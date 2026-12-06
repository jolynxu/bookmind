"""pages.skip_lines: which lines are headers, footers, page numbers or footnotes

Existing pages get [] (nothing skipped) until their book is processed again.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-05 23:58:20.658356
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('pages', sa.Column('skip_lines', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False))


def downgrade() -> None:
    op.drop_column('pages', 'skip_lines')
