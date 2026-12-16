"""JSON prompt architecture: prompt versions, prompt test runs, AI call log, provenance columns

Revision ID: 02c7d9e4a1b0
Revises: 01ba53105351
Create Date: 2026-12-16 16:00:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '02c7d9e4a1b0'
down_revision = '01ba53105351'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'prompt_versions',
        sa.Column('version_id', sa.UUID(), nullable=False),
        sa.Column('workspace_id', sa.UUID(), nullable=False),
        sa.Column('prompt_id', sa.String(length=64), nullable=False),
        sa.Column('version', sa.String(length=40), nullable=False),
        sa.Column('base_version', sa.String(length=40), nullable=False),
        sa.Column('content', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('change_note', sa.Text(), nullable=True),
        sa.Column('created_by', sa.UUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('activated_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['created_by'], ['users.user_id'], name=op.f('fk_prompt_versions_created_by_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.workspace_id'], name=op.f('fk_prompt_versions_workspace_id_workspaces'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('version_id', name=op.f('pk_prompt_versions')),
        sa.UniqueConstraint('workspace_id', 'prompt_id', 'version', name='uq_prompt_version'),
    )
    op.create_index(op.f('ix_prompt_versions_workspace_id'), 'prompt_versions', ['workspace_id'], unique=False)
    op.create_index('uq_prompt_active', 'prompt_versions', ['workspace_id', 'prompt_id'], unique=True,
                    postgresql_where=sa.text('is_active'))

    op.create_table(
        'prompt_test_runs',
        sa.Column('run_id', sa.UUID(), nullable=False),
        sa.Column('workspace_id', sa.UUID(), nullable=False),
        sa.Column('prompt_id', sa.String(length=64), nullable=False),
        sa.Column('prompt_version', sa.String(length=40), nullable=False),
        sa.Column('is_draft', sa.Boolean(), nullable=False),
        sa.Column('model_name', sa.String(length=100), nullable=True),
        sa.Column('model_version', sa.String(length=100), nullable=True),
        sa.Column('input_data', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('expected_output', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('actual_output', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('raw_response', sa.Text(), nullable=True),
        sa.Column('schema_valid', sa.Boolean(), nullable=False),
        sa.Column('matches_expected', sa.Boolean(), nullable=True),
        sa.Column('comparison', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=True),
        sa.Column('prompt_tokens', sa.Integer(), nullable=True),
        sa.Column('output_tokens', sa.Integer(), nullable=True),
        sa.Column('attempts', sa.Integer(), nullable=True),
        sa.Column('created_by', sa.UUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['created_by'], ['users.user_id'], name=op.f('fk_prompt_test_runs_created_by_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.workspace_id'], name=op.f('fk_prompt_test_runs_workspace_id_workspaces'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('run_id', name=op.f('pk_prompt_test_runs')),
    )
    op.create_index(op.f('ix_prompt_test_runs_workspace_id'), 'prompt_test_runs', ['workspace_id'], unique=False)
    op.create_index('ix_prompt_test_ws_prompt', 'prompt_test_runs', ['workspace_id', 'prompt_id', 'created_at'], unique=False)

    op.create_table(
        'ai_call_logs',
        sa.Column('call_id', sa.UUID(), nullable=False),
        sa.Column('workspace_id', sa.UUID(), nullable=False),
        sa.Column('prompt_id', sa.String(length=64), nullable=False),
        sa.Column('prompt_version', sa.String(length=40), nullable=False),
        sa.Column('prompt_source', sa.String(length=20), nullable=False),
        sa.Column('engine', sa.String(length=20), nullable=False),
        sa.Column('model_name', sa.String(length=100), nullable=True),
        sa.Column('model_version', sa.String(length=100), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('error_code', sa.String(length=50), nullable=True),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('item_count', sa.Integer(), nullable=True),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('prompt_tokens', sa.Integer(), nullable=False),
        sa.Column('output_tokens', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("status IN ('ok', 'invalid_response', 'timeout', 'unavailable', 'error', 'input_invalid')",
                           name=op.f('ck_ai_call_logs_call_status')),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.workspace_id'], name=op.f('fk_ai_call_logs_workspace_id_workspaces'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('call_id', name=op.f('pk_ai_call_logs')),
    )
    op.create_index('ix_ai_call_ws_created', 'ai_call_logs', ['workspace_id', 'created_at'], unique=False)
    op.create_index('ix_ai_call_ws_prompt', 'ai_call_logs', ['workspace_id', 'prompt_id'], unique=False)

    op.add_column('ai_model_settings', sa.Column('prompt_engine', sa.String(length=20), server_default='json', nullable=False))
    op.create_check_constraint(op.f('ck_ai_model_settings_prompt_engine'), 'ai_model_settings', "prompt_engine IN ('json', 'legacy_text')")
    op.add_column('extraction_staging', sa.Column('ai_provenance', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('extraction_staging', sa.Column('relationship_suggestions', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    # "transaction_categorization@1.0.0-custom.12+subcategory_identification@1.0.0" does not fit in 50 characters
    op.alter_column('transaction_classifications', 'prompt_version', type_=sa.String(length=120), existing_type=sa.String(length=50),
                    existing_nullable=False)


def downgrade() -> None:
    op.alter_column('transaction_classifications', 'prompt_version', type_=sa.String(length=50), existing_type=sa.String(length=120),
                    existing_nullable=False, postgresql_using='left(prompt_version, 50)')
    op.drop_column('extraction_staging', 'relationship_suggestions')
    op.drop_column('extraction_staging', 'ai_provenance')
    op.drop_constraint(op.f('ck_ai_model_settings_prompt_engine'), 'ai_model_settings', type_='check')
    op.drop_column('ai_model_settings', 'prompt_engine')
    op.drop_index('ix_ai_call_ws_prompt', table_name='ai_call_logs')
    op.drop_index('ix_ai_call_ws_created', table_name='ai_call_logs')
    op.drop_table('ai_call_logs')
    op.drop_index('ix_prompt_test_ws_prompt', table_name='prompt_test_runs')
    op.drop_index(op.f('ix_prompt_test_runs_workspace_id'), table_name='prompt_test_runs')
    op.drop_table('prompt_test_runs')
    op.drop_index('uq_prompt_active', table_name='prompt_versions', postgresql_where=sa.text('is_active'))
    op.drop_index(op.f('ix_prompt_versions_workspace_id'), table_name='prompt_versions')
    op.drop_table('prompt_versions')
