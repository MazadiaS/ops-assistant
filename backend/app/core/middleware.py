"""Request id, language, access log, response headers, unexpected errors and a limit on request sizes.

Plain ASGI rather than BaseHTTPMiddleware, which buffers streamed responses.
"""

import logging
import re
import time
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.errors import error_response, unexpected
from app.core.language import preferred_language, reader, say
from app.core.logging import log_context

logger = logging.getLogger(__name__)
access_log = logging.getLogger("app.access")

_REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
# Links for invitations, new passwords and downloads carry a token. Whoever reads the log must not get it.
_TOKEN = re.compile(r"(/(?:files|auth/+(?:invitations|password-resets))/+)[^/]+", re.IGNORECASE)
_JSON_LIMIT = 1024 * 1024
# Room for the form fields around the file.
_FORM_OVERHEAD = 64 * 1024
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        received = Headers(scope=scope)
        incoming = received.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID.match(incoming) else uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        token = log_context.set({"request_id": request_id})
        # Before the first error can happen. The pages say in every request which language they are in.
        language = reader.set(preferred_language(received.get("accept-language")))
        started = time.perf_counter()
        status = 0

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in _SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                # API answers are per user; nothing in between may keep them.
                headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            # Here and not in a handler of FastAPI: those run outside, without the request id and these headers.
            logger.exception("Unhandled error")
            if status:
                raise  # In the middle of an answer. All one can do is to break it off.
            await error_response(500, "internal_error", unexpected())(scope, receive, send_with_headers)
        finally:
            path = _TOKEN.sub(r"\1[token]", scope["path"])
            if not path.endswith(("/health/live", "/health/ready")):
                access_log.info(
                    "%s %s %s",
                    scope["method"],
                    path,
                    status,
                    extra={
                        "method": scope["method"],
                        "path": path,
                        "status": status,
                        "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                    },
                )
            log_context.reset(token)
            reader.reset(language)


class RequestLimitsMiddleware:
    """Refuses a request body that is too large before it fills the memory or the disk, and addresses
    with a NUL character in them, which nobody types and Postgres answers with an error."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if "\x00" in scope["path"] or b"%00" in scope["query_string"]:
            refusal = error_response(422, "invalid_input", say("The address contains a character that is not allowed."))
            await refusal(scope, receive, send)
            return

        headers = Headers(scope=scope)
        limit, message = _JSON_LIMIT, say("This request is too large.")
        if headers.get("content-type", "").startswith("multipart/form-data"):
            settings = get_settings()
            limit = settings.max_upload_bytes + _FORM_OVERHEAD
            message = say("Files can be at most {megabytes} MB.", megabytes=settings.max_upload_mb)

        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            await error_response(413, "too_large", message)(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            part = await receive()
            if part["type"] == "http.request":
                received += len(part.get("body", b""))
                if received > limit:
                    raise HTTPException(413, message)
            return part

        async def closing_send(part: Message) -> None:
            # A sender that did not announce the size may never stop, so hang up.
            if part["type"] == "http.response.start" and received > limit:
                MutableHeaders(scope=part)["Connection"] = "close"
            await send(part)

        await self.app(scope, limited_receive, closing_send)
