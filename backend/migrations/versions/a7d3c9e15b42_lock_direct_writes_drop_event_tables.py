"""only the API writes profiles and community rows; drop unused event tables

Revision ID: a7d3c9e15b42
Revises: b5e8a2c47d19
Create Date: 2026-12-27

The frontend never writes these tables with the publishable key; every write goes
through the API, which connects with its own role and checks the input. The old
grants let signed-in users skip those checks (future created_at on posts, any
avatar_path on their profile). Reads stay as they were.

search_events, recommendation_events and interactions were never written (0 rows
on 2026-12-27); analytics lives in backend/runtime_data/analytics.
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "a7d3c9e15b42"
down_revision: str | Sequence[str] | None = "b5e8a2c47d19"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

API_ONLY_TABLES = ("profiles", "community_posts", "community_comments", "community_reactions")
EVENT_TABLES = ("interactions", "search_events", "recommendation_events")


def upgrade() -> None:
    for table_name in API_ONLY_TABLES:
        op.execute(
            f"REVOKE INSERT, UPDATE, DELETE ON TABLE public.{table_name} FROM authenticated"
        )
    for table_name in EVENT_TABLES:  # interactions first: it references search_events
        op.drop_table(table_name)


def downgrade() -> None:
    op.execute(
        "GRANT INSERT, UPDATE, DELETE ON TABLE public.profiles TO authenticated"
    )
    op.execute(
        "GRANT INSERT, UPDATE, DELETE ON TABLE public.community_posts TO authenticated"
    )
    op.execute(
        "GRANT INSERT, UPDATE, DELETE ON TABLE public.community_comments TO authenticated"
    )
    op.execute(
        "GRANT INSERT, DELETE ON TABLE public.community_reactions TO authenticated"
    )

    # Same definitions as 0039fdbaddf3.
    op.create_table(
        "recommendation_events",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("session_id", sa.String(length=128), nullable=True),
        sa.Column("query", sa.Text(), nullable=True),
        sa.Column("model_version", sa.String(length=100), nullable=False),
        sa.Column("catalog_version", sa.String(length=100), nullable=False),
        sa.Column("result_drama_ids", postgresql.ARRAY(sa.BigInteger()), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "search_events",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("session_id", sa.String(length=128), nullable=True),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("filters", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("intent", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("result_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "interactions",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("session_id", sa.String(length=128), nullable=True),
        sa.Column("drama_id", sa.BigInteger(), nullable=True),
        sa.Column("search_event_id", sa.UUID(), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("position", sa.Integer(), nullable=True),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["drama_id"], ["dramas.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["search_event_id"], ["search_events.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    for table_name, columns in (
        ("recommendation_events", ("created_at", "session_id", "user_id")),
        ("search_events", ("created_at", "session_id", "user_id")),
        ("interactions", ("action", "created_at", "drama_id", "session_id", "user_id")),
    ):
        for column in columns:
            op.create_index(f"ix_{table_name}_{column}", table_name, [column], unique=False)
    for table_name in ("search_events", "recommendation_events", "interactions"):
        op.create_foreign_key(
            f"fk_{table_name}_user", table_name, "users", ["user_id"], ["id"],
            source_schema="public", referent_schema="auth", ondelete="SET NULL",
        )
        op.execute(f"ALTER TABLE public.{table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE public.{table_name} FROM anon, authenticated")
        op.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table_name} TO authenticated"
        )
        op.execute(f"""
            CREATE POLICY {table_name}_own_rows
            ON public.{table_name}
            FOR ALL
            TO authenticated
            USING ((SELECT auth.uid()) = user_id)
            WITH CHECK ((SELECT auth.uid()) = user_id)
        """)
