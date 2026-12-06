"""baseline: the schema before migrations existed

Until now the app created tables with Base.metadata.create_all(). This
migration creates the same tables, so a fresh database and an old one end
up identical. An old database already has these tables: init_db() "stamps"
it as being at 0001 instead of running this.

Revision ID: 0001
Revises: (none)
Create Date: 2026-12-05 23:57:56.072813
"""
from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op

from app.config import get_settings

revision: str = '0001'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")  # pgvector, for chunks.embedding
    op.create_table('books',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=300), nullable=False),
    sa.Column('author', sa.String(length=300), nullable=True),
    sa.Column('storage_key', sa.String(length=500), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('page_count', sa.Integer(), nullable=False),
    sa.Column('pages_processed', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('annotations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('book_id', sa.Integer(), nullable=False),
    sa.Column('page_number', sa.Integer(), nullable=False),
    sa.Column('quote', sa.Text(), nullable=False),
    sa.Column('prefix', sa.String(length=200), nullable=False),
    sa.Column('suffix', sa.String(length=200), nullable=False),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('color', sa.String(length=20), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['book_id'], ['books.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_annotations_book_id'), 'annotations', ['book_id'], unique=False)
    op.create_table('chunks',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('book_id', sa.Integer(), nullable=False),
    sa.Column('page_number', sa.Integer(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    # The vector size depends on the embedding model (384 for bge-small), so it
    # comes from the settings, like in models.py. Tests use smaller vectors.
    sa.Column('embedding', pgvector.sqlalchemy.vector.VECTOR(dim=get_settings().embedding_dim), nullable=False),
    sa.ForeignKeyConstraint(['book_id'], ['books.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_chunks_book_id'), 'chunks', ['book_id'], unique=False)
    op.create_table('pages',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('book_id', sa.Integer(), nullable=False),
    sa.Column('number', sa.Integer(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('used_ocr', sa.Boolean(), nullable=False),
    sa.Column('audio_key', sa.String(length=500), nullable=True),
    sa.ForeignKeyConstraint(['book_id'], ['books.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_pages_book_id'), 'pages', ['book_id'], unique=False)
    op.create_index('ix_pages_book_number', 'pages', ['book_id', 'number'], unique=True)


def downgrade() -> None:
    op.drop_index('ix_pages_book_number', table_name='pages')
    op.drop_index(op.f('ix_pages_book_id'), table_name='pages')
    op.drop_table('pages')
    op.drop_index(op.f('ix_chunks_book_id'), table_name='chunks')
    op.drop_table('chunks')
    op.drop_index(op.f('ix_annotations_book_id'), table_name='annotations')
    op.drop_table('annotations')
    op.drop_table('books')
