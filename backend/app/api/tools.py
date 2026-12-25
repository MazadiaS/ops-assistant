"""The tools of the assistant, and who may use them."""

from uuid import UUID

from fastapi import APIRouter, status

from app.core.actor import Role
from app.core.deps import AdminActor, CurrentActor, Db
from app.schemas.tools import ExceptionInput, PolicyInput, PolicyMatrix, ToolAccess
from app.services import permission_service

router = APIRouter(tags=["Tools and permissions"])


@router.get("/tools")
async def list_tools(actor: CurrentActor, db: Db) -> list[ToolAccess]:
    """What the assistant may do for the person who asks."""
    return await permission_service.describe_access(db, actor)


@router.get("/admin/tools")
async def read_matrix(_: AdminActor, db: Db) -> PolicyMatrix:
    return await permission_service.read_matrix(db)


@router.put("/admin/tools/{tool_name}/roles/{role}", status_code=status.HTTP_204_NO_CONTENT)
async def set_policy(tool_name: str, role: Role, body: PolicyInput, actor: AdminActor, db: Db) -> None:
    await permission_service.set_policy(db, actor, tool_name, role, body.permission)


@router.put("/admin/tools/{tool_name}/people/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def set_exception(tool_name: str, user_id: UUID, body: ExceptionInput, actor: AdminActor, db: Db) -> None:
    await permission_service.set_exception(db, actor, tool_name, user_id, body.permission, body.reason)


@router.delete("/admin/tools/{tool_name}/people/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_exception(tool_name: str, user_id: UUID, actor: AdminActor, db: Db) -> None:
    await permission_service.remove_exception(db, actor, tool_name, user_id)
