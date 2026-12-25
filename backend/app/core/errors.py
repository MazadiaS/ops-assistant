"""Errors that map to HTTP responses, and the one JSON shape they all share."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.language import Sentence, say, told
from app.core.logging import log_context


class AppError(Exception):
    status_code = 400
    code = "bad_request"
    # Whether the same request may well succeed a little later.
    retryable = False

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.code
        self.details = details
        self.headers = headers


class InvalidInput(AppError):
    status_code = 422
    code = "invalid_input"


class Unauthorized(AppError):
    status_code = 401
    code = "unauthorized"


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"


class NotFound(AppError):
    status_code = 404
    code = "not_found"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


class PayloadTooLarge(AppError):
    status_code = 413
    code = "too_large"


class RateLimited(AppError):
    status_code = 429
    code = "rate_limited"
    retryable = True

    def __init__(self, message: str, *, retry_after: int, code: str | None = None) -> None:
        super().__init__(message, code=code, headers={"Retry-After": str(retry_after)})


class ServiceUnavailable(AppError):
    status_code = 503
    code = "unavailable"
    retryable = True


def reason(exc: Exception) -> str:
    """The message as it was given. `str(exc)` would only be its English text."""
    message: str = exc.args[0]
    return message


def unexpected() -> Sentence:
    """The message for errors that nobody planned for. The reference leads to the entry in the log."""
    request_id = (log_context.get() or {}).get("request_id")
    if not request_id:
        return say("Something went wrong on our side. Please try again.")
    return say("Something went wrong on our side. Please try again. Reference: {id}", id=request_id[:8])


def problem_with(error: Any) -> str:
    """What is wrong with an input, in words for people. Pydantic knows them only in English."""
    context = error.get("ctx", {})
    match error["type"]:
        case "value_error" if isinstance(ours := context.get("error"), ValueError) and ours.args:
            return reason(ours)
        case "value_error" if "reason" in context:
            return say("This does not look like an email address.")
        case "missing":
            return say("This is missing.")
        case "string_too_short" if context["min_length"] == 1:
            return say("This cannot be empty.")
        case "string_too_short":
            return say("Please use at least {length} characters.", length=context["min_length"])
        case "string_too_long":
            return say("Please use at most {length:,} characters.", length=context["max_length"])
        case "too_long":
            return say("At most {length} are possible.", length=context["max_length"])
        case "greater_than_equal":
            return say("This has to be at least {limit:,}.", limit=context["ge"])
        case "less_than_equal":
            return say("This can be at most {limit:,}.", limit=context["le"])
        case "extra_forbidden":
            return say("This field is not known.")
        case kind if kind.startswith("date"):
            return say("This is not a date like 2026-01-31.")
        case kind if kind.startswith("url"):
            return say("This does not look like the address of a website.")
        case _:
            # In English, for whoever writes a program, with what would have been possible.
            return Sentence("This is not possible here.", {}, error["msg"])


def error_response(
    status: int, code: str, message: str, details: Any = None, headers: dict[str, str] | None = None
) -> JSONResponse:
    body = {
        "error": {
            "code": code,
            "message": told(message),
            "details": details,
            "request_id": (log_context.get() or {}).get("request_id"),
        }
    }
    return JSONResponse(body, status_code=status, headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return error_response(exc.status_code, exc.code, exc.message, exc.details, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # `input` is left out on purpose: it would echo passwords back.
        details = [
            {
                "field": ".".join(str(part) for part in error["loc"] if part not in ("body", "query", "path")),
                "message": told(problem_with(error)),
            }
            for error in exc.errors()
        ]
        message = details[0]["message"] if len(details) == 1 else say("Some fields need attention.")
        return error_response(422, "invalid_input", message, details)

    @app.exception_handler(HTTPException)
    async def handle_http(_: Request, exc: HTTPException) -> JSONResponse:
        known = {
            404: ("not_found", say("This does not exist.")),
            405: ("method_not_allowed", say("This is not possible here.")),
            413: ("too_large", exc.detail),
        }
        code, message = known.get(exc.status_code, ("http_error", exc.detail))
        return error_response(exc.status_code, code, message, headers=dict(exc.headers or {}))
