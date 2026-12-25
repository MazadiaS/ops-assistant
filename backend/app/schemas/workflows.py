"""Workflows: what people fill in, what then happens, and how a run went."""

import re
from datetime import datetime
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.core.actor import Role, Via
from app.core.basis import Basis
from app.core.language import Sentence, say
from app.core.network import ascii_host, is_plainly_private
from app.models.task import TaskKind, TaskPriority
from app.models.workflow import RunStatus, StepStatus
from app.schemas.common import ClientRef, Input, PersonOut, Schema, TeamRef, Told

Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
Label = Annotated[str, StringConstraints(min_length=1, max_length=120)]
# May contain {{inputs.client.name}}, {{steps.1.number}} and {{run.started_by}}.
Template = Annotated[str, StringConstraints(max_length=4_000)]
ShortTemplate = Annotated[str, StringConstraints(min_length=1, max_length=300)]

InputType = Literal["text", "long_text", "number", "date", "choice", "client", "person"]
REFERENCE = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")


class InputField(Input):
    """Something the person who starts the workflow has to say."""

    key: Key
    label: Label
    type: InputType = "text"
    required: bool = True
    help: Annotated[str, StringConstraints(max_length=300)] = ""
    options: Annotated[list[Label], Field(max_length=30)] = []

    @model_validator(mode="after")
    def _choices(self) -> Self:
        if self.type == "choice" and len(self.options) < 2:
            raise ValueError(say("“{label}” needs at least two options to choose from.", label=self.label))
        if self.type != "choice":
            self.options = []
        return self


class OnlyIf(Input):
    """The step is skipped unless the input has this value."""

    input: Key
    equals: Annotated[str, StringConstraints(max_length=120)]


class _Step(Input):
    name: Label
    only_if: OnlyIf | None = None


class CreateTaskStep(_Step):
    type: Literal["create_task"] = "create_task"
    title: ShortTemplate
    description: Template = ""
    kind: TaskKind = TaskKind.INTERNAL
    priority: TaskPriority = TaskPriority.NORMAL
    due_in_days: Annotated[int, Field(ge=0, le=365)] | None = None
    # The input that says which client it is for.
    client_input: Key | None = None
    # Without a team, it goes to the client's team, or to the team of whoever started it.
    team_id: UUID | None = None
    # "starter", or the input that says who.
    assignee: Key | None = None


class NotifyStep(_Step):
    type: Literal["notify"] = "notify"
    # "starter", "account_manager", "team", or the input that says who.
    to: Key = "starter"
    team_id: UUID | None = None
    client_input: Key | None = None
    title: ShortTemplate
    message: Template = ""

    @model_validator(mode="after")
    def _recipient(self) -> Self:
        if self.to == "team" and not self.team_id:
            raise ValueError(say("“{name}” needs a team to notify.", name=self.name))
        if self.to == "account_manager" and not self.client_input:
            raise ValueError(say("“{name}” needs to know which client's account manager to notify.", name=self.name))
        return self


class AddNoteStep(_Step):
    """An entry in the activity of a client."""

    type: Literal["add_note"] = "add_note"
    client_input: Key
    note: Annotated[str, StringConstraints(min_length=1, max_length=2_000)]


class WebhookStep(_Step):
    """Calls another system, for example Zapier, n8n or a script of our own."""

    type: Literal["webhook"] = "webhook"
    url: Annotated[str, StringConstraints(min_length=8, max_length=2_000)]
    data: Annotated[dict[Key, Annotated[str, StringConstraints(max_length=2_000)]], Field(max_length=30)] = {}

    @field_validator("url")
    @classmethod
    def _reachable(cls, url: str) -> str:
        from urllib.parse import urlsplit

        from app.core.config import get_settings

        try:
            parts = urlsplit(url)
            host, _ = ascii_host(parts.hostname or ""), parts.port
        except (ValueError, UnicodeError) as exc:
            raise ValueError(say("This is not a valid address.")) from exc
        private_allowed = get_settings().webhook_allow_private_hosts
        if parts.scheme != "https" and not (parts.scheme == "http" and private_allowed):
            raise ValueError(say("The address has to begin with https://"))
        if not host or parts.username or parts.password:
            raise ValueError(say("Use an address without a user name in it."))
        if is_plainly_private(host) and not private_allowed:
            raise ValueError(say("The address points into a private network."))
        return url


Step = Annotated[CreateTaskStep | NotifyStep | AddNoteStep | WebhookStep, Field(discriminator="type")]


