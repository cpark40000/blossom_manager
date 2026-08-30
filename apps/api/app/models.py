from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import Boolean, Date, DateTime, Enum, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class SystemRole(StrEnum):
    ADMIN = "ADMIN"
    OPERATOR = "OPERATOR"
    MEMBER = "MEMBER"


class MemberStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    LEFT = "LEFT"


class Position(StrEnum):
    DIRECTOR = "DIRECTOR"
    COACH = "COACH"
    CAPTAIN = "CAPTAIN"
    VICE_CAPTAIN = "VICE_CAPTAIN"
    TREASURER = "TREASURER"


class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"


class EventType(StrEnum):
    TRAINING = "TRAINING"
    LESSON = "LESSON"
    FRIENDLY_MATCH = "FRIENDLY_MATCH"
    TOURNAMENT = "TOURNAMENT"
    ETC = "ETC"


class EventStatus(StrEnum):
    SCHEDULED = "SCHEDULED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


def uuid_string() -> str:
    return str(uuid4())


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Member(Timestamped, Base):
    __tablename__ = "members"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    nickname: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    system_role: Mapped[SystemRole] = mapped_column(Enum(SystemRole), default=SystemRole.MEMBER)
    status: Mapped[MemberStatus] = mapped_column(Enum(MemberStatus), default=MemberStatus.ACTIVE)
    joined_at: Mapped[date] = mapped_column(Date, nullable=False)
    exclude_from_attendance_rate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    exclude_from_award: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Account(Timestamped, Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False, unique=True)
    login_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[AccountStatus] = mapped_column(Enum(AccountStatus), default=AccountStatus.ACTIVE)
    invited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class MemberPosition(Timestamped, Base):
    __tablename__ = "member_positions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)
    position: Mapped[Position] = mapped_column(Enum(Position), nullable=False)
    started_at: Mapped[date] = mapped_column(Date, nullable=False)
    ended_at: Mapped[date | None] = mapped_column(Date)
    assigned_by: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)


class Venue(Timestamped, Base):
    __tablename__ = "venues"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    address: Mapped[str | None] = mapped_column(String(500))
    phone: Mapped[str | None] = mapped_column(String(50))
    parking_info: Mapped[str | None] = mapped_column(Text)
    memo: Mapped[str | None] = mapped_column(Text)


class Event(Timestamped, Base):
    __tablename__ = "events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    event_type: Mapped[EventType] = mapped_column(Enum(EventType), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    venue_id: Mapped[str | None] = mapped_column(ForeignKey("venues.id"))
    venue_text: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    is_official_attendance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    lesson_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    lesson_weight: Mapped[str] = mapped_column(String(10), default="0.5", nullable=False)
    status: Mapped[EventStatus] = mapped_column(Enum(EventStatus), default=EventStatus.SCHEDULED)
    created_by: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)

    __table_args__ = (UniqueConstraint("title", "start_at", name="uq_events_title_start_at"),)
