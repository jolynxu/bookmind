"""users without email or password: each browser is a user, known by a cookie

Drops user_sessions, users.email and users.password_hash, and adds
users.token_hash (the SHA-256 of the random token in the browser's cookie).

Existing users and their books are kept. They had no cookie of this kind, so
each gets a random token_hash that no browser holds: their books stay in the
database but no one can open them until they're moved to a new user, e.g.
UPDATE books SET owner_id = <new user id> WHERE owner_id = <old user id>.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-06 18:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0006'
down_revision: str | None = '0005'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index('ix_user_sessions_user_id', table_name='user_sessions')
    op.drop_table('user_sessions')

    op.add_column('users', sa.Column('token_hash', sa.String(length=64), nullable=True))
    # 64 random hex characters (two built-in random UUIDs without dashes).
    op.execute("UPDATE users SET token_hash = replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '')")
    op.alter_column('users', 'token_hash', nullable=False)
    op.create_unique_constraint('users_token_hash_key', 'users', ['token_hash'])

    op.drop_column('users', 'password_hash')
    op.drop_column('users', 'email')  # also drops its unique constraint


def downgrade() -> None:
    # Cookie users have no email or password to go back to, so they (and
    # their books) are deleted.
    op.execute("DELETE FROM users")
    op.add_column('users', sa.Column('email', sa.String(length=320), nullable=False))
    op.create_unique_constraint('users_email_key', 'users', ['email'])
    op.add_column('users', sa.Column('password_hash', sa.String(length=200), nullable=False))
    op.drop_constraint('users_token_hash_key', 'users', type_='unique')
    op.drop_column('users', 'token_hash')
    op.create_table(
        'user_sessions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
    )
    op.create_index('ix_user_sessions_user_id', 'user_sessions', ['user_id'])
