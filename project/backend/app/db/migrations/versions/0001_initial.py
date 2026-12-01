"""Initial schema: every table in PLAN.md §4 (T02).

Revision ID: 0001
Revises:
Create Date: 2026-12-01

"""
from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0001'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Enum types are created once here, because several columns share them (answer_style, verification_status).
job_state = postgresql.ENUM('queued', 'running', 'done', 'failed', name='job_state', create_type=False)
import_format = postgresql.ENUM('own', 'other', name='import_format', create_type=False)
import_state = postgresql.ENUM('queued', 'running', 'done', 'failed', name='import_state', create_type=False)
question_origin = postgresql.ENUM('import', 'chat', 'manual', name='question_origin', create_type=False)
answer_style = postgresql.ENUM('short', 'detailed', 'step_by_step', 'with_mechanism', 'custom', name='answer_style', create_type=False)
verification_status = postgresql.ENUM('verified', 'unverified', 'used_unreviewed', name='verification_status', create_type=False)
source_kind = postgresql.ENUM('teacher', 'import', 'ai', 'web', name='source_kind', create_type=False)
duplicate_origin = postgresql.ENUM('chat', 'import', name='duplicate_origin', create_type=False)
duplicate_state = postgresql.ENUM('pending', 'same', 'different', name='duplicate_state', create_type=False)
import_result_state = postgresql.ENUM('pending', 'accepted', 'discarded', name='import_result_state', create_type=False)
message_role = postgresql.ENUM('user', 'assistant', 'system', name='message_role', create_type=False)
question_link_kind = postgresql.ENUM('similar', name='question_link_kind', create_type=False)
version_author = postgresql.ENUM('teacher', 'ai', 'import', name='version_author', create_type=False)
verification_method = postgresql.ENUM('ai_draft', 'save_and_approve', 'save_unverified', 'import_checked', 'import_unchecked', 'approve', 'revoke', 'undo', 'export_unreviewed', 'agent_revise', name='verification_method', create_type=False)
verification_actor = postgresql.ENUM('teacher', 'system', name='verification_actor', create_type=False)
ENUMS = [job_state, import_format, import_state, question_origin, answer_style, verification_status, source_kind, duplicate_origin, duplicate_state, import_result_state, message_role, question_link_kind, version_author, verification_method, verification_actor]


