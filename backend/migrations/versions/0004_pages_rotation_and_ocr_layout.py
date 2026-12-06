"""pages.rotation and pages.ocr_layout: selectable text over scanned pages

Existing pages get rotation 0 and no layout; the PDF view then falls back to
the PDF's own text layer. Reprocessing a book fills them in.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06 04:30:53.387660
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('pages', sa.Column('rotation', sa.Integer(), server_default='0', nullable=False))
    op.add_column('pages', sa.Column('ocr_layout', postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column('pages', 'ocr_layout')
    op.drop_column('pages', 'rotation')
