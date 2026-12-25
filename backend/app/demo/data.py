"""People, clients, tasks and workflows of an invented company. Dates are days from today."""

from dataclasses import dataclass, field
from typing import Any

from app.core.language import Sentence, say

COMPANY = "Fernhollow IT Services (demo)"
ABOUT = (
    "We look after computers, networks and cloud services for small companies in Ohio. "
    "This company is invented: its people, clients and numbers are not real."
)

SERVICE_DESK, FIELD, PROJECTS = "Service Desk", "Field Services", "Projects & Cloud"
TEAMS = {
    SERVICE_DESK: "First contact for all clients, by phone, email and remote access",
    FIELD: "On-site visits, cabling and hardware",
    PROJECTS: "Migrations, servers, cloud and backups",
}


@dataclass(frozen=True)
class Person:
    name: str
    role: str
    title: str
    teams: tuple[str, ...] = ()

    @property
    def email(self) -> str:
        return f"{self.name.split()[0].lower()}@fernhollow.example"


PEOPLE = (
    Person("Morgan Ellery", "admin", "Operations Director"),
    Person("Priya Raman", "manager", "Service Desk Manager", (SERVICE_DESK,)),
    Person("Tobias Lund", "manager", "Projects Lead", (PROJECTS,)),
    Person("Dana Whitfield", "support", "Senior Support Specialist", (SERVICE_DESK,)),
    Person("Marcus Oyelaran", "support", "Support Specialist", (SERVICE_DESK,)),
    Person("Renee Castillo", "support", "Field Technician", (FIELD,)),
    Person("Owen Becker", "support", "Field Technician", (FIELD,)),
    Person("Hana Sato", "support", "Cloud Engineer", (PROJECTS,)),
)


@dataclass(frozen=True)
class DemoClient:
    name: str
    team: str
    industry: str
    location: str
    plan: str
    hours: int
    manager: str
    about: str
    contacts: tuple[tuple[str, str, str], ...]
    aliases: tuple[str, ...] = ()
    status: str = "active"
    monthly: int = 0
    renews_in: int | None = None
    since: int = 400

    @property
    def domain(self) -> str:
        return "".join(letter for letter in self.name.lower() if letter.isalpha())[:18] + ".example"


CLIENTS = (
    DemoClient(
        "Harbor Dental Group",
        SERVICE_DESK,
        "Dental practice",
        "Dayton, OH",
        "Managed Plus",
        4,
        "Priya Raman",
        "Three dentists, 21 employees, two floors. The treatment rooms need the local server for X-ray images.",
        (("Carla Nunes", "Office Manager", "0142"), ("Dr. Lena Fischer", "Owner", "0143")),
        ("Harbor Dental",),
        monthly=2_850,
        renews_in=74,
        since=760,
    ),
    DemoClient(
        "Lindqvist & Marsh Law",
        SERVICE_DESK,
        "Law firm",
        "Columbus, OH",
        "Managed Plus",
        4,
        "Priya Raman",
        "Eleven lawyers and their assistants. Strict about confidentiality: never open documents without asking.",
        (("Theo Marsh", "Partner", "0121"), ("Ines Kowalski", "Office Manager", "0122")),
        ("Lindqvist and Marsh", "L&M Law"),
        monthly=3_400,
        renews_in=201,
        since=540,
    ),
    DemoClient(
        "Bluepeak Logistics",
        FIELD,
        "Logistics",
        "Grove City, OH",
        "Managed Core",
        8,
        "Tobias Lund",
        "Warehouse with 60 handheld scanners in two shifts. Wi-Fi is what matters most.",
        (("Sam Delgado", "Warehouse Manager", "0165"), ("Joyce Abara", "Finance", "0166")),
        ("Bluepeak",),
        monthly=4_150,
        renews_in=118,
        since=920,
    ),
    DemoClient(
        "Cedar Row Realty",
        SERVICE_DESK,
        "Real estate",
        "Westerville, OH",
        "Managed Core",
        8,
        "Priya Raman",
        "Fourteen agents who are mostly on the road. Laptops and phones, hardly anything in the office.",
        (("Nadia Brooks", "Operations", "0177"),),
        ("Cedar Row",),
        monthly=1_300,
        renews_in=39,
        since=310,
    ),
    DemoClient(
        "Orchard Street Pediatrics",
        SERVICE_DESK,
        "Medical practice",
        "Columbus, OH",
        "Managed Plus",
        4,
        "Priya Raman",
        "New client. They move from their previous provider this month.",
        (("Beth Calloway", "Practice Manager", "0188"),),
        ("Orchard Street",),
        "onboarding",
        monthly=1_950,
        renews_in=352,
        since=12,
    ),
    DemoClient(
        "Tidewater Brewing Co.",
        FIELD,
        "Brewery and taproom",
        "Lancaster, OH",
        "Break-fix",
        24,
        "Tobias Lund",
        "Pays by the hour. Point-of-sale terminals in the taproom, busy from Thursday to Sunday.",
        (("Gus Hollis", "Owner", "0154"),),
        ("Tidewater",),
        since=205,
    ),
    DemoClient(
        "Summit Ridge Accounting",
        PROJECTS,
        "Accounting",
        "Dublin, OH",
        "Managed Core",
        8,
        "Tobias Lund",
        "Nine accountants. Nothing may change between mid-January and April 15.",
        (("Helen Park", "Managing Partner", "0133"), ("Luis Romero", "IT contact", "0134")),
        ("Summit Ridge",),
        monthly=2_200,
        renews_in=88,
        since=630,
    ),
    DemoClient(
        "Northgate Community Theater",
        FIELD,
        "Theater",
        "Newark, OH",
        "Managed Core",
        8,
        "Tobias Lund",
        "A nonprofit. The house is closed for renovation, so the contract is paused until spring.",
        (("Avery Stone", "House Manager", "0199"),),
        ("Northgate",),
        "paused",
        monthly=640,
        renews_in=160,
        since=480,
    ),
)


