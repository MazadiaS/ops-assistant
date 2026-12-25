"""The configuration of the assistant: prompt, model and limits, in versions.

Version 0 is built in (app/prompts). Editing makes a draft, which can be tried out before
it is published. A published version never changes, and every answer remembers which one
it came from, so a worse version can be recognized and taken back.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app import prompts
from app.core.actor import Actor
from app.core.basis import basis_of, require_basis
from app.core.db import commit
from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.language import LANGUAGES, Sentence, say
from app.models import AgentConfig, ConfigStatus
from app.schemas.assistant import ConfigFields, ConfigInput, ConfigOut, ConfigSummary
from app.schemas.common import PersonOut
from app.services import activity_service
from app.tools import TOOLS

# One that ends with "…" is the beginning of a sentence: it goes into the message field, to be finished.
# Each with the tool that it needs. Where that is switched off, the suggestion would only lead to a refusal.
SUGGESTIONS: dict[Sentence, str] = {
    say("What is overdue in my team?"): "search_tasks",
    say("Catch me up on …"): "summarize_recent_activity",
    say("How do we unlock an account?"): "search_knowledge_base",
    say("Create a task for …"): "create_task",
}


@dataclass(frozen=True, slots=True)
class Setup:
    """One version, ready to use."""

    version: int = 0
    system_prompt: str = prompts.load("assistant")
    voice_prompt: str = prompts.load("voice")
    model: str | None = None
    effort: str = "medium"
    voice_model: str | None = None
    # People wait in silence. Talking needs a quick answer more than a perfect one.
    voice_effort: str = "low"
    max_steps: int = 12
    max_output_tokens: int = 16_000
    tool_descriptions: dict[str, str] = field(default_factory=dict)
    suggestions: tuple[str, ...] = tuple(SUGGESTIONS)

    def suggestions_for(self, allowed: Collection[str]) -> list[str]:
        """What somebody else has written is always shown: nobody knows which tool it needs."""
        return [text for text in map(_recognized, self.suggestions) if _tool_of(text) in (None, *allowed)]


def _recognized(suggestion: str) -> str:
    """In a stored version they are plain texts. Ours can be said in every language, and have been read in one."""
    forms = ((ours, {ours.in_(language) for language in LANGUAGES}) for ours in SUGGESTIONS)
    return next((ours for ours, said in forms if suggestion in said), suggestion)


def _tool_of(suggestion: str) -> str | None:
    return SUGGESTIONS.get(suggestion) if isinstance(suggestion, Sentence) else None


BUILT_IN = Setup()
_FIELDS = tuple(ConfigFields.model_fields)


def to_setup(config: AgentConfig) -> Setup:
    values: dict[str, Any] = {name: getattr(config, name) for name in _FIELDS}
    values["suggestions"] = tuple(values["suggestions"])
    return Setup(version=config.version, **values)


async def current(db: AsyncSession) -> Setup:
    config = await db.scalar(select(AgentConfig).where(AgentConfig.status == ConfigStatus.PUBLISHED))
    return to_setup(config) if config else BUILT_IN


async def setup_of(db: AsyncSession, version: int) -> Setup:
    if version == 0:
        return BUILT_IN
    config = await db.scalar(select(AgentConfig).where(AgentConfig.version == version))
    if config is None:
        raise NotFound(say("This version does not exist."))
    return to_setup(config)


# --- For administrators ------------------------------------------------------


def _with_people() -> Any:
    return select(AgentConfig).options(joinedload(AgentConfig.created_by), joinedload(AgentConfig.published_by))


def _to_out(config: AgentConfig) -> ConfigOut:
    return ConfigOut(
        basis=basis_of(_state_of(config)),
        version=config.version,
        status=config.status,
        note=config.note,
        created_by=PersonOut.model_validate(config.created_by) if config.created_by else None,
        published_by=PersonOut.model_validate(config.published_by) if config.published_by else None,
        created_at=config.created_at,
        updated_at=config.updated_at,
        published_at=config.published_at,
        **{name: getattr(config, name) for name in _FIELDS if name != "suggestions"},
        suggestions=list(map(_recognized, config.suggestions)),
    )


def _state_of(config: AgentConfig | None) -> dict[str, Any]:
    """What somebody sees who opens this version to change it. Without one, it is the built-in version."""
    if config is None:
        return {name: getattr(BUILT_IN, name) for name in _FIELDS} | {"note": _BUILT_IN_NOTE}
    return {name: getattr(config, name) for name in (*_FIELDS, "note")}


_BUILT_IN_NOTE = say("Built in")


def built_in(is_current: bool) -> ConfigOut:
    values = {name: getattr(BUILT_IN, name) for name in _FIELDS}
    values["suggestions"] = list(values["suggestions"])
    return ConfigOut(
        basis=basis_of(_state_of(None)),
        version=0,
        status=ConfigStatus.PUBLISHED if is_current else ConfigStatus.ARCHIVED,
        note=_BUILT_IN_NOTE,
        created_by=None,
        published_by=None,
        created_at=None,
        updated_at=None,
        published_at=None,
        **values,
    )


async def list_versions(db: AsyncSession) -> list[ConfigSummary]:
    configs: Sequence[AgentConfig] = (await db.scalars(_with_people().order_by(AgentConfig.version.desc()))).all()
    has_current = any(config.status is ConfigStatus.PUBLISHED for config in configs)
    every = [*(_to_out(config) for config in configs), built_in(not has_current)]
    return [ConfigSummary.model_validate(config) for config in every]


async def read_version(db: AsyncSession, version: int) -> ConfigOut:
    if version == 0:
        return built_in((await current(db)).version == 0)
    config = await db.scalar(_with_people().where(AgentConfig.version == version))
    if config is None:
        raise NotFound(say("This version does not exist."))
    return _to_out(config)


async def save_draft(db: AsyncSession, actor: Actor, data: ConfigInput) -> ConfigOut:
    if unknown := sorted(data.tool_descriptions.keys() - TOOLS.keys()):
        raise InvalidInput(say("There is no tool called {names}.", names=unknown))
    values = data.model_dump(exclude={"basis"})
    values["suggestions"] = [str(_recognized(text)) for text in data.suggestions]
    # An empty text, or the same as the built-in one, means: use the built-in one, also when it changes one day.
    values["tool_descriptions"] = {
        name: text for name, text in data.tool_descriptions.items() if text and text != TOOLS[name].description
    }
    draft = await db.scalar(select(AgentConfig).where(AgentConfig.status == ConfigStatus.DRAFT).with_for_update())
    if draft and _state_of(draft) == values:
        # Nothing to do. Perhaps it is the second attempt, after the answer to the first one got lost.
        return await read_version(db, draft.version)
    in_use = select(AgentConfig).where(AgentConfig.status == ConfigStatus.PUBLISHED)
    require_basis(data.basis, _state_of(draft or await db.scalar(in_use)))
    version = (await _write(db, actor, draft, values)).version
    activity_service.audit(
        db, actor, "assistant.draft_saved", say("Edited the draft of version {version}", version=version)
    )
    activity_service.tell_team(db, None, "draft.changed")
    await commit(db)
    return await read_version(db, version)


async def _write(db: AsyncSession, actor: Actor, draft: AgentConfig | None, values: dict[str, Any]) -> AgentConfig:
    if draft is None:
        latest = await db.scalar(select(func.max(AgentConfig.version))) or 0
        draft = AgentConfig(version=latest + 1, status=ConfigStatus.DRAFT, created_by_id=actor.user_id)
        db.add(draft)
    for name, value in values.items():
        setattr(draft, name, value)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Conflict(say("Somebody else has just started a draft."), code="overtaken") from exc
    return draft


async def discard_draft(db: AsyncSession, actor: Actor, basis: str) -> None:
    config = await _lock_draft(db, basis)
    activity_service.audit(
        db, actor, "assistant.draft_discarded", say("Discarded the draft of version {version}", version=config.version)
    )
    activity_service.tell_team(db, None, "draft.changed")
    await db.delete(config)
    await commit(db)


async def publish_draft(db: AsyncSession, actor: Actor, basis: str) -> ConfigOut:
    return await _publish(db, actor, await _lock_draft(db, basis))


async def _publish(db: AsyncSession, actor: Actor, config: AgentConfig) -> ConfigOut:
    before = await db.scalar(select(AgentConfig).where(AgentConfig.status == ConfigStatus.PUBLISHED).with_for_update())
    if before:
        before.status = ConfigStatus.ARCHIVED
        # Only one version may be published at any moment, so the old one has to go first.
        await db.flush()
    config.status = ConfigStatus.PUBLISHED
    config.published_by_id, config.published_at = actor.user_id, datetime.now(UTC)
    await db.flush()
    version = config.version
    summary = say("Published version {version} of the assistant", version=version)
    if config.note:
        summary = say("Published version {version} of the assistant: {note}", version=version, note=config.note)
    activity_service.audit(db, actor, "assistant.published", summary)
    activity_service.tell_team(db, None, "assistant.changed")
    await commit(db)
    return await read_version(db, version)


async def restore(db: AsyncSession, actor: Actor, version: int) -> ConfigOut:
    """An old version comes back as a new one. The history stays as it was."""
    old = await setup_of(db, version)
    if await db.scalar(select(AgentConfig.id).where(AgentConfig.status == ConfigStatus.DRAFT)):
        raise Conflict(say("There is a draft already. Publish or discard it first."), code="draft")
    note = say("Back to version {version}", version=version) if version else say("Back to the built-in version")
    values = {name: getattr(old, name) for name in _FIELDS} | {"note": note}
    values["suggestions"] = [str(text) for text in old.suggestions]
    return await _publish(db, actor, await _write(db, actor, None, values))


async def _lock_draft(db: AsyncSession, basis: str) -> AgentConfig:
    config = await db.scalar(select(AgentConfig).where(AgentConfig.status == ConfigStatus.DRAFT).with_for_update())
    if config is None:
        raise NotFound(say("There is no draft."))
    require_basis(basis, _state_of(config))
    return config
