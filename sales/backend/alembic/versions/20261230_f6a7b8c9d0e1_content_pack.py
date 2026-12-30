"""script and storyboard template on content videos

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-30 00:00:00
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("content_videos", sa.Column("pack", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("content_videos", "pack")