@dataclass(frozen=True)
class DemoTask:
    created: int
    client: str | None
    team: str
    title: str
    kind: str = "request"
    priority: str = "normal"
    status: str = "open"
    due: int | None = None
    assignee: str | None = None
    by: str = "Dana Whitfield"
    text: str = ""
    comments: tuple[tuple[str, str], ...] = ()
    closed: int | None = None
    via: str = "app"


_HD, _LM, _BP, _CR = "Harbor Dental Group", "Lindqvist & Marsh Law", "Bluepeak Logistics", "Cedar Row Realty"
_OS, _TB, _SR, _NG = (
    "Orchard Street Pediatrics",
    "Tidewater Brewing Co.",
    "Summit Ridge Accounting",
    "Northgate Community Theater",
)
_PR, _TL, _DW, _MO = "Priya Raman", "Tobias Lund", "Dana Whitfield", "Marcus Oyelaran"
_RC, _OB, _HS = "Renee Castillo", "Owen Becker", "Hana Sato"

TASKS = (
    DemoTask(29, _HD, SERVICE_DESK, "X-ray viewer is slow on the second floor", "incident", "high", "done", -26, _DW,
             _MO, "Images take 20 seconds to open. Only on the second floor.",
             ((_DW, "The switch on the second floor ran at 100 Mbit. Moved the uplink to another port, now 2 seconds."),),
             27),
    DemoTask(28, _LM, SERVICE_DESK, "New laptop for an associate who starts on the 1st", "request", "normal", "done",
             -21, _MO, _DW, "Standard setup, plus the dictation software.", closed=22),
    DemoTask(27, _BP, FIELD, "Scanners lose Wi-Fi in aisle 14", "incident", "high", "done", -24, _RC, _TL,
             "Eight scanners drop out at the far end of the hall.",
             ((_RC, "New shelves block the signal. Moved the access point by two meters and tested with six scanners."),),
             23),
    DemoTask(25, _CR, SERVICE_DESK, "Shared calendar does not sync on phones", "incident", "normal", "done", -20, _MO,
             closed=19),
    DemoTask(24, _SR, PROJECTS, "Restore a deleted folder from March", "request", "high", "done", -23, _HS, _TL,
             "The folder “Clients 2025” was deleted by mistake.", ((_HS, "Restored next to the original."),), 23,
             "chat"),
    DemoTask(22, _TB, FIELD, "Taproom terminal 2 does not print receipts", "incident", "high", "done", -20, _OB, _RC,
             closed=20),
    DemoTask(21, _HD, SERVICE_DESK, "Phishing email reported by the front desk", "incident", "urgent", "done", -21,
             _DW, _DW, "Nobody clicked. Sender pretends to be a parcel service.",
             ((_DW, "Removed from six mailboxes and blocked the domain."),), 21, "voice"),
    DemoTask(20, _LM, SERVICE_DESK, "Review who has access to the client folders", "follow_up", "normal", "done", -10,
             _PR, _PR, closed=11),
    DemoTask(18, _BP, FIELD, "Replace the battery of the power backup in rack 1", "request", "normal", "done", -9, _RC,
             _RC, closed=8),
    DemoTask(17, _NG, FIELD, "Switch off the equipment for the renovation", "request", "low", "done", -12, _OB, _TL,
             closed=12),
    DemoTask(16, _SR, PROJECTS, "Turn on multi-factor sign-in for the last two partners", "request", "high", "done",
             -10, _HS, _HS, closed=9, via="chat"),
    DemoTask(14, _CR, SERVICE_DESK, "Laptop of an agent stolen from a car", "incident", "urgent", "done", -14, _DW,
             _MO, "The disk is encrypted. Lock the device and change the passwords.",
             ((_DW, "Device wiped remotely, all sessions ended, passwords changed."),), 14),
    DemoTask(12, _OS, SERVICE_DESK, "Kick-off call with Orchard Street Pediatrics", "internal", "normal", "done", -9,
             _PR, _PR, closed=9),
    DemoTask(12, _OS, FIELD, "Site visit and network inventory for Orchard Street Pediatrics", "internal", "normal",
             "in_progress", 2, _RC, _PR, "Pictures of the rack and of the labels, please.",
             ((_RC, "Visit is agreed for the day after tomorrow, 7:30, before they open."),)),
    DemoTask(12, _OS, PROJECTS, "Set up monitoring and backup for Orchard Street Pediatrics", "internal", "high",
             "open", 5, _HS, _PR, "Restore one file as a test."),
    DemoTask(11, _OS, SERVICE_DESK, "Get the credentials from the previous provider", "follow_up", "high", "waiting",
             -2, _MO, _PR, "They answer slowly. Call instead of writing.",
             ((_MO, "Called twice. They promise the list by the end of the week."),)),
    DemoTask(10, _HD, SERVICE_DESK, "Move the scan folder to the new server", "request", "normal", "waiting", -1, _DW,
             _DW, "Only possible on a Friday afternoon, when the practice is closed.",
             ((_DW, "Waiting for Carla to confirm the date."),)),
    DemoTask(9, _BP, FIELD, "Twelve new handheld scanners for the night shift", "request", "normal", "in_progress", 6,
             _OB, _TL, "The devices arrive on Tuesday."),
    DemoTask(8, _LM, SERVICE_DESK, "Dictation software crashes when saving", "incident", "high", "in_progress", -1, _DW,
             _MO, "Two lawyers are affected since the update.",
             ((_DW, "The manufacturer confirms the problem and will send a corrected version."),)),
    DemoTask(8, _SR, PROJECTS, "Plan the file server migration before the tax season", "follow_up", "high", "open", 9,
             _TL, _TL, "Has to be finished before mid-January, or it waits until April."),
    DemoTask(7, _CR, SERVICE_DESK, "Two unused licenses can be cancelled", "follow_up", "low", "open", 20, None, _MO),
    DemoTask(6, _HD, SERVICE_DESK, "Front desk printer “Desk 1” is offline", "incident", "high", "in_progress", 0, _MO,
             _MO, "Desk 2 works, so patients can still be checked in.",
             ((_MO, "The address had changed again. Set a reservation and watching it until tomorrow."),), None, "voice"),
    DemoTask(5, _TB, FIELD, "Quote for new cabling in the taproom", "request", "normal", "open", 4, _OB, _RC),
    DemoTask(5, None, SERVICE_DESK, "Update the on-call plan for January", "internal", "normal", "open", 3, _PR, _PR),
    DemoTask(4, _LM, SERVICE_DESK, "VPN disconnects for a partner at home", "incident", "normal", "open", 1, _MO, _DW,
             "Happens every ten minutes on Wi-Fi. A cable has not been tried yet.", via="chat"),
    DemoTask(4, _SR, PROJECTS, "Backup of server SRA-02 failed two nights in a row", "incident", "high", "open", -1,
             _HS, _HS, "The disk of the backup server is 96 percent full."),
    DemoTask(3, _BP, FIELD, "Label printer at dock 3 prints blank labels", "incident", "normal", "open", 1, None, _TL),
    DemoTask(3, _HD, SERVICE_DESK, "New employee starts on Monday: account and email", "request", "normal", "open", 2,
             _DW, _DW, "Name and start date are in the email of Carla Nunes."),
    DemoTask(2, _CR, SERVICE_DESK, "Agent cannot open contracts on the tablet", "incident", "normal", "open", 2, _MO,
             _MO),
    DemoTask(1, _LM, SERVICE_DESK, "Suspicious sign-in from abroad for one account", "incident", "urgent",
             "in_progress", 0, _DW, _DW, "The account is locked and all sessions are ended. Forwarding rules checked.",
             ((_PR, "Please call Theo Marsh before noon, they want to know what happened."),)),
    DemoTask(1, _BP, FIELD, "Wi-Fi survey for the new hall", "request", "normal", "open", 13, _RC, _TL),
    DemoTask(0, _TB, FIELD, "Taproom Wi-Fi password should be changed", "request", "low", "open", 7, None, _OB),
)  # fmt: skip

