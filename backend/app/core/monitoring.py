"""Optional error reporting to Sentry."""

from typing import Any

import sentry_sdk

from app import __version__
from app.core.config import get_settings

# The SDK collects all of this unless told otherwise. Clients' data, what
# people ask the assistant and their recordings must never leave through an error report; the
# request id in the logs is enough to find out what happened.
_COLLECT_NOTHING: Any = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "graphql": {"document": False, "variables": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}


def init_sentry(component: str, **overrides: Any) -> None:
    """Does nothing without SENTRY_DSN."""
    settings = get_settings()
    dsn = overrides.pop("dsn", settings.sentry_dsn)
    if not dsn:
        return
    sentry_sdk.init(
        dsn=dsn,
        environment=settings.environment,
        release=f"ops-assistant@{__version__}",
        traces_sample_rate=settings.sentry_traces_sample_rate,
        data_collection=_COLLECT_NOTHING,
        max_request_body_size="never",
        # Log lines carry ids and file names.
        before_breadcrumb=lambda _crumb, _hint: None,
        **overrides,
    )
    sentry_sdk.set_tag("component", component)
