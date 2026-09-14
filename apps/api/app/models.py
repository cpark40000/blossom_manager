from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from uuid import uuid4

from sqlalchemy import Boolean, Date, DateTime, Enum, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class SystemRole(StrEnum):
    ADMIN = "ADMIN"
    OPERATOR = "OPERATOR"
    MEMBER = "MEMBER"


class MemberStatus(StrEnum):
    ACTIVE = "ACTIVE"
    RESTING = "RESTING"
    INACTIVE = "INACTIVE"
    LEFT = "LEFT"


class Position(StrEnum):
    PRESIDENT = "PRESIDENT"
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


class AttendanceStatus(StrEnum):
    PRESENT = "PRESENT"
    ABSENT = "ABSENT"
    LATE = "LATE"
    EXCUSED = "EXCUSED"
    UNKNOWN = "UNKNOWN"


class AttendanceSource(StrEnum):
    MANUAL = "MANUAL"
    FACE_REVIEW = "FACE_REVIEW"


class DutyType(StrEnum):
    VEST = "VEST"
    WATER = "WATER"


class AwardType(StrEnum):
    SINGLE = "SINGLE"
    CO_WINNER = "CO_WINNER"


class FaceLabelStatus(StrEnum):
    UNLABELED = "UNLABELED"
    LABELED = "LABELED"
    UNKNOWN = "UNKNOWN"
    IGNORE = "IGNORE"


class FaceModelStatus(StrEnum):
    TRAINING = "TRAINING"
    READY = "READY"
    FAILED = "FAILED"


class FaceRecognitionStatus(StrEnum):
    PROCESSING = "PROCESSING"
    READY = "READY"
    FAILED = "FAILED"


class FaceReviewStatus(StrEnum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"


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
    nickname: Mapped[str | None] = mapped_column(String(100), unique=True)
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


class AttendanceRecord(Timestamped, Base):
    __tablename__ = "attendance_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), nullable=False)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)
    status: Mapped[AttendanceStatus] = mapped_column(Enum(AttendanceStatus), nullable=False)
    source: Mapped[AttendanceSource] = mapped_column(Enum(AttendanceSource), default=AttendanceSource.MANUAL)
    source_reference_id: Mapped[str | None] = mapped_column(String(36))
    confirmed_by: Mapped[str | None] = mapped_column(ForeignKey("members.id"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (UniqueConstraint("event_id", "member_id", name="uq_attendance_event_member"),)


class DefaultDutyAssignment(Timestamped, Base):
    __tablename__ = "default_duty_assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    duty_type: Mapped[DutyType] = mapped_column(Enum(DutyType), nullable=False)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)
    assigned_by: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)

    __table_args__ = (UniqueConstraint("duty_type", "member_id", name="uq_default_duty_member"),)


class EventDutyAssignment(Timestamped, Base):
    __tablename__ = "event_duty_assignments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), nullable=False)
    duty_type: Mapped[DutyType] = mapped_column(Enum(DutyType), nullable=False)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)
    assigned_by: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)

    __table_args__ = (UniqueConstraint("event_id", "duty_type", "member_id", name="uq_assignment_event_duty_member"),)


class EventDutyFulfillment(Timestamped, Base):
    __tablename__ = "event_duty_fulfillments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), nullable=False)
    duty_type: Mapped[DutyType] = mapped_column(Enum(DutyType), nullable=False)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)
    recorded_by: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)

    __table_args__ = (UniqueConstraint("event_id", "duty_type", "member_id", name="uq_fulfillment_event_duty_member"),)


class AttendanceAward(Timestamped, Base):
    __tablename__ = "attendance_awards"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    award_month: Mapped[date] = mapped_column(Date, nullable=False)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)
    calculated_score: Mapped[str] = mapped_column(String(10), nullable=False)
    previous_month_score: Mapped[str | None] = mapped_column(String(10))
    award_type: Mapped[AwardType] = mapped_column(Enum(AwardType), nullable=False)
    decision_reason: Mapped[str | None] = mapped_column(Text)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("members.id"))
    policy_snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (UniqueConstraint("award_month", "member_id", name="uq_award_month_member"),)


