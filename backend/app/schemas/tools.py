"""The tools of the assistant and who may use them."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import StringConstraints

from app.core.actor import Role
from app.models.assistant import Permission
from app.schemas.common import Input, PersonOut, Schema, Told


class ToolAccess(Schema):
    """What the assistant can do for the person who asks."""

    name: str
    title: Told
    writes: bool
    permission: Permission
    source: Literal["default", "role", "person"]


class ToolInfo(Schema):
    name: str
    title: Told
    # One sentence for people. The description is written for the model.
    about: Told
    description: str
    writes: bool
    default: Permission
    permissions: dict[Role, Permission]


class ExceptionOut(Schema):
    user: PersonOut
    role: Role
    tool_name: str
    permission: Permission
    reason: str
    created_at: datetime


class PolicyMatrix(Schema):
    tools: list[ToolInfo]
    exceptions: list[ExceptionOut]


class PolicyInput(Input):
    permission: Permission


class ExceptionInput(Input):
    permission: Permission
    reason: Annotated[str, StringConstraints(max_length=300)] = ""
