"""add private drama notes and shareable lists

Revision ID: c3f7b1d8e256
Revises: d9e1f4a7c3b6
Create Date: 2026-12-28
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c3f7b1d8e256"
down_revision: str | Sequence[str] | None = "d9e1f4a7c3b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _times() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)
        for name in ("created_at", "updated_at")
    ]


def upgrade() -> None:
    op.create_table(
        "drama_notes",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("drama_id", sa.BigInteger(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        *_times(),
        sa.CheckConstraint("length(body) BETWEEN 1 AND 1000", name="ck_drama_notes_body_len"),
        sa.ForeignKeyConstraint(["user_id"], ["auth.users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["drama_id"], ["dramas.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "drama_id"),
    )
    op.create_table(
        "list_shares",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("show_name", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_times(),
        sa.ForeignKeyConstraint(["user_id"], ["auth.users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_list_shares_user"),
    )
    for table in ("drama_notes", "list_shares"):
        op.execute(
            f"""
            CREATE TRIGGER set_{table}_updated_at
            BEFORE UPDATE ON public.{table}
            FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

            -- Only the backend (database owner) reads and writes these; the
            -- public REST API gets no access at all.
            ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;
            REVOKE ALL ON TABLE public.{table} FROM anon, authenticated;
            """
        )


def downgrade() -> None:
    op.drop_table("list_shares")
    op.drop_table("drama_notes")
