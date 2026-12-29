"""What Supabase's own API lets visitors (anon) and members (authenticated) do, for every public table.

Anyone can call that API with the public key from the website, so the rules in the database are the
only protection there. Our own API connects as the owner and is not limited by them.
"""

import uuid

import psycopg
import pytest
from psycopg import sql
from psycopg.errors import InsufficientPrivilege

# all: every row. own: only the member's own rows. none: refused.
# Nobody may write anything: every change goes through our API.
READ = {
    # table: (anon, authenticated)
    "dramas": ("all", "all"),
    "genres": ("all", "all"),
    "drama_genres": ("all", "all"),
    "people": ("all", "all"),
    "drama_credits": ("all", "all"),
    "keywords": ("all", "all"),
    "drama_keywords": ("all", "all"),
    "profiles": ("all", "own"),
    "community_posts": ("all", "all"),
    "community_comments": ("all", "all"),
    "community_reactions": ("all", "all"),
    "watchlist_items": ("none", "own"),
    "ratings": ("none", "own"),
    "user_preferences": ("none", "own"),
    "drama_notes": ("none", "none"),
    "list_shares": ("none", "none"),
    "wrapped_shares": ("none", "none"),
    "moderators": ("none", "none"),
    "community_reports": ("none", "none"),
    "alembic_version": ("none", "none"),
}
# Added by a later migration; from then on the lines above count.
MAY_BE_MISSING = {"moderators", "community_reports"}
OWNER_COLUMN = {"profiles": "id", "community_reports": "reporter_id"}

# A row in every table, so that "sees nothing" means refused and not empty.
CATALOG = """
    INSERT INTO dramas (id, source_key, catalog_index, slug, title, image_id) VALUES (1, 'a', 1, 'a', 'A', 'a');
    INSERT INTO genres (id, name) VALUES (1, 'Romance');
    INSERT INTO people (id, name) VALUES (1, 'An actor');
    INSERT INTO keywords (id, name) VALUES (1, 'Time travel');
    INSERT INTO drama_genres VALUES (1, 1);
    INSERT INTO drama_credits VALUES (1, 1, 'actor', 0);
    INSERT INTO drama_keywords VALUES (1, 1);
"""
# One per member. The parts in %(...)s are filled in by add_members.
MEMBER_ROWS = {
    "watchlist_items": "(user_id, drama_id) VALUES (%(me)s, 1)",
    "ratings": "(user_id, drama_id, rating) VALUES (%(me)s, 1, 8)",
    "user_preferences": "(user_id, category, preference_key, score) VALUES (%(me)s, 'genre', 'Romance', 1)",
    "drama_notes": "(user_id, drama_id, body) VALUES (%(me)s, 1, 'A private note')",
    "list_shares": "(user_id) VALUES (%(me)s)",
    "wrapped_shares": "(user_id, year, stats_json) VALUES (%(me)s, 2026, '{}')",
    "community_posts": "(id, user_id, post_type, title, body) VALUES (%(post)s, %(me)s, 'review', 'Title', 'Text')",
    # On the other member's post, so deleting an account has to reach into someone else's thread.
    "community_comments": "(post_id, user_id, body) VALUES (%(other_post)s, %(me)s, 'A comment')",
    "community_reactions": "(post_id, user_id) VALUES (%(other_post)s, %(me)s)",
    "moderators": "(user_id) VALUES (%(me)s)",
    "community_reports": "(reporter_id, post_id, reason) VALUES (%(me)s, %(other_post)s, 'spam')",
}


@pytest.fixture(scope="module")
def empty_database(empty_database):
    """Also what Supabase does before our migrations run: every new table is open to its API until we close it."""
    with psycopg.connect(empty_database) as connection:
        for things in ("TABLES", "SEQUENCES", "FUNCTIONS"):
            connection.execute(
                f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON {things} TO anon, authenticated, service_role"
            )
        connection.execute("GRANT ALL ON storage.objects, storage.buckets TO anon, authenticated")
    return empty_database


@pytest.fixture(scope="module")
def tables(database_url) -> dict[str, tuple[str, bool]]:
    """Every table and view in public: its kind and whether it has row level security."""
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT relname, relkind::text, relrowsecurity FROM pg_class "
            "WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p', 'v', 'm', 'f')"
        )
        return {name: (kind, secured) for name, kind, secured in rows}


def add_members(connection, tables) -> tuple[str, str]:
    """Two new members, each with a row in every table that can hold one."""
    members = [str(uuid.uuid4()), str(uuid.uuid4())]
    posts = [str(uuid.uuid4()), str(uuid.uuid4())]
    for member in members:
        connection.execute(
            "INSERT INTO auth.users (id, email) VALUES (%s, %s)", (member, f"{member[:8]}@example.com")
        )
    for table, values in MEMBER_ROWS.items():
        if table not in tables:
            continue
        for mine, other in ((0, 1), (1, 0)):
            connection.execute(
                f"INSERT INTO {table} {values}",
                {"me": members[mine], "post": posts[mine], "other_post": posts[other]},
            )
    return members[0], members[1]


@pytest.fixture(scope="module")
def members(database_url, tables):
    with psycopg.connect(database_url) as connection:
        connection.execute(CATALOG)
        return add_members(connection, tables)


@pytest.fixture
def database(database_url):
    """A connection of which nothing is kept."""
    connection = psycopg.connect(database_url)
    yield connection
    connection.rollback()
    connection.close()


def become(connection, role: str, user_id: str = "") -> None:
    """Continue as a caller of Supabase's API."""
    connection.execute("SELECT set_config('request.jwt.claim.sub', %s, true)", (user_id,))
    connection.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))


