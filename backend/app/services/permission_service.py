"""Who may let the assistant do what.

Every tool has one of three permissions for a person: `off` (the assistant cannot call it,
and only knows that it is switched off), `ask` (it prepares the action, the person confirms it) or
`auto`. An exception for the person goes first, then the policy of their role, then the
default of the tool.

This only limits what the *assistant* does. What the person may see and change at all is
decided by the services and the database, and the assistant acts with exactly those rights.
"""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.actor import Actor, Role
from app.core.db import commit
from app.core.errors import NotFound
from app.core.language import Sentence, say
from app.models import Permission, ToolException, ToolPolicy, User
from app.schemas.common import PersonOut
from app.schemas.tools import ExceptionOut, PolicyMatrix, ToolAccess, ToolInfo
from app.services import activity_service
from app.services.auth_service import ROLE_LABELS
from app.tools import TOOLS

Source = Literal["default", "role", "person"]
LABELS = {Permission.OFF: say("off"), Permission.ASK: say("asks first"), Permission.AUTO: say("on its own")}


@dataclass(frozen=True, slots=True)
class Access:
    permission: Permission
    source: Source


async def access_of(db: AsyncSession, actor: Actor) -> dict[str, Access]:
    """The permission of every tool for this person. Read again for every step, so a change counts at once."""
    access = {name: Access(tool.default_permission, "default") for name, tool in TOOLS.items()}
    policies = await db.execute(
        select(ToolPolicy.tool_name, ToolPolicy.permission).where(ToolPolicy.role == actor.role)
    )
    for name, permission in policies:
        if name in access:
            access[name] = Access(permission, "role")
    exceptions = await db.execute(
        select(ToolException.tool_name, ToolException.permission).where(ToolException.user_id == actor.user_id)
    )
    for name, permission in exceptions:
        if name in access:
            access[name] = Access(permission, "person")
    return access


async def describe_access(db: AsyncSession, actor: Actor) -> list[ToolAccess]:
    """What the assistant can do for this person, for the interface."""
    access = await access_of(db, actor)
    return [
        ToolAccess(
            name=name,
            title=tool.title,
            writes=tool.writes,
            permission=access[name].permission,
            source=access[name].source,
        )
        for name, tool in TOOLS.items()
    ]


# --- For administrators ------------------------------------------------------


async def read_matrix(db: AsyncSession) -> PolicyMatrix:
    stored = {(policy.tool_name, policy.role): policy.permission for policy in await db.scalars(select(ToolPolicy))}
    exceptions = await db.scalars(
        select(ToolException).options(joinedload(ToolException.user)).order_by(ToolException.created_at.desc())
    )
    return PolicyMatrix(
        tools=[
            ToolInfo(
                name=name,
                title=tool.title,
                about=tool.about,
                description=tool.description,
                writes=tool.writes,
                default=tool.default_permission,
                permissions={role: stored.get((name, role), tool.default_permission) for role in Role},
            )
            for name, tool in TOOLS.items()
        ],
        exceptions=[
            ExceptionOut(
                user=PersonOut.model_validate(found.user),
                role=found.user.role,
                tool_name=found.tool_name,
                permission=found.permission,
                reason=found.reason,
                created_at=found.created_at,
            )
            for found in exceptions
            if found.tool_name in TOOLS
        ],
    )


def _known(tool_name: str) -> Sentence:
    if tool_name not in TOOLS:
        raise NotFound(say("This tool does not exist."))
    return TOOLS[tool_name].title


async def set_policy(db: AsyncSession, actor: Actor, tool_name: str, role: Role, permission: Permission) -> None:
    title = _known(tool_name)
    statement = insert(ToolPolicy).values(
        role=role, tool_name=tool_name, permission=permission, updated_by_id=actor.user_id
    )
    await db.execute(
        statement.on_conflict_do_update(
            index_elements=[ToolPolicy.role, ToolPolicy.tool_name],
            set_={"permission": permission, "updated_by_id": actor.user_id},
        )
    )
    activity_service.audit(
        db,
        actor,
        "permission.changed",
        say("“{tool}” for {who}: {permission}", tool=title, who=ROLE_LABELS[role], permission=LABELS[permission]),
        data={"tool": tool_name, "role": role.value, "permission": permission.value},
    )
    activity_service.tell_team(db, None, "tools.changed")
    await commit(db)


async def set_exception(
    db: AsyncSession, actor: Actor, tool_name: str, user_id: UUID, permission: Permission, reason: str
) -> None:
    title = _known(tool_name)
    user = await db.get(User, user_id)
    if user is None:
        raise NotFound(say("This person does not exist."))
    fields = {"permission": permission, "reason": reason, "created_by_id": actor.user_id}
    statement = insert(ToolException).values(user_id=user_id, tool_name=tool_name, **fields)
    await db.execute(
        statement.on_conflict_do_update(index_elements=[ToolException.user_id, ToolException.tool_name], set_=fields)
    )
    values = {"tool": title, "who": user.full_name, "permission": LABELS[permission]}
    activity_service.audit(
        db,
        actor,
        "permission.exception_set",
        say("“{tool}” only for {who}: {permission} ({reason})", **values, reason=reason)
        if reason
        else say("“{tool}” only for {who}: {permission}", **values),
        entity=("user", user.id, user.full_name),
        data={"tool": tool_name, "permission": permission.value},
    )
    activity_service.tell_person(db, user_id, "tools.changed")
    await commit(db)


async def remove_exception(db: AsyncSession, actor: Actor, tool_name: str, user_id: UUID) -> None:
    title = _known(tool_name)
    user = await db.get(User, user_id)
    removed = await db.scalar(
        delete(ToolException)
        .where(ToolException.user_id == user_id, ToolException.tool_name == tool_name)
        .returning(ToolException.id)
    )
    if user is None or removed is None:
        raise NotFound(say("This exception does not exist anymore."))
    activity_service.audit(
        db,
        actor,
        "permission.exception_removed",
        say("“{tool}” for {who}: the exception was removed", tool=title, who=user.full_name),
        entity=("user", user.id, user.full_name),
        data={"tool": tool_name},
    )
    activity_service.tell_person(db, user_id, "tools.changed")
    await commit(db)
