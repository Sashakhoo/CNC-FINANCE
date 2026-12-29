"""deal type on companies, for sales commission

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-29 00:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c3d4e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("deal_type", sa.String(20), server_default="TRAINING", nullable=False))


def downgrade() -> None:
    op.drop_column("companies", "deal_type")
