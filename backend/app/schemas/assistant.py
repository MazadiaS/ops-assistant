"""The configuration of the assistant."""

from datetime import datetime
from typing import Annotated

from pydantic import Field, StringConstraints, field_validator

from app.core.basis import Basis
from app.core.config import Effort
from app.models.assistant import ConfigStatus
from app.schemas.common import Input, PersonOut, Schema, Told

ModelName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$")]
Suggestion = Annotated[str, StringConstraints(min_length=3, max_length=120)]
ToolDescription = Annotated[str, StringConstraints(max_length=2_000)]


class ConfigFields(Schema):
    system_prompt: str
    # Added for people who speak instead of type.
    voice_prompt: str
    # Empty: the default model of the connected provider.
    model: str | None
    effort: Effort
    voice_model: str | None
    voice_effort: Effort
    max_steps: int
    max_output_tokens: int
    # Instead of the built-in description, by tool.
    tool_descriptions: dict[str, str]
    suggestions: list[Told]


class ConfigSummary(Schema):
    version: int
    status: ConfigStatus
    note: Told
    created_by: PersonOut | None
    published_by: PersonOut | None
    # Empty for the built-in version.
    created_at: datetime | None
    updated_at: datetime | None
    published_at: datetime | None


class ConfigOut(ConfigFields, ConfigSummary):
    basis: str


class DraftBasis(Input):
    """Which state of the draft it is about."""

    basis: Basis


class ConfigInput(DraftBasis):
    """The basis is that of the draft, or of the version in use if there is no draft yet."""

    system_prompt: Annotated[str, StringConstraints(min_length=20, max_length=30_000)]
    voice_prompt: Annotated[str, StringConstraints(max_length=8_000)] = ""
    model: ModelName | None = None
    effort: Effort = "medium"
    voice_model: ModelName | None = None
    voice_effort: Effort = "low"
    max_steps: Annotated[int, Field(ge=1, le=30)] = 12
    max_output_tokens: Annotated[int, Field(ge=1_000, le=64_000)] = 16_000
    tool_descriptions: dict[str, ToolDescription] = {}
    suggestions: Annotated[list[Suggestion], Field(max_length=8)] = []
    note: Annotated[str, StringConstraints(max_length=300)] = ""

    @field_validator("model", "voice_model", mode="before")
    @classmethod
    def _empty_is_none(cls, value: object) -> object:
        return None if value == "" else value


class ModelOption(Schema):
    name: str
    # US dollars per million tokens. Empty when the price is not known.
    input_price: float | None
    output_price: float | None


class ConnectionOut(Schema):
    """What the assistant is connected to. Set in the environment, not here."""

    provider: str | None
    default_model: str | None
    models: list[ModelOption]
    stt: str
    tts: str


class TryInput(Input):
    """A test question for a version that does not have to be published."""

    message: Annotated[str, StringConstraints(min_length=1, max_length=4_000)]
    version: Annotated[int, Field(ge=0)]
    # Answer as if the question had been spoken.
    speaking: bool = False
