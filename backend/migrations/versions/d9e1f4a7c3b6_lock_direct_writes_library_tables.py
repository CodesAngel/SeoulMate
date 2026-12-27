"""only the API writes watchlist, rating and preference rows

Revision ID: d9e1f4a7c3b6
Revises: a7d3c9e15b42
Create Date: 2026-12-27

Same reasoning as a7d3c9e15b42. The frontend reads and writes the library only
through the API (/me/watchlist, /me/ratings), which checks the input. The old
grants let a signed-in user write their own rows straight through the database
API with the publishable key, for example a made-up completed_at or
episodes_watched, which then shows up in their public Wrapped share.
Reads stay as they were.
"""

from collections.abc import Sequence

from alembic import op


revision: str = "d9e1f4a7c3b6"
down_revision: str | Sequence[str] | None = "a7d3c9e15b42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ONLY_TABLES = ("watchlist_items", "ratings", "user_preferences")


def upgrade() -> None:
    for table_name in API_ONLY_TABLES:
        op.execute(
            f"REVOKE INSERT, UPDATE, DELETE ON TABLE public.{table_name} FROM authenticated"
        )
    op.execute(
        "REVOKE USAGE ON SEQUENCE public.user_preferences_id_seq FROM authenticated"
    )


def downgrade() -> None:
    for table_name in API_ONLY_TABLES:
        op.execute(
            f"GRANT INSERT, UPDATE, DELETE ON TABLE public.{table_name} TO authenticated"
        )
    op.execute(
        "GRANT USAGE ON SEQUENCE public.user_preferences_id_seq TO authenticated"
    )
