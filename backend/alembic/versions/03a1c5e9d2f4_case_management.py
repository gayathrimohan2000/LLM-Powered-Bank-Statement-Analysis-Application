"""Case management: cases, upload batches (folder uploads) and case_id on every case-data table

Existing data is preserved: every workspace that already holds data gets one case named "Existing data"
(case number from case_number_seq) and every existing row is assigned to it, before case_id becomes NOT NULL.
Identity keys move from workspace scope to case scope (PAN / account fingerprints, classification cache,
pending category suggestions), and children reference parents through (parent_id, case_id).

If two processed copies of the same file existed in one workspace, the later copies are marked as duplicates
of the earliest one (the new one-processed-copy-per-(case, hash) rule); no rows are deleted.

Downgrade removes cases again; it fails if the same PAN or account exists in two cases of one workspace.

Revision ID: 03a1c5e9d2f4
Revises: 02c7d9e4a1b0
Create Date: 2026-12-16 18:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = '03a1c5e9d2f4'
down_revision = '02c7d9e4a1b0'
branch_labels = None
depends_on = None

# table -> has workspace_id (all except transaction_sources)
CASE_TABLES = [
    'personal_information', 'bank_accounts', 'account_holders', 'uploaded_files', 'bank_statements', 'transactions',
    'transfer_matches', 'transaction_classifications', 'category_suggestions', 'classification_cache',
    'processing_jobs', 'extraction_staging', 'manual_review_queue',
]
# table -> name of its (case_id, workspace_id) -> cases FK
CASE_FKS = {
    'personal_information': 'fk_person_case_ws', 'bank_accounts': 'fk_account_case_ws', 'account_holders': 'fk_holder_case_ws',
    'uploaded_files': 'fk_file_case_ws', 'bank_statements': 'fk_statement_case_ws', 'transactions': 'fk_txn_case_ws',
    'transfer_matches': 'fk_transfer_case_ws', 'transaction_classifications': 'fk_cls_case_ws',
    'category_suggestions': 'fk_suggestion_case_ws', 'classification_cache': 'fk_cache_case_ws',
    'processing_jobs': 'fk_job_case_ws', 'extraction_staging': 'fk_staging_case_ws', 'manual_review_queue': 'fk_review_case_ws',
}
# parent tables: (pk, case_id) unique constraint
PARENT_UQ = {
    'personal_information': ('uq_person_case', 'person_id'), 'bank_accounts': ('uq_account_case', 'account_id'),
    'uploaded_files': ('uq_file_case', 'file_id'), 'bank_statements': ('uq_statement_case', 'statement_id'),
    'transactions': ('uq_txn_case', 'transaction_id'),
}
# child -> parent links through (parent_id, case_id): (table, name, local col, remote table, remote col, ondelete)
CHILD_FKS = [
    ('account_holders', 'fk_holder_person_case', 'person_id', 'personal_information', 'person_id', 'CASCADE'),
    ('account_holders', 'fk_holder_account_case', 'account_id', 'bank_accounts', 'account_id', 'CASCADE'),
    ('bank_statements', 'fk_statement_account_case', 'account_id', 'bank_accounts', 'account_id', None),
    ('bank_statements', 'fk_statement_file_case', 'file_id', 'uploaded_files', 'file_id', None),
    ('transactions', 'fk_txn_account_case', 'account_id', 'bank_accounts', 'account_id', None),
    ('transaction_sources', 'fk_source_txn_case', 'transaction_id', 'transactions', 'transaction_id', 'CASCADE'),
    ('transaction_sources', 'fk_source_statement_case', 'statement_id', 'bank_statements', 'statement_id', 'CASCADE'),
    ('transfer_matches', 'fk_transfer_debit_case', 'debit_transaction_id', 'transactions', 'transaction_id', 'CASCADE'),
    ('transfer_matches', 'fk_transfer_credit_case', 'credit_transaction_id', 'transactions', 'transaction_id', 'CASCADE'),
    ('transaction_classifications', 'fk_cls_txn_case', 'transaction_id', 'transactions', 'transaction_id', 'CASCADE'),
    ('processing_jobs', 'fk_job_file_case', 'file_id', 'uploaded_files', 'file_id', 'CASCADE'),
    ('extraction_staging', 'fk_staging_file_case', 'file_id', 'uploaded_files', 'file_id', 'CASCADE'),
    ('manual_review_queue', 'fk_review_file_case', 'file_id', 'uploaded_files', 'file_id', 'CASCADE'),
]


def upgrade() -> None:
    op.execute("CREATE SEQUENCE IF NOT EXISTS case_number_seq START 1")
    op.create_table(
        'cases',
        sa.Column('case_id', sa.UUID(), nullable=False),
        sa.Column('workspace_id', sa.UUID(), nullable=False),
        sa.Column('case_number', sa.String(length=30), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('created_by', sa.UUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("status IN ('open', 'closed')", name=op.f('ck_cases_status')),
        sa.ForeignKeyConstraint(['created_by'], ['users.user_id'], name=op.f('fk_cases_created_by_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.workspace_id'], name=op.f('fk_cases_workspace_id_workspaces'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('case_id', name=op.f('pk_cases')),
        sa.UniqueConstraint('case_id', 'workspace_id', name='uq_case_ws'),
        sa.UniqueConstraint('case_number', name=op.f('uq_cases_case_number')),
    )
    op.create_index(op.f('ix_cases_workspace_id'), 'cases', ['workspace_id'], unique=False)
    op.create_index(op.f('ix_cases_created_by'), 'cases', ['created_by'], unique=False)
    op.create_index('uq_case_ws_name', 'cases', ['workspace_id', sa.text('lower(name)')], unique=True)

    op.create_table(
        'upload_batches',
        sa.Column('batch_id', sa.UUID(), nullable=False),
        sa.Column('workspace_id', sa.UUID(), nullable=False),
        sa.Column('case_id', sa.UUID(), nullable=False),
        sa.Column('source_type', sa.String(length=20), nullable=False),
        sa.Column('folder_name', sa.String(length=255), nullable=True),
        sa.Column('total_files', sa.Integer(), nullable=False),
        sa.Column('new_files', sa.Integer(), nullable=False),
        sa.Column('modified_files', sa.Integer(), nullable=False),
        sa.Column('skipped_files', sa.Integer(), nullable=False),
        sa.Column('rejected_files', sa.Integer(), nullable=False),
        sa.Column('uploaded_by', sa.UUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("source_type IN ('files', 'folder')", name=op.f('ck_upload_batches_source_type')),
        sa.ForeignKeyConstraint(['case_id', 'workspace_id'], ['cases.case_id', 'cases.workspace_id'], name='fk_batch_case_ws', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['uploaded_by'], ['users.user_id'], name=op.f('fk_upload_batches_uploaded_by_users'), ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.workspace_id'], name=op.f('fk_upload_batches_workspace_id_workspaces'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('batch_id', name=op.f('pk_upload_batches')),
        sa.UniqueConstraint('batch_id', 'case_id', name='uq_batch_case'),
    )
    op.create_index(op.f('ix_upload_batches_workspace_id'), 'upload_batches', ['workspace_id'], unique=False)
    op.create_index(op.f('ix_upload_batches_case_id'), 'upload_batches', ['case_id'], unique=False)
    op.create_index(op.f('ix_upload_batches_uploaded_by'), 'upload_batches', ['uploaded_by'], unique=False)

    # ---- new columns (nullable until backfilled)
    for t in CASE_TABLES + ['transaction_sources']:
        op.add_column(t, sa.Column('case_id', sa.UUID(), nullable=True))
    op.add_column('uploaded_files', sa.Column('batch_id', sa.UUID(), nullable=True))
    op.add_column('uploaded_files', sa.Column('relative_path', sa.String(length=1024), nullable=True))
    op.add_column('audit_logs', sa.Column('case_id', sa.UUID(), nullable=True))
    op.add_column('ai_call_logs', sa.Column('case_id', sa.UUID(), nullable=True))

    # ---- preserve existing data: one "Existing data" case per workspace that holds any case data
    union = " UNION ".join(f"SELECT workspace_id FROM {t}" for t in CASE_TABLES)
    op.execute(f"""
        INSERT INTO cases (case_id, workspace_id, case_number, name, description, status, created_at, updated_at)
        SELECT gen_random_uuid(), w.workspace_id, 'CASE-' || lpad(nextval('case_number_seq')::text, 6, '0'), 'Existing data',
               'Created automatically when case management was introduced. Holds all data uploaded before that.',
               'open', now(), now()
        FROM (SELECT DISTINCT workspace_id FROM ({union}) u) w ORDER BY w.workspace_id
    """)
    for t in CASE_TABLES:
        op.execute(f"UPDATE {t} x SET case_id = c.case_id FROM cases c WHERE c.workspace_id = x.workspace_id AND x.case_id IS NULL")
    op.execute("UPDATE transaction_sources s SET case_id = t.case_id FROM transactions t WHERE t.transaction_id = s.transaction_id")
    # one processed copy per (case, file hash): later identical copies become duplicates of the earliest one
    op.execute("""
        UPDATE uploaded_files f SET processing_status = 'duplicate', duplicate_of_file_id = k.keep_id,
               status_message = 'Identical to a file uploaded earlier in this case (marked during the case migration)'
        FROM (SELECT file_id,
                     first_value(file_id) OVER (PARTITION BY case_id, file_hash ORDER BY uploaded_at, file_id) AS keep_id,
                     row_number() OVER (PARTITION BY case_id, file_hash ORDER BY uploaded_at, file_id) AS rn
              FROM uploaded_files WHERE processing_status NOT IN ('duplicate', 'failed', 'cancelled')) k
        WHERE f.file_id = k.file_id AND k.rn > 1
    """)
    for t in CASE_TABLES + ['transaction_sources']:
        op.alter_column(t, 'case_id', nullable=False)

    # ---- indexes and constraints on the new columns
    for t in CASE_TABLES:
        op.create_index(op.f(f'ix_{t}_case_id'), t, ['case_id'], unique=False)
        op.create_foreign_key(CASE_FKS[t], t, 'cases', ['case_id', 'workspace_id'], ['case_id', 'workspace_id'], ondelete='CASCADE')
    op.create_index(op.f('ix_transaction_sources_case_id'), 'transaction_sources', ['case_id'], unique=False)
    op.create_foreign_key(op.f('fk_transaction_sources_case_id_cases'), 'transaction_sources', 'cases', ['case_id'], ['case_id'],
                          ondelete='CASCADE')
    op.create_index(op.f('ix_uploaded_files_batch_id'), 'uploaded_files', ['batch_id'], unique=False)
    op.create_index(op.f('ix_audit_logs_case_id'), 'audit_logs', ['case_id'], unique=False)
    op.create_foreign_key(op.f('fk_audit_logs_case_id_cases'), 'audit_logs', 'cases', ['case_id'], ['case_id'], ondelete='SET NULL')
    op.create_index(op.f('ix_ai_call_logs_case_id'), 'ai_call_logs', ['case_id'], unique=False)

    for t, (name, pk) in PARENT_UQ.items():
        op.create_unique_constraint(name, t, [pk, 'case_id'])
    op.create_foreign_key('fk_file_batch_case', 'uploaded_files', 'upload_batches', ['batch_id', 'case_id'], ['batch_id', 'case_id'])
    for t, name, col, rt, rcol, ondelete in CHILD_FKS:
        op.create_foreign_key(name, t, rt, [col, 'case_id'], [rcol, 'case_id'], ondelete=ondelete)

    # ---- identity keys: workspace scope -> case scope
    op.drop_index('uq_person_pan_fingerprint', table_name='personal_information')
    op.drop_index('ix_person_ws_name', table_name='personal_information')
    op.create_index('uq_person_case_pan_fingerprint', 'personal_information', ['case_id', 'pan_fingerprint'], unique=True,
                    postgresql_where=sa.text('pan_fingerprint IS NOT NULL'))
    op.create_index('ix_person_case_name', 'personal_information', ['case_id', 'normalized_name'], unique=False)
    op.drop_index('uq_account_fingerprint', table_name='bank_accounts')
    op.create_index('uq_account_case_fingerprint', 'bank_accounts', ['case_id', 'account_fingerprint'], unique=True,
                    postgresql_where=sa.text('account_fingerprint IS NOT NULL'))
    op.drop_constraint('uq_cache_ws_key', 'classification_cache', type_='unique')
    op.create_unique_constraint('uq_cache_case_key', 'classification_cache', ['case_id', 'cache_key'])
    op.drop_index('uq_suggestion_pending', table_name='category_suggestions')
    op.create_index('uq_suggestion_pending', 'category_suggestions',
                    ['case_id', sa.text('lower(suggested_category)'), sa.text("lower(coalesce(suggested_subcategory, ''))")],
                    unique=True, postgresql_where=sa.text("status = 'pending'"))
    op.create_index('uq_file_case_hash_active', 'uploaded_files', ['case_id', 'file_hash'], unique=True,
                    postgresql_where=sa.text("processing_status NOT IN ('duplicate', 'failed', 'cancelled')"))
    op.create_index('ix_file_case_path', 'uploaded_files', ['case_id', 'relative_path'], unique=False)
    op.create_index('ix_txn_case_date', 'transactions', ['case_id', 'transaction_date'], unique=False)
    op.create_index('ix_cls_case_current', 'transaction_classifications', ['case_id', 'category_id'], unique=False,
                    postgresql_where=sa.text('is_current'))
    op.create_index('ix_job_case_status', 'processing_jobs', ['case_id', 'job_status'], unique=False)
    op.create_index('ix_review_case_status_type', 'manual_review_queue', ['case_id', 'status', 'review_type'], unique=False)


def downgrade() -> None:
    for name, table in [('ix_review_case_status_type', 'manual_review_queue'), ('ix_job_case_status', 'processing_jobs'),
                        ('ix_cls_case_current', 'transaction_classifications'), ('ix_txn_case_date', 'transactions'),
                        ('ix_file_case_path', 'uploaded_files'), ('uq_file_case_hash_active', 'uploaded_files'),
                        ('uq_suggestion_pending', 'category_suggestions'), ('uq_account_case_fingerprint', 'bank_accounts'),
                        ('ix_person_case_name', 'personal_information'), ('uq_person_case_pan_fingerprint', 'personal_information')]:
        op.drop_index(name, table_name=table)
    op.drop_constraint('uq_cache_case_key', 'classification_cache', type_='unique')
    op.create_unique_constraint('uq_cache_ws_key', 'classification_cache', ['workspace_id', 'cache_key'])
    op.create_index('uq_suggestion_pending', 'category_suggestions',
                    ['workspace_id', sa.text('lower(suggested_category)'), sa.text("lower(coalesce(suggested_subcategory, ''))")],
                    unique=True, postgresql_where=sa.text("status = 'pending'"))
    op.create_index('uq_account_fingerprint', 'bank_accounts', ['workspace_id', 'account_fingerprint'], unique=True,
                    postgresql_where=sa.text('account_fingerprint IS NOT NULL'))
    op.create_index('ix_person_ws_name', 'personal_information', ['workspace_id', 'normalized_name'], unique=False)
    op.create_index('uq_person_pan_fingerprint', 'personal_information', ['workspace_id', 'pan_fingerprint'], unique=True,
                    postgresql_where=sa.text('pan_fingerprint IS NOT NULL'))

    for t, name, *_ in CHILD_FKS:
        op.drop_constraint(name, t, type_='foreignkey')
    op.drop_constraint('fk_file_batch_case', 'uploaded_files', type_='foreignkey')
    for t, (name, _pk) in PARENT_UQ.items():
        op.drop_constraint(name, t, type_='unique')
    op.drop_constraint(op.f('fk_audit_logs_case_id_cases'), 'audit_logs', type_='foreignkey')
    op.drop_index(op.f('ix_audit_logs_case_id'), table_name='audit_logs')
    op.drop_index(op.f('ix_ai_call_logs_case_id'), table_name='ai_call_logs')
    op.drop_index(op.f('ix_uploaded_files_batch_id'), table_name='uploaded_files')
    op.drop_constraint(op.f('fk_transaction_sources_case_id_cases'), 'transaction_sources', type_='foreignkey')
    op.drop_index(op.f('ix_transaction_sources_case_id'), table_name='transaction_sources')
    for t in CASE_TABLES:
        op.drop_constraint(CASE_FKS[t], t, type_='foreignkey')
        op.drop_index(op.f(f'ix_{t}_case_id'), table_name=t)
    for t in CASE_TABLES + ['transaction_sources', 'audit_logs', 'ai_call_logs']:
        op.drop_column(t, 'case_id')
    op.drop_column('uploaded_files', 'relative_path')
    op.drop_column('uploaded_files', 'batch_id')
    op.drop_table('upload_batches')
    op.drop_table('cases')
    op.execute("DROP SEQUENCE IF EXISTS case_number_seq")
