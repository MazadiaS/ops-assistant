"""The migrations make exactly the database that the models describe."""

import asyncio
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url

from app.core.config import get_settings
from app.core.language import pack, say
from app.models import Base


class Database:
    """An empty one, next to that of the other tests."""

    def __init__(self) -> None:
        self._owner = make_url(get_settings().migration_database_url or "").set(drivername="postgresql")
        self._name = f"ops_migrations_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"
        url = self._owner.set(database=self._name)
        self._dsn = url.render_as_string(hide_password=False)
        self.config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
        self.config.attributes["url"] = url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)

    def __enter__(self) -> "Database":
        self._outside(f'DROP DATABASE IF EXISTS "{self._name}" WITH (FORCE)', f'CREATE DATABASE "{self._name}"')
        return self

    def __exit__(self, *_: object) -> None:
        self._outside(f'DROP DATABASE IF EXISTS "{self._name}" WITH (FORCE)')

    def _outside(self, *statements: str) -> None:
        async def run() -> None:
            connection = await asyncpg.connect(self._owner.render_as_string(hide_password=False))
            for statement in statements:
                await connection.execute(statement)
            await connection.close()

        asyncio.run(run())

    def rows(self, statement: str, *values: Any) -> list[tuple[Any, ...]]:
        async def run() -> list[tuple[Any, ...]]:
            connection = await asyncpg.connect(self._dsn)
            found = await connection.fetch(statement, *values)
            await connection.close()
            return [tuple(row) for row in found]

        return asyncio.run(run())

    def run(self, *statements: str) -> None:
        async def run() -> None:
            connection = await asyncpg.connect(self._dsn)
            for statement in statements:
                await connection.execute(statement)
            await connection.close()

        asyncio.run(run())

    def texts(self, statement: str) -> list[Any]:
        """All values in one list. JSON comes as a text."""
        values = [value for row in self.rows(statement) for value in row]
        return [json.loads(value) if value and value[0] in "[{" else value for value in values]


@pytest.fixture
def fresh() -> Iterator[Database]:
    with Database() as made:
        yield made


def test_the_models_and_the_migrations_agree(fresh: Database) -> None:
    command.upgrade(fresh.config, "head")
    command.check(fresh.config)


def test_every_table_is_protected(fresh: Database) -> None:
    """Whoever adds a table has to think about who may see it. FORCE is not needed: the application is not the owner."""
    command.upgrade(fresh.config, "head")
    protected = dict(
        fresh.rows(
            "SELECT relname::text, relrowsecurity FROM pg_class "
            "WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace AND relname <> 'alembic_version'"
        )
    )
    assert protected.keys() == {table.name for table in Base.metadata.sorted_tables}
    assert all(protected.values())
    policies = {name for (name,) in fresh.rows("SELECT DISTINCT tablename::text FROM pg_policies")}
    assert policies == protected.keys(), "without a policy, nobody would see anything"


def test_all_the_way_back(fresh: Database) -> None:
    command.upgrade(fresh.config, "head")
    command.downgrade(fresh.config, "base")
    left = fresh.rows(
        "SELECT relname::text FROM pg_class WHERE relkind IN ('r', 'S') AND relnamespace = 'public'::regnamespace"
    )
    assert left == [("alembic_version",)]
    functions = fresh.rows(
        "SELECT proname::text FROM pg_proc p WHERE pronamespace = 'public'::regnamespace "
        "AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e')"
    )
    assert functions == []
    command.upgrade(fresh.config, "head")


# What the application deletes. People and clients are only deactivated.
DELETED = ("conversations", "knowledge_documents", "messages", "teams", "workflow_runs", "workflows")


def test_deleting_does_not_read_whole_tables(fresh: Database) -> None:
    """Postgres looks into every table that refers to a deleted row. Without an index it reads all of them."""
    command.upgrade(fresh.config, "head")
    missing = fresh.rows(
        "SELECT c.conrelid::regclass::text, a.attname::text FROM pg_constraint c "
        "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] "
        "WHERE c.contype = 'f' AND c.confrelid::regclass::text = ANY($1) AND NOT EXISTS ("
        "  SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid AND i.indkey[0] = c.conkey[1])",
        list(DELETED),
    )
    assert missing == []


def test_texts_that_are_there_already_are_kept(fresh: Database) -> None:
    """From plain texts to sentences that can be said in every language, and back."""
    command.upgrade(fresh.config, "0001")
    # Without the foreign keys: this is only about the columns that change.
    some = "SET session_replication_role = replica; INSERT INTO "
    fresh.run(
        some + "activity_logs (id, kind, via, actor_name, action, summary, data) VALUES "
        "(gen_random_uuid(), 'work', 'app', 'Dana', 'task.created', 'Created “it”, 100%', '{}')",
        some + "notifications (id, user_id, kind, title, body) VALUES "
        "(gen_random_uuid(), gen_random_uuid(), 'workflow', 'Finished', '')",
        some + "tool_calls (id, conversation_id, message_id, provider_call_id, position, tool_name, input, label, "
        "status, permission, preview, links, summary) VALUES (gen_random_uuid(), gen_random_uuid(), "
        "gen_random_uuid(), 'x', 0, 'create_task', '{}', 'Create a task', 'succeeded', 'ask', "
        """'[{"label": "Title", "value": "Printer", "before": null}]', '[]', NULL)""",
    )
    command.upgrade(fresh.config, "head")
    logged = "SELECT summary FROM activity_logs ORDER BY created_at"
    assert fresh.texts(logged) == [{"text": "Created “it”, 100%"}]
    assert fresh.texts("SELECT body FROM notifications") == [{"text": ""}]
    calls = "SELECT label, summary, preview, links FROM tool_calls"
    preview = [{"label": "Title", "value": "Printer", "before": None}]
    assert fresh.texts(calls) == [{"text": "Create a task"}, None, preview, []]

    title = pack(say("Title"))
    fresh.run(
        "UPDATE tool_calls SET "
        f"label = '{json.dumps(pack(say('Create the task “{title}”', title='Printer')))}', "
        f"preview = '{json.dumps([{'label': title, 'value': 'Printer', 'before': None}])}'"
    )
    command.downgrade(fresh.config, "0001")
    assert fresh.rows(logged) == [("Created “it”, 100%",)]
    assert fresh.texts(calls) == ["Create the task “Printer”", None, preview, []]