# Days ago, client, author, what happened.
NOTES = (
    (26, _BP, _TL, "Spoke with Sam Delgado about the new hall. They plan to open it in February and want Wi-Fi there."),
    (19, _LM, _PR, "Quarterly review with Ines Kowalski. Happy with the response times, unhappy with the dictation "
     "software."),
    (13, _HD, _DW, "Carla Nunes called: a new hygienist starts next month and needs an account and a laptop."),
    (9, _OS, _PR, "Kick-off call with Beth Calloway. The previous provider ends at the end of the month. They worry "
     "most about the vaccine fridge alarm, which goes over our network."),
    (6, _SR, _TL, "Helen Park agrees to the migration if it is done before mid-January."),
    (3, _TB, _RC, "Gus Hollis thinks about changing from break-fix to Managed Core. Send a comparison after the "
     "holidays."),
    (2, _HD, _MO, "Carla Nunes says that Desk 1 went offline again right after lunch."),
)  # fmt: skip

# Workflow, who starts it, how, and what they enter. A number of days becomes a date.
RUNS: tuple[tuple[str, str, str, dict[str, str | int]], ...] = (
    ("Employee leaves a client", _DW, "chat",
     {"client": _CR, "employee": "Paul Whitaker", "last_day": 6, "equipment": "yes"}),
    ("Employee leaves a client", _MO, "app",
     {"client": _LM, "employee": "Greta Holm", "last_day": 9, "equipment": "no"}),
)  # fmt: skip

