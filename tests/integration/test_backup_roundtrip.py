"""scripts/backup.py on a real PostgreSQL: dump, encrypt, restore, compare.

Two kinds of target: a plain PostgreSQL (what the nightly check uses) and an imitation of a new
Supabase project: its own auth tables, an account without superuser rights, and default rights
that give anon everything. The imitation is not Supabase; see docs/deployment/BACKUPS.md.
"""

import json
import os
import shutil
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from sqlalchemy.engine import make_url

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import backup
from backup import BackupError

SERVER_URL = os.environ.get("SEOULMATE_TEST_DATABASE_URL", "")
STUB = Path(__file__).with_name("supabase_stub.sql")
PASSPHRASE = "a passphrase for tests only"
MINA, JUN = str(uuid.uuid4()), str(uuid.uuid4())

pytestmark = pytest.mark.skipif(not shutil.which("gpg"), reason="needs gpg")

# The account tables with the parts of Supabase's that can trouble a restore: generated columns,
# partial and expression indexes, comments on indexes, a check, row security, and many more columns than the stub.
REAL_AUTH = """
ALTER TABLE auth.users
    ADD instance_id uuid, ADD aud varchar(255), ADD role varchar(255), ADD encrypted_password varchar(255),
    ADD email_confirmed_at timestamptz, ADD confirmation_token varchar(255), ADD recovery_token varchar(255),
    ADD email_change_confirm_status smallint DEFAULT 0, ADD banned_until timestamptz, ADD raw_app_meta_data jsonb,
    ADD phone text DEFAULT NULL::varchar, ADD phone_confirmed_at timestamptz, ADD updated_at timestamptz,
    ADD confirmed_at timestamptz GENERATED ALWAYS AS (LEAST(email_confirmed_at, phone_confirmed_at)) STORED,
    ADD is_sso_user boolean NOT NULL DEFAULT false, ADD is_anonymous boolean NOT NULL DEFAULT false,
    ADD CONSTRAINT users_phone_key UNIQUE (phone),
    ADD CONSTRAINT users_email_change_confirm_status_check CHECK (email_change_confirm_status BETWEEN 0 AND 2);
CREATE UNIQUE INDEX users_email_partial_key ON auth.users (email) WHERE is_sso_user = false;
CREATE UNIQUE INDEX confirmation_token_idx ON auth.users (confirmation_token)
    WHERE confirmation_token::text !~ '^[0-9 ]*$';
CREATE INDEX users_instance_id_email_idx ON auth.users (instance_id, lower(email::text));
ALTER TABLE auth.identities
    ADD email text GENERATED ALWAYS AS (lower(identity_data ->> 'email')) STORED,
    ADD last_sign_in_at timestamptz,
    ADD CONSTRAINT identities_provider_id_provider_unique UNIQUE (provider_id, provider);
CREATE INDEX identities_email_idx ON auth.identities (email text_pattern_ops);
COMMENT ON INDEX auth.users_email_partial_key IS 'Auth: only when is_sso_user is false';
COMMENT ON INDEX auth.identities_email_idx IS 'Auth: queries on the email column';
ALTER TABLE auth.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth.identities ENABLE ROW LEVEL SECURITY;
-- Supabase's own function in public, for its own event trigger: not ours to restore.
CREATE FUNCTION public.rls_auto_enable() RETURNS event_trigger LANGUAGE plpgsql AS $$ BEGIN END $$;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON FUNCTIONS TO anon, authenticated, service_role;
"""

SIGN_UP = """
INSERT INTO auth.users (id, email, raw_user_meta_data, email_confirmed_at, encrypted_password)
VALUES (%s, %s, jsonb_build_object('display_name', %s::text), now(), 'hash')"""

NEW_DRAMA = """
INSERT INTO public.dramas (catalog_index, source_key, slug, image_id, title)
VALUES (%(number)s, %(key)s, %(key)s, %(key)s, %(title)s) RETURNING id"""


def url_of(name: str, **changes) -> str:
    return make_url(SERVER_URL).set(database=name, **changes).render_as_string(hide_password=False)


@pytest.fixture(scope="module")
def empty_database(empty_database):
    """The stub with Supabase's larger account tables; the migrations then run on top of it."""
    with psycopg.connect(empty_database) as connection:
        connection.execute(REAL_AUTH)
    return empty_database


