"""The settings that administrators change in the interface."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db import commit
from app.core.errors import InvalidInput
from app.core.language import say
from app.models import CompanySettings
from app.schemas.settings import CompanySettingsUpdate
from app.services import activity_service

_LABELS = {
    "company_name": say("company name"),
    "company_about": say("company description"),
    "monthly_budget": say("monthly budget"),
    "daily_budget_per_person": say("daily budget per person"),
    "keep_conversations_days": say("days that conversations are kept"),
}


async def get_settings_row(db: AsyncSession) -> CompanySettings:
    # The first migration creates the row.
    return (await db.scalars(select(CompanySettings))).one()


async def update_settings(db: AsyncSession, actor: Actor, data: CompanySettingsUpdate) -> CompanySettings:
    settings = (await db.scalars(select(CompanySettings).with_for_update())).one()
    changes = data.model_dump(exclude_unset=True)
    if changes.get("company_name", "") is None:
        raise InvalidInput(say("The company needs a name."))
    if changes.get("company_about", "") is None:
        changes["company_about"] = ""
    changed = {field: value for field, value in changes.items() if getattr(settings, field) != value}
    if not changed:
        return settings
    for field, value in changed.items():
        setattr(settings, field, value)
    settings.updated_by_id = actor.user_id
    told = [say("{setting} {value}", setting=_LABELS[field], value=_shown(value)) for field, value in changed.items()]
    activity_service.audit(db, actor, "settings.updated", say("Changed the settings: {changes}", changes=told))
    activity_service.tell_team(db, None, "settings.changed")
    await commit(db)
    return settings


def _shown(value: object) -> str:
    return say("removed") if value in (None, "") else f'"{str(value)[:80]}"'
