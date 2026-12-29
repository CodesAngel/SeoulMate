"""add moderators, reports and hidden community content

Revision ID: e4b9c2a7d615
Revises: c3f7b1d8e256
Create Date: 2026-12-29

Only adds, so the previous version of the API keeps working on it. A downgrade
forgets what was hidden: those posts and comments become public again.
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e4b9c2a7d615"
down_revision: str | Sequence[str] | None = "c3f7b1d8e256"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _uuid(name: str, **options) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), **options)


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _public_read(table: str, condition: str) -> None:
    op.execute(
        f"""
        DROP POLICY IF EXISTS {table}_public_read ON public.{table};
        CREATE POLICY {table}_public_read
        ON public.{table} FOR SELECT
        TO anon, authenticated
        USING ({condition});
        """
    )


def upgrade() -> None:
    op.create_table(
        "moderators",
        _uuid("user_id", nullable=False),
        _created_at(),
        sa.ForeignKeyConstraint(["user_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "community_reports",
        _uuid("id", server_default=sa.text("gen_random_uuid()"), nullable=False),
        _uuid("reporter_id", nullable=False),
        _uuid("post_id", nullable=True),
        _uuid("comment_id", nullable=True),
        sa.Column("reason", sa.String(length=20), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
        _created_at(),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        _uuid("resolved_by", nullable=True),
        sa.CheckConstraint(
            "(post_id IS NULL) <> (comment_id IS NULL)", name="ck_community_reports_one_target"
        ),
        sa.CheckConstraint(
            "reason IN ('spam', 'abuse', 'spoiler', 'other')", name="ck_community_reports_reason"
        ),
        sa.CheckConstraint(
            "status IN ('open', 'resolved', 'dismissed')", name="ck_community_reports_status"
        ),
        sa.CheckConstraint("length(details) <= 500", name="ck_community_reports_details_len"),
        sa.ForeignKeyConstraint(["reporter_id"], ["profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["post_id"], ["community_posts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["comment_id"], ["community_comments.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resolved_by"], ["profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reporter_id", "post_id", name="uq_community_reports_post"),
        sa.UniqueConstraint("reporter_id", "comment_id", name="uq_community_reports_comment"),
    )
    op.create_index("ix_community_reports_post_id", "community_reports", ["post_id"])
    op.create_index("ix_community_reports_comment_id", "community_reports", ["comment_id"])
    op.create_index("ix_community_reports_status_created", "community_reports", ["status", "created_at"])

    for table in ("moderators", "community_reports"):
        op.execute(
            f"""
            -- Only the backend (database owner) reads and writes these; the
            -- public REST API gets no access at all.
            ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;
            REVOKE ALL ON TABLE public.{table} FROM anon, authenticated;
            """
        )

    for table in ("community_posts", "community_comments"):
        op.add_column(table, sa.Column("hidden_at", sa.DateTime(timezone=True), nullable=True))
        op.add_column(table, _uuid("hidden_by", nullable=True))
        op.add_column(table, sa.Column("hidden_reason", sa.String(length=200), nullable=True))
        op.create_foreign_key(
            f"{table}_hidden_by_fkey", table, "profiles", ["hidden_by"], ["id"], ondelete="SET NULL"
        )

    # Supabase's own REST API must not show what a moderator hid either.
    _public_read("community_posts", "hidden_at IS NULL")
    _public_read(
        "community_comments",
        """hidden_at IS NULL AND EXISTS (
            SELECT 1 FROM public.community_posts AS post
            WHERE post.id = post_id AND post.hidden_at IS NULL
        )""",
    )


def downgrade() -> None:
    # The policies use the columns, so they go back first.
    for table in ("community_comments", "community_posts"):
        _public_read(table, "true")
        for column in ("hidden_reason", "hidden_by", "hidden_at"):
            op.drop_column(table, column)
    op.drop_table("community_reports")
    op.drop_table("moderators")
