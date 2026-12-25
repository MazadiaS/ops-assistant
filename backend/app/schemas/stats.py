"""How much the assistant is used, how well it works and what it costs."""

import datetime as dt

from app.schemas.common import PersonOut, Schema, Told


class Totals(Schema):
    cost_micros: int
    questions: int
    conversations: int
    people: int
    tool_calls: int
    # Tool calls that ended with an error.
    failed_tool_calls: int
    # Calls to a model or a speech service, and how many of them failed.
    model_calls: int
    failed_model_calls: int
    good_ratings: int
    bad_ratings: int
    # True when some calls had no known price, so the real cost is higher.
    has_unknown_prices: bool


class Latency(Schema):
    """Milliseconds. Empty when nothing was measured."""

    # From the message to the first word of the answer.
    first_text_median: int | None
    first_text_p95: int | None
    # From the message to the end of the answer, with all tools in between.
    answer_median: int | None
    answer_p95: int | None
    # From the end of speech to the first sound of the answer.
    voice_median: int | None
    voice_p95: int | None


class DayUsage(Schema):
    day: dt.date
    chat_cost_micros: int
    voice_cost_micros: int
    other_cost_micros: int
    questions: int


class PersonUsage(Schema):
    user: PersonOut
    questions: int
    cost_micros: int


class ModelUsage(Schema):
    kind: str
    provider: str
    model: str
    calls: int
    failed: int
    input_tokens: int
    cache_read_tokens: int
    output_tokens: int
    audio_ms: int
    characters: int
    cost_micros: int
    priced: bool


class ToolUsage(Schema):
    name: str
    title: Told
    calls: int
    succeeded: int
    failed: int
    # Of those that needed an OK.
    approved: int
    declined: int
    denied: int
    duration_median: int | None


class VersionUsage(Schema):
    version: int
    answers: int
    good_ratings: int
    bad_ratings: int
    cost_micros: int


class BudgetState(Schema):
    monthly_budget: float | None
    spent_this_month_micros: int


class StatsOut(Schema):
    since: dt.date
    until: dt.date
    totals: Totals
    # The same number of days before, for comparison.
    before: Totals
    latency: Latency
    days: list[DayUsage]
    people: list[PersonUsage]
    models: list[ModelUsage]
    tools: list[ToolUsage]
    versions: list[VersionUsage]
    budget: BudgetState