class EventPhoto(Timestamped, Base):
    __tablename__ = "event_photos"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    event_id: Mapped[str] = mapped_column(ForeignKey("events.id"), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)


class FaceDatasetPhoto(Timestamped, Base):
    __tablename__ = "face_dataset_photos"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    source_filename: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    detection_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    detection_error: Mapped[str | None] = mapped_column(Text)


class FaceAnnotation(Timestamped, Base):
    __tablename__ = "face_annotations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    dataset_photo_id: Mapped[str] = mapped_column(
        ForeignKey("face_dataset_photos.id", ondelete="CASCADE"), nullable=False
    )
    face_index: Mapped[int] = mapped_column(Integer, nullable=False)
    x: Mapped[int] = mapped_column(Integer, nullable=False)
    y: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    member_id: Mapped[str | None] = mapped_column(ForeignKey("members.id", ondelete="SET NULL"))
    label_status: Mapped[FaceLabelStatus] = mapped_column(
        Enum(FaceLabelStatus), default=FaceLabelStatus.UNLABELED, nullable=False
    )

    __table_args__ = (
        UniqueConstraint("dataset_photo_id", "face_index", name="uq_face_annotation_photo_index"),
    )


class FaceModelVersion(Timestamped, Base):
    __tablename__ = "face_model_versions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    algorithm: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[FaceModelStatus] = mapped_column(Enum(FaceModelStatus), nullable=False)
    artifact_filename: Mapped[str | None] = mapped_column(String(500), unique=True)
    member_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    training_face_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    distance_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    metrics_json: Mapped[str] = mapped_column(Text, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_by: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)


class EventPhotoRecognition(Timestamped, Base):
    __tablename__ = "event_photo_recognitions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    event_photo_id: Mapped[str] = mapped_column(
        ForeignKey("event_photos.id", ondelete="CASCADE"), nullable=False
    )
    model_version_id: Mapped[str] = mapped_column(ForeignKey("face_model_versions.id"), nullable=False)
    status: Mapped[FaceRecognitionStatus] = mapped_column(Enum(FaceRecognitionStatus), nullable=False)
    image_width: Mapped[int | None] = mapped_column(Integer)
    image_height: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(ForeignKey("members.id"), nullable=False)

    __table_args__ = (
        UniqueConstraint("event_photo_id", "model_version_id", name="uq_recognition_photo_model"),
    )


class FaceRecognitionCandidate(Timestamped, Base):
    __tablename__ = "face_recognition_candidates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    recognition_id: Mapped[str] = mapped_column(
        ForeignKey("event_photo_recognitions.id", ondelete="CASCADE"), nullable=False
    )
    face_index: Mapped[int] = mapped_column(Integer, nullable=False)
    x: Mapped[int] = mapped_column(Integer, nullable=False)
    y: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    detection_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    predicted_member_id: Mapped[str | None] = mapped_column(ForeignKey("members.id", ondelete="SET NULL"))
    distance: Mapped[float | None] = mapped_column(Float)
    review_status: Mapped[FaceReviewStatus] = mapped_column(
        Enum(FaceReviewStatus), default=FaceReviewStatus.PENDING, nullable=False
    )
    reviewed_member_id: Mapped[str | None] = mapped_column(ForeignKey("members.id", ondelete="SET NULL"))
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("members.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("recognition_id", "face_index", name="uq_recognition_candidate_index"),
    )


class FaceLearningFeedback(Timestamped, Base):
    __tablename__ = "face_learning_feedback"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_string)
    member_id: Mapped[str] = mapped_column(ForeignKey("members.id", ondelete="CASCADE"), nullable=False)
    source_candidate_id: Mapped[str | None] = mapped_column(
        ForeignKey("face_recognition_candidates.id", ondelete="SET NULL"), unique=True
    )
    source_event_photo_id: Mapped[str | None] = mapped_column(
        ForeignKey("event_photos.id", ondelete="SET NULL")
    )
    source_photo_key: Mapped[str] = mapped_column(String(100), nullable=False)
    embedding_json: Mapped[str] = mapped_column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint("source_photo_key", "member_id", name="uq_face_learning_feedback_photo_member"),
    )