class WorkflowInput(Input):
    """A whole definition, as the editor sends it."""

    name: Annotated[str, StringConstraints(min_length=3, max_length=120)]
    description: Annotated[str, StringConstraints(max_length=1_000)] = ""
    inputs: Annotated[list[InputField], Field(max_length=15)] = []
    steps: Annotated[list[Step], Field(min_length=1, max_length=20)]
    min_role: Role = Role.SUPPORT
    team_id: UUID | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        types = {field.key: field.type for field in self.inputs}
        if len(types) != len(self.inputs):
            raise ValueError(say("Two inputs have the same name."))

        def need(step: _Step, key: str | None, type_: Literal["client", "person"]) -> None:
            if key is not None and types.get(key) != type_:
                if type_ == "client":
                    raise ValueError(say("“{name}” needs a client, and “{key}” is not one.", name=step.name, key=key))
                raise ValueError(say("“{name}” needs a person, and “{key}” is not one.", name=step.name, key=key))

        for number, step in enumerate(self.steps, 1):
            if step.only_if and step.only_if.input not in types:
                raise ValueError(
                    say(
                        "“{name}” depends on “{input}”, which is not an input.",
                        name=step.name,
                        input=step.only_if.input,
                    )
                )
            match step:
                case CreateTaskStep():
                    need(step, step.client_input, "client")
                    if step.assignee != "starter":
                        need(step, step.assignee, "person")
                case NotifyStep():
                    need(step, step.client_input, "client")
                    if step.to not in ("starter", "account_manager", "team"):
                        need(step, step.to, "person")
                case AddNoteStep():
                    need(step, step.client_input, "client")
            for template in _templates(step):
                for reference in REFERENCE.findall(template):
                    if problem := _check_reference(reference, types, self.steps[: number - 1]):
                        raise ValueError(
                            say(
                                "“{name}” uses {{{{{reference}}}}}: {problem}",
                                name=step.name,
                                reference=reference,
                                problem=problem,
                            )
                        )
        return self


def _templates(step: _Step) -> list[str]:
    match step:
        case CreateTaskStep():
            return [step.title, step.description]
        case NotifyStep():
            return [step.title, step.message]
        case AddNoteStep():
            return [step.note]
        case WebhookStep():
            return list(step.data.values())
        case _:
            return []


_INPUT_PARTS = {"client": ("name", "id"), "person": ("name", "email", "id")}
STEP_RESULTS = {
    "create_task": ("number", "title", "link"),
    "notify": ("count",),
    "add_note": (),
    "webhook": ("status",),
}
RUN_PARTS = ("started_by", "date", "id", "workflow")


def _check_reference(reference: str, types: dict[str, InputType], earlier: list[Step]) -> Sentence | None:
    """Mistakes are found when the workflow is saved, and not in the middle of a run."""
    match reference.split("."):
        case ["inputs", key, *part] if key in types:
            parts = _INPUT_PARTS.get(types[key], ())
            if not part or (len(part) == 1 and part[0] in parts):
                return None
            return say("“{key}” has no “{part}”.", key=key, part=".".join(part))
        case ["inputs", key, *_]:
            return say("there is no input “{key}”.", key=key)
        case ["steps", number, part] if number.isdecimal() and 1 <= int(number) <= len(earlier):
            results = STEP_RESULTS[earlier[int(number) - 1].type]
            return None if part in results else say("step {number} has no result “{part}”.", number=number, part=part)
        case ["steps", "removed", *_]:
            # The editor writes this when it deletes a step.
            return say("this step has been removed. Take it out of the text, or choose another one.")
        case ["steps", *_]:
            return say("only the results of earlier steps can be used, for example {{{{steps.1.number}}}}.")
        case ["run", part] if part in RUN_PARTS:
            return None
        case _:
            return say("this is not known here.")


class WorkflowChange(WorkflowInput):
    basis: Basis


class WorkflowSummary(Schema):
    """What people need to start one."""

    id: UUID
    name: str
    description: str
    inputs: list[InputField]
    step_names: list[str]
    team: TeamRef | None


class WorkflowOut(Schema):
    """For the editor."""

    id: UUID
    name: str
    description: str
    inputs: list[InputField]
    steps: list[Step]
    min_role: Role
    team: TeamRef | None
    is_active: bool
    version: int
    updated_at: datetime
    basis: str
    runs_last_30_days: int = 0
    failed_last_30_days: int = 0


class WorkflowSaved(WorkflowOut):
    # Shown once, when it was just created.
    signing_secret: str | None = None


class SecretOut(Schema):
    signing_secret: str


class RunStart(Input):
    # By the key of the input: text, a number, a date as 2026-01-31, or the id or name of a client or person.
    inputs: dict[Key, str | int | float | None] = {}


class RunInput(Schema):
    label: str
    type: InputType
    # Text, a number, a date, or {"id", "name"} of a client or person.
    value: Any
    # The database keeps the keys of an object in an order of its own.
    position: int = 0


class RunStepOut(Schema):
    position: int
    type: str
    label: str
    status: StepStatus
    attempts: int
    summary: Told | None
    link: str | None
    error: Told | None
    started_at: datetime | None
    finished_at: datetime | None


class RunSummary(Schema):
    id: UUID
    workflow_id: UUID
    workflow_name: str
    status: RunStatus
    started_by: PersonOut
    via: Via
    client: ClientRef | None
    # The first thing that was filled in, besides the client. It tells two runs of the same workflow apart.
    about: str | None
    error: Told | None
    created_at: datetime
    finished_at: datetime | None


class RunOut(RunSummary):
    inputs: dict[str, RunInput]
    steps: list[RunStepOut]
    conversation_id: UUID | None
    # For whoever is looking at it.
    can_cancel: bool
    can_retry: bool