@pytest.fixture(scope="module")
def source(database_url):
    with psycopg.connect(database_url) as connection:
        for user, email, name in ((MINA, "Mina@example.com", "Mina"), (JUN, "jun@example.com", "Jun")):
            connection.execute(SIGN_UP, (user, email, name))
            connection.execute(
                """INSERT INTO auth.identities (user_id, provider, provider_id, identity_data)
                   VALUES (%s, 'email', %s, jsonb_build_object('email', %s::text))""", (user, user, email))
        # A name changed after signing up: a sign-up trigger that fires during a restore would lose it.
        connection.execute("UPDATE public.profiles SET display_name = 'Mina K.' WHERE id = %s", (MINA,))
        drama = connection.execute(
            NEW_DRAMA, {"number": 0, "key": "a", "title": 'Signal \\ "tvN"'}).fetchone()[0]
        connection.execute("""INSERT INTO public.community_posts (user_id, drama_id, post_type, title, body)
                              VALUES (%s, %s, 'review', 'Great', E'two\nlines\tand 한국어')""", (MINA, drama))
        connection.execute("INSERT INTO public.drama_notes (user_id, drama_id, body) VALUES (%s, %s, 'mine')",
                           (JUN, drama))
        for user in (MINA, JUN):
            connection.execute("INSERT INTO public.ratings (user_id, drama_id, rating) VALUES (%s, %s, 8)", (user, drama))
        connection.execute("INSERT INTO storage.objects (bucket_id, name) VALUES ('avatars', %s)", (f"{MINA}/avatar",))
    return database_url


@pytest.fixture(scope="module")
def encrypted(source, tmp_path_factory):
    """One encrypted backup of the source, made by the same steps as the nightly run."""
    folder = tmp_path_factory.mktemp("backup")
    parts = folder / "parts"
    parts.mkdir()
    facts, avatars = backup.dump_database(backup.parse_url(source, "source"), parts)
    assert avatars == [f"{MINA}/avatar"]
    backup.pack(parts, {"created": "now", "problems": [], **facts}, folder / "backup.tar")
    backup.encrypt(folder / "backup.tar", folder / "backup.gpg", PASSPHRASE)
    assert b"example.com" not in (folder / "backup.gpg").read_bytes()
    return folder / "backup.gpg"


@pytest.fixture
def new_database():
    """Makes new databases; drops them and the test's own accounts afterwards."""
    made = []

    def make(owner: str | None = None) -> str:
        name = f"seoulmate_test_{uuid.uuid4().hex[:10]}"
        with psycopg.connect(SERVER_URL, autocommit=True) as server:
            server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            made.append((name, owner))
            if owner:
                server.execute(sql.SQL("ALTER DATABASE {} OWNER TO {}").format(sql.Identifier(name), sql.Identifier(owner)))
        return name

    yield make
    with psycopg.connect(SERVER_URL, autocommit=True) as server:
        for name, owner in made:
            server.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
            if owner:
                server.execute(sql.SQL("DROP ROLE {}, {}").format(sql.Identifier(owner), sql.Identifier(f"{owner}_auth")))


@pytest.fixture
def new_project(new_database):
    """An imitation of a new Supabase project; returns the URL of its limited account."""
    account = f"seoulmate_test_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(SERVER_URL, autocommit=True) as server:
        server.execute(sql.SQL("CREATE ROLE {} LOGIN BYPASSRLS PASSWORD 'test'").format(sql.Identifier(account)))
        server.execute(sql.SQL("CREATE ROLE {}").format(sql.Identifier(f"{account}_auth")))
    name = new_database(account)
    with psycopg.connect(url_of(name)) as connection:
        connection.execute(STUB.read_text(encoding="utf-8"))
        connection.execute(REAL_AUTH.replace("DEFAULT PRIVILEGES", f"DEFAULT PRIVILEGES FOR ROLE {account}"))
        # A newer project can have columns that the backup doesn't know.
        connection.execute("ALTER TABLE auth.users ADD something_new text")
        connection.execute(f"""
            ALTER TABLE auth.users OWNER TO {account}_auth; ALTER TABLE auth.identities OWNER TO {account}_auth;
            GRANT USAGE ON SCHEMA auth, storage TO {account}, {account}_auth;
            GRANT ALL ON ALL TABLES IN SCHEMA auth, storage TO {account};
            ALTER TABLE storage.objects OWNER TO {account}""")
    return url_of(name, username=account, password="test")


def restore(encrypted, url, folder, passphrase=PASSPHRASE):
    folder.mkdir()
    manifest = backup.unpack(encrypted, passphrase, folder)
    backup.restore_database(folder, manifest, backup.parse_url(url, "target"))


def rows(url, query):
    with psycopg.connect(url) as connection:
        return connection.execute(query).fetchall()


ALL_ROWS = [
    "SELECT * FROM public.profiles ORDER BY id", "SELECT * FROM public.community_posts",
    "SELECT * FROM public.drama_notes", "SELECT * FROM public.dramas",
    "SELECT id, email, raw_user_meta_data, encrypted_password, confirmed_at FROM auth.users ORDER BY id",
    "SELECT id, user_id, provider_id, identity_data, email FROM auth.identities ORDER BY id",
    "SELECT id, public, file_size_limit, allowed_mime_types FROM storage.buckets",
]


