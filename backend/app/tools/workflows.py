from typing import Annotated, Any
from urllib.parse import urlsplit

from pydantic import Field

from app.core.language import Sentence, say
from app.models import Permission
from app.schemas.workflows import RunInput
from app.services import workflow_service
from app.tools.base import Fact, Link, Outcome, Plan, Tool, ToolArgs, ToolContext


class ListInternalWorkflowsArgs(ToolArgs):
    pass


class ListInternalWorkflows(Tool[ListInternalWorkflowsArgs]):
    name = "list_internal_workflows"
    title = say("List workflows")
    about = say("Says which workflows there are, and what they need.")
    description = (
        "The internal workflows this person can start: what each one does and which inputs it needs. Call it before "
        "trigger_internal_workflow, unless you have seen the list already."
    )
    args = ListInternalWorkflowsArgs

    async def plan(self, context: ToolContext, args: ListInternalWorkflowsArgs) -> Plan:
        return Plan(say("List the internal workflows"))

    async def run(self, context: ToolContext, args: ListInternalWorkflowsArgs) -> Outcome:
        found = await workflow_service.list_available(context.db, context.actor)
        workflows = [
            {
                "name": workflow.name,
                "description": workflow.description,
                "inputs": {field.key: _hint(field) for field in workflow_service.inputs_of(workflow)},
                "steps": [step["name"] for step in workflow.steps],
            }
            for workflow in found
        ]
        return Outcome({"workflows": workflows}, say("{count} workflow | {count} workflows", count=len(found)))


def _hint(field: Any) -> str:
    kinds = {
        "client": "name of a client",
        "person": "name of a colleague",
        "date": "date as YYYY-MM-DD",
        "choice": "one of: " + ", ".join(field.options),
        "number": "number",
    }
    parts = [field.label, kinds.get(field.type, "text"), field.help, "" if field.required else "optional"]
    return "; ".join(filter(None, parts))


class TriggerInternalWorkflowArgs(ToolArgs):
    workflow: Annotated[str, Field(min_length=1, max_length=120)] = Field(
        description="Name of the workflow, as list_internal_workflows returned it."
    )
    inputs: dict[str, str | int | float | None] = Field(
        default={}, description="The inputs of the workflow, by their keys. Names for clients and colleagues."
    )


class TriggerInternalWorkflow(Tool[TriggerInternalWorkflowArgs]):
    name = "trigger_internal_workflow"
    title = say("Start a workflow")
    about = say("Starts a workflow with all of its steps. If one of them sends data elsewhere, it always asks first.")
    description = (
        "Starts an internal workflow, for example the onboarding of a client. It creates the tasks, notifies people "
        "and calls other systems as the administrators defined it. If a required input is missing, ask the person "
        "for it. It runs in the background: say that it was started, not that it is finished."
    )
    args = TriggerInternalWorkflowArgs
    writes = True
    default_permission = Permission.ASK

    async def _prepare(self, context: ToolContext, args: TriggerInternalWorkflowArgs) -> workflow_service.Prepared:
        workflow = await workflow_service.find_available(context.db, context.actor, args.workflow)
        return await workflow_service.prepare(context.db, context.actor, workflow, args.inputs)

    async def plan(self, context: ToolContext, args: TriggerInternalWorkflowArgs) -> Plan:
        prepared = await self._prepare(context, args)
        workflow = prepared.workflow
        facts = [Fact(given.label, _shown(given)) for given in prepared.inputs.values() if given.value is not None]
        steps = [_step(number, step) for number, step in enumerate(workflow.steps, 1)]
        facts.append(Fact(say("What will happen"), say("{steps:lines}", steps=steps)))
        hosts = list(dict.fromkeys(_host(step) for step in workflow.steps if step["type"] == "webhook"))
        label = say("Start the workflow “{name}”", name=workflow.name)
        if prepared.client:
            label = say("Start the workflow “{name}” for {client}", name=workflow.name, client=prepared.client.name)
        return Plan(
            label,
            tuple(facts),
            always_ask=say("This workflow sends data to another system: {hosts}.", hosts=hosts) if hosts else None,
            basis=f"{workflow.id} version {workflow.version}",
        )

    async def run(self, context: ToolContext, args: TriggerInternalWorkflowArgs) -> Outcome:
        run = await workflow_service.start(context.db, context.actor, await self._prepare(context, args))
        data = {
            "status": "started, runs in the background",
            "workflow": run.workflow_name,
            "steps": [step.label for step in run.steps],
            "link": workflow_service.run_link(run.id),
        }
        link = Link(run.workflow_name, workflow_service.run_link(run.id))
        return Outcome(data, say("Started “{name}”", name=run.workflow_name), (link,))


def _host(step: dict[str, Any]) -> str:
    return str(urlsplit(step["url"]).hostname)


def _step(number: int, step: dict[str, Any]) -> Sentence:
    if step["type"] != "webhook":
        return say("{number}. {name}", number=number, name=step["name"])
    return say("{number}. {name} (sends data to {host})", number=number, name=step["name"], host=_host(step))


def _shown(given: RunInput) -> str:
    return str(given.value["name"]) if isinstance(given.value, dict) else str(given.value)
