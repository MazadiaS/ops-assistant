"""Commands for whoever runs the assistant: python -m app.cli --help"""

import argparse
import asyncio
import getpass
import json
import os
import secrets
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import exists, select, update

from app.core.actor import SYSTEM, Role
from app.core.config import get_settings
from app.core.db import commit, dispose_engine, init_engine, system_session
from app.core.errors import AppError, Conflict, InvalidInput
from app.core.logging import configure_logging
from app.core.passwords import require_good_password
from app.core.redis import close_redis, enqueue, init_redis
from app.core.security import hash_password
from app.core.timezones import require_known_timezone
from app.models import DocumentChunk, DocumentStatus, KnowledgeDocument, User
from app.schemas.common import Email, NewPassword, PersonName
from app.services import activity_service
from app.services.directory_service import require_free_name
from app.services.embeddings import get_embedder
from app.services.settings_service import get_settings_row


@asynccontextmanager
async def _services() -> AsyncIterator[None]:
    init_engine()
    await init_redis()
    try:
        yield
    finally:
        await close_redis()
        await dispose_engine()


async def create_admin(args: argparse.Namespace) -> None:
    """The first administrator. Everybody else is invited in the application."""
    email = TypeAdapter(Email).validate_python(args.email)
    name = TypeAdapter(PersonName).validate_python(args.name)
    password = TypeAdapter(NewPassword).validate_python(_ask_for_password())
    async with _services(), system_session("create an administrator") as db:
        await require_known_timezone(db, args.timezone)
        await require_free_name(db, name)
        require_good_password(password, name, email, args.company or "")
        if await db.scalar(select(exists().where(User.email == email))):
            raise Conflict(f"There is an account for {email} already.")
        user = User(
            email=email,
            full_name=name,
            job_title=args.job_title,
            password_hash=await hash_password(password),
            role=Role.ADMIN,
            timezone=args.timezone,
        )
        db.add(user)
        if args.company:
            (await get_settings_row(db)).company_name = args.company
        await db.flush()
        activity_service.audit(
            db,
            SYSTEM,
            "user.created",
            f"Created the administrator {name} on the command line",
            entity=("user", user.id, name),
        )
        await commit(db)
    print(f"{name} can now sign in as an administrator: {get_settings().public_url}/login")


def _ask_for_password() -> str:
    """From the terminal, or from ADMIN_PASSWORD. Never as an argument: those are visible to other users."""
    if password := os.environ.get("ADMIN_PASSWORD"):
        return password
    try:
        password = getpass.getpass("Password (at least 10 characters): ")
        repeated = getpass.getpass("Again: ")
    except EOFError:
        raise InvalidInput("There is no terminal to ask for a password. Set ADMIN_PASSWORD instead.") from None
    if password != repeated:
        raise InvalidInput("The two passwords are different.")
    return password


async def seed_demo(args: argparse.Namespace) -> None:
    """An invented company with people, clients, tasks and documents, for an empty installation."""
    from app.demo.data import COMPANY
    from app.demo.seed import seed

    if get_settings().is_production and not args.even_in_production:
        raise InvalidInput("This is production. Add --even-in-production if you really want demo accounts here.")
    given = get_settings().demo_password
    password = given.get_secret_value() if given else secrets.token_urlsafe(9)
    TypeAdapter(NewPassword).validate_python(password)
    async with _services():
        accounts = await seed(password, history=not args.no_history)
    print(f"{COMPANY} is ready. Everything in it is invented. Sign in with:\n")
    for email, role in accounts:
        print(f"  {email:<30} {role}")
    print("\n  Password for all of them: " + ("DEMO_PASSWORD from .env" if given else password))


async def reindex(args: argparse.Namespace) -> None:
    """After changing the embedding model: read and index the documents again, in the background."""
    async with _services():
        async with system_session("reindex documents") as db:
            outdated = exists().where(
                DocumentChunk.document_id == KnowledgeDocument.id,
                DocumentChunk.embedding_model != get_embedder().name,
            )
            ready = KnowledgeDocument.status == DocumentStatus.READY
            rows = await db.scalars(
                update(KnowledgeDocument)
                .where(ready if args.all else ready & outdated)
                .values(status=DocumentStatus.QUEUED, attempts=0)
                .returning(KnowledgeDocument.id)
            )
            documents = [str(document_id) for document_id in rows]
            await commit(db)
        for document_id in documents:
            await enqueue("process_document", document_id)
    if documents:
        print(f"{len(documents)} documents wait for the worker. Until it is done, they are found by their words only.")
    else:
        print("Every document is up to date.")


async def openapi(args: argparse.Namespace) -> None:
    """The description of the API, from which the frontend's types are generated."""
    from app.main import create_app

    text = json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Manage the operations assistant.")
    commands = parser.add_subparsers(required=True, metavar="command")

    command = commands.add_parser("create-admin", help=create_admin.__doc__)
    command.add_argument("--email", required=True)
    command.add_argument("--name", required=True, help="full name")
    command.add_argument("--job-title", default="")
    command.add_argument("--company", help="name of the company, shown to everybody")
    command.add_argument("--timezone", default="America/New_York")
    command.set_defaults(run=create_admin)

    command = commands.add_parser("seed-demo", help=seed_demo.__doc__)
    command.add_argument("--no-history", action="store_true", help="without invented conversations and costs")
    command.add_argument("--even-in-production", action="store_true")
    command.set_defaults(run=seed_demo)

    command = commands.add_parser("reindex", help=reindex.__doc__)
    command.add_argument("--all", action="store_true", help="also documents that are up to date")
    command.set_defaults(run=reindex)

    command = commands.add_parser("openapi", help=openapi.__doc__)
    command.add_argument("--output", type=Path)
    command.set_defaults(run=openapi)

    args = parser.parse_args()
    configure_logging("WARNING", "console")
    try:
        asyncio.run(args.run(args))
    except AppError as exc:
        sys.exit(f"Error: {exc.message}")
    except ValidationError as exc:
        sys.exit("Error: " + "; ".join(error["msg"] for error in exc.errors(include_input=False)))


if __name__ == "__main__":
    main()
