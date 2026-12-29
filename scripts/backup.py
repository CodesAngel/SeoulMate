"""Encrypted backups of what exists nowhere else: accounts, user content, avatars, taste profiles.

  run             dump, encrypt, restore the encrypted file into an empty throwaway PostgreSQL,
                  compare, upload to a private Hugging Face dataset, remove old copies
  restore         put the database of a backup into an EMPTY database (also the check in "run")
  extract         decrypt a backup into a folder (avatars.tar, user_profiles.tar and the dumps)
  upload-avatars  put the avatars of a backup back into Supabase Storage

Setup, checks and the steps for a real restore: docs/deployment/BACKUPS.md.

The repository and its Actions logs are public. So this script never prints rows, emails, file
names with user ids, passwords, or the text of an unexpected error (only its type and line).
"""

import argparse
import contextlib
import getpass
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote

DEFAULT_REPO = "mehmoodulhaq570/seoulmate-backups"
MIN_PASSPHRASE = 20
DAILY_COPIES = 7
WEEKLY_COPIES = 4
MAX_AVATAR_BYTES = 10 * 1024 * 1024  # the bucket allows 2 MB
AVATARS_SECONDS = 600
PROFILES_SECONDS = 300
NAME = re.compile(r"seoulmate-([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{4}Z)\.tar\.gpg")
NAME_TIME = "%Y-%m-%dT%H%MZ"
# Not passed on to the programs this script starts.
SECRETS = ("DATABASE_URL", "BACKUP_PASSPHRASE", "HF_TOKEN", "VERIFY_DATABASE_URL",
           "RESTORE_DATABASE_URL", "SUPABASE_SECRET_KEY", "VM_SSH_KEY")


class BackupError(Exception):
    """A problem with a message that is safe to print in a public log."""


def say(message: str) -> None:
    print(message, flush=True)


def fail(message: str) -> None:
    prefix = "::error::" if os.environ.get("GITHUB_ACTIONS") else "ERROR: "
    print(f"{prefix}{message}", flush=True)


# --- names and retention -------------------------------------------------------------------------

def backup_name(now: datetime) -> str:
    return f"seoulmate-{now.astimezone(timezone.utc).strftime(NAME_TIME)}.tar.gpg"


def backup_time(name: str) -> datetime | None:
    """When this copy was made; None for any file that is not exactly one of ours."""
    match = NAME.fullmatch(name)
    if not match:
        return None
    try:
        return datetime.strptime(match[1], NAME_TIME).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def copies_to_delete(names, now: datetime) -> list[str]:
    """Everything of ours except the newest copy of each of the 7 newest days and 4 newest weeks.

    Nothing older than those 4 ISO weeks is kept, also not after a gap: a deleted account must
    not stay in a backup for longer.
    """
    ours = sorted(((made, name) for name in names if (made := backup_time(name))), reverse=True)
    this_monday = now.date() - timedelta(days=now.weekday())
    oldest = this_monday - timedelta(weeks=WEEKLY_COPIES - 1)
    days, weeks = {}, {}
    for made, name in ours:
        if made.date() >= oldest:
            days.setdefault(made.date(), name)
            weeks.setdefault(made.isocalendar()[:2], name)
    keep = {*list(days.values())[:DAILY_COPIES], *weeks.values()}
    return [name for _made, name in ours if name not in keep]


# --- passphrase and encryption -------------------------------------------------------------------

def check_passphrase(value: str) -> str:
    value = value.strip("\r\n")
    if "\n" in value or "\r" in value:
        raise BackupError("The backup passphrase must be one line.")
    if len(value.strip()) < MIN_PASSPHRASE:
        raise BackupError(f"The backup passphrase needs at least {MIN_PASSPHRASE} characters.")
    return value


def read_passphrase(fd: int | None) -> str:
    if fd is not None:
        with os.fdopen(fd, encoding="utf-8") as stream:
            return check_passphrase(stream.read())
    if "BACKUP_PASSPHRASE" in os.environ:
        return check_passphrase(os.environ["BACKUP_PASSPHRASE"])
    if sys.stdin.isatty():
        return check_passphrase(getpass.getpass("Backup passphrase: "))
    raise BackupError("Set BACKUP_PASSPHRASE or use --passphrase-fd.")


def gpg(arguments: list[str], passphrase: str) -> bool:
    # Its own home folder: nothing in the user's keyring or settings plays a part.
    home = tempfile.mkdtemp(prefix="smgpg-")
    try:
        done = subprocess.run(
            [tool("gpg"), "--homedir", home, "--batch", "--yes", "--quiet", "--no-symkey-cache",
             "--pinentry-mode", "loopback", "--passphrase-fd", "0", *arguments],
            input=passphrase.encode() + b"\n", env=child_env(), capture_output=True,
        )
        return done.returncode == 0
    finally:
        if shutil.which("gpgconf"):
            subprocess.run(["gpgconf", "--homedir", home, "--kill", "all"], capture_output=True)
        shutil.rmtree(home, ignore_errors=True)


def encrypt(plain: Path, target: Path, passphrase: str) -> None:
    # The dumps are compressed already. The high s2k count makes guessing the passphrase slow.
    if not gpg(["--symmetric", "--cipher-algo", "AES256", "--s2k-digest-algo", "SHA512",
                "--s2k-count", "65011712", "--compress-algo", "none",
                "--output", str(target), str(plain)], passphrase):
        raise BackupError("gpg could not encrypt the backup.")


def decrypt(source: Path, target: Path, passphrase: str) -> None:
    if not gpg(["--output", str(target), "--decrypt", str(source)], passphrase):
        target.unlink(missing_ok=True)  # gpg writes data before it notices that a file was changed
        raise BackupError("The backup could not be decrypted: wrong passphrase, or a damaged file.")


# --- database connections and tools --------------------------------------------------------------

