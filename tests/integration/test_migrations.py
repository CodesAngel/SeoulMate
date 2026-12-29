"""The migrations on a real PostgreSQL: up, down, up again, and the same result as the models."""

import psycopg
import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, create_engine, inspect

from conftest import PROJECT_ROOT, alembic

# In the models but not in the database. Harmless: they cost some speed at most, or repeat the primary key.
# Anything else that shows up here is a forgotten migration (or a forgotten model).
KNOWN_DIFFERENCES = {
    # Never created by f2c84d1e9a73. The first is covered by ix_community_comments_post_created.
    ("add_index", "ix_community_comments_post_id"),
    ("add_index", "ix_community_comments_user_id"),
    ("add_index", "ix_community_comments_created_at"),
    ("add_index", "ix_community_posts_user_id"),
    # The same columns as the primary key, so PostgreSQL keeps only that one.
    ("add_constraint", "community_reactions(post_id, user_id, reaction_type)"),
}
# Alembic doesn't compare CHECK rules. This one is in the database only; the API checks the same.
KNOWN_CHECKS = {"ck_watchlist_items_episodes_watched"}
# Models that came before their migration. They count as soon as the table exists.
MAY_BE_MISSING = {"moderators", "community_reports"}

SCHEMA = {
    "columns": """SELECT table_name, column_name, data_type, is_nullable, column_default
                  FROM information_schema.columns WHERE table_schema = 'public'""",
    "indexes": "SELECT tablename, indexdef FROM pg_indexes WHERE schemaname = 'public'",
    "constraints": """SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid)
                      FROM pg_constraint WHERE connamespace = 'public'::regnamespace""",
    "policies": """SELECT schemaname, tablename, policyname, cmd, roles::text, qual, with_check
                   FROM pg_policies WHERE schemaname IN ('public', 'storage')""",
    "triggers": """SELECT tgrelid::regclass::text, pg_get_triggerdef(oid)
                   FROM pg_trigger WHERE NOT tgisinternal""",
    "functions": "SELECT proname, prosrc FROM pg_proc WHERE pronamespace = 'public'::regnamespace",
    "grants": """SELECT table_name, column_name, grantee, privilege_type FROM information_schema.column_privileges
                 WHERE table_schema = 'public' AND grantee IN ('anon', 'authenticated')""",
    "row level security": "SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = 'public'::regnamespace",
}


def schema(url: str) -> dict[str, set]:
    with psycopg.connect(url) as connection:
        return {part: set(connection.execute(query).fetchall()) for part, query in SCHEMA.items()}


def test_there_is_exactly_one_head():
    config = Config(PROJECT_ROOT / "alembic.ini")
    config.set_main_option("script_location", str(PROJECT_ROOT / "backend" / "migrations"))
    heads = ScriptDirectory.from_config(config).get_heads()
    assert len(heads) == 1, f"two migrations follow the same one, so upgrade head fails: {heads}"


@pytest.fixture
def connection(database_url):
    engine = create_engine(database_url.replace("postgresql://", "postgresql+psycopg://", 1))
    with engine.connect() as open_connection:
        yield open_connection
    engine.dispose()


@pytest.fixture
def models(connection):
    """The tables of the models, without auth.users (Supabase's) and those that wait for their migration."""
    from database import models as _models  # noqa: F401  fills Base.metadata
    from database.base import Base

    existing = set(inspect(connection).get_table_names())
    return Base.metadata, {
        name: table
        for name, table in Base.metadata.tables.items()
        if table.schema is None and (name in existing or name not in MAY_BE_MISSING)
    }


def describe(change) -> tuple[str, str]:
    """A short, stable name for one difference that Alembic found."""
    if isinstance(change, list):  # changes to one column come as a list
        kind, _schema, table, column, *_ = change[0]
        return kind, f"{table}.{column}"
    kind, *what = change
    if kind.endswith("_column"):
        return kind, f"{what[1]}.{what[2].name}"
    subject = what[0]
    if kind.endswith(("_constraint", "_fk")):
        return kind, f"{subject.table.name}({', '.join(column.name for column in subject.columns)})"
    return kind, subject.name


def test_the_models_match_the_database(connection, models):
    metadata, ours = models

    def include(item, name, kind, _reflected, _compare_to):
        if kind != "table":
            return True
        # A table that only the database has must show up, so only skip the ones known to wait.
        return not item.info.get("skip_autogenerate") and (name in ours or name not in MAY_BE_MISSING)

    context = MigrationContext.configure(connection, opts={"compare_type": True, "include_object": include})
    found = {describe(change) for change in compare_metadata(context, metadata)}
    assert found - KNOWN_DIFFERENCES == set(), "models and migrations differ: write a migration (or fix the model)"
    assert KNOWN_DIFFERENCES - found == set(), "no longer different: take it out of KNOWN_DIFFERENCES"


def test_the_check_rules_match_the_models(connection, models):
    _metadata, ours = models
    in_models = {
        rule.name for table in ours.values() for rule in table.constraints if isinstance(rule, CheckConstraint)
    }
    database = inspect(connection)
    in_database = {rule["name"] for table in database.get_table_names() for rule in database.get_check_constraints(table)}
    assert in_models - in_database == set(), "in the models, but no migration adds it"
    assert in_database - in_models == KNOWN_CHECKS


def test_every_updated_at_changes_by_itself(connection, models):
    """The code never sets updated_at; a table without the trigger would keep its first value."""
    _metadata, ours = models
    wanted = {name for name, table in ours.items() if "updated_at" in table.columns}
    have = connection.exec_driver_sql(
        "SELECT relname FROM pg_trigger JOIN pg_class ON pg_class.oid = tgrelid "
        "JOIN pg_proc ON pg_proc.oid = tgfoid WHERE proname = 'set_updated_at'"
    ).scalars()
    assert wanted - set(have) == set()


# Last, and on the same database: if going down breaks, the tests above still say something useful.
def test_all_migrations_go_up_down_and_up_again(database_url):
    first = schema(database_url)
    with psycopg.connect(database_url) as connection:
        # With a user and a drama in it, like the real one.
        connection.execute("INSERT INTO auth.users (id, email) VALUES (gen_random_uuid(), 'mina@example.com')")
        connection.execute(
            "INSERT INTO dramas (source_key, catalog_index, slug, title, image_id) VALUES ('a', 1, 'a', 'A', 'a')"
        )

    alembic(database_url, "downgrade", "base")
    left = schema(database_url)
    assert {row[0] for row in left["columns"]} == {"alembic_version"}
    for part in ("policies", "triggers", "functions"):
        assert left[part] == set(), f"downgrade left {part} behind"

    alembic(database_url, "upgrade", "head")
    second = schema(database_url)
    for part in SCHEMA:
        assert second[part] == first[part], f"{part} differ after going down and up again"
