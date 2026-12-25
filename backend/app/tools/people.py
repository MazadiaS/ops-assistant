from typing import Annotated

from pydantic import Field

from app.core.language import say
from app.services import directory_service, task_service
from app.services.auth_service import ROLE_LABELS
from app.tools.base import Outcome, Plan, Tool, ToolArgs, ToolContext, given, quoted


class LookUpColleaguesArgs(ToolArgs):
    name: Annotated[str, Field(max_length=120)] = Field(
        default="", description="Name or job title, or a part of it. Leave it out to list everybody."
    )
    team: Annotated[str, Field(max_length=80)] | None = Field(default=None, description="Only this team.")


class LookUpColleagues(Tool[LookUpColleaguesArgs]):
    name = "look_up_colleagues"
    title = say("Look up colleagues")
    about = say("Says who does what, how to reach them and how many unfinished tasks they have.")
    description = (
        "Colleagues with job title, teams, email and how many unfinished tasks they have. Use it to find out who is "
        "responsible for something, or who has time for a task."
    )
    args = LookUpColleaguesArgs

    async def plan(self, context: ToolContext, args: LookUpColleaguesArgs) -> Plan:
        filters = given(quoted(args.name) if args.name else None, args.team)
        return Plan(say("Look up colleagues: {filters}", filters=filters) if filters else say("Look up colleagues"))

    async def run(self, context: ToolContext, args: LookUpColleaguesArgs) -> Outcome:
        db, actor = context.db, context.actor
        team = await directory_service.resolve_team(db, args.team) if args.team else None
        people = await directory_service.list_colleagues(
            db, search=args.name.strip(), team_id=team.id if team else None, limit=50
        )
        if not people and args.name:
            people = await directory_service.find_people(db, actor, args.name)
        workload = await task_service.count_open_by_person(db, actor)
        data = {
            "colleagues": [
                {
                    "name": person.full_name,
                    "job_title": person.job_title,
                    "role": ROLE_LABELS[person.role],
                    "teams": [team.name for team in person.teams] if not person.all_teams else "all teams",
                    "email": person.email,
                    "unfinished_tasks": workload.get(person.id, 0),
                }
                for person in people
            ]
        }
        return Outcome(data, say("{count} colleague | {count} colleagues", count=len(people)))