def upgrade() -> None:
    # The compose db already has these (docker/db-init); hosted Postgres may not.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    bind = op.get_bind()
    for enum in ENUMS:
        enum.create(bind)

    op.create_table('job',
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
    sa.Column('state', job_state, server_default='queued', nullable=False),
    sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
    sa.Column('run_after', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_job'))
    )
    op.create_index('ix_job_state_run_after', 'job', ['state', 'run_after'], unique=False)
    op.create_table('llm_call',
    sa.Column('purpose', sa.Text(), nullable=False),
    sa.Column('model', sa.Text(), nullable=False),
    sa.Column('input_tokens', sa.Integer(), server_default='0', nullable=False),
    sa.Column('output_tokens', sa.Integer(), server_default='0', nullable=False),
    sa.Column('cache_read_input_tokens', sa.Integer(), server_default='0', nullable=False),
    sa.Column('cache_creation_input_tokens', sa.Integer(), server_default='0', nullable=False),
    sa.Column('stop_reason', sa.Text(), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_llm_call'))
    )
    op.create_table('teacher',
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('preferred_sites', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_teacher')),
    sa.UniqueConstraint('email', name=op.f('uq_teacher_email'))
    )
    op.create_table('conversation',
    sa.Column('teacher_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.Text(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['teacher_id'], ['teacher.id'], name=op.f('fk_conversation_teacher_id_teacher')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_conversation'))
    )
    op.create_index(op.f('ix_conversation_teacher_id'), 'conversation', ['teacher_id'], unique=False)
    op.create_table('import_job',
    sa.Column('teacher_id', sa.Uuid(), nullable=False),
    sa.Column('filename', sa.Text(), nullable=False),
    sa.Column('stored_path', sa.Text(), nullable=False),
    sa.Column('own_checked_work', sa.Boolean(), nullable=False),
    sa.Column('format', import_format, nullable=True),
    sa.Column('state', import_state, server_default='queued', nullable=False),
    sa.Column('summary', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['teacher_id'], ['teacher.id'], name=op.f('fk_import_job_teacher_id_teacher')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_import_job'))
    )
    op.create_index(op.f('ix_import_job_teacher_id'), 'import_job', ['teacher_id'], unique=False)
    op.create_table('paper',
    sa.Column('teacher_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['teacher_id'], ['teacher.id'], name=op.f('fk_paper_teacher_id_teacher')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_paper'))
    )
    op.create_index(op.f('ix_paper_teacher_id'), 'paper', ['teacher_id'], unique=False)
    op.create_table('question',
    sa.Column('teacher_id', sa.Uuid(), nullable=False),
    sa.Column('body_md', sa.Text(), nullable=False),
    sa.Column('normalized_text', sa.Text(), nullable=False),
    sa.Column('chapter', sa.Text(), nullable=True),
    sa.Column('topics', sa.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
    sa.Column('embedding', pgvector.sqlalchemy.vector.VECTOR(dim=384), nullable=True),
    sa.Column('embedding_model', sa.Text(), nullable=True),
    sa.Column('search_tsv', postgresql.TSVECTOR(), sa.Computed("to_tsvector('simple', body_md)", persisted=True), nullable=False),
    sa.Column('origin', question_origin, nullable=False),
    sa.Column('merged_into_id', sa.Uuid(), nullable=True),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['merged_into_id'], ['question.id'], name=op.f('fk_question_merged_into_id_question')),
    sa.ForeignKeyConstraint(['teacher_id'], ['teacher.id'], name=op.f('fk_question_teacher_id_teacher')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_question'))
    )
    op.create_index(op.f('ix_question_merged_into_id'), 'question', ['merged_into_id'], unique=False)
    op.create_index('ix_question_normalized_text_trgm', 'question', ['normalized_text'], unique=False, postgresql_using='gin', postgresql_ops={'normalized_text': 'gin_trgm_ops'})
    op.create_index('ix_question_search_tsv', 'question', ['search_tsv'], unique=False, postgresql_using='gin')
    op.create_index(op.f('ix_question_teacher_id'), 'question', ['teacher_id'], unique=False)
    op.create_table('upload',
    sa.Column('teacher_id', sa.Uuid(), nullable=False),
    sa.Column('path', sa.Text(), nullable=False),
    sa.Column('mime', sa.Text(), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['teacher_id'], ['teacher.id'], name=op.f('fk_upload_teacher_id_teacher')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_upload'))
    )
    op.create_index(op.f('ix_upload_teacher_id'), 'upload', ['teacher_id'], unique=False)
    op.create_table('answer',
    sa.Column('teacher_id', sa.Uuid(), nullable=False),
    sa.Column('question_id', sa.Uuid(), nullable=False),
    sa.Column('style', answer_style, nullable=False),
    sa.Column('custom_style_name', sa.Text(), nullable=True),
    sa.Column('status', verification_status, nullable=False),
    sa.Column('source', source_kind, nullable=False),
    sa.Column('current_version_id', sa.Uuid(), nullable=True),
    sa.Column('derived_from_answer_id', sa.Uuid(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['derived_from_answer_id'], ['answer.id'], name=op.f('fk_answer_derived_from_answer_id_answer')),
    sa.ForeignKeyConstraint(['question_id'], ['question.id'], name=op.f('fk_answer_question_id_question')),
    sa.ForeignKeyConstraint(['teacher_id'], ['teacher.id'], name=op.f('fk_answer_teacher_id_teacher')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_answer'))
    )
    op.create_index(op.f('ix_answer_current_version_id'), 'answer', ['current_version_id'], unique=False)
    op.create_index(op.f('ix_answer_derived_from_answer_id'), 'answer', ['derived_from_answer_id'], unique=False)
    op.create_index(op.f('ix_answer_question_id'), 'answer', ['question_id'], unique=False)
    op.create_index(op.f('ix_answer_teacher_id'), 'answer', ['teacher_id'], unique=False)
    op.create_index('uq_answer_question_id_style_custom_style_name', 'answer', ['question_id', 'style', sa.literal_column("coalesce(custom_style_name, '')")], unique=True)
    op.create_table('duplicate_candidate',
    sa.Column('teacher_id', sa.Uuid(), nullable=False),
    sa.Column('new_question_id', sa.Uuid(), nullable=False),
    sa.Column('candidate_question_id', sa.Uuid(), nullable=False),
    sa.Column('origin', duplicate_origin, nullable=False),
    sa.Column('state', duplicate_state, server_default='pending', nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['candidate_question_id'], ['question.id'], name=op.f('fk_duplicate_candidate_candidate_question_id_question')),
    sa.ForeignKeyConstraint(['new_question_id'], ['question.id'], name=op.f('fk_duplicate_candidate_new_question_id_question')),
    sa.ForeignKeyConstraint(['teacher_id'], ['teacher.id'], name=op.f('fk_duplicate_candidate_teacher_id_teacher')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_duplicate_candidate'))
    )
    op.create_index(op.f('ix_duplicate_candidate_candidate_question_id'), 'duplicate_candidate', ['candidate_question_id'], unique=False)
    op.create_index(op.f('ix_duplicate_candidate_new_question_id'), 'duplicate_candidate', ['new_question_id'], unique=False)
    op.create_index(op.f('ix_duplicate_candidate_teacher_id'), 'duplicate_candidate', ['teacher_id'], unique=False)
    op.create_table('import_result',
    sa.Column('import_job_id', sa.Uuid(), nullable=False),
    sa.Column('question_md', sa.Text(), nullable=False),
    sa.Column('answer_md', sa.Text(), nullable=True),
    sa.Column('style_guess', answer_style, nullable=False),
    sa.Column('state', import_result_state, server_default='pending', nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['import_job_id'], ['import_job.id'], name=op.f('fk_import_result_import_job_id_import_job'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_import_result'))
    )
    op.create_index(op.f('ix_import_result_import_job_id'), 'import_result', ['import_job_id'], unique=False)
    op.create_table('message',
    sa.Column('conversation_id', sa.Uuid(), nullable=False),
    sa.Column('role', message_role, nullable=False),
    sa.Column('content', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversation.id'], name=op.f('fk_message_conversation_id_conversation'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_message')),
    sa.UniqueConstraint('conversation_id', 'seq', name=op.f('uq_message_conversation_id_seq'))
    )
    op.create_index(op.f('ix_message_conversation_id'), 'message', ['conversation_id'], unique=False)
    op.create_table('paper_export',
    sa.Column('paper_id', sa.Uuid(), nullable=False),
    sa.Column('question_paper_path', sa.Text(), nullable=False),
    sa.Column('answer_key_path', sa.Text(), nullable=False),
    sa.Column('items', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['paper_id'], ['paper.id'], name=op.f('fk_paper_export_paper_id_paper'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_paper_export'))
    )
    op.create_index(op.f('ix_paper_export_paper_id'), 'paper_export', ['paper_id'], unique=False)
    op.create_table('paper_item',
    sa.Column('paper_id', sa.Uuid(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('question_id', sa.Uuid(), nullable=False),
    sa.Column('style', answer_style, nullable=False),
    sa.Column('custom_style_name', sa.Text(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['paper_id'], ['paper.id'], name=op.f('fk_paper_item_paper_id_paper'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['question_id'], ['question.id'], name=op.f('fk_paper_item_question_id_question')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_paper_item'))
    )
    op.create_index(op.f('ix_paper_item_paper_id'), 'paper_item', ['paper_id'], unique=False)
    op.create_index(op.f('ix_paper_item_question_id'), 'paper_item', ['question_id'], unique=False)
    op.create_table('question_link',
    sa.Column('question_id', sa.Uuid(), nullable=False),
    sa.Column('other_question_id', sa.Uuid(), nullable=False),
    sa.Column('kind', question_link_kind, nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['other_question_id'], ['question.id'], name=op.f('fk_question_link_other_question_id_question')),
    sa.ForeignKeyConstraint(['question_id'], ['question.id'], name=op.f('fk_question_link_question_id_question')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_question_link'))
    )
    op.create_index(op.f('ix_question_link_other_question_id'), 'question_link', ['other_question_id'], unique=False)
    op.create_index(op.f('ix_question_link_question_id'), 'question_link', ['question_id'], unique=False)
    op.create_table('answer_version',
    sa.Column('answer_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('body_md', sa.Text(), nullable=False),
    sa.Column('author', version_author, nullable=False),
    sa.Column('web_sources', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['answer_id'], ['answer.id'], name=op.f('fk_answer_version_answer_id_answer'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_answer_version')),
    sa.UniqueConstraint('answer_id', 'version', name=op.f('uq_answer_version_answer_id_version'))
    )
    op.create_index(op.f('ix_answer_version_answer_id'), 'answer_version', ['answer_id'], unique=False)
    # answer and answer_version point at each other.
    op.create_foreign_key(op.f('fk_answer_current_version_id_answer_version'), 'answer', 'answer_version', ['current_version_id'], ['id'])
    op.create_table('verification_event',
    sa.Column('answer_id', sa.Uuid(), nullable=False),
    sa.Column('from_status', verification_status, nullable=True),
    sa.Column('to_status', verification_status, nullable=False),
    sa.Column('method', verification_method, nullable=False),
    sa.Column('actor', verification_actor, nullable=False),
    sa.Column('answer_version_id', sa.Uuid(), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['answer_id'], ['answer.id'], name=op.f('fk_verification_event_answer_id_answer'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['answer_version_id'], ['answer_version.id'], name=op.f('fk_verification_event_answer_version_id_answer_version')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_verification_event'))
    )
    op.create_index(op.f('ix_verification_event_answer_id'), 'verification_event', ['answer_id'], unique=False)
    op.create_index(op.f('ix_verification_event_answer_version_id'), 'verification_event', ['answer_version_id'], unique=False)


def downgrade() -> None:
    op.drop_constraint(op.f('fk_answer_current_version_id_answer_version'), 'answer', type_='foreignkey')
    op.drop_table('verification_event')
    op.drop_table('answer_version')
    op.drop_table('question_link')
    op.drop_table('paper_item')
    op.drop_table('paper_export')
    op.drop_table('message')
    op.drop_table('import_result')
    op.drop_table('duplicate_candidate')
    op.drop_table('answer')
    op.drop_table('upload')
    op.drop_table('question')
    op.drop_table('paper')
    op.drop_table('import_job')
    op.drop_table('conversation')
    op.drop_table('teacher')
    op.drop_table('llm_call')
    op.drop_table('job')
    bind = op.get_bind()
    for enum in reversed(ENUMS):
        enum.drop(bind)
    # The vector and pg_trgm extensions stay: other objects in the database may use them.
