"""Who may see what, as conditions for queries.

The policies in the first migration say the same in SQL, and Postgres applies them to
every row. tests/test_access.py checks both against each other.
"""

from typing import Any

from sqlalchemy import ColumnElement, and_, or_, select, true
from sqlalchemy.orm import InstrumentedAttribute

from app.core.actor import Actor, Role
from app.core.errors import InvalidInput
from app.core.language import say
from app.models import ActivityLog, Client, KnowledgeDocument, LogKind, Task, Workflow, WorkflowRun


def in_teams(actor: Actor, column: InstrumentedAttribute) -> ColumnElement[bool]:  # type: ignore[type-arg]
    return true() if actor.all_teams else column.in_(actor.team_ids)


def visible_clients(actor: Actor) -> ColumnElement[bool]:
    return in_teams(actor, Client.team_id)


def visible_tasks(actor: Actor) -> ColumnElement[bool]:
    if actor.all_teams:
        return true()
    return or_(
        Task.team_id.in_(actor.team_ids),
        Task.assignee_id == actor.user_id,
        Task.created_by_id == actor.user_id,
        Task.client_id.in_(select(Client.id).where(visible_clients(actor))),
    )


def _roles_up_to(actor: Actor) -> list[Role]:
    return [role for role in Role if actor.at_least(role)]


def visible_documents(actor: Actor) -> ColumnElement[bool]:
    if actor.is_admin:
        return true()
    document = KnowledgeDocument
    return or_(
        document.uploaded_by_id == actor.user_id,
        and_(
            document.min_role.in_(_roles_up_to(actor)),
            or_(document.team_id.is_(None), in_teams(actor, document.team_id)),
            or_(document.client_id.is_(None), document.client_id.in_(select(Client.id).where(visible_clients(actor)))),
        ),
    )


def visible_workflows(actor: Actor) -> ColumnElement[bool]:
    """What somebody can start. Administrators edit the others, too, but in the admin area."""
    return and_(
        Workflow.is_active,
        Workflow.min_role.in_(_roles_up_to(actor)),
        or_(Workflow.team_id.is_(None), in_teams(actor, Workflow.team_id)),
    )


def visible_runs(actor: Actor) -> ColumnElement[bool]:
    if actor.is_admin:
        return true()
    return or_(
        WorkflowRun.started_by_id == actor.user_id,
        and_(
            WorkflowRun.team_id.is_not(None),
            in_teams(actor, WorkflowRun.team_id),
            WorkflowRun.min_role.in_(_roles_up_to(actor)),
        ),
    )


def visible_work_log(actor: Actor) -> ColumnElement[bool]:
    """The activity that people see. The audit log is for administrators only."""
    if actor.is_admin:
        return ActivityLog.kind == LogKind.WORK
    return and_(
        ActivityLog.kind == LogKind.WORK,
        or_(
            ActivityLog.actor_id == actor.user_id,
            and_(ActivityLog.team_id.is_not(None), in_teams(actor, ActivityLog.team_id)),
        ),
    )


def like(term: str) -> str:
    """For ILIKE: what people type is text, not a pattern."""
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# More of them hardly narrow it down, and each one costs a look at every row.
_MOST_WORDS = 8


def words_in(search: str) -> list[str]:
    return search.split()[:_MOST_WORDS]


def every_word(search: str, *texts: ColumnElement[Any] | InstrumentedAttribute[Any]) -> list[ColumnElement[bool]]:
    """Each word has to be in one of these texts, wherever that is: "dental harbor" finds "Harbor Dental"."""
    return [or_(*(text.ilike(like(word)) for text in texts)) for word in words_in(search)]


def require_team(actor: Actor, team_id: object) -> None:
    if not actor.sees_team(team_id):  # type: ignore[arg-type]
        raise InvalidInput(say("You can only choose a team that you belong to."), code="other_team")
