from collections.abc import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from .settings import get_database_settings


settings = get_database_settings()

POOL = {"pool_pre_ping": True, "pool_size": 5, "max_overflow": 5}

engine = create_engine(settings.database_url, **POOL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

# The website gives up on a request after 10 seconds, so the API must answer before that.
API_CONNECT_SECONDS = 5
API_POOL_WAIT_SECONDS = 5
API_SESSION_LIMITS = {
    "statement_timeout": "5s",
    "lock_timeout": "3s",
    "idle_in_transaction_session_timeout": "15s",
}
# For scripts that may take long. Set explicitly: through the pooler, a script can get a
# database connection that the API used before.
SCRIPT_LIMITS_SQL = "SET LOCAL statement_timeout = '15min'; SET LOCAL lock_timeout = '1min'"


def use_api_timeouts(url: str | None = None) -> None:
    """Give this process short database limits. Only the API calls this; scripts keep long ones."""
    global engine
    engine = create_engine(
        url or settings.database_url,
        **POOL,
        hide_parameters=True,  # errors are logged: keep posts, notes and emails out of them
        pool_timeout=API_POOL_WAIT_SECONDS,
        connect_args={"connect_timeout": API_CONNECT_SECONDS},
    )

    @event.listens_for(engine, "connect")
    def set_limits(connection, _record):
        # Once per connection, not per request: each round trip to the database takes about 117 ms.
        with connection.cursor() as cursor:
            cursor.execute("; ".join(f"SET {name} = '{value}'" for name, value in API_SESSION_LIMITS.items()))
        connection.commit()

    SessionLocal.configure(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """Provide one SQLAlchemy session for a request or unit of work."""

    with SessionLocal() as session:
        yield session
