from datetime import date, datetime, timezone

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models import AttendanceStatus, DutyType, EventStatus, EventType, MemberStatus, Position, SystemRole


class LoginRequest(BaseModel):
    login_id: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    must_change_password: bool


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class SessionResponse(BaseModel):
    member: "MemberResponse"


class MemberCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    nickname: str = Field(min_length=1, max_length=100)
    joined_at: date
    system_role: SystemRole = SystemRole.MEMBER
    login_id: str = Field(min_length=3, max_length=100)
    temporary_password: str = Field(min_length=8, max_length=128)


class MemberUpdate(BaseModel):
    name: str | None = None
    nickname: str | None = None
    status: MemberStatus | None = None
    system_role: SystemRole | None = None
    exclude_from_attendance_rate: bool | None = None
    exclude_from_award: bool | None = None


class MemberResponse(BaseModel):
    id: str
    name: str
    nickname: str
    system_role: SystemRole
    status: MemberStatus
    joined_at: date
    exclude_from_attendance_rate: bool
    exclude_from_award: bool

    model_config = {"from_attributes": True}


class PositionCreate(BaseModel):
    position: Position
    started_at: date
    ended_at: date | None = None

    @model_validator(mode="after")
    def validate_period(self):
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("ended_at must be on or after started_at")
        return self


class PositionUpdate(BaseModel):
    ended_at: date


class PositionResponse(PositionCreate):
    id: str
    member_id: str
    assigned_by: str

    model_config = {"from_attributes": True}


class VenueCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    address: str | None = None
    phone: str | None = None
    parking_info: str | None = None
    memo: str | None = None


class VenueResponse(VenueCreate):
    id: str
    model_config = {"from_attributes": True}


class EventCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    event_type: EventType
    start_at: datetime
    end_at: datetime
    venue_id: str | None = None
    venue_text: str | None = None
    description: str | None = None
    is_official_attendance: bool = False
    lesson_enabled: bool = False

    @field_validator("start_at", "end_at")
    @classmethod
    def normalize_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_time_range(self):
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class EventUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    event_type: EventType | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    venue_id: str | None = None
    venue_text: str | None = None
    description: str | None = None
    is_official_attendance: bool | None = None
    lesson_enabled: bool | None = None
    status: EventStatus | None = None

    @field_validator("start_at", "end_at")
    @classmethod
    def normalize_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class EventResponse(EventCreate):
    id: str
    status: EventStatus
    created_by: str

    model_config = {"from_attributes": True}


class EventPhotoResponse(BaseModel):
    id: str
    event_id: str
    storage_key: str
    uploaded_by: str
    created_at: datetime

    model_config = {"from_attributes": True}


class AttendanceItem(BaseModel):
    member_id: str
    status: AttendanceStatus


class AttendanceBatch(BaseModel):
    records: list[AttendanceItem]
    confirm: bool = True


class DutyMembers(BaseModel):
    member_ids: list[str]


class DutyFulfillmentCreate(BaseModel):
    duty_type: DutyType
    member_id: str


class DutyAssignmentResponse(BaseModel):
    id: str
    duty_type: DutyType
    member_id: str
    assigned_by: str

    model_config = {"from_attributes": True}


class DutyFulfillmentResponse(BaseModel):
    id: str
    duty_type: DutyType
    member_id: str
    recorded_by: str

    model_config = {"from_attributes": True}


class DutyOverview(BaseModel):
    assignments: list[DutyAssignmentResponse]
    fulfillments: list[DutyFulfillmentResponse]


class AwardDecision(BaseModel):
    member_ids: list[str] = Field(min_length=1)
    decision_reason: str | None = Field(default=None, max_length=1000)