DOCUMENTS: tuple[tuple[str, str, str, dict[str, str]], ...] = (
    ("locked-accounts.md", "Locked and expired accounts", "runbook", {}),
    ("printer-offline.md", "Printers that show as offline", "runbook", {}),
    ("vpn-problems.md", "VPN connection problems", "runbook", {}),
    ("priorities.md", "Priorities and response times", "policy", {}),
    ("on-call.md", "After hours and on call", "policy", {}),
    ("client-onboarding.md", "Taking on a new client", "guide", {}),
    ("employee-leaves.md", "When an employee leaves a client", "guide", {}),
    ("phishing.md", "Suspicious emails and phishing reports", "runbook", {}),
    ("backups.md", "Backups and restores", "guide", {}),
    ("laptop-setup.md", "Standard laptop setup", "guide", {}),
    ("harbor-dental-site.md", "Harbor Dental: notes about the site", "client_notes", {"client": _HD}),
    ("contract-renewals.md", "Contract renewals and price changes", "policy", {"min_role": "manager"}),
)


def workflows(team_ids: dict[str, Any]) -> list[dict[str, Any]]:
    client = {"key": "client", "label": "Client", "type": "client"}
    return [
        {
            "name": "New client onboarding",
            "description": "Creates the tasks for the first two weeks with a new client and tells everybody involved.",
            "min_role": "manager",
            "inputs": [
                client,
                {"key": "start", "label": "First day", "type": "date"},
                {"key": "lead", "label": "Who leads the onboarding", "type": "person"},
            ],
            "steps": [
                {
                    "type": "create_task",
                    "name": "Kick-off call",
                    "title": "Kick-off call with {{inputs.client.name}}",
                    "description": "Contacts, opening hours, systems, and what hurts most. First day: {{inputs.start}}.",
                    "client_input": "client",
                    "assignee": "lead",
                    "due_in_days": 3,
                },
                {
                    "type": "create_task",
                    "name": "Site visit",
                    "title": "Site visit and network inventory for {{inputs.client.name}}",
                    "client_input": "client",
                    "team_id": team_ids[FIELD],
                    "due_in_days": 7,
                },
                {
                    "type": "create_task",
                    "name": "Monitoring and backup",
                    "title": "Set up monitoring and backup for {{inputs.client.name}}",
                    "description": "Restore one file as a test.",
                    "client_input": "client",
                    "team_id": team_ids[PROJECTS],
                    "priority": "high",
                    "due_in_days": 10,
                },
                {
                    "type": "notify",
                    "name": "Tell the lead",
                    "to": "lead",
                    "title": "You lead the onboarding of {{inputs.client.name}}",
                    "message": "The first task is #{{steps.1.number}}. First day: {{inputs.start}}.",
                },
                {
                    "type": "add_note",
                    "name": "Note for the client",
                    "client_input": "client",
                    "note": "Onboarding started by {{run.started_by}}. Lead: {{inputs.lead.name}}.",
                },
            ],
        },
        {
            "name": "Employee leaves a client",
            "description": "Closes the accounts of somebody who leaves, and gets the equipment back.",
            "inputs": [
                client,
                {"key": "employee", "label": "Who leaves", "help": "Full name"},
                {"key": "last_day", "label": "Last day", "type": "date"},
                {
                    "key": "equipment",
                    "label": "Is there equipment to collect?",
                    "type": "choice",
                    "options": ["yes", "no"],
                },
            ],
            "steps": [
                {
                    "type": "create_task",
                    "name": "Disable the accounts",
                    "title": "Disable the accounts of {{inputs.employee}}",
                    "description": "On {{inputs.last_day}}. See “When an employee leaves a client”.",
                    "client_input": "client",
                    "kind": "request",
                    "priority": "high",
                    "due_in_days": 1,
                },
                {
                    "type": "create_task",
                    "name": "Collect the equipment",
                    "title": "Collect the equipment of {{inputs.employee}}",
                    "client_input": "client",
                    "team_id": team_ids[FIELD],
                    "due_in_days": 7,
                    "only_if": {"input": "equipment", "equals": "yes"},
                },
                {
                    "type": "notify",
                    "name": "Tell the account manager",
                    "to": "account_manager",
                    "client_input": "client",
                    "title": "{{inputs.employee}} leaves {{inputs.client.name}}",
                    "message": "Last day: {{inputs.last_day}}. Ticket #{{steps.1.number}}.",
                },
            ],
        },
        {
            "name": "Major incident",
            "description": "For an outage at a client: an urgent task, and everybody who has to know learns about it.",
            "inputs": [client, {"key": "what", "label": "What happened", "type": "long_text"}],
            "steps": [
                {
                    "type": "create_task",
                    "name": "Urgent task",
                    "title": "Major incident at {{inputs.client.name}}",
                    "description": "{{inputs.what}}",
                    "client_input": "client",
                    "assignee": "starter",
                    "kind": "incident",
                    "priority": "urgent",
                    "due_in_days": 0,
                },
                {
                    "type": "notify",
                    "name": "Tell the account manager",
                    "to": "account_manager",
                    "client_input": "client",
                    "title": "Major incident at {{inputs.client.name}}",
                    "message": "{{inputs.what}} Ticket #{{steps.1.number}}.",
                },
                {
                    "type": "notify",
                    "name": "Tell the service desk",
                    "to": "team",
                    "team_id": team_ids[SERVICE_DESK],
                    "title": "Major incident at {{inputs.client.name}}",
                    "message": "Expect calls. Ticket #{{steps.1.number}}.",
                },
                {
                    "type": "add_note",
                    "name": "Note for the client",
                    "client_input": "client",
                    "note": "Major incident reported by {{run.started_by}}: {{inputs.what}}",
                },
            ],
        },
    ]


