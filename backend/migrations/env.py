from logging.config import fileConfig
from pathlib import Path
import sys

from sqlalchemy import engine_from_config, pool, text

from alembic import context

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database.base import Base
from database import models  # noqa: F401
from database.session import SCRIPT_LIMITS_SQL
from database.settings import get_database_settings

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
target_metadata = Base.metadata

database_url = get_database_settings().database_url.replace("%", "%%")
config.set_main_option("sqlalchemy.url", database_url)


def include_object(object_, name, type_, reflected, compare_to):
    """Keep Supabase-managed auth tables out of application migrations."""

    if type_ == "table" and object_.info.get("skip_autogenerate", False):
        return False
    return True


def close_version_table(ctx, **_):
    """Supabase opens every new table in public to its own API, and no migration creates Alembic's table.

    Runs inside the transaction of each migration, so `alembic current` and `check` change nothing.
    """
    ctx.connection.execute(text("ALTER TABLE public.alembic_version ENABLE ROW LEVEL SECURITY"))
    ctx.connection.execute(text("REVOKE ALL ON TABLE public.alembic_version FROM anon, authenticated"))


# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        compare_type=True,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_object=include_object,
            on_version_apply=close_version_table,
        )

        with context.begin_transaction():
            connection.execute(text(SCRIPT_LIMITS_SQL))
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
