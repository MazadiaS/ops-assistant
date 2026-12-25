"""The log of everything that happens, notifications, and live updates to open browser tabs."""

import re
from collections.abc import Iterable
from datetime import datetime
from functools import partial
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.actor import Actor, Via
from app.core.db import after_commit, commit
from app.core.language import pack, patterns_with, reader
from app.core.redis import EVERYONE, publish, team_channel, user_channel
from app.models import ActivityLog, LogKind, Notification, User
from app.schemas.accounts import Preferences
from app.schemas.common import ActivityOut, AuditOut, NotificationList, NotificationOut, Page
from app.services.access import like, visible_clients, visible_work_log

About = Literal["notes", "tasks", "clients", "documents", "workflows"]
# The first part of an action says what it is about.
_ABOUT: dict[About, str] = {
    "notes": "note",
    "tasks": "task",
    "clients": "client",
    "documents": "document",
    "workflows": "workflow",
}

# The signs of Markdown. On a single line they are only noise.
_SIGNS = re.compile(
    r"!?\[([^\]]*)\]\([^)]*\)|^\s*(?:#{1,6}\s+|>\s?|[-*+]\s+(?:\[[ xX]\]\s+)?)|\*\*|__|~~|`+", re.MULTILINE
)


def excerpt(text: str, length: int = 140) -> str:
    """The beginning of a longer text, for one line."""
    line = " ".join(_SIGNS.sub(r"\1", text).split())
    return line if len(line) <= length else line[: length - 1].rstrip() + "…"


def record(
    db: AsyncSession,
    actor: Actor,
    action: str,
    summary: str,
    *,
    kind: LogKind = LogKind.WORK,
    entity: tuple[str, UUID, str] | None = None,
    team_id: UUID | None = None,
    client_id: UUID | None = None,
    data: dict[str, Any] | None = None,
) -> None:
    """Add an entry to the current transaction: no change without its entry in the log."""
    entity_type, entity_id, entity_label = entity or (None, None, None)
    db.add(
        ActivityLog(
            kind=kind,
            via=actor.via,
            actor_id=actor.user_id,
            actor_name=actor.name,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            entity_label=entity_label[:255] if entity_label else None,
            team_id=team_id,
            client_id=client_id,
            summary=summary,
            data=data or {},
            conversation_id=actor.conversation_id,
            tool_call_id=actor.tool_call_id,
            request_id=actor.request_id,
            ip=actor.ip,
        )
    )


def audit(db: AsyncSession, actor: Actor, action: str, summary: str, **details: Any) -> None:
    """Something that only administrators need to know about."""
    record(db, actor, action, summary, kind=LogKind.AUDIT, **details)


# --- Live updates ------------------------------------------------------------


def tell_team(db: AsyncSession, team_id: UUID | None, event: str, **data: Any) -> None:
    """Tell open browser tabs that something changed. Without a team, it concerns everybody.

    Only ids are sent. The browser fetches the rest, and then every check applies.
    """
    channel = team_channel(team_id) if team_id else EVERYONE
    after_commit(db, partial(publish, channel, event, **data))


def tell_person(db: AsyncSession, user_id: UUID, event: str, **data: Any) -> None:
    after_commit(db, partial(publish, user_channel(user_id), event, **data))


# --- Reading the log ---------------------------------------------------------


def _is_about(about: str) -> ColumnElement[bool]:
    return ActivityLog.action.startswith(f"{about}.", autoescape=True)