URL = re.compile(
    r"postgres(?:ql)?(?:\+\w+)?://(?:(?P<user>[^:/@]*)(?::(?P<password>[^@]*))?@)?"
    r"(?P<host>\[[^\]]+\]|[^:/?@]+)(?::(?P<port>\d+))?/(?P<dbname>[^?]+)(?:\?(?P<query>.*))?"
)
URL_OPTIONS = ("sslmode", "sslrootcert", "connect_timeout")


def is_local(database: dict) -> bool:
    return database["host"] in ("localhost", "127.0.0.1", "::1")


def parse_url(url: str, what: str) -> dict:
    """libpq settings from a URL, also in SQLAlchemy form (postgresql+psycopg://)."""
    match = URL.fullmatch(url.strip())
    if not match:
        raise BackupError(f"{what} is not a PostgreSQL URL with a host and a database name.")
    database = {
        "host": match["host"].strip("[]"),
        "port": match["port"] or "5432",
        "user": unquote(match["user"] or "postgres"),
        "dbname": unquote(match["dbname"]),
        "connect_timeout": "30",
    }
    if match["password"]:
        database["password"] = unquote(match["password"])
    for name, value in parse_qsl(match["query"] or ""):
        if name not in URL_OPTIONS:
            raise BackupError(f"{what} has an option this script doesn't know: {name}")
        database[name] = value
    if database["port"] == "6543":
        raise BackupError(f"{what} uses the transaction pooler. Use the session pooler, port 5432.")
    if not is_local(database) and database.setdefault("sslmode", "require") not in (
        "require", "verify-ca", "verify-full"
    ):
        raise BackupError(f"{what} must use sslmode=require.")
    return database


def database_from_env(name: str) -> dict:
    if not os.environ.get(name):
        raise BackupError(f"Set {name}.")
    return parse_url(os.environ[name], name)


def child_env(database: dict | None = None) -> dict:
    """The environment for a program: no secrets of ours, the password not on its command line."""
    env = {k: v for k, v in os.environ.items() if k not in SECRETS and not k.startswith("PG")}
    for name, value in (database or {}).items():
        env["PGDATABASE" if name == "dbname" else f"PG{name.upper()}"] = value
    return env


def tool(name: str) -> str:
    """Path of a program; for PostgreSQL's own the newest one installed, all from one version."""
    if name.startswith(("pg_", "psql")):
        folders = [Path(os.environ["PG_BIN"])] if os.environ.get("PG_BIN") else sorted(
            Path("/usr/lib/postgresql").glob("*/bin"), key=lambda p: float(p.parent.name), reverse=True
        )
        for folder in folders:
            if found := shutil.which(name, path=str(folder)):
                return found
    if found := shutil.which(name):
        return found
    raise BackupError(f"{name} is not installed.")


@contextlib.contextmanager
def connect(database: dict):
    import psycopg

    try:
        # Prepared statements are of no use here, and poolers don't always support them.
        connection = psycopg.connect(**database, prepare_threshold=None)
    except psycopg.OperationalError:
        raise BackupError(f"Can't connect to the database on {database['host']}.") from None
    with connection:
        # An empty search path makes PostgreSQL write out every name in full, so the source and
        # the restored copy describe themselves in the same words. No row security: an account
        # that sees only some rows then gets an error instead of a backup with holes.
        connection.execute("""
            SET search_path = ''; SET row_security = off;
            SET statement_timeout = 0; SET idle_in_transaction_session_timeout = 0""")
        connection.commit()
        yield connection


# --- what is in a database -----------------------------------------------------------------------

# Objects that belong to an extension are not in a dump, so they are not counted either.
OWN = "NOT EXISTS (SELECT 1 FROM pg_depend e WHERE e.objid = {}.oid AND e.deptype = 'e')"
PUBLIC_TABLES = f"""
    SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public' AND c.relkind = 'r' AND {OWN.format('c')} ORDER BY 1"""
# Supabase puts such functions in public (rls_auto_enable). They belong to the project, not to us.
EVENT_FUNCTIONS = """
    SELECT p.proname FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace
      AND p.prorettype = 'event_trigger'::regtype"""

GRANTS = f"""
    WITH things AS (
        SELECT CASE relkind WHEN 'S' THEN 'sequence ' ELSE 'table ' END || relname AS thing, relowner AS owner,
               coalesce(relacl, acldefault(CASE relkind WHEN 'S' THEN 's' ELSE 'r' END::"char", relowner)) AS acl
        FROM pg_class c WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p', 'v', 'm', 'S')
          AND {OWN.format('c')}
        UNION ALL
        SELECT 'column ' || c.relname || '.' || a.attname, c.relowner, a.attacl
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
        WHERE c.relnamespace = 'public'::regnamespace AND a.attacl IS NOT NULL AND {OWN.format('c')}
        UNION ALL
        SELECT 'function ' || p.oid::regprocedure, proowner, coalesce(proacl, acldefault('f', proowner))
        FROM pg_proc p WHERE pronamespace = 'public'::regnamespace
          AND prorettype <> 'event_trigger'::regtype AND {OWN.format('p')}
    )
    SELECT thing || ' to ' || coalesce(r.rolname, 'PUBLIC'),
           string_agg(privilege_type, ', ' ORDER BY privilege_type)
    FROM things, aclexplode(acl) g LEFT JOIN pg_roles r ON r.oid = g.grantee
    WHERE g.grantee <> owner GROUP BY 1"""

