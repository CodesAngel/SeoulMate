"""Add, remove or list community moderators.

Run it on the server, which has the database address in backend/.env:

    python scripts/set_moderator.py add someone@example.com
    python scripts/set_moderator.py remove 7ad67681-f972-49f4-a695-2c0b20e14b9a
    python scripts/set_moderator.py list

This is the only way to become a moderator: nothing in the API or on the website can do it.
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import OperationalError, ProgrammingError

PROJECT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database.models import Moderator  # noqa: E402
from database.session import SCRIPT_LIMITS_SQL, SessionLocal  # noqa: E402


def find_account(session, who: str) -> tuple[uuid.UUID, str]:
    """The id and a readable name of one account, by email address or user id."""
    try:
        condition, value = "u.id = :value", uuid.UUID(who)
    except ValueError:
        if "@" not in who:
            raise SystemExit(f"'{who}' is not an email address or a user id.") from None
        condition, value = "lower(u.email) = lower(:value)", who.strip()
    found = session.execute(
        text(
            "SELECT u.id, u.email, p.id AS profile, p.display_name FROM auth.users u "
            f"LEFT JOIN public.profiles p ON p.id = u.id WHERE {condition}"
        ),
        {"value": value},
    ).all()
    if not found:
        raise SystemExit(f"No account found for {who}. They need to sign up on the website first.")
    if len(found) > 1:
        ids = ", ".join(str(row.id) for row in found)
        raise SystemExit(f"More than one account uses {who}. Use one of these ids instead: {ids}")
    account = found[0]
    if account.profile is None:
        raise SystemExit(f"The account {who} has no profile, so it can't be a moderator.")
    return account.id, f"{account.display_name or 'No name'} ({account.email or account.id})"


def add(session, who: str) -> str:
    user_id, name = find_account(session, who)
    if session.get(Moderator, user_id):
        return f"{name} is already a moderator."
    session.add(Moderator(user_id=user_id))
    return f"{name} is now a moderator."


def remove(session, who: str) -> str:
    user_id, name = find_account(session, who)
    moderator = session.get(Moderator, user_id)
    if not moderator:
        return f"{name} is not a moderator."
    session.delete(moderator)
    return f"{name} is no longer a moderator."


def list_all(session) -> str:
    rows = session.execute(
        text(
            "SELECT m.user_id, m.created_at, u.email, p.display_name FROM public.moderators m "
            "JOIN public.profiles p ON p.id = m.user_id JOIN auth.users u ON u.id = m.user_id "
            "ORDER BY m.created_at"
        )
    ).all()
    if not rows:
        return "There are no moderators yet."
    return "\n".join(
        f"{row.created_at:%Y-%m-%d}  {row.user_id}  {row.email or '-'}  {row.display_name or 'No name'}" for row in rows
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, explanation in (("add", "make somebody a moderator"), ("remove", "take the role away")):
        commands.add_parser(name, help=explanation).add_argument("who", help="email address or user id")
    commands.add_parser("list", help="show all moderators")
    arguments = parser.parse_args()

    try:
        with SessionLocal() as session:
            session.execute(text(SCRIPT_LIMITS_SQL))
            if arguments.command == "list":
                message = list_all(session)
            else:
                message = (add if arguments.command == "add" else remove)(session, arguments.who)
            session.commit()
    except ProgrammingError as error:
        if getattr(error.orig, "sqlstate", "") != "42P01":  # undefined table
            raise
        raise SystemExit(
            "The moderators table doesn't exist yet. Run the migrations first: python -m alembic upgrade head"
        ) from None
    except OperationalError as error:
        raise SystemExit(f"The database didn't answer: {error.orig}") from None
    print(message)


if __name__ == "__main__":
    main()
