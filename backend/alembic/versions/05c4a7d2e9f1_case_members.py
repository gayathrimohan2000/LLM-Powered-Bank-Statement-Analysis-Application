"""Case access per user: case_members

Owners and admins see every case of their workspace; other members only the cases they belong to.
Existing access is preserved: a case's creator becomes its member, and cases without a recorded creator
(the "Existing data" cases made by the case migration) get every current member of their workspace,
because before this revision every member could see them.

Revision ID: 05c4a7d2e9f1
Revises: 04b8e2f6c3d1
Create Date: 2026-12-17
"""
import sqlalchemy as sa
from alembic import op

revision = '05c4a7d2e9f1'
down_revision = '04b8e2f6c3d1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'case_members',
        sa.Column('case_id', sa.UUID(), nullable=False),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('added_by', sa.UUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['case_id'], ['cases.case_id'], name=op.f('fk_case_members_case_id_cases'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.user_id'], name=op.f('fk_case_members_user_id_users'), ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['added_by'], ['users.user_id'], name=op.f('fk_case_members_added_by_users'), ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('case_id', 'user_id', name=op.f('pk_case_members')),
    )
    op.create_index(op.f('ix_case_members_user_id'), 'case_members', ['user_id'], unique=False)
    op.create_index(op.f('ix_case_members_added_by'), 'case_members', ['added_by'], unique=False)
    op.execute("""
        INSERT INTO case_members (case_id, user_id, added_by)
        SELECT c.case_id, c.created_by, c.created_by FROM cases c
        JOIN workspace_members m ON m.workspace_id = c.workspace_id AND m.user_id = c.created_by
        WHERE c.created_by IS NOT NULL
        ON CONFLICT DO NOTHING
    """)
    op.execute("""
        INSERT INTO case_members (case_id, user_id)
        SELECT c.case_id, m.user_id FROM cases c JOIN workspace_members m ON m.workspace_id = c.workspace_id
        WHERE c.created_by IS NULL
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    op.drop_index(op.f('ix_case_members_added_by'), table_name='case_members')
    op.drop_index(op.f('ix_case_members_user_id'), table_name='case_members')
    op.drop_table('case_members')