# What a restore must bring back besides the rows: per kind a query for names and properties.
# No expressions (checks, defaults, policy conditions): PostgreSQL can word the same one differently
# after a dump and restore, and a false alarm here would stop the backups.
STRUCTURE = {
    "columns": f"""
        SELECT c.relname || '.' || a.attname, concat_ws(' ', format_type(a.atttypid, a.atttypmod),
               CASE WHEN a.attnotnull THEN 'not null' END, CASE WHEN a.atthasdef THEN 'default' END)
        FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'
          AND a.attnum > 0 AND NOT a.attisdropped AND {OWN.format('c')}""",
    "constraints": """
        SELECT conrelid::regclass || ' ' || conname, contype::text FROM pg_constraint
        WHERE connamespace = 'public'::regnamespace AND contype <> 'n'""",
    "indexes": "SELECT indexname, tablename::text FROM pg_indexes WHERE schemaname = 'public'",
    "row security": """
        SELECT relname, 'on' FROM pg_class
        WHERE relnamespace = 'public'::regnamespace AND relrowsecurity""",
    "policies": """
        SELECT concat_ws('.', schemaname, tablename, policyname),
               concat_ws(' ', permissive, cmd, 'to', (SELECT string_agg(r, ',' ORDER BY r) FROM unnest(roles) r))
        FROM pg_policies WHERE schemaname = 'public' OR (schemaname = 'storage' AND tablename = 'objects')""",
    # On Supabase's own tables only the triggers that call a function of ours.
    "triggers": """
        SELECT concat_ws('.', t.tgrelid::regclass, t.tgname), t.tgenabled::text || t.tgtype || p.oid::regprocedure
        FROM pg_trigger t JOIN pg_proc p ON p.oid = t.tgfoid JOIN pg_class c ON c.oid = t.tgrelid
        WHERE NOT t.tgisinternal AND (c.relnamespace = 'public'::regnamespace
          OR (p.pronamespace = 'public'::regnamespace AND c.oid = to_regclass('auth.users')))""",
    "grants": GRANTS,
}


def describe(connection) -> dict:
    """Row counts, migration and structure, to compare a restored copy with its source."""
    from psycopg import sql

    tables = [("public", name) for (name,) in connection.execute(PUBLIC_TABLES)]
    tables += [("auth", "users"), ("auth", "identities")]
    rows = {
        ".".join(table): connection.execute(
            sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(*table))
        ).fetchone()[0]
        for table in tables
    }
    if "public.alembic_version" not in rows:
        raise BackupError("This database has no alembic_version table: it is not a SeoulMate database.")
    revisions = sorted(r for (r,) in connection.execute("SELECT version_num FROM public.alembic_version"))
    return {
        "alembic_revision": ",".join(revisions),
        "rows": rows,
        "structure": {kind: dict(sorted(connection.execute(query).fetchall())) for kind, query in STRUCTURE.items()},
    }


def differences(expected: dict, found: dict) -> list[str]:
    """What is not the same, in words that are safe to print."""
    lines = []
    if expected["alembic_revision"] != found["alembic_revision"]:
        lines.append(f"migration {found['alembic_revision']} instead of {expected['alembic_revision']}")
    for table in sorted({*expected["rows"], *found["rows"]}):
        if (want := expected["rows"].get(table)) != (got := found["rows"].get(table)):
            lines.append(f"{table}: " + ("table missing" if got is None else "table not expected" if want is None
                                         else "a different number of rows"))
    for kind, wanted in expected["structure"].items():
        got = found["structure"][kind]
        changed = sorted(name for name in {*wanted, *got} if wanted.get(name) != got.get(name))
        lines += [f"{kind}: {name}" for name in changed]
    return lines


# --- collecting the parts ------------------------------------------------------------------------

def run_tool(command: list[str], database: dict | None, action: str) -> bytes:
    done = subprocess.run(command, env=child_env(database), capture_output=True)
    if done.returncode:
        # Only the first line of these programs' own errors; the rest can repeat SQL and values.
        reason = next((line for line in done.stderr.decode(errors="replace").splitlines() if "error:" in line), "")
        if database and database.get("password"):
            reason = reason.replace(database["password"], "***")
        raise BackupError(f"{action} failed. {reason}".strip())
    return done.stdout


def dump_database(source: dict, folder: Path) -> tuple[dict, list[str]]:
    """Write the dumps; return the manifest entries and the names of the avatar files."""
    with connect(source) as connection:
        connection.isolation_level = _repeatable_read()
        connection.read_only = True
        # The dumps and the counts look at the same moment, so they agree while people use the site.
        snapshot = connection.execute("SELECT pg_export_snapshot()").fetchone()[0]
        facts = describe(connection)
        if not facts["rows"].get("public.dramas"):
            raise BackupError("The dramas table is missing or has 0 rows. Something is wrong with the "
                              "database, so no backup was made and the old copies were left alone.")
        facts["postgresql"] = connection.execute("SHOW server_version").fetchone()[0]
        facts["event_functions"] = [name for (name,) in connection.execute(EVENT_FUNCTIONS)]
        facts["roles"] = [name for (name,) in connection.execute("""
            SELECT DISTINCT r.rolname::text FROM pg_roles r WHERE r.oid IN (
                SELECT (aclexplode(relacl)).grantee FROM pg_class WHERE relnamespace = 'public'::regnamespace
                UNION SELECT (aclexplode(a.attacl)).grantee FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
                      WHERE c.relnamespace = 'public'::regnamespace
                UNION SELECT (aclexplode(proacl)).grantee FROM pg_proc WHERE pronamespace = 'public'::regnamespace
                UNION SELECT unnest(polroles) FROM pg_policy)
            ORDER BY 1""")]
        columns = ("id", "name", "public", "file_size_limit", "allowed_mime_types")
        facts["buckets"] = [dict(zip(columns, row)) for row in connection.execute(
            f"SELECT {', '.join(columns)} FROM storage.buckets ORDER BY id")]
        avatars = [name for (name,) in connection.execute(
            "SELECT name FROM storage.objects WHERE bucket_id = 'avatars' ORDER BY name")]
        common = [tool("pg_dump"), "--format=custom", f"--snapshot={snapshot}", "--lock-wait-timeout=60000",
                  "--no-publications", "--no-subscriptions", "--no-security-labels"]
        for name, options in {
            "public.dump": ["--schema=public"],
            "auth.dump": ["--table=auth.users", "--table=auth.identities", "--no-privileges"],
            # Only for the access rules on avatars, which are outside schema public.
            "storage.dump": ["--schema-only", "--table=storage.objects", "--no-privileges"],
        }.items():
            run_tool([*common, *options, f"--file={folder / name}"], source, f"Dumping {name}")
    return facts, avatars


