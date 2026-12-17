"""Session revocation: users.token_version and users.password_changed_at

Revision ID: 04b8e2f6c3d1
Revises: 03a1c5e9d2f4
Create Date: 2026-12-17
"""
import sqlalchemy as sa
from alembic import op

revision = '04b8e2f6c3d1'
down_revision = '03a1c5e9d2f4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('users', sa.Column('token_version', sa.Integer(), server_default='0', nullable=False))
    op.add_column('users', sa.Column('password_changed_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('users', 'password_changed_at')
    op.drop_column('users', 'token_version')