def check_restored(source, target, admin):
    for query in ALL_ROWS:
        assert rows(target, query) == rows(source, query), query
    with backup.connect(backup.parse_url(source, "s")) as one, backup.connect(backup.parse_url(target, "t")) as two:
        wanted, found = backup.describe(one), backup.describe(two)
    assert backup.differences(wanted, found) == [] and wanted == found
    assert wanted["structure"]["grants"]["table dramas to anon"] == "SELECT"
    assert "table drama_notes to anon" not in found["structure"]["grants"]
    assert "storage.objects.avatars_owner_insert" in found["structure"]["policies"]

    # The next account gets its profile from the trigger, and the next drama a free id.
    with psycopg.connect(admin) as connection:
        new = str(uuid.uuid4())
        connection.execute(SIGN_UP, (new, "new@example.com", "New"))
        assert connection.execute("SELECT display_name FROM public.profiles WHERE id = %s", (new,)).fetchone() == ("New",)
        connection.execute(NEW_DRAMA, {"number": 1, "key": "b", "title": "Next"})
        # The access rules work: visitors read dramas, and never the notes.
        connection.execute("SET LOCAL ROLE anon")
        assert connection.execute("SELECT count(*) FROM public.dramas").fetchone() == (2,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            connection.execute("SELECT 1 FROM public.drama_notes")
        connection.rollback()
        # Somebody who is signed in sees only their own ratings.
        connection.execute("SET LOCAL ROLE authenticated")
        connection.execute("SELECT set_config('request.jwt.claim.sub', %s, true)", (JUN,))
        assert connection.execute("SELECT user_id::text FROM public.ratings").fetchall() == [(JUN,)]


def test_restore_into_a_plain_postgresql(source, encrypted, new_database, tmp_path):
    target = url_of(new_database())
    restore(encrypted, target, tmp_path / "r")
    check_restored(source, target, target)
    indexes = {name for (name,) in rows(target, "SELECT indexname FROM pg_indexes WHERE schemaname = 'auth'")}
    assert {"users_email_partial_key", "confirmation_token_idx", "identities_email_idx"} <= indexes


def test_counts_are_exact_while_people_use_the_site(source, new_database, tmp_path, monkeypatch):
    """A row written after the count, but before the dump, must be in neither."""
    dump, late = backup.run_tool, str(uuid.uuid4())

    def write_first(command, *arguments):
        if "--schema=public" in command:
            with psycopg.connect(source) as connection:
                connection.execute(SIGN_UP, (late, "late@example.com", "Late"))
        return dump(command, *arguments)

    monkeypatch.setattr(backup, "run_tool", write_first)
    try:
        facts, _avatars = backup.dump_database(backup.parse_url(source, "source"), tmp_path)
    finally:
        with psycopg.connect(source) as connection:
            connection.execute("DELETE FROM auth.users WHERE id = %s", (late,))
    assert facts["rows"]["auth.users"] == facts["rows"]["public.profiles"] == 2
    target = url_of(new_database())
    backup.restore_database(tmp_path, facts, backup.parse_url(target, "target"))
    assert rows(target, "SELECT count(*) FROM auth.users") == [(2,)]


def test_restore_into_an_imitated_supabase_project(source, encrypted, new_project, tmp_path):
    restore(encrypted, new_project, tmp_path / "r")
    check_restored(source, new_project, url_of(make_url(new_project).database))


def test_a_target_with_tables_or_accounts_is_refused(encrypted, source, new_database, new_project, tmp_path):
    with pytest.raises(BackupError, match="not empty"):
        restore(encrypted, source, tmp_path / "a")
    other = url_of(new_database())
    with psycopg.connect(other) as connection:
        connection.execute("CREATE TABLE public.something (id int)")
    with pytest.raises(BackupError, match="not empty"):
        restore(encrypted, other, tmp_path / "b")
    with psycopg.connect(new_project) as connection:
        connection.execute("INSERT INTO auth.users (id) VALUES (gen_random_uuid())")
    with pytest.raises(BackupError, match="accounts"):
        restore(encrypted, new_project, tmp_path / "c")


def test_wrong_passphrase_and_damaged_files(encrypted, tmp_path):
    def attempt(path, passphrase=PASSPHRASE):
        folder = tmp_path / uuid.uuid4().hex
        folder.mkdir()
        with pytest.raises(BackupError, match="decrypted"):
            backup.unpack(path, passphrase, folder)
        assert list(folder.iterdir()) == []  # nothing half decrypted stays behind

    attempt(encrypted, "another passphrase, long enough")
    content = encrypted.read_bytes()
    for name, changed in {
        "one byte": content[:-200] + bytes([content[-200] ^ 1]) + content[-199:],
        "cut off": content[: len(content) // 2],
    }.items():
        path = tmp_path / name
        path.write_bytes(changed)
        attempt(path)


def test_a_part_that_does_not_match_its_checksum(encrypted, tmp_path):
    """The right passphrase, but wrong content: only the manifest can tell."""
    folder = tmp_path / "parts"
    folder.mkdir()
    manifest = backup.unpack(encrypted, PASSPHRASE, folder)
    backup.pack(folder, manifest, tmp_path / "x.tar")
    raw = (tmp_path / "x.tar").read_bytes()
    good = (folder / "auth.dump").read_bytes()
    (tmp_path / "x.tar").write_bytes(raw.replace(good, good[:-1] + bytes([good[-1] ^ 1])))
    backup.encrypt(tmp_path / "x.tar", tmp_path / "x.gpg", PASSPHRASE)
    (tmp_path / "again").mkdir()
    with pytest.raises(BackupError, match="auth.dump doesn't match"):
        backup.unpack(tmp_path / "x.gpg", PASSPHRASE, tmp_path / "again")


def test_lost_rows_are_noticed(encrypted, new_database, tmp_path):
    folder = tmp_path / "r"
    folder.mkdir()
    manifest = backup.unpack(encrypted, PASSPHRASE, folder)
    manifest["rows"]["public.community_posts"] += 1
    manifest["structure"]["policies"]["public.dramas.gone"] = "x"
    with pytest.raises(BackupError) as error:
        backup.restore_database(folder, manifest, backup.parse_url(url_of(new_database()), "target"))
    assert "public.community_posts: a different number of rows" in str(error.value)
    assert "policies: public.dramas.gone" in str(error.value)


def test_a_failed_restore_changes_nothing_and_prints_no_rows(encrypted, new_project, tmp_path):
    with psycopg.connect(url_of(make_url(new_project).database)) as connection:
        connection.execute("ALTER TABLE auth.users ADD CONSTRAINT no_mina CHECK (email NOT LIKE 'Mina%')")
    with pytest.raises(BackupError) as error:
        restore(encrypted, new_project, tmp_path / "r")
    assert "the accounts (error code 23514)" in str(error.value) and "example.com" not in str(error.value)
    assert rows(new_project, "SELECT count(*) FROM auth.users") == [(0,)]
    assert rows(new_project, "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'") == [(0,)]


def test_no_backup_of_a_database_without_dramas(source, new_database, tmp_path):
    copy = new_database()
    with psycopg.connect(url_of(copy)) as connection:
        connection.execute(STUB.read_text(encoding="utf-8"))
        connection.execute("CREATE TABLE public.dramas (); CREATE TABLE public.alembic_version (version_num text)")
    with pytest.raises(BackupError, match="0 rows"):
        backup.dump_database(backup.parse_url(url_of(copy), "source"), tmp_path)


def test_the_whole_command(source, new_database, tmp_path, monkeypatch, capfd):
    """run --output, then restore and extract, the way a person uses them."""
    monkeypatch.setenv("DATABASE_URL", source.replace("postgresql://", "postgresql+psycopg://", 1))
    monkeypatch.setenv("VERIFY_DATABASE_URL", url_of(new_database()))
    monkeypatch.setenv("BACKUP_PASSPHRASE", PASSPHRASE)
    monkeypatch.setenv("SUPABASE_URL", "http://localhost:9")  # nothing answers there
    monkeypatch.delenv("VM_HOST", raising=False)
    # The side parts fail, so the run fails; the copy of the database is there and complete.
    assert backup.main(["run", "--output", str(tmp_path / "out")]) == 1
    (saved,) = (tmp_path / "out").iterdir()
    assert backup.backup_time(saved.name)

    target = url_of(new_database())
    monkeypatch.setenv("RESTORE_DATABASE_URL", target)
    assert backup.main(["restore", str(saved)]) == 0
    assert rows(target, "SELECT count(*) FROM auth.users") == [(2,)]
    assert backup.main(["restore", str(saved)]) == 1  # not empty any more
    assert backup.main(["extract", str(saved), str(tmp_path / "files")]) == 0
    assert "problems" in json.loads((tmp_path / "files/manifest.json").read_text())

    printed = "".join(capfd.readouterr())
    assert "taste profiles could not be copied" in printed and "Some avatars could not be fetched" in printed
    for private in (MINA, JUN, "example.com", "Mina", PASSPHRASE):
        assert private not in printed