def _repeatable_read():
    from psycopg import IsolationLevel

    return IsolationLevel.REPEATABLE_READ


def fetch_avatars(session, base_url: str, names: list[str], target: Path) -> list[str]:
    """Save the avatars into a tar; return the names that could not be fetched."""
    missing, failed_in_a_row = [], 0
    deadline = time.monotonic() + AVATARS_SECONDS
    stamp = int(time.time())
    with tarfile.open(target, "w") as archive:
        for name in names:
            content = None
            if failed_in_a_row < 5 and time.monotonic() < deadline:
                # The stamp avoids an old copy from the cache: a new avatar replaces the same file.
                url = f"{base_url.rstrip('/')}/storage/v1/object/public/avatars/{quote(name, safe='/')}?backup={stamp}"
                content = _download(session, url)
            if content is None:
                failed_in_a_row += 1
                missing.append(name)
                continue
            failed_in_a_row = 0
            member = tarfile.TarInfo(name)
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
    return missing


def _download(session, url: str) -> bytes | None:
    import requests

    for attempt in range(3):
        try:
            answer = session.get(url, timeout=30)
            if answer.status_code == 200 and 0 < len(answer.content) <= MAX_AVATAR_BYTES:
                return answer.content
            if answer.status_code in (400, 404):
                return None
        except requests.RequestException:
            pass
        time.sleep(attempt)
    return None


def still_there(source: dict, names: list[str]) -> bool:
    """Whether any of these avatars still exists: somebody may have deleted theirs meanwhile."""
    with connect(source) as connection:
        return connection.execute(
            "SELECT EXISTS (SELECT 1 FROM storage.objects WHERE bucket_id = 'avatars' AND name = ANY(%s))", (names,)
        ).fetchone()[0]


def fetch_profiles(target: Path) -> bool:
    """Copy the taste profiles from the server; they exist only there, as files."""
    host, user, key = (os.environ.get(name, "") for name in ("VM_HOST", "VM_USER", "VM_SSH_KEY_FILE"))
    if not (host and user and key):
        return False
    command = ["ssh", "-i", key, "-o", "BatchMode=yes", "-o", "ConnectTimeout=30", "-o", "ServerAliveInterval=15",
               f"{user}@{host}",
               "tar -C SeoulMate/backend/runtime_data --exclude='*.tmp' -cf - user_profiles"]
    try:
        with target.open("wb") as output:
            done = subprocess.run(command, env=child_env(), stdin=subprocess.DEVNULL, stdout=output,
                                  stderr=subprocess.DEVNULL, timeout=PROFILES_SECONDS)
        # 1 means that a file changed or went away while tar was reading; the API is running.
        return done.returncode in (0, 1) and check_profiles(target)
    except (OSError, subprocess.TimeoutExpired):
        return False


def check_profiles(path: Path) -> bool:
    """Whether the tar is complete and holds only plain files in user_profiles/."""
    try:
        with tarfile.open(path) as archive:
            for member in archive:
                parts = Path(member.name).parts
                if parts[:1] != ("user_profiles",) or ".." in parts or not (member.isfile() or member.isdir()):
                    return False
        # Without this marker at the end the connection broke off; tarfile alone doesn't mind.
        with path.open("rb") as stream:
            stream.seek(-1024, os.SEEK_END)
            return stream.read() == bytes(1024)
    except (tarfile.TarError, OSError):
        return False


# --- one file ------------------------------------------------------------------------------------

def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


DATABASE_PARTS = ("public.dump", "auth.dump", "storage.dump")
SIDE_PARTS = ("avatars.tar", "user_profiles.tar")


