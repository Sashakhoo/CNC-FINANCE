"""marketing content production

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-29 00:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def _common(table: str, user_column: str | None = None):
    cols = [
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=f"pk_{table}"),
    ]
    if user_column:
        cols.append(sa.Column(user_column, sa.BigInteger(), nullable=False))
        cols.append(sa.ForeignKeyConstraint([user_column], ["users.id"], name=f"fk_{table}_{user_column}_users",
                                            ondelete="CASCADE"))
    return cols


def upgrade() -> None:
    op.create_table(
        "content_videos", *_common("content_videos", "owner_id"),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("video_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="PLANNED", nullable=False),
        sa.Column("due_date", sa.Date()),
        sa.Column("footage_url", sa.String(1000)),
        sa.Column("note", sa.Text()),
        sa.Column("script_url", sa.String(1000)),
        sa.Column("script_ready_on", sa.Date()),
        sa.Column("storyboard_url", sa.String(1000)),
        sa.Column("storyboard_ready_on", sa.Date()),
        sa.Column("video_url", sa.String(1000)),
        sa.Column("submitted_on", sa.Date()),
        sa.Column("approved_on", sa.Date()),
        sa.Column("sent_back", sa.Integer(), server_default="0", nullable=False),
        sa.Column("feedback", sa.Text()),
    )
    op.create_index("ix_content_videos_owner_id", "content_videos", ["owner_id"])
    op.create_table(
        "content_files", *_common("content_files"),
        sa.Column("video_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(["video_id"], ["content_videos.id"],
                                name="fk_content_files_video_id_content_videos", ondelete="CASCADE"),
        sa.UniqueConstraint("video_id", "kind", name="uq_content_files_video_id"),
    )
    op.create_table(
        "content_reports", *_common("content_reports", "owner_id"),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("ideas", sa.Integer(), server_default="0", nullable=False),
        sa.Column("plan_url", sa.String(1000)),
        sa.Column("notes", sa.Text()),
        sa.UniqueConstraint("owner_id", "week_start", name="uq_content_reports_owner_id"),
    )
    op.create_table(
        "content_plans", *_common("content_plans", "owner_id"),
        sa.Column("plan", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint("owner_id", name="uq_content_plans_owner_id"),
    )
    op.create_table(
        "content_months", *_common("content_months", "owner_id"),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("closed", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.UniqueConstraint("owner_id", "month", name="uq_content_months_owner_id"),
    )


def downgrade() -> None:
    for table in ("content_months", "content_plans", "content_reports", "content_files", "content_videos"):
        op.drop_table(table)
