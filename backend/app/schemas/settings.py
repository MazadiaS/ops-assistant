from decimal import Decimal
from typing import Annotated

from pydantic import Field, StringConstraints

from app.schemas.common import Input, Schema

Money = Annotated[Decimal, Field(ge=0, le=1_000_000, decimal_places=2)]


class CompanySettingsOut(Schema):
    company_name: str
    company_about: str
    monthly_budget: float | None
    daily_budget_per_person: float | None
    keep_conversations_days: int | None


class CompanySettingsUpdate(Input):
    """Only what is sent is changed. An empty value (null) removes a limit."""

    company_name: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None
    company_about: Annotated[str, StringConstraints(max_length=1000)] | None = None
    monthly_budget: Money | None = None
    daily_budget_per_person: Money | None = None
    keep_conversations_days: Annotated[int, Field(ge=1, le=3650)] | None = None