def pack(folder: Path, manifest: dict, target: Path) -> None:
    names = [name for name in (*DATABASE_PARTS, *SIDE_PARTS) if (folder / name).exists()]
    manifest["parts"] = {
        name: {"bytes": (folder / name).stat().st_size, "sha256": sha256(folder / name)} for name in names
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    with tarfile.open(target, "w") as archive:
        for name in ("manifest.json", *names):
            archive.add(folder / name, arcname=name)


def unpack(encrypted: Path, passphrase: str, folder: Path) -> dict:
    """Decrypt into this folder, check every part against the manifest, and return the manifest."""
    plain = folder / "backup.tar"
    decrypt(encrypted, plain, passphrase)
    try:
        with tarfile.open(plain) as archive:
            for member in archive:
                if member.name not in ("manifest.json", *DATABASE_PARTS, *SIDE_PARTS) or not member.isfile():
                    raise BackupError("The backup holds a file that doesn't belong there.")
                archive.extract(member, folder, filter="data")
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        parts = manifest["parts"]
    except (tarfile.TarError, OSError, ValueError, KeyError):
        raise BackupError("The backup is damaged: it can't be unpacked.") from None
    finally:
        plain.unlink(missing_ok=True)
    for name in DATABASE_PARTS:
        if name not in parts:
            raise BackupError(f"The backup has no {name}.")
    for name, wanted in parts.items():
        path = folder / name
        if not path.is_file() or path.stat().st_size != wanted["bytes"] or sha256(path) != wanted["sha256"]:
            raise BackupError(f"The backup is damaged: {name} doesn't match its checksum.")
    return manifest


# --- restore -------------------------------------------------------------------------------------

# What the dump expects from Supabase, for a plain PostgreSQL (like tests/integration/supabase_stub.sql).
# auth.users and auth.identities themselves come from the dump.
SUPABASE_STAND_IN = """
CREATE SCHEMA IF NOT EXISTS auth;
CREATE SCHEMA IF NOT EXISTS storage;
GRANT USAGE ON SCHEMA public, auth, storage TO anon, authenticated, service_role;
CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS
    $$ SELECT coalesce(nullif(current_setting('request.jwt.claim.sub', true), ''),
        nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'sub')::uuid $$;
CREATE OR REPLACE FUNCTION auth.role() RETURNS text LANGUAGE sql STABLE AS
    $$ SELECT coalesce(nullif(current_setting('request.jwt.claim.role', true), ''),
        nullif(current_setting('request.jwt.claims', true), '')::jsonb ->> 'role') $$;
CREATE OR REPLACE FUNCTION auth.jwt() RETURNS jsonb LANGUAGE sql STABLE AS
    $$ SELECT nullif(current_setting('request.jwt.claims', true), '')::jsonb $$;
CREATE OR REPLACE FUNCTION storage.foldername(name text) RETURNS text[] LANGUAGE sql IMMUTABLE AS
    $$ SELECT (string_to_array(name, '/'))[1 : array_length(string_to_array(name, '/'), 1) - 1] $$;
CREATE TABLE IF NOT EXISTS storage.buckets (
    id text PRIMARY KEY, name text NOT NULL, public boolean DEFAULT false,
    file_size_limit bigint, allowed_mime_types text[]);
CREATE TABLE IF NOT EXISTS storage.objects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(), bucket_id text REFERENCES storage.buckets (id),
    name text, owner uuid);
ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;
"""

# Supabase gives anon and authenticated every right on each new table in public. The dump only says
# what differs from PostgreSQL's own defaults, so those extra rights would stay. Take them away
# first; the dump's own grants come right after.
REVOKE_DEFAULTS = """
DO $$
DECLARE thing record;
BEGIN
    FOR thing IN
        SELECT DISTINCT 'TABLE' AS kind, c.oid::regclass::text AS name, r.rolname
        FROM pg_catalog.pg_class c, pg_catalog.aclexplode(c.relacl) g JOIN pg_catalog.pg_roles r ON r.oid = g.grantee
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm', 'S')
          AND g.grantee <> c.relowner
        UNION
        SELECT 'FUNCTION', p.oid::regprocedure::text, r.rolname
        FROM pg_catalog.pg_proc p, pg_catalog.aclexplode(p.proacl) g JOIN pg_catalog.pg_roles r ON r.oid = g.grantee
        WHERE p.pronamespace = 'public'::regnamespace AND p.prorettype <> 'event_trigger'::regtype
          AND g.grantee <> p.proowner
    LOOP
        EXECUTE format('REVOKE ALL ON %s %s FROM %I', thing.kind, thing.name, thing.rolname);
    END LOOP;
END $$;
"""


class Dump:
    """One pg_dump archive, taken apart by its table of contents."""

    def __init__(self, path: Path):
        self.path = path

    def entries(self, section: str) -> list[tuple[str, str]]:
        """(line of the list, its text without the numbers), in the archive's order."""
        listed = run_tool([tool("pg_restore"), "--list", f"--section={section}", str(self.path)], None,
                          f"Reading {self.path.name}").decode()
        return [(line, line.split(" ", 3)[3]) for line in listed.splitlines() if re.match(r"\d+; ", line)]

    def sql(self, lines: list[str]) -> bytes:
        """The SQL for exactly these entries, without owners: the restoring account owns everything."""
        if not lines:
            return b""
        chosen = self.path.with_suffix(".list")
        chosen.write_text("\n".join(lines) + "\n", encoding="utf-8")
        output = self.path.with_suffix(".sql")
        run_tool([tool("pg_restore"), "--no-owner", f"--use-list={chosen}", f"--file={output}", str(self.path)],
                 None, f"Reading {self.path.name}")
        try:
            return output.read_bytes()
        finally:
            output.unlink()


def restore_steps(folder: Path, manifest: dict, plain: bool) -> list[tuple[str, bytes]]:
    """The whole restore as SQL in order. plain: a PostgreSQL without Supabase's auth schema."""
    public, auth = Dump(folder / "public.dump"), Dump(folder / "auth.dump")

    # Schema public exists already in a new database. The default rights belong to Supabase's own
    # roles, and a new project brings the same ones.
    skipped = ["SCHEMA - public ", "COMMENT - SCHEMA public ", "ACL - SCHEMA public ", "DEFAULT ACL "]
    for name in manifest["event_functions"]:
        skipped += [f"FUNCTION public {name}() ", f"ACL public FUNCTION {name}() ", f"COMMENT public FUNCTION {name}() "]
    before = [entry for entry in public.entries("pre-data") if not entry[1].startswith(tuple(skipped))]
    after = [line for line, text in public.entries("post-data") if not text.startswith(tuple(skipped))]
    grants = [line for line, text in before if text.startswith("ACL ")]
    tables = [line for line, text in before if not text.startswith("ACL ")]
    rows = [line for line, _text in public.entries("data")]
    # Not in name order: an identity needs its user first.
    accounts = [line for name in ("users", "identities") for line, text in auth.entries("data")
                if text.startswith(f"TABLE DATA auth {name} ")]
    if len(accounts) != 2:
        raise BackupError("auth.dump doesn't hold the rows of auth.users and auth.identities.")
    rules = auth.entries("post-data")
    our_triggers = tuple(f"TRIGGER auth users {name.removeprefix('auth.users.')} "
                         for name in manifest["structure"]["triggers"] if name.startswith("auth.users."))

    steps = []
    if plain:
        roles = {"anon", "authenticated", "service_role", *manifest["roles"]}
        wanted = ", ".join("'" + role.replace("'", "''") + "'" for role in sorted(roles))
        steps += [
            ("roles", f"""
DO $$ DECLARE wanted text; BEGIN
    FOREACH wanted IN ARRAY ARRAY[{wanted}] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = wanted) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', wanted);
        END IF;
    END LOOP;
END $$;
""".encode()),
            ("the Supabase stand-in", SUPABASE_STAND_IN.encode()),
            ("the account tables", auth.sql([line for line, _text in auth.entries("pre-data")])),
        ]
    # The trigger that makes a profile for a new account comes last: the profiles are in the dump.
    steps.append(("the accounts", auth.sql(accounts)))
    if plain:
        steps += [
            ("the account keys", auth.sql([line for line, text in rules
                                           if not text.startswith(("TRIGGER ", "INDEX ", "COMMENT "))])),
            # Supabase adds indexes of its own, some with extensions that a plain server may not
            # have. No data depends on them here, so one that fails is skipped. Comments wait for them:
            # Supabase describes some of its indexes.
            ("the account indexes", b"\\set ON_ERROR_STOP 0\n\\set ON_ERROR_ROLLBACK on\n"
             + auth.sql([line for line, text in rules if text.startswith(("INDEX ", "COMMENT "))])
             + b"\n\\set ON_ERROR_ROLLBACK off\n\\set ON_ERROR_STOP 1\n"),
        ]
    steps += [
        ("the tables", public.sql(tables)),
        ("the rows", public.sql(rows)),
        ("keys, indexes, triggers and policies", public.sql(after)),
        ("the grants", REVOKE_DEFAULTS.encode() + public.sql(grants)),
        ("the sign-up trigger", auth.sql([line for line, text in rules if text.startswith(our_triggers or ("-",))])),
    ]
    return steps


def run_sql(database: dict, steps: list[tuple[str, bytes]], folder: Path, show_errors: bool) -> None:
    """Run the steps in one transaction: afterwards everything is there, or nothing."""
    script = folder / "restore.sql"
    with script.open("wb") as output:
        for name, content in steps:
            output.write(f"\n\\echo {name}\n".encode() + content)
    try:
        # sqlstate: the full text of an error can repeat a row, for example somebody's email address.
        done = subprocess.run(
            [tool("psql"), "--no-psqlrc", "--quiet", "--single-transaction", "--output", os.devnull,
             "--set=ON_ERROR_STOP=1", f"--set=VERBOSITY={'default' if show_errors else 'sqlstate'}",
             f"--file={script}"],
            env=child_env(database), stdout=subprocess.PIPE, stderr=None if show_errors else subprocess.PIPE,
        )
    finally:
        script.unlink()
    if done.returncode:
        reached = done.stdout.decode().split("\n")[-2:-1] or ["the start"]
        codes = re.findall(r"ERROR:\s+([0-9A-Z]{5})\b", (done.stderr or b"").decode(errors="replace"))
        raise BackupError(
            f"PostgreSQL refused the restore at: {reached[0]}"
            + (f" (error code {codes[-1]})" if codes else "")
            + ". Nothing was changed by this step. On your own computer, --show-errors prints the full error."
        )


def check_target(connection, manifest: dict) -> bool:
    """Refuse a database that isn't empty. Returns whether it is a plain PostgreSQL (no auth.users)."""
    major = connection.info.server_version // 10000
    wanted = int(re.match(r"\d+", manifest["postgresql"])[0])
    if major < wanted:
        raise BackupError(f"The target runs PostgreSQL {major}; this backup needs {wanted} or newer.")
    relations, functions = connection.execute(f"""
        SELECT (SELECT count(*) FROM pg_class c WHERE relnamespace = 'public'::regnamespace
                  AND relkind IN ('r', 'p', 'v', 'm', 'S', 'f') AND {OWN.format('c')}),
               (SELECT count(*) FROM pg_proc p WHERE pronamespace = 'public'::regnamespace
                  AND prorettype <> 'event_trigger'::regtype AND {OWN.format('p')})""").fetchone()
    if relations or functions:
        raise BackupError("The target is not empty: schema public already has tables or functions. "
                          "Restore into a new database or a new Supabase project.")
    if connection.execute("SELECT to_regclass('auth.users')").fetchone()[0] is None:
        return True
    if connection.execute("SELECT EXISTS (SELECT 1 FROM auth.users)").fetchone()[0]:
        raise BackupError("The target is not empty: it already has accounts in auth.users.")
    return False


def restore_database(folder: Path, manifest: dict, target: dict, show_errors: bool = False) -> None:
    """Restore the unpacked backup into an empty database and compare it with the manifest."""
    with connect(target) as connection:
        plain = check_target(connection, manifest)
    run_sql(target, restore_steps(folder, manifest, plain), folder, show_errors)

    # In a second transaction: on Supabase the Storage tables have an owner of their own, and a
    # refusal there must not undo the restored database.
    try:
        restore_storage_rules(folder, manifest, target, show_errors)
    except BackupError as error:
        raise BackupError(f"The database is restored, but the Storage bucket and its rules are not. {error}") from None

    with connect(target) as connection:
        if wrong := differences(manifest, describe(connection)):
            raise BackupError("The restored database differs from the backup: " + "; ".join(wrong[:20]))


def restore_storage_rules(folder: Path, manifest: dict, target: dict, show_errors: bool) -> None:
    import psycopg

    try:
        with connect(target) as connection:
            for bucket in manifest["buckets"]:
                connection.execute(
                    """INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
                       VALUES (%(id)s, %(name)s, %(public)s, %(file_size_limit)s, %(allowed_mime_types)s)
                       ON CONFLICT (id) DO NOTHING""", bucket)
            existing = tuple(f"POLICY storage objects {name} " for (name,) in connection.execute(
                "SELECT policyname FROM pg_policies WHERE schemaname = 'storage' AND tablename = 'objects'"))
    except psycopg.Error as error:
        raise BackupError(f"PostgreSQL refused the bucket (error code {error.sqlstate}).") from None
    storage = Dump(folder / "storage.dump")
    policies = [line for line, text in storage.entries("post-data")
                if text.startswith("POLICY storage objects ") and not text.startswith(existing or ("-",))]
    run_sql(target, [("the Storage policies", storage.sql(policies))], folder, show_errors)


# --- upload --------------------------------------------------------------------------------------

def check_private(api, repo: str) -> None:
    if api.repo_info(repo, repo_type="dataset").private is not True:
        raise BackupError(f"The dataset {repo} is not private. Nothing was uploaded. Make it private first.")


def stored_copies(api, repo: str) -> dict:
    """Our backup files in the dataset, by exact name. Anything else there is never touched."""
    listed = api.list_repo_tree(repo, repo_type="dataset")
    return {item.path: item for item in listed if backup_time(item.path) and hasattr(item, "size")}


def upload(api, repo: str, path: Path) -> None:
    """Upload one encrypted backup, and make sure that it arrived."""
    from huggingface_hub.errors import RepositoryNotFoundError

    if not backup_time(path.name):
        raise BackupError("Not a backup file name.")
    try:
        api.repo_info(repo, repo_type="dataset")
    except RepositoryNotFoundError:
        api.create_repo(repo, repo_type="dataset", private=True)
    check_private(api, repo)
    if path.name in stored_copies(api, repo):
        raise BackupError(f"{path.name} exists already.")
    api.upload_file(path_or_fileobj=str(path), path_in_repo=path.name, repo_id=repo, repo_type="dataset",
                    commit_message=f"Add {path.name}")
    arrived = stored_copies(api, repo).get(path.name)
    if arrived is None or arrived.size != path.stat().st_size or (
        arrived.lfs is not None and arrived.lfs.sha256 != sha256(path)
    ):
        raise BackupError("The upload is not listed correctly in the dataset. No old copy was removed.")


def prune(api, repo: str, just_uploaded: str, now: datetime) -> int:
    """Remove old copies for good. Only call this after upload() succeeded."""
    copies = stored_copies(api, repo)
    old = copies_to_delete(copies, now)
    if just_uploaded not in copies or just_uploaded in old:
        raise BackupError("The new copy is not in the dataset, so no old copy was removed.")
    if old:
        # Exact names without wildcards, although the API calls them patterns.
        api.delete_files(repo, old, repo_type="dataset", commit_message="Remove old backups")

    # A deleted file stays in the Git history, and its content in the file store. Both must go.
    # Also when nothing was deleted just now: an earlier run may have stopped halfway.
    left = stored_copies(api, repo)
    if set(left) != set(copies) - set(old):
        raise BackupError("The dataset doesn't list the copies that should be there. Look at it by hand.")
    current = {copy.lfs.sha256 for copy in left.values() if copy.lfs is not None}
    stored = [item for item in api.list_lfs_files(repo, repo_type="dataset") if backup_time(item.filename or "")]
    if not current <= {oid for item in stored for oid in (item.oid, item.file_oid)}:
        raise BackupError("Can't tell which stored files belong to the current copies, so nothing was "
                          "deleted for good. Look at the dataset's storage page by hand.")
    unused = [item for item in stored if not {item.oid, item.file_oid} & current]
    if old or unused:
        api.super_squash_history(repo, repo_type="dataset", commit_message="Backups")
    if unused:
        api.permanently_delete_lfs_files(repo, unused, repo_type="dataset")
    if set(stored_copies(api, repo)) != set(left):
        raise BackupError("Copies are missing after the clean-up. Look at the dataset by hand.")
    return len(old)


# --- commands ------------------------------------------------------------------------------------

def command_run(options) -> int:
    started = time.monotonic()
    passphrase = read_passphrase(options.passphrase_fd)
    source, check = database_from_env("DATABASE_URL"), database_from_env("VERIFY_DATABASE_URL")
    if not is_local(check):
        raise BackupError("VERIFY_DATABASE_URL must be a throwaway PostgreSQL on this machine.")
    for name in ("gpg", "pg_dump", "pg_restore", "psql"):
        tool(name)
    api = repo = None
    if not options.output:
        from huggingface_hub import HfApi

        if not os.environ.get("HF_TOKEN"):
            raise BackupError("Set HF_TOKEN, or use --output to keep the backup on this machine.")
        api, repo = HfApi(token=os.environ["HF_TOKEN"]), os.environ.get("BACKUP_REPO") or DEFAULT_REPO
    with tempfile.TemporaryDirectory(prefix="seoulmate-backup-") as temp:
        return make_backup(source, check, passphrase, Path(temp), api, repo, options.output, started)


def make_backup(source, check, passphrase, temp: Path, api, repo, output: Path | None, started: float) -> int:
    now = datetime.now(timezone.utc)
    parts, restored = temp / "parts", temp / "restored"
    parts.mkdir()
    restored.mkdir()

    say("Dumping the database.")
    facts, avatars = dump_database(source, parts)
    manifest = {"created": now.isoformat(timespec="seconds"), **facts}
    problems = collect_side_parts(source, avatars, parts)
    manifest["problems"] = problems

    encrypted = temp / backup_name(now)
    pack(parts, manifest, temp / "backup.tar")
    encrypt(temp / "backup.tar", encrypted, passphrase)
    (temp / "backup.tar").unlink()
    shutil.rmtree(parts)

    say("Restoring the encrypted file into an empty database to check it.")
    if unpack(encrypted, passphrase, restored) != json.loads(json.dumps(manifest)):
        raise BackupError("The encrypted backup doesn't hold what was packed.")
    restore_database(restored, manifest, check)
    say("The restored copy matches: rows, migration, policies, grants, triggers.")

    if output:
        output.mkdir(parents=True, exist_ok=True)
        shutil.copy2(encrypted, output / encrypted.name)
        say(f"Saved {output / encrypted.name}")
    else:
        upload(api, repo, encrypted)
        say(f"Uploaded {encrypted.name}")
        try:
            say(f"Removed {prune(api, repo, encrypted.name, now)} old copies.")
        except Exception as error:
            problems.append(f"The backup is saved, but cleaning up old copies failed: {safe_text(error)}")

    write_summary(encrypted.stat().st_size, manifest["rows"], time.monotonic() - started)
    for problem in problems:
        fail(problem)
    return 1 if problems else 0


def collect_side_parts(source: dict, avatars: list[str], parts: Path) -> list[str]:
    """Avatars and taste profiles. A problem here must not cost us the copy of the database."""
    problems = []
    try:
        import requests

        base = os.environ.get("SUPABASE_URL", "")
        missing = fetch_avatars(requests.Session(), base, avatars, parts / "avatars.tar")
        if missing and still_there(source, missing):
            problems.append("Some avatars could not be fetched. The database is saved; check SUPABASE_URL and Storage.")
    except Exception as error:
        (parts / "avatars.tar").unlink(missing_ok=True)
        problems.append(f"The avatars could not be saved ({safe_text(error)}). The database is saved.")
    if not fetch_profiles(parts / "user_profiles.tar"):
        (parts / "user_profiles.tar").unlink(missing_ok=True)
        problems.append("The taste profiles could not be copied from the server. The database is saved; "
                        "check that the server is up and the VM_* secrets are right.")
    return problems


def write_summary(size: int, rows: dict, seconds: float) -> None:
    lines = [
        "## Backup", "",
        f"- Size: {size / 1024 / 1024:.1f} MB",
        f"- Tables: {len(rows)}",
        f"- Rows: {sum(rows.values()):,}",
        f"- Duration: {seconds:.0f} s",
    ]
    say("\n".join(lines[2:]))
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as summary:
            summary.write("\n".join(lines) + "\n")


def command_restore(options) -> int:
    passphrase = read_passphrase(options.passphrase_fd)
    target = database_from_env("RESTORE_DATABASE_URL")
    with tempfile.TemporaryDirectory(prefix="seoulmate-restore-") as temp:
        manifest = unpack(options.file, passphrase, Path(temp))
        say(f"Restoring the backup of {manifest['created']} into {target['dbname']} on {target['host']}.")
        restore_database(Path(temp), manifest, target, options.show_errors)
    say(f"Done. {len(manifest['rows'])} tables with {sum(manifest['rows'].values()):,} rows, all as in the backup.")
    say("Avatars and taste profiles are separate steps: docs/deployment/BACKUPS.md.")
    return 0


def command_extract(options) -> int:
    passphrase = read_passphrase(options.passphrase_fd)
    options.into.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(options.into.iterdir()):
        raise BackupError("The folder is not empty.")
    manifest = unpack(options.file, passphrase, options.into)
    say(f"Backup of {manifest['created']}: " + ", ".join(manifest["parts"]))
    for problem in manifest["problems"]:
        say(f"Note: {problem}")
    say("These files are not encrypted. Delete the folder when you are done.")
    return 0


def image_type(content: bytes) -> str | None:
    """Avatar files have no extension, so the type comes from the first bytes."""
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return None


def upload_avatars(session, base_url: str, secret_key: str, archive_path: Path) -> tuple[int, int]:
    """Put every avatar back under its old name; return how many were saved and how many failed."""
    saved = failed = 0
    with tarfile.open(archive_path) as archive:
        for member in archive:
            content = archive.extractfile(member).read()
            kind = image_type(content)
            answer = kind and session.post(
                f"{base_url.rstrip('/')}/storage/v1/object/avatars/{quote(member.name, safe='/')}",
                headers={"apikey": secret_key, "Authorization": f"Bearer {secret_key}", "Content-Type": kind,
                         "Cache-Control": "max-age=3600", "x-upsert": "true"},
                data=content, timeout=60,
            )
            if answer is not None and answer.status_code == 200:
                saved += 1
            else:
                failed += 1
    return saved, failed


def command_upload_avatars(options) -> int:
    import requests

    passphrase = read_passphrase(options.passphrase_fd)
    base, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SECRET_KEY")
    if not (base and key):
        raise BackupError("Set SUPABASE_URL and SUPABASE_SECRET_KEY of the project to restore into.")
    with tempfile.TemporaryDirectory(prefix="seoulmate-restore-") as temp:
        if "avatars.tar" not in unpack(options.file, passphrase, Path(temp))["parts"]:
            raise BackupError("This backup has no avatars. Take the avatars from another copy.")
        saved, failed = upload_avatars(requests.Session(), base, key, Path(temp) / "avatars.tar")
    say(f"Avatars put back: {saved}. Failed: {failed}.")
    return 1 if failed else 0


def safe_text(error: Exception) -> str:
    """Text for a public log: our own messages in full, of anything else only its type and place."""
    if isinstance(error, BackupError):
        return str(error)
    here = [frame for frame in traceback.extract_tb(error.__traceback__) if frame.filename == __file__]
    place = f" at line {here[-1].lineno} ({here[-1].name})" if here else ""
    status = getattr(getattr(error, "response", None), "status_code", None)
    return f"{type(error).__name__}{f' {status}' if status else ''}{place}"


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--passphrase-fd", type=int, metavar="N",
                        help="read the passphrase from this file descriptor instead of BACKUP_PASSPHRASE")
    commands = parser.add_subparsers(required=True, metavar="command")

    run = commands.add_parser("run", parents=[common], help="make, check and upload a backup")
    run.add_argument("--output", type=Path, metavar="FOLDER", help="save it here instead of uploading it")
    run.set_defaults(action=command_run)

    restore = commands.add_parser("restore", parents=[common],
                                  help="restore the database into the empty one at RESTORE_DATABASE_URL")
    restore.add_argument("file", type=Path)
    restore.add_argument("--show-errors", action="store_true",
                         help="print PostgreSQL's full errors; they can contain personal data")
    restore.set_defaults(action=command_restore)

    extract = commands.add_parser("extract", parents=[common], help="decrypt a backup into a folder")
    extract.add_argument("file", type=Path)
    extract.add_argument("into", type=Path)
    extract.set_defaults(action=command_extract)

    avatars = commands.add_parser("upload-avatars", parents=[common], help="put the avatars back into Storage")
    avatars.add_argument("file", type=Path)
    avatars.set_defaults(action=command_upload_avatars)

    options = parser.parse_args(arguments)
    try:
        return options.action(options)
    except Exception as error:
        fail(safe_text(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
