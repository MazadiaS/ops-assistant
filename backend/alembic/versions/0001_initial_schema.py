"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-23 13:18:23.870369
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "activity_logs",
    "agent_configs",
    "client_contacts",
    "clients",
    "company_settings",
    "conversations",
    "document_chunks",
    "invitations",
    "knowledge_documents",
    "messages",
    "notifications",
    "refresh_tokens",
    "task_comments",
    "tasks",
    "team_members",
    "teams",
    "tool_calls",
    "tool_exceptions",
    "tool_policies",
    "usage_events",
    "users",
    "workflow_run_steps",
    "workflow_runs",
    "workflows",
)


# Expressions for the policies. The sub-selects make Postgres evaluate each function once
# per query instead of once per row.
SYSTEM = "(SELECT app_is_system())"
ME = "(SELECT app_user_id())"
RANK = "(SELECT app_role_rank())"
ADMIN = f"{RANK} >= 3"
SIGNED_IN = f"({SYSTEM} OR {ME} IS NOT NULL)"


def _sees_team(column: str) -> str:
    return f"((SELECT app_all_teams()) OR {column} = ANY ((SELECT app_team_ids())::uuid[]))"


def _exists(parent: str, condition: str) -> str:
    # The parent has policies of its own, so its rules apply here as well.
    return f"EXISTS (SELECT 1 FROM {parent} WHERE {condition})"