@dataclass(frozen=True)
class Exchange:
    """A question and an answer for the invented history of the assistant."""

    question: str
    tool: str
    label: str
    input: dict[str, Any]
    summary: str | None
    answer: str
    # What a person decided, for tools that ask first.
    decision: str = ""
    roles: tuple[str, ...] = ("support", "manager", "admin")
    links: tuple[dict[str, str], ...] = field(default=())


def _tasks(count: int) -> Sentence:
    return say("{count} task | {count} tasks", count=count)


def _search(words: str) -> Sentence:
    return say("Search the knowledge base: {filters}", filters=[say("“{words}”", words=words)])


def _passages(count: int) -> Sentence:
    return say("Found passages in {count} document | Found passages in {count} documents", count=count)


_WEEK = say("{count} day | {count} days", count=7)
# In the words of the tools, so that everybody can read them in their own language.
EXCHANGES = (
    Exchange("What is overdue in my team?", "search_tasks", say("Search tasks: {filters}", filters=[say("overdue")]),
             {"due": "overdue"}, _tasks(4),
             "Four tasks are overdue. The most pressing one is the failed backup at Summit Ridge Accounting."),
    Exchange("How do we unlock an account when we don't know the caller?", "search_knowledge_base",
             _search("unlock account unknown caller"), {"query": "unlock account unknown caller"}, _passages(3),
             "Call back on the number we have on file, not on one from the call. For another person's account you need "
             "the OK of a listed contact in writing. This is from “Locked and expired accounts”."),
    Exchange("Catch me up on Harbor Dental before my call", "summarize_recent_activity",
             say("Review the last {days}: {what}", days=_WEEK, what="Harbor Dental Group"),
             {"client": "Harbor Dental", "days": 7},
             say("{entries} in {days}", entries=say("{count} entry | {count} entries", count=9), days=_WEEK),
             "The printer at desk 1 went offline again and is being watched. A new employee starts on Monday, and the "
             "move of the scan folder waits for a date from Carla Nunes."),
    Exchange("Create a ticket for Bluepeak: scanner 7 has a broken trigger", "create_task",
             say("Create the task “{title}” for {client}", title="Scanner 7 has a broken trigger",
                 client="Bluepeak Logistics"),
             {"title": "Scanner 7 has a broken trigger", "client": "Bluepeak"}, say("Created"),
             "Done, the task is with Field Services.", "approved"),
    Exchange("What is the response time for a high ticket on Managed Core?", "search_knowledge_base",
             _search("response time high Managed Core"), {"query": "response time high Managed Core"}, _passages(2),
             "Eight hours. For Managed Plus it is four. Source: “Priorities and response times”."),
    Exchange("Who is the main contact at Lindqvist & Marsh?", "get_client_info",
             say("Look up {client}", client="Lindqvist & Marsh Law"),
             {"client": "Lindqvist & Marsh"}, "Lindqvist & Marsh Law",
             "Theo Marsh, Partner. For day-to-day questions there is Ines Kowalski, the Office Manager."),
    Exchange("Cancel the cabling quote for Tidewater", "update_task", "Cancel the cabling quote", {"status": "cancelled"},
             None, "All right, the quote stays open.", "declined"),
    Exchange("Which of my tasks are due this week?", "search_tasks",
             say("Search tasks: {filters}", filters=[say("of the person asking"), say("due within a week")]),
             {"assignee": "me", "due": "week"}, _tasks(3),
             "Three: the VPN problem at Lindqvist & Marsh, the tablet at Cedar Row and the credentials for Orchard "
             "Street."),
    Exchange("Someone at Cedar Row clicked a link in a strange email. What now?", "search_knowledge_base",
             _search("clicked phishing link"), {"query": "clicked phishing link"}, _passages(4),
             "Treat it as urgent. Reset the password and end all sessions, check the sign-ins of the last 14 days and "
             "look for forwarding rules. Then tell a manager. Source: “Suspicious emails and phishing reports”."),
    Exchange("Note for Tidewater: Gus wants a comparison of the plans after the holidays", "log_activity",
             say("Write a note about {client}", client="Tidewater Brewing Co."), {"client": "Tidewater"},
             say("Noted for {name}", name="Tidewater Brewing Co."), "Noted.", "approved"),
    Exchange("Who in Projects has the fewest unfinished tasks?", "look_up_colleagues",
             say("Look up colleagues: {filters}", filters=["Projects & Cloud"]),
             {"team": "Projects & Cloud"}, say("{count} colleague | {count} colleagues", count=2),
             "Tobias Lund has one, Hana Sato has two.", roles=("manager", "admin")),
    Exchange("Which contracts renew in the next 60 days?", "search_clients",
             say("Search clients"), {"query": ""}, say("{count} client | {count} clients", count=8),
             "Only Cedar Row Realty, in about five weeks.", roles=("manager", "admin")),
)  # fmt: skip
