"""said in every language

Texts of the application are kept together with their pattern and their values, so that everybody can read them in
their own language. What is there already stays as it is, in English.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-25 06:10:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# With the longest text that each of them could hold before.
TEXTS: dict[str, dict[str, int | None]] = {
    "activity_logs": {"summary": None},
    "agent_configs": {"note": 300},
    "knowledge_documents": {"error": None, "warning": None},
    "notifications": {"title": 200, "body": None},
    "tool_calls": {"label": 300, "approval_reason": None, "summary": None},
    "workflow_run_steps": {"summary": None, "error": None},
    "workflow_runs": {"error": None},
}
LISTS = {"tool_calls": ("preview", "links")}


def _change(table: str, column: str, kind: str, using: str) -> None:
    op.execute(f"ALTER TABLE {table} ALTER COLUMN {column} TYPE {kind} USING {using}")


def upgrade() -> None:
    for table, columns in TEXTS.items():
        for column in columns:
            packed = f"CASE WHEN {column} IS NOT NULL THEN jsonb_build_object('text', {column}) END"
            _change(table, column, "jsonb", packed)
    for table, lists in LISTS.items():
        for column in lists:
            _change(table, column, "jsonb", f"{column}::jsonb")


def downgrade() -> None:
    for table, columns in TEXTS.items():
        for column, length in columns.items():
            text = f"{column} ->> 'text'"
            if length:
                _change(table, column, f"varchar({length})", f"left({text}, {length})")
            else:
                _change(table, column, "text", text)
    # Inside of a list, every sentence goes back to its English text.
    op.execute("""
        CREATE FUNCTION in_english(list jsonb) RETURNS jsonb LANGUAGE sql IMMUTABLE AS $$
            SELECT coalesce(jsonb_agg((
                SELECT jsonb_object_agg(key, CASE jsonb_typeof(value) WHEN 'object' THEN value -> 'text' ELSE value END)
                FROM jsonb_each(item)
            ) ORDER BY place), '[]')
            FROM jsonb_array_elements(list) WITH ORDINALITY AS items(item, place)
        $$
    """)
    for table, lists in LISTS.items():
        for column in lists:
            _change(table, column, "json", f"in_english({column})::json")
    op.execute("DROP FUNCTION in_english(jsonb)")
