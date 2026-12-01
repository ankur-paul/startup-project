"""Trial metric views, PLAN.md §14 (T25). `GET /admin/metrics` returns all of them.

Days and weeks are in Asia/Kolkata, weeks start on Monday (A19).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-01

"""
from collections.abc import Sequence

from alembic import op

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TZ = "Asia/Kolkata"

VIEWS = {
    # Main measure. Each (week, Paper, Answer) once (A21): reused when it was Verified at export and the Answer
    # was created before the Paper.
    "metrics_reuse_weekly": f"""
        WITH exported AS (
            SELECT date_trunc('week', e.created_at AT TIME ZONE '{TZ}')::date AS week,
                   e.paper_id,
                   (item ->> 'answer_id')::uuid AS answer_id,
                   bool_or(item ->> 'status' = 'verified') AS verified_at_export
            FROM paper_export e
            CROSS JOIN LATERAL jsonb_array_elements(e.items) AS item
            GROUP BY 1, 2, 3
        )
        SELECT x.week,
               count(*) AS exported_answers,
               count(*) FILTER (WHERE x.verified_at_export AND a.created_at < p.created_at) AS reused_answers,
               round(
                   (count(*) FILTER (WHERE x.verified_at_export AND a.created_at < p.created_at))::numeric
                   / count(*), 3
               ) AS reuse_share
        FROM exported x
        JOIN paper p ON p.id = x.paper_id
        LEFT JOIN answer a ON a.id = x.answer_id
        GROUP BY x.week
    """,
    # Paper created -> its first export. Papers never exported are left out.
    "metrics_paper_build_time": """
        SELECT p.id AS paper_id,
               p.title,
               p.created_at AS paper_created_at,
               min(e.created_at) AS first_export_at,
               round(extract(epoch FROM min(e.created_at) - p.created_at) / 60, 1) AS build_minutes
        FROM paper p
        JOIN paper_export e ON e.paper_id = p.id
        GROUP BY p.id
    """,
    # `ai`/`web` Answers that were approved: first AI version vs. the version of the first approval. levenshtein()
    # takes at most 255 characters, so both sides are cut to that.
    "metrics_edits_before_approve": """
        WITH first_ai AS (
            SELECT DISTINCT ON (answer_id) answer_id, id AS version_id, body_md
            FROM answer_version
            WHERE author = 'ai'
            ORDER BY answer_id, version
        ), first_approval AS (
            SELECT DISTINCT ON (answer_id) answer_id, answer_version_id, created_at
            FROM verification_event
            WHERE to_status = 'verified'
            ORDER BY answer_id, created_at
        )
        SELECT a.id AS answer_id,
               a.source,
               ap.created_at AS approved_at,
               f.version_id AS first_ai_version_id,
               ap.answer_version_id AS approved_version_id,
               levenshtein(left(f.body_md, 255), left(v.body_md, 255)) AS edit_distance
        FROM answer a
        JOIN first_ai f ON f.answer_id = a.id
        JOIN first_approval ap ON ap.answer_id = a.id
        JOIN answer_version v ON v.id = ap.answer_version_id
        WHERE a.source IN ('ai', 'web')
    """,
    # A day counts when the Teacher sent a chat message or exported a Paper.
    "metrics_active_days_weekly": f"""
        WITH activity AS (
            SELECT (created_at AT TIME ZONE '{TZ}')::date AS day, 'chat' AS kind
            FROM message
            WHERE role = 'user'
            UNION ALL
            SELECT (created_at AT TIME ZONE '{TZ}')::date, 'export'
            FROM paper_export
        )
        SELECT date_trunc('week', day::timestamp)::date AS week,
               count(DISTINCT day) AS active_days,
               count(DISTINCT day) FILTER (WHERE kind = 'chat') AS chat_days,
               count(DISTINCT day) FILTER (WHERE kind = 'export') AS export_days
        FROM activity
        GROUP BY 1
    """,
    # Token counts only: prices are settings, so /admin/metrics adds the cost (A20).
    "metrics_cost_daily": f"""
        SELECT (created_at AT TIME ZONE '{TZ}')::date AS day,
               count(*) AS calls,
               sum(input_tokens) AS input_tokens,
               sum(output_tokens) AS output_tokens,
               sum(cache_read_input_tokens) AS cache_read_input_tokens,
               sum(cache_creation_input_tokens) AS cache_creation_input_tokens
        FROM llm_call
        GROUP BY 1
    """,
}


def upgrade() -> None:
    # The compose db's contrib has it; so do the common hosted Postgres services.
    op.execute("CREATE EXTENSION IF NOT EXISTS fuzzystrmatch")
    for name, sql in VIEWS.items():
        op.execute(f"CREATE VIEW {name} AS {sql}")


def downgrade() -> None:
    for name in reversed(VIEWS):
        op.execute(f"DROP VIEW {name}")
    # fuzzystrmatch stays, like the extensions in 0001.
