from fastapi import APIRouter

from app.api import (
    activity,
    admin,
    auth,
    chat,
    clients,
    health,
    knowledge,
    live,
    people,
    tasks,
    tools,
    voice,
    workflows,
)

api_router = APIRouter(prefix="/api/v1")
for module in (health, auth, live, chat, voice, tools, clients, tasks, knowledge, workflows, activity, people, admin):
    api_router.include_router(module.router)
api_router.include_router(knowledge.upload_router)
api_router.include_router(knowledge.files_router)
