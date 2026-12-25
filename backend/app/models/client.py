from datetime import date
from enum import StrEnum
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, IdMixin, TimestampMixin, enum_column
from app.models.person import Team, User


class ClientStatus(StrEnum):
    ONBOARDING = "onboarding"
    ACTIVE = "active"
    PAUSED = "paused"
    ENDED = "ended"


class Client(IdMixin, TimestampMixin, Base):
    """A company we work for."""

    __tablename__ = "clients"
    __table_args__ = (
        CheckConstraint("monthly_value_cents >= 0", name="monthly_value_positive"),
        CheckConstraint("response_hours > 0", name="response_hours_positive"),
        # Per team: refusing a name that only another team has would reveal who their clients are.
        UniqueConstraint("team_id", "name"),
        Index("ix_clients_name_trgm", "name", postgresql_using="gin", postgresql_ops={"name": "gin_trgm_ops"}),
    )

    name: Mapped[str] = mapped_column(String(160))
    # Other names people use for it. They help the search, and speech recognition.
    aliases: Mapped[list[str]] = mapped_column(default=list)
    team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"), index=True)
    status: Mapped[ClientStatus] = mapped_column(enum_column(ClientStatus, "status"), default=ClientStatus.ACTIVE)
    industry: Mapped[str] = mapped_column(String(80), default="")
    location: Mapped[str] = mapped_column(String(160), default="")
    website: Mapped[str | None] = mapped_column(String(300))
    plan: Mapped[str] = mapped_column(String(80), default="")
    # Agreed time to the first response, in hours.
    response_hours: Mapped[int | None]
    about: Mapped[str] = mapped_column(Text, default="")
    account_manager_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)

    # The contract. Only managers and administrators see these two, in the interface as
    # well as through the assistant; see client_service.contract_of().
    monthly_value_cents: Mapped[int | None] = mapped_column(BigInteger)
    renews_on: Mapped[date | None]

    team: Mapped[Team] = relationship(lazy="raise")
    account_manager: Mapped[User | None] = relationship(lazy="raise")
    contacts: Mapped[list["ClientContact"]] = relationship(
        lazy="raise", order_by="(ClientContact.is_primary.desc(), ClientContact.name)", passive_deletes=True
    )


class ClientContact(IdMixin, TimestampMixin, Base):
    __tablename__ = "client_contacts"

    client_id: Mapped[UUID] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(120), default="")
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(40))
    is_primary: Mapped[bool] = mapped_column(default=False)
