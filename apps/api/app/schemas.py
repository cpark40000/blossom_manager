from datetime import date, datetime, timezone

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models import AttendanceStatus, DutyType, EventStatus, EventType, FaceLabelStatus, FaceModelStatus, FaceRecognitionStatus, FaceReviewStatus, MemberStatus, Position, SystemRole


class LoginRequest(BaseModel):
    login_id: str
    password: str

    @field_validator("login_id")
    @classmethod
    def normalize_login_id(cls, value: str) -> str:
        compact = "".join(character for character in value if character not in " -()")
        return compact if compact.isdigit() else value.strip()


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
    nickname: str | None = Field(default=None, min_length=1, max_length=100)
    system_role: SystemRole = SystemRole.MEMBER
    login_id: str | None = Field(default=None, min_length=10, max_length=11)

    @field_validator("name", "nickname")
    @classmethod
    def trim_member_text(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator("login_id", mode="before")
    @classmethod
    def normalize_phone_login(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        compact = "".join(character for character in value if character not in " -()")
        if not compact.isdigit() or len(compact) not in {10, 11}:
            raise ValueError("login_id must be a 10 or 11 digit phone number")
        return compact


class MemberUpdate(BaseModel):
    name: str | None = None
    nickname: str | None = None
    status: MemberStatus | None = None
    system_role: SystemRole | None = None
    exclude_from_attendance_rate: bool | None = None
    exclude_from_award: bool | None = None

    @field_validator("name", "nickname")
    @classmethod
    def trim_member_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("must not be blank")
        return trimmed


class MemberResponse(BaseModel):
    id: str
    name: str
    nickname: str | None
    system_role: SystemRole
    status: MemberStatus
    joined_at: date
    exclude_from_attendance_rate: bool
    exclude_from_award: bool

    model_config = {"from_attributes": True}


class MemberAccountCreate(BaseModel):
    login_id: str = Field(min_length=10, max_length=11)

    @field_validator("login_id", mode="before")
    @classmethod
    def normalize_phone_login(cls, value: str) -> str:
        compact = "".join(character for character in value if character not in " -()")
        if not compact.isdigit() or len(compact) not in {10, 11}:
            raise ValueError("login_id must be a 10 or 11 digit phone number")
        return compact


class MemberAccountResponse(BaseModel):
    member_id: str
    login_id: str
    status: str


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


class MemberPositionSet(BaseModel):
    position: Position | None = None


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


class FaceAnnotationResponse(BaseModel):
    id: str
    face_index: int
    x: int
    y: int
    width: int
    height: int
    confidence: float
    is_manual: bool
    member_id: str | None
    label_status: FaceLabelStatus

    model_config = {"from_attributes": True}


class FaceDatasetPhotoResponse(BaseModel):
    id: str
    source_filename: str
    width: int
    height: int
    detection_completed_at: datetime | None
    detection_error: str | None
    annotations: list[FaceAnnotationResponse] = Field(default_factory=list)


class FaceLabelSuggestionResponse(BaseModel):
    annotation_id: str
    predicted_member_id: str | None
    distance: float


class FaceLabelSuggestionBatchResponse(BaseModel):
    algorithm: str
    distance_threshold: float
    suggestions: list[FaceLabelSuggestionResponse] = Field(default_factory=list)


class FaceAnnotationUpdate(BaseModel):
    member_id: str | None = None
    label_status: FaceLabelStatus

    @model_validator(mode="after")
    def validate_member_label(self):
        if self.label_status == FaceLabelStatus.LABELED and self.member_id is None:
            raise ValueError("member_id is required for a labeled face")
        if self.label_status != FaceLabelStatus.LABELED and self.member_id is not None:
            raise ValueError("member_id is only allowed for a labeled face")
        return self


class FaceAnnotationCreate(BaseModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(ge=12)
    height: int = Field(ge=12)


class FaceModelResponse(BaseModel):
    id: str
    algorithm: str
    status: FaceModelStatus
    member_count: int
    training_face_count: int
    distance_threshold: float
    metrics_json: str
    error: str | None
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class FaceCandidateResponse(BaseModel):
    id: str
    face_index: int
    x: int
    y: int
    width: int
    height: int
    detection_confidence: float
    is_manual: bool
    predicted_member_id: str | None
    distance: float | None
    review_status: FaceReviewStatus
    reviewed_member_id: str | None

    model_config = {"from_attributes": True}


class PhotoRecognitionResponse(BaseModel):
    id: str
    event_photo_id: str
    model_version_id: str
    status: FaceRecognitionStatus
    image_width: int | None
    image_height: int | None
    error: str | None
    candidates: list[FaceCandidateResponse] = Field(default_factory=list)


class FaceCandidateReview(BaseModel):
    review_status: FaceReviewStatus
    member_id: str | None = None

    @model_validator(mode="after")
    def validate_review(self):
        if self.review_status == FaceReviewStatus.CONFIRMED and self.member_id is None:
            raise ValueError("member_id is required when confirming a face")
        if self.review_status != FaceReviewStatus.CONFIRMED and self.member_id is not None:
            raise ValueError("member_id is only allowed when confirming a face")
        return self


class ManualFaceCandidateCreate(BaseModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    width: int = Field(ge=1)
    height: int = Field(ge=1)
    member_id: str


class FaceCandidateSelection(BaseModel):
    member_ids: list[str]

    @model_validator(mode="after")
    def validate_unique_members(self):
        if len(self.member_ids) != len(set(self.member_ids)):
            raise ValueError("member_ids must be unique")
        return self


class AttendanceItem(BaseModel):
    member_id: str
    status: AttendanceStatus


class AttendanceBatch(BaseModel):
    records: list[AttendanceItem] = Field(min_length=1)
    confirm: bool = True

    @model_validator(mode="after")
    def validate_unique_members(self):
        member_ids = [record.member_id for record in self.records]
        if len(member_ids) != len(set(member_ids)):
            raise ValueError("attendance records must contain unique member IDs")
        return self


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
