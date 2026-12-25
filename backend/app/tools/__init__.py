"""Everything the assistant can do. The order is the one the model and the admin area see."""

from typing import Any

from app.tools.activity import LogActivity, SummarizeRecentActivity
from app.tools.base import Tool
from app.tools.clients import GetClientInfo, SearchClients
from app.tools.knowledge import SearchKnowledgeBase
from app.tools.people import LookUpColleagues
from app.tools.tasks import CreateTask, GetTask, SearchTasks, UpdateTask
from app.tools.workflows import ListInternalWorkflows, TriggerInternalWorkflow

TOOLS: dict[str, Tool[Any]] = {
    tool.name: tool
    for tool in (
        GetClientInfo(),
        SearchClients(),
        SearchKnowledgeBase(),
        SearchTasks(),
        GetTask(),
        CreateTask(),
        UpdateTask(),
        SummarizeRecentActivity(),
        LogActivity(),
        LookUpColleagues(),
        ListInternalWorkflows(),
        TriggerInternalWorkflow(),
    )
}