def refused(connection, statement) -> bool:
    try:
        with connection.transaction():
            connection.execute(statement)
    except InsufficientPrivilege:
        return True
    return False


def test_every_public_table_has_an_expectation(tables):
    new = set(tables) - set(READ)
    assert not new, (
        f"new in schema public: {sorted(new)}. Supabase's API can reach it. Decide who may read it, "
        "close it in the migration (ENABLE ROW LEVEL SECURITY; REVOKE ALL ... FROM anon, authenticated) "
        "and add it to READ in this file, and to MEMBER_ROWS if members own its rows."
    )
    gone = set(READ) - set(tables) - MAY_BE_MISSING
    assert not gone, f"in READ, but not in the database: {sorted(gone)}"


def test_every_public_table_has_row_level_security(tables):
    is_open = sorted(name for name, (kind, secured) in tables.items() if kind in "rp" and not secured)
    assert not is_open, f"add ALTER TABLE public.<name> ENABLE ROW LEVEL SECURITY to the migration for {is_open}"


@pytest.mark.parametrize("table", READ)
@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_reading(database, tables, members, role, table):
    if table not in tables:
        assert table in MAY_BE_MISSING
        return
    me, other = members
    expected = READ[table][role == "authenticated"]
    has_owner = table in MEMBER_ROWS or table == "profiles"
    column = OWNER_COLUMN.get(table, "user_id") if has_owner else None
    become(database, role, me if role == "authenticated" else "")

    # count(*) works with access to any column, so this also catches a grant on one column.
    if expected == "none":
        assert refused(database, f"SELECT count(*) FROM {table}"), f"{role} can read {table}"
    elif column is None:
        assert database.execute(f"SELECT count(*) FROM {table}").fetchone()[0] > 0
    else:
        seen = {str(owner) for (owner,) in database.execute(f"SELECT {column} FROM {table}")}
        assert seen == ({me, other} if expected == "all" else {me})


@pytest.mark.parametrize("table", READ)
@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_nobody_can_write(database, tables, members, role, table):
    if table not in tables:
        assert table in MAY_BE_MISSING
        return
    [column] = database.execute(
        "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum = 1", (table,)
    ).fetchone()
    may = database.execute(
        """SELECT has_any_column_privilege(%(role)s, %(table)s, 'INSERT'),
                  has_any_column_privilege(%(role)s, %(table)s, 'UPDATE'),
                  has_table_privilege(%(role)s, %(table)s, 'DELETE'),
                  has_table_privilege(%(role)s, %(table)s, 'TRUNCATE')""",
        {"role": role, "table": f"public.{table}"},
    ).fetchone()
    assert may == (False, False, False, False), f"{role} may insert, update, delete, truncate {table}: {may}"

    become(database, role, members[0] if role == "authenticated" else "")
    for statement in (
        f"INSERT INTO {table} DEFAULT VALUES",
        f"UPDATE {table} SET {column} = NULL",
        f"DELETE FROM {table}",
        f"TRUNCATE {table} CASCADE",
    ):
        assert refused(database, statement), f"{role} was not refused: {statement}"


def test_a_signed_in_request_without_a_user_sees_no_personal_rows(database, members):
    become(database, "authenticated")
    for table, (_, expected) in READ.items():
        if expected == "own":
            assert database.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,), table


def test_members_can_only_store_an_avatar_in_their_own_folder(database, members):
    me, other = members
    add = "INSERT INTO storage.objects (bucket_id, name) VALUES ('avatars', '{}/avatar')"
    database.execute(add.format(other))
    become(database, "authenticated", me)
    database.execute(add.format(me))
    assert refused(database, add.format(other))
    for change in ("UPDATE storage.objects SET owner = NULL", "DELETE FROM storage.objects"):
        assert database.execute(f"{change} WHERE name = '{other}/avatar'").rowcount == 0
    assert database.execute(f"DELETE FROM storage.objects WHERE name = '{me}/avatar'").rowcount == 1


@pytest.mark.parametrize(
    ("chosen", "expected"),
    [('{"display_name": "Mina"}', "Mina"), ('{"display_name": ""}', "mina.kim"), (None, "mina.kim")],
)
def test_signing_up_creates_a_profile(database, chosen, expected):
    user_id = uuid.uuid4()
    database.execute(
        "INSERT INTO auth.users (id, email, raw_user_meta_data) VALUES (%s, 'mina.kim@example.com', %s)",
        (user_id, chosen),
    )
    assert database.execute("SELECT display_name FROM profiles WHERE id = %s", (user_id,)).fetchall() == [(expected,)]


def test_deleting_an_account_removes_everything_of_that_member_and_nothing_else(database, tables, members):
    leaving, staying = add_members(database, tables)

    def rows_about(user_id: str) -> dict[str, int]:
        counts = {}
        for table, (kind, _) in tables.items():
            if kind in "rp":
                query = f"SELECT count(*) FROM {table} AS found WHERE found::text LIKE %s"
                [counts[table]] = database.execute(query, (f"%{user_id}%",)).fetchone()
        return {table: count for table, count in counts.items() if count}

    expected = {"profiles", *MEMBER_ROWS} & set(tables)
    assert set(rows_about(leaving)) == expected
    database.execute("DELETE FROM auth.users WHERE id = %s", (leaving,))
    assert rows_about(leaving) == {}
    # The other member's comment, like and report were on the deleted post, so they go with it.
    on_the_post = {"community_comments", "community_reactions", "community_reports"}
    assert set(rows_about(staying)) == expected - on_the_post
