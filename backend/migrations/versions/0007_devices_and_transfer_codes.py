"""devices + transfer codes: one library, several browsers

A user (library) used to have exactly one browser (users.token_hash). Now each
browser is a row in devices, so a one-time code can link another browser to
the same library. Every existing browser keeps working: its token_hash is
copied into a device row before the column is dropped.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-06 20:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'devices',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index('ix_devices_user_id', 'devices', ['user_id'])
    op.execute("INSERT INTO devices (user_id, token_hash, created_at) SELECT id, token_hash, created_at FROM users")

    op.drop_column('users', 'token_hash')  # also drops its unique constraint
    op.add_column('users', sa.Column('transfer_code_hash', sa.String(length=64), nullable=True))
    op.add_column('users', sa.Column('transfer_expires_at', sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint('users_transfer_code_hash_key', 'users', ['transfer_code_hash'])


def downgrade() -> None:
    op.drop_constraint('users_transfer_code_hash_key', 'users', type_='unique')
    op.drop_column('users', 'transfer_expires_at')
    op.drop_column('users', 'transfer_code_hash')
    # Back to one browser per user: keep each user's first device.
    op.add_column('users', sa.Column('token_hash', sa.String(length=64), nullable=True))
    op.execute(
        "UPDATE users SET token_hash = d.token_hash FROM "
        "(SELECT DISTINCT ON (user_id) user_id, token_hash FROM devices ORDER BY user_id, id) d "
        "WHERE d.user_id = users.id"
    )
    op.execute("DELETE FROM users WHERE token_hash IS NULL")
    op.alter_column('users', 'token_hash', nullable=False)
    op.create_unique_constraint('users_token_hash_key', 'users', ['token_hash'])
    op.drop_index('ix_devices_user_id', table_name='devices')
    op.drop_table('devices')