def _secure_rows() -> None:
    """Row-level security: a transaction sees and writes only what its person may.

    app/core/db.py describes the person at the start of every transaction. Without that,
    the functions yield nothing, so a connection without a scope sees no rows at all.
    """
    for name, returns, body in (
        ("app_is_system()", "boolean", "coalesce(current_setting('app.system', true), 'off') = 'on'"),
        ("app_user_id()", "uuid", "nullif(current_setting('app.user_id', true), '')::uuid"),
        ("app_role_rank()", "integer", "coalesce(nullif(current_setting('app.role_rank', true), ''), '0')::integer"),
        ("app_all_teams()", "boolean", "coalesce(current_setting('app.all_teams', true), 'off') = 'on'"),
        ("app_team_ids()", "uuid[]", "coalesce(nullif(current_setting('app.team_ids', true), ''), '{}')::uuid[]"),
    ):
        op.execute(f"CREATE FUNCTION {name} RETURNS {returns} LANGUAGE sql STABLE PARALLEL SAFE AS $$ SELECT {body} $$")
    op.execute(
        "CREATE FUNCTION app_rank(role text) RETURNS integer LANGUAGE sql IMMUTABLE PARALLEL SAFE AS "
        "$$ SELECT CASE role WHEN 'support' THEN 1 WHEN 'manager' THEN 2 ELSE 3 END $$"
    )

    def protect(table: str, *policies: tuple[str, str, str, str | None]) -> None:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        # FORCE also covers the owner of the table, for databases with a single account.
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        for name, command, using, check in policies:
            clauses = "" if command == "INSERT" else f" USING ({using})"
            if command != "SELECT":
                clauses += f" WITH CHECK ({check or using})"
            op.execute(f"CREATE POLICY {name} ON {table} FOR {command}{clauses}")

    # Everybody knows the teams, the colleagues and what the assistant is set up to do.
    for table in ("teams", "team_members", "agent_configs", "tool_policies", "company_settings"):
        protect(
            table,
            ("everybody_reads", "SELECT", SIGNED_IN, None),
            ("administrators_write", "ALL", f"{SYSTEM} OR {ADMIN}", None),
        )
    protect(
        "users",
        ("everybody_reads", "SELECT", SIGNED_IN, None),
        ("own_account", "UPDATE", f"id = {ME}", None),
        ("administrators_write", "ALL", f"{SYSTEM} OR {ADMIN}", None),
    )
    protect("invitations", ("administrators", "ALL", f"{SYSTEM} OR {ADMIN}", None))
    protect(
        "refresh_tokens",
        ("own_sessions", "ALL", f"{SYSTEM} OR user_id = {ME}", None),
        # They end the sessions of others, for example after a laptop was lost. Postgres only changes
        # rows that somebody can also see.
        ("administrators_find", "SELECT", ADMIN, None),
        ("administrators_end", "UPDATE", ADMIN, None),
    )
    protect(
        "tool_exceptions",
        ("own_exceptions", "SELECT", f"user_id = {ME}", None),
        ("administrators_write", "ALL", f"{SYSTEM} OR {ADMIN}", None),
    )

    # Clients and work: by team.
    protect("clients", ("team", "ALL", f"{SYSTEM} OR {_sees_team('team_id')}", None))
    protect(
        "client_contacts",
        ("client", "ALL", f"{SYSTEM} OR {_exists('clients', 'clients.id = client_contacts.client_id')}", None),
    )
    task = (
        f"{SYSTEM} OR {_sees_team('team_id')} OR assignee_id = {ME} OR created_by_id = {ME}"
        f" OR (client_id IS NOT NULL AND {_exists('clients', 'clients.id = tasks.client_id')})"
    )
    protect("tasks", ("team", "ALL", task, None))
    protect(
        "task_comments", ("task", "ALL", f"{SYSTEM} OR {_exists('tasks', 'tasks.id = task_comments.task_id')}", None)
    )

    # Knowledge: by role, team and client together.
    client = _exists("clients", "clients.id = knowledge_documents.client_id")
    protect(
        "knowledge_documents",
        (
            "audience",
            "ALL",
            f"{SYSTEM} OR {ADMIN} OR uploaded_by_id = {ME} OR (app_rank(min_role) <= {RANK}"
            f" AND (team_id IS NULL OR {_sees_team('team_id')}) AND (client_id IS NULL OR {client}))",
            None,
        ),
    )
    document = _exists("knowledge_documents", "knowledge_documents.id = document_chunks.document_id")
    protect("document_chunks", ("document", "ALL", f"{SYSTEM} OR {document}", None))

    # The log. Everybody may add what they did themselves. Nobody may change it.
    protect(
        "activity_logs",
        ("administrators_read", "SELECT", f"{SYSTEM} OR {ADMIN}", None),
        (
            "team_reads_work",
            "SELECT",
            f"kind = 'work' AND (actor_id = {ME} OR (team_id IS NOT NULL AND {_sees_team('team_id')}))",
            None,
        ),
        ("own_actions", "INSERT", "", f"{SYSTEM} OR actor_id = {ME}"),
    )
    protect(
        "notifications",
        ("own", "ALL", f"{SYSTEM} OR user_id = {ME}", None),
        ("tell_others", "INSERT", "", SIGNED_IN),
    )

    # Workflows: by role and team; runs also for those who started them.
    protect(
        "workflows",
        (
            "audience",
            "SELECT",
            f"is_active AND app_rank(min_role) <= {RANK} AND (team_id IS NULL OR {_sees_team('team_id')})",
            None,
        ),
        ("administrators_write", "ALL", f"{SYSTEM} OR {ADMIN}", None),
    )
    starter = f"{SYSTEM} OR {ADMIN} OR started_by_id = {ME}"
    protect(
        "workflow_runs",
        ("starter", "ALL", starter, None),
        (
            "team",
            "SELECT",
            f"team_id IS NOT NULL AND {_sees_team('team_id')} AND app_rank(min_role) <= {RANK}",
            None,
        ),
    )
    run = "workflow_runs.id = workflow_run_steps.run_id"
    protect(
        "workflow_run_steps",
        (
            "starter",
            "ALL",
            f"{SYSTEM} OR {_exists('workflow_runs', f'{run} AND ({ADMIN} OR started_by_id = {ME})')}",
            None,
        ),
        ("visible_run", "SELECT", _exists("workflow_runs", run), None),
    )

    # Conversations are personal. Administrators can read them, but not write in them.
    protect(
        "conversations",
        ("own", "ALL", f"{SYSTEM} OR user_id = {ME}", None),
        ("administrators_read", "SELECT", ADMIN, None),
    )
    for table in ("messages", "tool_calls"):
        own = _exists("conversations", f"conversations.id = {table}.conversation_id AND conversations.user_id = {ME}")
        protect(
            table,
            ("own", "ALL", f"{SYSTEM} OR {own}", None),
            ("administrators_read", "SELECT", ADMIN, None),
        )
    protect(
        "usage_events",
        ("own_or_administrators_read", "SELECT", f"{SYSTEM} OR {ADMIN} OR user_id = {ME}", None),
        ("own", "INSERT", "", f"{SYSTEM} OR user_id = {ME}"),
    )


