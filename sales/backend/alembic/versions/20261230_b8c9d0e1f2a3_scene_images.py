"""pictures on storyboard scenes

Revision ID: b8c9d0e1f2a3
Revises: a7b8c9d0e1f2
Create Date: 2026-12-30 00:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_images",
        sa.Column("video_id", sa.BigInteger(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["video_id"], ["content_videos.id"], name="fk_content_images_video_id_content_videos",
                                ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="pk_content_images"),
    )
    op.create_index("ix_content_images_video_id", "content_images", ["video_id"])


def downgrade() -> None:
    op.drop_table("content_images")
