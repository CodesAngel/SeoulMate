"""The database session of one API request.

Apart from session.py, which scripts use on machines without FastAPI.
"""

from collections.abc import Generator

from fastapi import Request
from sqlalchemy.orm import Session

from .session import SessionLocal


def get_db(request: Request) -> Generator[Session, None, None]:
    with SessionLocal() as session:
        if request.method == "GET":
            # Reads need no transaction: without BEGIN and ROLLBACK they take two round trips, not four.
            session.bind = session.get_bind().execution_options(isolation_level="AUTOCOMMIT")
        yield session