def _keep_the_log() -> None:
    """The audit log can only grow, whoever is connected."""
    op.execute(
        "CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS "
        "$$ BEGIN RAISE EXCEPTION '% can only be added to', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege'; END $$"
    )
    op.execute(
        "CREATE TRIGGER append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON activity_logs "
        "FOR EACH STATEMENT EXECUTE FUNCTION refuse_change()"
    )


def _keep_the_rights() -> None:
    """Policies are about rows. People may change their own, but not what it says about their rights."""
    op.execute(
        "CREATE FUNCTION refuse_new_rights() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
        "IF NOT app_is_system() AND app_role_rank() < 3 AND (NEW.role, NEW.all_teams, NEW.is_active, NEW.email) "
        "IS DISTINCT FROM (OLD.role, OLD.all_teams, OLD.is_active, OLD.email) THEN "
        "RAISE EXCEPTION 'only administrators change rights' USING ERRCODE = 'insufficient_privilege'; "
        "END IF; RETURN NEW; END $$"
    )
    op.execute("CREATE TRIGGER keep_rights BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION refuse_new_rights()")


def _grant_application_role() -> None:
    url = sa.make_url(get_settings().database_url)
    role = sa.sql.quoted_name(url.username or "ops_app", quote=True)
    bind = op.get_bind()
    quoted = bind.dialect.identifier_preparer.quote(role)

    # On a managed database the role may not exist yet. Create it without a
    # password; the operator then runs ALTER ROLE ... LOGIN PASSWORD '...'.
    exists = bind.scalar(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": str(role)})
    if not exists:
        op.execute(f"CREATE ROLE {quoted} NOLOGIN NOSUPERUSER NOBYPASSRLS")

    op.execute(f"GRANT USAGE ON SCHEMA public TO {quoted}")
    op.execute(f"GRANT USAGE ON SEQUENCE task_number_seq TO {quoted}")
    for table in TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {quoted}")
    for table in ("activity_logs", "usage_events"):
        op.execute(f"REVOKE UPDATE, DELETE ON {table} FROM {quoted}")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE SEQUENCE task_number_seq START WITH 1001")

    op.create_table(
        "activity_logs",
        sa.Column(
            "kind",
            sa.Enum("work", "audit", name="kind", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column(
            "via",
            sa.Enum(
                "app",
                "chat",
                "voice",
                "workflow",
                "system",
                name="via",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("actor_name", sa.String(length=120), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=True),
        sa.Column("entity_id", sa.Uuid(), nullable=True),
        sa.Column("entity_label", sa.String(length=255), nullable=True),
        sa.Column("team_id", sa.Uuid(), nullable=True),
        sa.Column("client_id", sa.Uuid(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("tool_call_id", sa.Uuid(), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_activity_logs")),
    )
    op.create_index("ix_activity_logs_actor_id_created_at", "activity_logs", ["actor_id", "created_at"], unique=False)
    op.create_index("ix_activity_logs_client_id_created_at", "activity_logs", ["client_id", "created_at"], unique=False)
    op.create_index("ix_activity_logs_created_at", "activity_logs", ["created_at"], unique=False)
    op.create_index("ix_activity_logs_entity", "activity_logs", ["entity_type", "entity_id"], unique=False)
    op.create_index("ix_activity_logs_team_id_created_at", "activity_logs", ["team_id", "created_at"], unique=False)
    op.create_table(
        "teams",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_teams")),
        sa.UniqueConstraint("name", name=op.f("uq_teams_name")),
    )
    op.create_table(
        "users",
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("job_title", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column(
            "role",
            sa.Enum("support", "manager", "admin", name="role", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("all_teams", sa.Boolean(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("preferences", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("email = lower(email)", name=op.f("ck_users_email_lowercase")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "agent_configs",
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "draft", "published", "archived", name="status", native_enum=False, create_constraint=True, length=32
            ),
            nullable=False,
        ),
        sa.Column("note", sa.String(length=300), nullable=False),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("voice_prompt", sa.Text(), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=True),
        sa.Column("effort", sa.String(length=10), nullable=False),
        sa.Column("voice_model", sa.String(length=80), nullable=True),
        sa.Column("voice_effort", sa.String(length=10), nullable=False),
        sa.Column("max_steps", sa.Integer(), nullable=False),
        sa.Column("max_output_tokens", sa.Integer(), nullable=False),
        sa.Column("tool_descriptions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("suggestions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("published_by_id", sa.Uuid(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("max_steps BETWEEN 1 AND 50", name=op.f("ck_agent_configs_max_steps_range")),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_agent_configs_created_by_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["published_by_id"], ["users.id"], name=op.f("fk_agent_configs_published_by_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_configs")),
        sa.UniqueConstraint("version", name=op.f("uq_agent_configs_version")),
    )
    op.create_index(
        "uq_agent_configs_draft", "agent_configs", ["status"], unique=True, postgresql_where=sa.text("status = 'draft'")
    )
    op.create_index(
        "uq_agent_configs_published",
        "agent_configs",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'published'"),
    )
    op.create_table(
        "clients",
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("aliases", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "onboarding",
                "active",
                "paused",
                "ended",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("industry", sa.String(length=80), nullable=False),
        sa.Column("location", sa.String(length=160), nullable=False),
        sa.Column("website", sa.String(length=300), nullable=True),
        sa.Column("plan", sa.String(length=80), nullable=False),
        sa.Column("response_hours", sa.Integer(), nullable=True),
        sa.Column("about", sa.Text(), nullable=False),
        sa.Column("account_manager_id", sa.Uuid(), nullable=True),
        sa.Column("monthly_value_cents", sa.BigInteger(), nullable=True),
        sa.Column("renews_on", sa.Date(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("monthly_value_cents >= 0", name=op.f("ck_clients_monthly_value_positive")),
        sa.CheckConstraint("response_hours > 0", name=op.f("ck_clients_response_hours_positive")),
        sa.ForeignKeyConstraint(
            ["account_manager_id"], ["users.id"], name=op.f("fk_clients_account_manager_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name=op.f("fk_clients_team_id"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clients")),
        sa.UniqueConstraint("team_id", "name", name=op.f("uq_clients_team_id_name")),
    )
    op.create_index(op.f("ix_clients_account_manager_id"), "clients", ["account_manager_id"], unique=False)
    op.create_index(
        "ix_clients_name_trgm",
        "clients",
        ["name"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"name": "gin_trgm_ops"},
    )
    op.create_index(op.f("ix_clients_team_id"), "clients", ["team_id"], unique=False)
    op.create_table(
        "company_settings",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column("company_name", sa.String(length=120), nullable=False),
        sa.Column("company_about", sa.String(length=1000), nullable=False),
        sa.Column("monthly_budget", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("daily_budget_per_person", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("keep_conversations_days", sa.Integer(), nullable=True),
        sa.Column("updated_by_id", sa.Uuid(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_company_settings_single_row")),
        sa.ForeignKeyConstraint(
            ["updated_by_id"], ["users.id"], name=op.f("fk_company_settings_updated_by_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_company_settings")),
    )
    op.create_table(
        "conversations",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column(
            "channel",
            sa.Enum(
                "app",
                "chat",
                "voice",
                "workflow",
                "system",
                name="channel",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum("idle", "awaiting_approval", name="status", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("last_message_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_conversations_user_id"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
    )
    op.create_index("ix_conversations_last_message_at", "conversations", ["last_message_at"], unique=False)
    op.create_index(
        "ix_conversations_user_id_last_message_at", "conversations", ["user_id", "last_message_at"], unique=False
    )
    op.create_table(
        "invitations",
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column(
            "role",
            sa.Enum("support", "manager", "admin", name="role", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("all_teams", sa.Boolean(), nullable=False),
        sa.Column("team_ids", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("invited_by_id", sa.Uuid(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["invited_by_id"], ["users.id"], name=op.f("fk_invitations_invited_by_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invitations")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_invitations_token_hash")),
    )
    op.create_table(
        "notifications",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("link", sa.String(length=300), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_notifications_user_id"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index("ix_notifications_user_id_created_at", "notifications", ["user_id", "created_at"], unique=False)
    op.create_table(
        "refresh_tokens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_refresh_tokens_user_id"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refresh_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_refresh_tokens_token_hash")),
    )
    op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"], unique=False)
    op.create_index(op.f("ix_refresh_tokens_family_id"), "refresh_tokens", ["family_id"], unique=False)
    op.create_index(op.f("ix_refresh_tokens_user_id"), "refresh_tokens", ["user_id"], unique=False)
    op.create_table(
        "team_members",
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name=op.f("fk_team_members_team_id"), ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_team_members_user_id"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("team_id", "user_id", name=op.f("pk_team_members")),
    )
    op.create_index(op.f("ix_team_members_user_id"), "team_members", ["user_id"], unique=False)
    op.create_table(
        "tool_exceptions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column(
            "permission",
            sa.Enum("off", "ask", "auto", name="permission", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_tool_exceptions_created_by_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_tool_exceptions_user_id"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_exceptions")),
        sa.UniqueConstraint("user_id", "tool_name", name=op.f("uq_tool_exceptions_user_id_tool_name")),
    )
    op.create_table(
        "tool_policies",
        sa.Column(
            "role",
            sa.Enum("support", "manager", "admin", name="role", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column(
            "permission",
            sa.Enum("off", "ask", "auto", name="permission", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("updated_by_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["updated_by_id"], ["users.id"], name=op.f("fk_tool_policies_updated_by_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_policies")),
        sa.UniqueConstraint("role", "tool_name", name=op.f("uq_tool_policies_role_tool_name")),
    )
    op.create_table(
        "workflows",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("inputs", sa.JSON(), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column(
            "min_role",
            sa.Enum(
                "support", "manager", "admin", name="min_role", native_enum=False, create_constraint=True, length=32
            ),
            nullable=False,
        ),
        sa.Column("team_id", sa.Uuid(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("signing_secret_encrypted", sa.Text(), nullable=False),
        sa.Column("updated_by_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("version > 0", name=op.f("ck_workflows_version_positive")),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name=op.f("fk_workflows_team_id"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["updated_by_id"], ["users.id"], name=op.f("fk_workflows_updated_by_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflows")),
        sa.UniqueConstraint("name", name=op.f("uq_workflows_name")),
    )
    op.create_index(op.f("ix_workflows_team_id"), "workflows", ["team_id"], unique=False)
    op.create_table(
        "client_contacts",
        sa.Column("client_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"], name=op.f("fk_client_contacts_client_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_client_contacts")),
    )
    op.create_index(op.f("ix_client_contacts_client_id"), "client_contacts", ["client_id"], unique=False)
    op.create_table(
        "knowledge_documents",
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "runbook",
                "policy",
                "guide",
                "client_notes",
                name="kind",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("team_id", sa.Uuid(), nullable=True),
        sa.Column("client_id", sa.Uuid(), nullable=True),
        sa.Column(
            "min_role",
            sa.Enum(
                "support", "manager", "admin", name="min_role", native_enum=False, create_constraint=True, length=32
            ),
            nullable=False,
        ),
        sa.Column("file_name", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "queued",
                "processing",
                "ready",
                "failed",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("warning", sa.Text(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_by_id", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"], name=op.f("fk_knowledge_documents_client_id"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["team_id"], ["teams.id"], name=op.f("fk_knowledge_documents_team_id"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by_id"], ["users.id"], name=op.f("fk_knowledge_documents_uploaded_by_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_documents")),
    )
    op.create_index(op.f("ix_knowledge_documents_client_id"), "knowledge_documents", ["client_id"], unique=False)
    op.create_index(op.f("ix_knowledge_documents_sha256"), "knowledge_documents", ["sha256"], unique=False)
    op.create_index(op.f("ix_knowledge_documents_team_id"), "knowledge_documents", ["team_id"], unique=False)
    op.create_table(
        "messages",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column(
            "role",
            sa.Enum("user", "assistant", name="role", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column(
            "via",
            sa.Enum(
                "app",
                "chat",
                "voice",
                "workflow",
                "system",
                name="via",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=True),
        sa.Column("model", sa.String(length=80), nullable=True),
        sa.Column("fingerprint", sa.String(length=16), nullable=True),
        sa.Column("config_version", sa.Integer(), nullable=True),
        sa.Column("stop_reason", sa.String(length=40), nullable=True),
        sa.Column("usage", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("cost_micros", sa.BigInteger(), nullable=False),
        sa.Column("timings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=True),
        sa.Column("rating_note", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("rating IN (-1, 1)", name=op.f("ck_messages_rating_is_up_or_down")),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], name=op.f("fk_messages_conversation_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
        sa.UniqueConstraint("conversation_id", "seq", name=op.f("uq_messages_conversation_id_seq")),
    )
    op.create_index("ix_messages_created_at", "messages", ["created_at"], unique=False)
    op.create_table(
        "tasks",
        sa.Column("number", sa.Integer(), server_default=sa.text("nextval('task_number_seq')"), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "incident",
                "request",
                "follow_up",
                "internal",
                name="kind",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "in_progress",
                "waiting",
                "done",
                "cancelled",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "priority",
            sa.Enum(
                "low", "normal", "high", "urgent", name="priority", native_enum=False, create_constraint=True, length=32
            ),
            nullable=False,
        ),
        sa.Column("due_on", sa.Date(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("team_id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Uuid(), nullable=True),
        sa.Column("assignee_id", sa.Uuid(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_via",
            sa.Enum(
                "app",
                "chat",
                "voice",
                "workflow",
                "system",
                name="created_via",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "(status IN ('done', 'cancelled')) = (closed_at IS NOT NULL)",
            name=op.f("ck_tasks_closed_at_matches_status"),
        ),
        sa.ForeignKeyConstraint(["assignee_id"], ["users.id"], name=op.f("fk_tasks_assignee_id"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], name=op.f("fk_tasks_client_id"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_tasks_created_by_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name=op.f("fk_tasks_team_id"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tasks")),
        sa.UniqueConstraint("number", name=op.f("uq_tasks_number")),
    )
    op.create_index("ix_tasks_assignee_id_status", "tasks", ["assignee_id", "status"], unique=False)
    op.create_index("ix_tasks_client_id_created_at", "tasks", ["client_id", "created_at"], unique=False)
    op.create_index("ix_tasks_team_id_status_due_on", "tasks", ["team_id", "status", "due_on"], unique=False)
    op.create_index(
        "ix_tasks_title_trgm",
        "tasks",
        ["title"],
        unique=False,
        postgresql_using="gin",
        postgresql_ops={"title": "gin_trgm_ops"},
    )
    op.create_table(
        "usage_events",
        sa.Column(
            "kind",
            sa.Enum("llm", "stt", "tts", name="kind", native_enum=False, create_constraint=True, length=32),
            nullable=False,
        ),
        sa.Column("purpose", sa.String(length=20), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("config_version", sa.Integer(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("audio_ms", sa.Integer(), nullable=False),
        sa.Column("characters", sa.Integer(), nullable=False),
        sa.Column("cost_micros", sa.BigInteger(), nullable=False),
        sa.Column("priced", sa.Boolean(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("first_result_ms", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(length=40), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], name=op.f("fk_usage_events_conversation_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_usage_events_user_id"), ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_events")),
    )
    op.create_index("ix_usage_events_conversation_id", "usage_events", ["conversation_id"], unique=False)
    op.create_index("ix_usage_events_created_at", "usage_events", ["created_at"], unique=False)
    op.create_index("ix_usage_events_user_id_created_at", "usage_events", ["user_id", "created_at"], unique=False)
    op.create_table(
        "workflow_runs",
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_name", sa.String(length=120), nullable=False),
        sa.Column("workflow_version", sa.Integer(), nullable=False),
        sa.Column(
            "min_role",
            sa.Enum(
                "support",
                "manager",
                "admin",
                name="min_role",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("inputs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "queued",
                "running",
                "succeeded",
                "failed",
                "cancelled",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("started_by_id", sa.Uuid(), nullable=False),
        sa.Column(
            "via",
            sa.Enum(
                "app",
                "chat",
                "voice",
                "workflow",
                "system",
                name="via",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("team_id", sa.Uuid(), nullable=True),
        sa.Column("client_id", sa.Uuid(), nullable=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"], name=op.f("fk_workflow_runs_client_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["started_by_id"], ["users.id"], name=op.f("fk_workflow_runs_started_by_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], name=op.f("fk_workflow_runs_team_id"), ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["workflow_id"], ["workflows.id"], name=op.f("fk_workflow_runs_workflow_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_runs")),
    )
    op.create_index(op.f("ix_workflow_runs_client_id"), "workflow_runs", ["client_id"], unique=False)
    op.create_index("ix_workflow_runs_created_at", "workflow_runs", ["created_at"], unique=False)
    op.create_index(op.f("ix_workflow_runs_started_by_id"), "workflow_runs", ["started_by_id"], unique=False)
    op.create_index(
        "ix_workflow_runs_status_next_attempt_at", "workflow_runs", ["status", "next_attempt_at"], unique=False
    )
    op.create_index(op.f("ix_workflow_runs_team_id"), "workflow_runs", ["team_id"], unique=False)
    op.create_index(
        "ix_workflow_runs_workflow_id_created_at", "workflow_runs", ["workflow_id", "created_at"], unique=False
    )
    op.create_table(
        "document_chunks",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("heading", sa.String(length=300), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "content_tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', coalesce(heading, '') || ' ' || content)", persisted=True),
            nullable=False,
        ),
        sa.Column("embedding", Vector(384), nullable=False),
        sa.Column("embedding_model", sa.String(length=80), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id"], ["knowledge_documents.id"], name=op.f("fk_document_chunks_document_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_document_chunks")),
        sa.UniqueConstraint("document_id", "ordinal", name=op.f("uq_document_chunks_document_id_ordinal")),
    )
    op.create_index(
        "ix_document_chunks_content_tsv", "document_chunks", ["content_tsv"], unique=False, postgresql_using="gin"
    )
    op.create_index(
        "ix_document_chunks_embedding",
        "document_chunks",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_table(
        "task_comments",
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_via",
            sa.Enum(
                "app",
                "chat",
                "voice",
                "workflow",
                "system",
                name="created_via",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["author_id"], ["users.id"], name=op.f("fk_task_comments_author_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], name=op.f("fk_task_comments_task_id"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_task_comments")),
    )
    op.create_index("ix_task_comments_task_id_created_at", "task_comments", ["task_id", "created_at"], unique=False)
    op.create_table(
        "tool_calls",
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("provider_call_id", sa.String(length=128), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("tool_name", sa.String(length=64), nullable=False),
        sa.Column("input", sa.JSON(), nullable=False),
        sa.Column("label", sa.String(length=300), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending_approval",
                "running",
                "succeeded",
                "failed",
                "declined",
                "denied",
                "interrupted",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("permission", sa.String(length=8), nullable=False),
        sa.Column("approval_reason", sa.Text(), nullable=True),
        sa.Column("preview", sa.JSON(), nullable=False),
        sa.Column("basis", sa.String(length=80), nullable=True),
        sa.Column("decided_by_id", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "decided_via",
            sa.Enum(
                "app",
                "chat",
                "voice",
                "workflow",
                "system",
                name="decided_via",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=True,
        ),
        sa.Column("output", sa.Text(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("links", sa.JSON(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], name=op.f("fk_tool_calls_conversation_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["decided_by_id"], ["users.id"], name=op.f("fk_tool_calls_decided_by_id"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["message_id"], ["messages.id"], name=op.f("fk_tool_calls_message_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_calls")),
        sa.UniqueConstraint("message_id", "provider_call_id", name=op.f("uq_tool_calls_message_id_provider_call_id")),
    )
    op.create_index(
        "ix_tool_calls_conversation_id_created_at", "tool_calls", ["conversation_id", "created_at"], unique=False
    )
    op.create_index("ix_tool_calls_created_at", "tool_calls", ["created_at"], unique=False)
    op.create_index("ix_tool_calls_tool_name_created_at", "tool_calls", ["tool_name", "created_at"], unique=False)
    op.create_table(
        "workflow_run_steps",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("definition", sa.JSON(), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "running",
                "succeeded",
                "failed",
                "skipped",
                name="status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("link", sa.String(length=300), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["workflow_runs.id"], name=op.f("fk_workflow_run_steps_run_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_run_steps")),
        sa.UniqueConstraint("run_id", "position", name=op.f("uq_workflow_run_steps_run_id_position")),
    )

    op.execute("INSERT INTO company_settings (id, company_name, company_about) VALUES (1, 'Your company', '')")
    _secure_rows()
    _keep_the_log()
    _keep_the_rights()
    _grant_application_role()


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TABLE {table} CASCADE")
    op.execute("DROP SEQUENCE task_number_seq")
    for function in (
        "app_is_system()",
        "app_user_id()",
        "app_role_rank()",
        "app_all_teams()",
        "app_team_ids()",
        "app_rank(text)",
        "refuse_change()",
        "refuse_new_rights()",
    ):
        op.execute(f"DROP FUNCTION {function}")