async def list_work(
    db: AsyncSession,
    actor: Actor,
    *,
    about: About | None = None,
    client_id: UUID | None = None,
    entity: tuple[str, UUID] | None = None,
    person_id: UUID | None = None,
    team_id: UUID | None = None,
    since: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Page[ActivityOut]:
    conditions = [visible_work_log(actor)]
    if about:
        conditions.append(_is_about(_ABOUT[about]))
    if client_id:
        conditions.append(ActivityLog.client_id == client_id)
    if entity:
        conditions += [ActivityLog.entity_type == entity[0], ActivityLog.entity_id == entity[1]]
    if person_id:
        conditions.append(ActivityLog.actor_id == person_id)
    if team_id:
        conditions.append(ActivityLog.team_id == team_id)
    if since:
        conditions.append(ActivityLog.created_at >= since)
    rows, total = await _page(db, actor, conditions, limit, offset)
    return Page(items=[ActivityOut.model_validate(row) for row in rows], total=total)


async def count_by_action(
    db: AsyncSession,
    actor: Actor,
    *,
    client_id: UUID | None = None,
    person_id: UUID | None = None,
    team_id: UUID | None = None,
    since: datetime,
) -> dict[str, int]:
    """How often what happened, for example {"task.created": 12}."""
    conditions = [visible_work_log(actor), ActivityLog.created_at >= since]
    if client_id:
        conditions.append(ActivityLog.client_id == client_id)
    if person_id:
        conditions.append(ActivityLog.actor_id == person_id)
    if team_id:
        conditions.append(ActivityLog.team_id == team_id)
    rows = await db.execute(
        select(ActivityLog.action, func.count())
        .where(*conditions)
        .group_by(ActivityLog.action)
        .order_by(func.count().desc())
    )
    return {row[0]: row[1] for row in rows}


async def save_team_note(db: AsyncSession, actor: Actor, note: str) -> None:
    """Something internal. With several teams it only appears in one's own activity: nobody said whose it is."""
    team_id = actor.team_ids[0] if len(actor.team_ids) == 1 else None
    record(db, actor, "note.added", note, team_id=team_id)
    await commit(db)


async def list_everything(
    db: AsyncSession,
    actor: Actor,
    *,
    kind: LogKind | None = None,
    via: Via | None = None,
    action: str | None = None,
    person_id: UUID | None = None,
    conversation_id: UUID | None = None,
    search: str = "",
    since: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Page[AuditOut]:
    """The audit log. The caller has checked that an administrator asks."""
    conditions = []
    if kind:
        conditions.append(ActivityLog.kind == kind)
    if via:
        conditions.append(ActivityLog.via == via)
    if action:
        # "auth" finds "auth.signed_in" and everything else about signing in.
        conditions.append(or_(ActivityLog.action == action, _is_about(action)))
    if person_id:
        conditions.append(ActivityLog.actor_id == person_id)
    if conversation_id:
        # What the assistant did in it, and who read or deleted it.
        about_it = and_(ActivityLog.entity_type == "conversation", ActivityLog.entity_id == conversation_id)
        conditions.append(or_(ActivityLog.conversation_id == conversation_id, about_it))
    if search:
        conditions.append(_says(search))
    if since:
        conditions.append(ActivityLog.created_at >= since)
    rows, total = await _page(db, actor, conditions, limit, offset)
    return Page(items=[AuditOut.model_validate(row) for row in rows], total=total)


def _says(search: str) -> ColumnElement[bool]:
    """Every entry is stored in English. Whoever reads it in another language also searches in that one."""
    text = ActivityLog.summary["text"].astext
    patterns = patterns_with(search, reader.get())
    return or_(
        text.ilike(like(search.replace("№", "#"))),
        ActivityLog.entity_label.ilike(like(search)),
        *([ActivityLog.summary["pattern"].astext.in_(patterns)] if patterns else []),
    )


async def _page(
    db: AsyncSession, actor: Actor, conditions: list[ColumnElement[bool]], limit: int, offset: int
) -> tuple[Iterable[ActivityLog], int]:
    total = await db.scalar(select(func.count()).select_from(ActivityLog).where(*conditions))
    rows = await db.scalars(
        select(ActivityLog)
        .options(joinedload(ActivityLog.client.and_(visible_clients(actor))))
        .where(*conditions)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id)
        .limit(limit)
        .offset(offset)
    )
    return rows, total or 0


# --- Notifications -----------------------------------------------------------

_PREFERENCE = {
    "task_assigned": "notify_task_assigned",
    "task_comment": "notify_task_comments",
    "workflow": "notify_workflows",
}


async def notify(
    db: AsyncSession,
    actor: Actor,
    user_ids: Iterable[UUID | None],
    *,
    kind: str,
    title: str,
    body: str = "",
    link: str | None = None,
    include_actor: bool = False,
) -> int:
    """Notify people, honouring their preferences. Returns how many were notified."""
    recipients: set[UUID | None] = {user_id for user_id in user_ids if user_id}
    if not include_actor:
        recipients.discard(actor.user_id)
    if not recipients:
        return 0

    count = 0
    for user in await db.scalars(select(User).where(User.id.in_(recipients), User.is_active)):
        preference = _PREFERENCE.get(kind)
        if preference and not getattr(Preferences.model_validate(user.preferences), preference):
            continue
        db.add(Notification(user_id=user.id, kind=kind, title=title, body=body, link=link))
        # Said in their language by whoever is connected with them, see app/api/live.py.
        tell_person(db, user.id, "notification.created", title=pack(title), link=link)
        count += 1
    return count


async def list_notifications(db: AsyncSession, user_id: UUID, *, limit: int = 30) -> NotificationList:
    rows = await db.scalars(
        select(Notification)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc(), Notification.id)
        .limit(limit)
    )
    unread = await db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
    )
    return NotificationList(items=[NotificationOut.model_validate(row) for row in rows], unread=unread or 0)


async def mark_read(db: AsyncSession, user_id: UUID, notification_id: UUID | None = None) -> None:
    """One, or all of them."""
    statement = update(Notification).where(Notification.user_id == user_id, Notification.read_at.is_(None))
    if notification_id:
        statement = statement.where(Notification.id == notification_id)
    await db.execute(statement.values(read_at=func.now()))
    tell_person(db, user_id, "notifications.read")
    await commit(db)
