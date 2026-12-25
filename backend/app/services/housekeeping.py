"""Clearing out what is no longer needed. The worker does it once an hour."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete

from app.core.db import commit, system_session
from app.models import Conversation, Invitation, Notification, RefreshToken
from app.services.settings_service import get_settings_row

logger = logging.getLogger(__name__)

_KEEP_NOTIFICATIONS = timedelta(days=90)


async def run() -> None:
    now = datetime.now(UTC)
    async with system_session("clear out what has expired") as db:
        await db.execute(delete(RefreshToken).where(RefreshToken.expires_at < now - timedelta(days=1)))
        await db.execute(delete(Invitation).where(Invitation.expires_at < now - timedelta(days=30)))
        await db.execute(delete(Notification).where(Notification.created_at < now - _KEEP_NOTIFICATIONS))
        keep_days = (await get_settings_row(db)).keep_conversations_days
        if keep_days:
            # The audit log stays: what the assistant did is recorded there, without what was said.
            too_old = Conversation.last_message_at < now - timedelta(days=keep_days)
            gone = await db.scalars(
                delete(Conversation).where(too_old, Conversation.pinned.is_(False)).returning(Conversation.id)
            )
            if count := len(gone.all()):
                logger.info("old conversations deleted", extra={"count": count})
        await commit(db)
