"""books.text_mode: where page text comes from ("auto" or "ocr")

Existing books get "auto": their PDF's own text, with OCR for garbled pages.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06 03:18:50.181344
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('books', sa.Column('text_mode', sa.String(length=10), server_default='auto', nullable=False))


def downgrade() -> None:
    op.drop_column('books', 'text_mode')
