from collections.abc import Generator
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from uuid import uuid4
from zoneinfo import ZoneInfo

import cv2
import jwt
import numpy as np
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.config import club_timezone, cors_origin_regex, cors_origins, face_dataset_path, face_detector_model_path, face_label_backup_path, face_labeling_enabled, face_model_artifact_path, face_recognizer_model_path, max_photo_bytes
from app.face_labeling import DetectedFace, FaceEmbeddingExample, create_sface_recognizer, decode_image, detect_faces, detect_faces_in_image, image_dimensions, list_source_photos, match_detected_face, predict_lbph_faces, predict_sface_faces, resolve_source_photo, sface_embedding, train_sface_model
from app.awards import AwardAttendance, AwardEvent, AwardMember, award_period_bounds, calculate_award_scores, rank_award_candidates
from app.calendar_days import calendar_special_days
from app.models import Account, AccountStatus, AttendanceAward, AttendanceRecord, AttendanceSource, AttendanceStatus, AwardType, DefaultDutyAssignment, DutyType, Event, EventDutyAssignment, EventDutyFulfillment, EventPhoto, EventPhotoRecognition, EventStatus, FaceAnnotation, FaceDatasetPhoto, FaceLabelStatus, FaceLearningFeedback, FaceModelStatus, FaceModelVersion, FaceRecognitionCandidate, FaceRecognitionStatus, FaceReviewStatus, Member, MemberPosition, MemberStatus, Position, SystemRole, Venue
from app.schemas import AttendanceBatch, AwardDecision, DutyFulfillmentCreate, DutyFulfillmentResponse, DutyMembers, DutyOverview, EventCreate, EventPhotoResponse, EventResponse, EventUpdate, FaceAnnotationCreate, FaceAnnotationResponse, FaceAnnotationUpdate, FaceCandidateResponse, FaceCandidateReview, FaceCandidateSelection, FaceDatasetPhotoResponse, FaceLabelSuggestionBatchResponse, FaceLabelSuggestionResponse, FaceModelResponse, LoginRequest, ManualFaceCandidateCreate, MemberAccountCreate, MemberAccountResponse, MemberCreate, MemberPositionSet, MemberResponse, MemberUpdate, PasswordChange, PhotoRecognitionResponse, PositionCreate, PositionResponse, PositionUpdate, SessionResponse, TokenResponse, VenueCreate, VenueResponse
from app.security import create_access_token, hash_password, read_access_token, verify_password
from app.statistics import calculate_attendance_rate
from app.storage import photo_storage

app = FastAPI(title="Blossom Manager API", version="0.1.0")
logger = logging.getLogger(__name__)
CLUB_TIMEZONE = ZoneInfo(club_timezone())
INITIAL_MEMBER_PASSWORD = "1234"
face_model_training_lock = Lock()
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_origin_regex=cors_origin_regex(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
bearer = HTTPBearer(auto_error=False)


def event_local_date(value: datetime) -> date:
    aware = value.replace(tzinfo=value.tzinfo or timezone.utc)
    return aware.astimezone(CLUB_TIMEZONE).date()


def local_midnight_utc(value: date) -> datetime:
    return datetime.combine(value, datetime.min.time(), tzinfo=CLUB_TIMEZONE).astimezone(timezone.utc)


def ensure_event_is_not_future(event: Event) -> None:
    if event_local_date(event.start_at) > datetime.now(CLUB_TIMEZONE).date():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="미래 일정은 출석과 당번 수행자를 입력할 수 없습니다.",
        )


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


def get_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def current_member(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer), session: Session = Depends(get_session)
) -> Member:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="authentication required")
    try:
        member_id = read_access_token(credentials.credentials)
    except jwt.InvalidTokenError as error:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token") from error
    member = session.get(Member, member_id)
    if member is None or member.status not in (MemberStatus.ACTIVE, MemberStatus.RESTING):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="inactive or missing member")
    account = session.scalar(select(Account).where(Account.member_id == member.id))
    if account is None or account.status != AccountStatus.ACTIVE:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="inactive or missing account")
    if account.must_change_password and request.url.path not in {"/auth/change-password", "/auth/me"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="password change required")
    return member


def require_roles(*roles: SystemRole):
    def dependency(member: Member = Depends(current_member)) -> Member:
        if member.system_role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="insufficient permission")
        return member
    return dependency


def ensure_face_labeling_enabled() -> None:
    if not face_labeling_enabled():
        raise HTTPException(status_code=404, detail="face labeling is disabled")


def face_dataset_photo_response(session: Session, photo: FaceDatasetPhoto) -> FaceDatasetPhotoResponse:
    annotations = list(session.scalars(
        select(FaceAnnotation)
        .where(FaceAnnotation.dataset_photo_id == photo.id)
        .order_by(FaceAnnotation.face_index)
    ))
    return FaceDatasetPhotoResponse(
        id=photo.id,
        source_filename=photo.source_filename,
        width=photo.width,
        height=photo.height,
        detection_completed_at=photo.detection_completed_at,
        detection_error=photo.detection_error,
        annotations=[FaceAnnotationResponse.model_validate(item) for item in annotations],
    )


def photo_recognition_response(
    session: Session, recognition: EventPhotoRecognition
) -> PhotoRecognitionResponse:
    candidates = list(session.scalars(
        select(FaceRecognitionCandidate)
        .where(FaceRecognitionCandidate.recognition_id == recognition.id)
        .order_by(FaceRecognitionCandidate.face_index)
    ))
    return PhotoRecognitionResponse(
        id=recognition.id,
        event_photo_id=recognition.event_photo_id,
        model_version_id=recognition.model_version_id,
        status=recognition.status,
        image_width=recognition.image_width,
        image_height=recognition.image_height,
        error=recognition.error,
        candidates=[FaceCandidateResponse.model_validate(item) for item in candidates],
    )


def reconcile_face_review_attendance(session: Session, event_id: str) -> tuple[int, int]:
    """Rebuild unconfirmed face-review attendance from every surviving event photo."""
    supporting_recognition_by_member: dict[str, str] = {}
    rows = session.execute(
        select(
            FaceRecognitionCandidate.reviewed_member_id,
            FaceRecognitionCandidate.recognition_id,
        )
        .join(
            EventPhotoRecognition,
            EventPhotoRecognition.id == FaceRecognitionCandidate.recognition_id,
        )
        .join(EventPhoto, EventPhoto.id == EventPhotoRecognition.event_photo_id)
        .join(Member, Member.id == FaceRecognitionCandidate.reviewed_member_id)
        .where(
            EventPhoto.event_id == event_id,
            EventPhotoRecognition.status == FaceRecognitionStatus.READY,
            FaceRecognitionCandidate.review_status == FaceReviewStatus.CONFIRMED,
            FaceRecognitionCandidate.reviewed_member_id.is_not(None),
            Member.status.in_((MemberStatus.ACTIVE, MemberStatus.RESTING)),
        )
        .order_by(EventPhotoRecognition.created_at, FaceRecognitionCandidate.face_index)
    ).all()
    for member_id, recognition_id in rows:
        supporting_recognition_by_member.setdefault(member_id, recognition_id)

    staged_records = list(session.scalars(select(AttendanceRecord).where(
        AttendanceRecord.event_id == event_id,
        AttendanceRecord.source == AttendanceSource.FACE_REVIEW,
        AttendanceRecord.confirmed_at.is_(None),
    )))
    for record in staged_records:
        if record.member_id not in supporting_recognition_by_member:
            session.delete(record)

    staged = 0
    skipped_confirmed = 0
    for member_id, recognition_id in supporting_recognition_by_member.items():
        record = session.scalar(select(AttendanceRecord).where(
            AttendanceRecord.event_id == event_id,
            AttendanceRecord.member_id == member_id,
        ))
        if record is not None and record.confirmed_at is not None:
            skipped_confirmed += 1
            continue
        if record is not None and record.source != AttendanceSource.FACE_REVIEW:
            continue
        if record is None:
            record = AttendanceRecord(event_id=event_id, member_id=member_id)
            session.add(record)
        record.status = AttendanceStatus.PRESENT
        record.source = AttendanceSource.FACE_REVIEW
        record.source_reference_id = recognition_id
        record.confirmed_by = None
        record.confirmed_at = None
        staged += 1
    return staged, skipped_confirmed


def write_face_label_backup(session: Session) -> None:
    photos = list(session.scalars(select(FaceDatasetPhoto).order_by(FaceDatasetPhoto.source_filename)))
    annotations = list(session.scalars(select(FaceAnnotation).order_by(
        FaceAnnotation.dataset_photo_id, FaceAnnotation.face_index
    )))
    annotations_by_photo: dict[str, list[FaceAnnotation]] = {}
    for annotation in annotations:
        annotations_by_photo.setdefault(annotation.dataset_photo_id, []).append(annotation)
    member_ids = {annotation.member_id for annotation in annotations if annotation.member_id}
    member_names = {
        member.id: member.name
        for member in session.scalars(select(Member).where(Member.id.in_(member_ids)))
    } if member_ids else {}
    payload = {
        "version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "photos": [
            {
                "source_filename": photo.source_filename,
                "width": photo.width,
                "height": photo.height,
                "annotations": [
                    {
                        "face_index": annotation.face_index,
                        "box": [annotation.x, annotation.y, annotation.width, annotation.height],
                        "confidence": annotation.confidence,
                        "is_manual": annotation.is_manual,
                        "label_status": annotation.label_status.value,
                        "member_id": annotation.member_id,
                        "member_name": member_names.get(annotation.member_id),
                    }
                    for annotation in annotations_by_photo.get(photo.id, [])
                ],
            }
            for photo in photos
        ],
    }
    destination = face_label_backup_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(f".{destination.name}.{uuid4()}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(destination)


@app.get("/dashboard")
def dashboard(_: Member = Depends(current_member), session: Session = Depends(get_session)) -> dict[str, object]:
    now = datetime.now(timezone.utc)
    events = list(session.scalars(select(Event).order_by(Event.start_at)))
    active_members = list(session.scalars(select(Member).where(Member.status == MemberStatus.ACTIVE)))
    confirmed_records = list(session.scalars(select(AttendanceRecord).where(AttendanceRecord.confirmed_at.is_not(None))))
    confirmed_by_event: dict[str, set[str]] = {}
    for record in confirmed_records:
        confirmed_by_event.setdefault(record.event_id, set()).add(record.member_id)
    assignments = list(session.scalars(select(EventDutyAssignment)))
    assignment_keys = {(item.event_id, item.duty_type) for item in assignments}
    upcoming = [event for event in events if event.status.value == "SCHEDULED" and event.start_at.replace(tzinfo=event.start_at.tzinfo or timezone.utc) >= now][:5]
    unconfirmed = []
    for event in events:
        if not event.is_official_attendance or event.status.value == "CANCELLED" or event.start_at.replace(tzinfo=event.start_at.tzinfo or timezone.utc) >= now:
            continue
        expected_member_ids = {member.id for member in active_members if member.joined_at <= event_local_date(event.start_at)}
        if not expected_member_ids.issubset(confirmed_by_event.get(event.id, set())):
            unconfirmed.append(event)
    duty_unassigned = sum((event.id, duty) not in assignment_keys for event in upcoming for duty in DutyType)
    photo_count = session.query(EventPhoto).count()
    local_today = datetime.now(CLUB_TIMEZONE).date()
    current_month = local_today.replace(day=1)
    award_winner_count = session.query(AttendanceAward).filter_by(award_month=current_month).count()
    return {
        "attendance_unconfirmed": len(unconfirmed),
        "unconfirmed_events": [
            EventResponse.model_validate(event).model_dump(mode="json")
            for event in reversed(unconfirmed)
        ],
        "duty_unassigned": duty_unassigned,
        "photo_count": photo_count,
        "award_winner_count": award_winner_count,
        "upcoming_events": [EventResponse.model_validate(event).model_dump(mode="json") for event in upcoming],
    }


@app.get("/calendar/special-days")
def special_calendar_days(year: int, _: Member = Depends(current_member)) -> list[dict[str, str]]:
    if not 1948 <= year <= 2100:
        raise HTTPException(status_code=422, detail="year must be between 1948 and 2100")
    return calendar_special_days(year)


@app.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, session: Session = Depends(get_session)) -> TokenResponse:
    account = session.scalar(select(Account).where(Account.login_id == payload.login_id))
    if account is None or account.status != AccountStatus.ACTIVE or not verify_password(payload.password, account.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    member = session.get(Member, account.member_id)
    if member is None or member.status not in (MemberStatus.ACTIVE, MemberStatus.RESTING):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    account.last_login_at = datetime.now(timezone.utc)
    session.commit()
    return TokenResponse(access_token=create_access_token(account.member_id), must_change_password=account.must_change_password)


@app.get("/auth/me", response_model=SessionResponse)
def get_session_member(member: Member = Depends(current_member)) -> SessionResponse:
    return SessionResponse(member=MemberResponse.model_validate(member))


@app.post("/auth/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(payload: PasswordChange, member: Member = Depends(current_member), session: Session = Depends(get_session)) -> None:
    account = session.scalar(select(Account).where(Account.member_id == member.id))
    if account is None or not verify_password(payload.current_password, account.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="current password is incorrect")
    if verify_password(payload.new_password, account.password_hash):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="new password must be different")
    account.password_hash = hash_password(payload.new_password)
    account.must_change_password = False
    session.commit()


@app.get("/members", response_model=list[MemberResponse])
def list_members(_: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[Member]:
    return list(session.scalars(select(Member).order_by(Member.name, Member.nickname)))


@app.get("/members/nickname-availability")
def nickname_availability(
    nickname: str,
    exclude_member_id: str | None = None,
    _: Member = Depends(current_member),
    session: Session = Depends(get_session),
) -> dict[str, bool]:
    normalized = nickname.strip()
    if not normalized:
        raise HTTPException(status_code=422, detail="nickname must not be blank")
    statement = select(Member.id).where(Member.nickname == normalized)
    if exclude_member_id is not None:
        statement = statement.where(Member.id != exclude_member_id)
    return {"available": session.scalar(statement) is None}


@app.post("/members", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
def create_member(payload: MemberCreate, actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> Member:
    if payload.system_role != SystemRole.MEMBER and actor.system_role != SystemRole.ADMIN:
        raise HTTPException(status_code=403, detail="only admins can create privileged accounts")
    member = Member(
        name=payload.name,
        nickname=payload.nickname,
        joined_at=datetime.now(CLUB_TIMEZONE).date(),
        system_role=payload.system_role,
    )
    try:
        session.add(member)
        session.flush()
        if payload.login_id is not None:
            session.add(Account(
                member_id=member.id,
                login_id=payload.login_id,
                password_hash=hash_password(INITIAL_MEMBER_PASSWORD),
                must_change_password=False,
            ))
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="nickname or phone number already exists") from error
    session.refresh(member)
    return member


@app.get("/member-accounts", response_model=list[MemberAccountResponse])
def list_member_accounts(
    _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> list[MemberAccountResponse]:
    return [
        MemberAccountResponse(
            member_id=account.member_id,
            login_id=account.login_id,
            status=account.status.value,
        )
        for account in session.scalars(select(Account).order_by(Account.created_at))
    ]


@app.post(
    "/members/{member_id}/account",
    response_model=MemberAccountResponse,
    status_code=status.HTTP_201_CREATED,
)
def issue_member_account(
    member_id: str,
    payload: MemberAccountCreate,
    _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> MemberAccountResponse:
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")
    if member.status in (MemberStatus.INACTIVE, MemberStatus.LEFT):
        raise HTTPException(status_code=409, detail="비활성 또는 탈퇴 회원에게는 계정을 발급할 수 없습니다.")
    if session.scalar(select(Account.id).where(Account.member_id == member_id)) is not None:
        raise HTTPException(status_code=409, detail="이미 로그인 계정이 발급된 회원입니다.")
    account = Account(
        member_id=member.id,
        login_id=payload.login_id,
        password_hash=hash_password(INITIAL_MEMBER_PASSWORD),
        must_change_password=False,
    )
    session.add(account)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="이미 사용 중인 휴대폰 번호입니다.") from error
    session.refresh(account)
    return MemberAccountResponse(
        member_id=account.member_id,
        login_id=account.login_id,
        status=account.status.value,
    )


@app.post("/members/{member_id}/account/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_member_password(
    member_id: str,
    actor: Member = Depends(require_roles(SystemRole.ADMIN)),
    session: Session = Depends(get_session),
) -> None:
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")
    account = session.scalar(select(Account).where(Account.member_id == member_id))
    if account is None:
        raise HTTPException(status_code=404, detail="로그인 계정이 발급되지 않은 회원입니다.")
    if account.status != AccountStatus.ACTIVE or member.status in (MemberStatus.INACTIVE, MemberStatus.LEFT):
        raise HTTPException(status_code=409, detail="비활성 또는 탈퇴 회원의 비밀번호는 재설정할 수 없습니다.")
    account.password_hash = hash_password(INITIAL_MEMBER_PASSWORD)
    account.must_change_password = False
    session.commit()


@app.get("/positions", response_model=list[PositionResponse])
def list_positions(_: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[MemberPosition]:
    return list(session.scalars(select(MemberPosition).order_by(MemberPosition.started_at.desc())))


@app.post("/members/{member_id}/positions", response_model=PositionResponse, status_code=status.HTTP_201_CREATED)
def assign_position(member_id: str, payload: PositionCreate, actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> MemberPosition:
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")
    if payload.position in (Position.DIRECTOR, Position.COACH):
        raise HTTPException(status_code=409, detail="감독과 코치 직책은 고정되어 변경할 수 없습니다.")
    if member.system_role == SystemRole.ADMIN:
        raise HTTPException(status_code=409, detail="관리자 역할은 고정되어 변경할 수 없습니다.")
    future_or_same = session.scalar(select(MemberPosition).where(
        MemberPosition.position == payload.position,
        MemberPosition.started_at >= payload.started_at,
        or_(MemberPosition.ended_at.is_(None), MemberPosition.ended_at >= payload.started_at),
    ))
    if future_or_same is not None:
        raise HTTPException(status_code=409, detail="position period overlaps an existing assignment")
    prior_assignments = session.scalars(select(MemberPosition).where(
        MemberPosition.position == payload.position,
        MemberPosition.started_at < payload.started_at,
        or_(MemberPosition.ended_at.is_(None), MemberPosition.ended_at >= payload.started_at),
    ))
    for prior in prior_assignments:
        prior.ended_at = payload.started_at - timedelta(days=1)
    assignment = MemberPosition(member_id=member_id, assigned_by=actor.id, **payload.model_dump())
    session.add(assignment)
    if member.system_role == SystemRole.MEMBER:
        member.system_role = SystemRole.OPERATOR
    session.commit()
    session.refresh(assignment)
    return assignment


@app.patch("/positions/{position_id}", response_model=PositionResponse)
def close_position(position_id: str, payload: PositionUpdate, _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> MemberPosition:
    assignment = session.get(MemberPosition, position_id)
    if assignment is None:
        raise HTTPException(status_code=404, detail="position not found")
    if assignment.position in (Position.DIRECTOR, Position.COACH):
        raise HTTPException(status_code=409, detail="감독과 코치 직책은 고정되어 변경할 수 없습니다.")
    if payload.ended_at < assignment.started_at:
        raise HTTPException(status_code=422, detail="ended_at must be on or after started_at")
    assignment.ended_at = payload.ended_at
    session.commit()
    session.refresh(assignment)
    return assignment


@app.put("/members/{member_id}/position")
def set_member_position(
    member_id: str,
    payload: MemberPositionSet,
    actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> dict[str, str | None]:
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")
    if member.system_role == SystemRole.ADMIN:
        raise HTTPException(status_code=409, detail="관리자 역할은 고정되어 변경할 수 없습니다.")
    if payload.position in (Position.DIRECTOR, Position.COACH):
        raise HTTPException(status_code=409, detail="감독과 코치 직책은 고정되어 변경할 수 없습니다.")

    today = datetime.now(CLUB_TIMEZONE).date()
    active_assignments = list(session.scalars(select(MemberPosition).where(
        MemberPosition.started_at <= today,
        or_(MemberPosition.ended_at.is_(None), MemberPosition.ended_at >= today),
    )))
    fixed_member_ids = {
        assignment.member_id for assignment in active_assignments
        if assignment.position in (Position.DIRECTOR, Position.COACH)
    }
    if member.id in fixed_member_ids:
        raise HTTPException(status_code=409, detail="감독과 코치 직책은 고정되어 변경할 수 없습니다.")

    variable_positions = {Position.PRESIDENT, Position.CAPTAIN, Position.VICE_CAPTAIN, Position.TREASURER}
    current = [assignment for assignment in active_assignments if assignment.position in variable_positions]
    current_for_member = next((assignment for assignment in current if assignment.member_id == member.id), None)
    if current_for_member is not None and current_for_member.position == payload.position:
        return {"member_id": member.id, "position": payload.position.value}

    affected_member_ids = {member.id}
    for assignment in current:
        if assignment.member_id == member.id or assignment.position == payload.position:
            affected_member_ids.add(assignment.member_id)
            if assignment.started_at >= today:
                session.delete(assignment)
            else:
                assignment.ended_at = today - timedelta(days=1)

    if payload.position is not None:
        session.add(MemberPosition(
            member_id=member.id,
            position=payload.position,
            started_at=today,
            assigned_by=actor.id,
        ))
    session.flush()
    for affected_id in affected_member_ids:
        affected = session.get(Member, affected_id)
        if affected is None or affected.system_role == SystemRole.ADMIN:
            continue
        has_active_position = session.scalar(select(MemberPosition.id).where(
            MemberPosition.member_id == affected_id,
            MemberPosition.started_at <= today,
            or_(MemberPosition.ended_at.is_(None), MemberPosition.ended_at >= today),
        )) is not None
        affected.system_role = SystemRole.OPERATOR if has_active_position else SystemRole.MEMBER
    session.commit()
    return {"member_id": member.id, "position": payload.position.value if payload.position else None}


@app.patch("/members/{member_id}", response_model=MemberResponse)
def update_member(member_id: str, payload: MemberUpdate, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> Member:
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")
    changed_fields = set(payload.model_dump(exclude_none=True))
    if actor.system_role == SystemRole.MEMBER and actor.id != member_id:
        raise HTTPException(status_code=403, detail="members can only update their own nickname")
    if actor.system_role == SystemRole.MEMBER and changed_fields - {"nickname"}:
        raise HTTPException(status_code=403, detail="members can only update their own nickname")
    if payload.system_role is not None and actor.system_role != SystemRole.ADMIN:
        raise HTTPException(status_code=403, detail="only admins can change system roles")
    if payload.system_role is not None and payload.system_role != member.system_role and (
        member.system_role == SystemRole.ADMIN or payload.system_role == SystemRole.ADMIN
    ):
        raise HTTPException(status_code=409, detail="관리자 역할은 고정되어 변경할 수 없습니다.")
    today = datetime.now(CLUB_TIMEZONE).date()
    fixed_position = session.scalar(select(MemberPosition).where(
        MemberPosition.member_id == member.id,
        MemberPosition.position.in_((Position.DIRECTOR, Position.COACH)),
        MemberPosition.started_at <= today,
        or_(MemberPosition.ended_at.is_(None), MemberPosition.ended_at >= today),
    ))
    if fixed_position is not None and (
        (payload.system_role is not None and payload.system_role != member.system_role)
        or payload.status == MemberStatus.LEFT
    ):
        raise HTTPException(status_code=409, detail="감독과 코치 역할은 고정되어 변경할 수 없습니다.")
    if payload.status is not None and member.system_role == SystemRole.ADMIN and actor.system_role != SystemRole.ADMIN:
        raise HTTPException(status_code=403, detail="관리자 상태는 관리자만 변경할 수 있습니다.")
    if payload.status in (MemberStatus.INACTIVE, MemberStatus.LEFT) and actor.id == member_id:
        raise HTTPException(status_code=422, detail="자신의 계정은 비활성 또는 탈퇴 상태로 변경할 수 없습니다.")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(member, field, value)
    if payload.status == MemberStatus.LEFT:
        variable_positions = (Position.PRESIDENT, Position.CAPTAIN, Position.VICE_CAPTAIN, Position.TREASURER)
        active_positions = list(session.scalars(select(MemberPosition).where(
            MemberPosition.member_id == member.id,
            MemberPosition.position.in_(variable_positions),
            MemberPosition.started_at <= today,
            or_(MemberPosition.ended_at.is_(None), MemberPosition.ended_at >= today),
        )))
        for assignment in active_positions:
            if assignment.started_at >= today:
                session.delete(assignment)
            else:
                assignment.ended_at = today - timedelta(days=1)
        member.system_role = SystemRole.MEMBER
    if payload.status is not None:
        scheduled_events = list(session.scalars(select(Event).where(Event.status == EventStatus.SCHEDULED)))
        upcoming_event_ids = [event.id for event in scheduled_events if event_local_date(event.start_at) >= today]
        if upcoming_event_ids:
            session.query(EventDutyAssignment).filter(
                EventDutyAssignment.event_id.in_(upcoming_event_ids),
                EventDutyAssignment.member_id == member.id,
            ).delete(synchronize_session=False)
            if payload.status == MemberStatus.ACTIVE:
                defaults = list(session.scalars(select(DefaultDutyAssignment).where(
                    DefaultDutyAssignment.member_id == member.id,
                )))
                session.add_all(
                    EventDutyAssignment(
                        event_id=event_id,
                        duty_type=default.duty_type,
                        member_id=member.id,
                        assigned_by=actor.id,
                    )
                    for event_id in upcoming_event_ids
                    for default in defaults
                )
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="nickname already exists") from error
    session.refresh(member)
    return member


@app.delete("/members/{member_id}/permanent", status_code=status.HTTP_204_NO_CONTENT)
def permanently_delete_member(
    member_id: str,
    actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> None:
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")
    if member.status != MemberStatus.LEFT:
        raise HTTPException(status_code=409, detail="탈퇴 처리된 회원만 영구 삭제할 수 있습니다.")
    if member.id == actor.id:
        raise HTTPException(status_code=409, detail="자신의 계정은 영구 삭제할 수 없습니다.")

    photo_keys = list(session.scalars(select(EventPhoto.storage_key).where(EventPhoto.uploaded_by == member.id)))
    uploaded_photo_event_ids = set(session.scalars(select(EventPhoto.event_id).where(
        EventPhoto.uploaded_by == member.id
    )))
    uploaded_photo_ids = list(session.scalars(select(EventPhoto.id).where(EventPhoto.uploaded_by == member.id)))
    recognition_ids = list(session.scalars(select(EventPhotoRecognition.id).where(
        EventPhotoRecognition.event_photo_id.in_(uploaded_photo_ids)
    ))) if uploaded_photo_ids else []
    if recognition_ids:
        session.query(FaceRecognitionCandidate).filter(
            FaceRecognitionCandidate.recognition_id.in_(recognition_ids)
        ).delete(synchronize_session=False)
        session.query(EventPhotoRecognition).filter(
            EventPhotoRecognition.id.in_(recognition_ids)
        ).delete(synchronize_session=False)
    session.query(Event).filter_by(created_by=member.id).update({Event.created_by: actor.id}, synchronize_session=False)
    session.query(AttendanceRecord).filter_by(member_id=member.id).delete(synchronize_session=False)
    session.query(AttendanceRecord).filter_by(confirmed_by=member.id).update(
        {AttendanceRecord.confirmed_by: None}, synchronize_session=False
    )
    session.query(DefaultDutyAssignment).filter_by(member_id=member.id).delete(synchronize_session=False)
    session.query(DefaultDutyAssignment).filter_by(assigned_by=member.id).update(
        {DefaultDutyAssignment.assigned_by: actor.id}, synchronize_session=False
    )
    session.query(EventDutyAssignment).filter_by(member_id=member.id).delete(synchronize_session=False)
    session.query(EventDutyAssignment).filter_by(assigned_by=member.id).update(
        {EventDutyAssignment.assigned_by: actor.id}, synchronize_session=False
    )
    session.query(EventDutyFulfillment).filter_by(member_id=member.id).delete(synchronize_session=False)
    session.query(EventDutyFulfillment).filter_by(recorded_by=member.id).update(
        {EventDutyFulfillment.recorded_by: actor.id}, synchronize_session=False
    )
    session.query(AttendanceAward).filter_by(member_id=member.id).delete(synchronize_session=False)
    session.query(AttendanceAward).filter_by(decided_by=member.id).update(
        {AttendanceAward.decided_by: None}, synchronize_session=False
    )
    session.query(FaceAnnotation).filter_by(member_id=member.id).update(
        {FaceAnnotation.member_id: None, FaceAnnotation.label_status: FaceLabelStatus.UNKNOWN},
        synchronize_session=False,
    )
    session.query(FaceLearningFeedback).filter_by(member_id=member.id).delete(synchronize_session=False)
    session.query(FaceRecognitionCandidate).filter_by(predicted_member_id=member.id).update(
        {FaceRecognitionCandidate.predicted_member_id: None}, synchronize_session=False
    )
    session.query(FaceRecognitionCandidate).filter_by(reviewed_member_id=member.id).update(
        {
            FaceRecognitionCandidate.reviewed_member_id: None,
            FaceRecognitionCandidate.review_status: FaceReviewStatus.REJECTED,
        },
        synchronize_session=False,
    )
    session.query(FaceRecognitionCandidate).filter_by(reviewed_by=member.id).update(
        {FaceRecognitionCandidate.reviewed_by: None}, synchronize_session=False
    )
    session.query(FaceModelVersion).filter_by(created_by=member.id).update(
        {FaceModelVersion.created_by: actor.id}, synchronize_session=False
    )
    session.query(FaceModelVersion).update({FaceModelVersion.is_active: False}, synchronize_session=False)
    session.query(EventPhotoRecognition).filter_by(created_by=member.id).update(
        {EventPhotoRecognition.created_by: actor.id}, synchronize_session=False
    )
    session.query(EventPhoto).filter_by(uploaded_by=member.id).delete(synchronize_session=False)
    session.query(MemberPosition).filter_by(member_id=member.id).delete(synchronize_session=False)
    session.query(MemberPosition).filter_by(assigned_by=member.id).update(
        {MemberPosition.assigned_by: actor.id}, synchronize_session=False
    )
    session.query(Account).filter_by(member_id=member.id).delete(synchronize_session=False)
    session.delete(member)
    session.flush()
    for event_id in uploaded_photo_event_ids:
        reconcile_face_review_attendance(session, event_id)
    session.commit()

    if photo_keys:
        storage = photo_storage()
        for storage_key in photo_keys:
            try:
                storage.delete(storage_key)
            except Exception:
                logger.exception("failed to delete former member photo", extra={"storage_key": storage_key})


@app.get("/venues", response_model=list[VenueResponse])
def list_venues(_: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[Venue]:
    return list(session.scalars(select(Venue).order_by(Venue.name)))


@app.post("/venues", response_model=VenueResponse, status_code=status.HTTP_201_CREATED)
def create_venue(payload: VenueCreate, _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> Venue:
    venue = Venue(**payload.model_dump())
    session.add(venue)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="venue name already exists") from error
    session.refresh(venue)
    return venue


@app.get("/duties/defaults/{duty_type}", response_model=DutyMembers)
def get_default_duty_assignments(
    duty_type: DutyType,
    _: Member = Depends(current_member),
    session: Session = Depends(get_session),
) -> DutyMembers:
    member_ids = list(session.scalars(
        select(DefaultDutyAssignment.member_id).where(DefaultDutyAssignment.duty_type == duty_type)
    ))
    return DutyMembers(member_ids=member_ids)


@app.put("/duties/defaults/{duty_type}", response_model=DutyMembers)
def set_default_duty_assignments(
    duty_type: DutyType,
    payload: DutyMembers,
    actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> DutyMembers:
    member_ids = set(payload.member_ids)
    existing_member_ids = set(session.scalars(select(Member.id).where(Member.id.in_(member_ids)))) if member_ids else set()
    if existing_member_ids != member_ids:
        raise HTTPException(status_code=404, detail="one or more members not found")
    current_member_ids = set(session.scalars(select(DefaultDutyAssignment.member_id).where(
        DefaultDutyAssignment.duty_type == duty_type,
    )))
    new_member_ids = member_ids - current_member_ids
    active_new_member_ids = set(session.scalars(select(Member.id).where(
        Member.id.in_(new_member_ids),
        Member.status == MemberStatus.ACTIVE,
    ))) if new_member_ids else set()
    if active_new_member_ids != new_member_ids:
        raise HTTPException(status_code=409, detail="휴식 중인 회원은 당번으로 지정할 수 없습니다.")
    session.query(DefaultDutyAssignment).filter_by(duty_type=duty_type).delete()
    session.add_all(
        DefaultDutyAssignment(duty_type=duty_type, member_id=member_id, assigned_by=actor.id)
        for member_id in member_ids
    )
    today = datetime.now(CLUB_TIMEZONE).date()
    scheduled_events = list(session.scalars(select(Event).where(Event.status == EventStatus.SCHEDULED)))
    upcoming_event_ids = [event.id for event in scheduled_events if event_local_date(event.start_at) >= today]
    if upcoming_event_ids:
        session.query(EventDutyAssignment).filter(
            EventDutyAssignment.event_id.in_(upcoming_event_ids),
            EventDutyAssignment.duty_type == duty_type,
        ).delete(synchronize_session=False)
        session.add_all(
            EventDutyAssignment(
                event_id=event_id,
                duty_type=duty_type,
                member_id=member_id,
                assigned_by=actor.id,
            )
            for event_id in upcoming_event_ids
            for member_id in member_ids
        )
    session.commit()
    return DutyMembers(member_ids=sorted(member_ids))


@app.get("/events", response_model=list[EventResponse])
def list_events(from_at: datetime | None = None, to_at: datetime | None = None, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[Event]:
    statement = select(Event).order_by(Event.start_at)
    if from_at:
        statement = statement.where(Event.start_at >= from_at)
    if to_at:
        statement = statement.where(Event.start_at < to_at)
    return list(session.scalars(statement))


@app.get("/events/{event_id}", response_model=EventResponse)
def get_event(event_id: str, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> Event:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    return event


@app.post("/events", response_model=EventResponse, status_code=status.HTTP_201_CREATED)
def create_event(payload: EventCreate, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> Event:
    event = Event(**payload.model_dump(), created_by=actor.id)
    session.add(event)
    try:
        session.flush()
        defaults = list(session.scalars(
            select(DefaultDutyAssignment)
            .join(Member, Member.id == DefaultDutyAssignment.member_id)
            .where(Member.status == MemberStatus.ACTIVE)
        ))
        session.add_all(
            EventDutyAssignment(
                event_id=event.id,
                duty_type=default.duty_type,
                member_id=default.member_id,
                assigned_by=default.assigned_by,
            )
            for default in defaults
        )
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="event with same title and start time already exists") from error
    session.refresh(event)
    return event


@app.patch("/events/{event_id}", response_model=EventResponse)
def update_event(event_id: str, payload: EventUpdate, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> Event:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    if event.created_by != actor.id and actor.system_role not in (SystemRole.ADMIN, SystemRole.OPERATOR):
        raise HTTPException(status_code=403, detail="cannot edit another member's event")
    updates = payload.model_dump(exclude_unset=True)
    required_fields = {"title", "event_type", "start_at", "end_at", "is_official_attendance", "lesson_enabled", "status"}
    if any(updates.get(field) is None for field in required_fields & updates.keys()):
        raise HTTPException(status_code=422, detail="required event fields cannot be null")
    next_start = updates.get("start_at", event.start_at)
    next_end = updates.get("end_at", event.end_at)
    if next_end <= next_start:
        raise HTTPException(status_code=422, detail="end_at must be after start_at")
    for field, value in updates.items():
        setattr(event, field, value)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="event with same title and start time already exists") from error
    session.refresh(event)
    return event


@app.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: str, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> None:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    if event.created_by != actor.id and actor.system_role not in (SystemRole.ADMIN, SystemRole.OPERATOR):
        raise HTTPException(status_code=403, detail="cannot delete another member's event")
    photo_keys = list(session.scalars(select(EventPhoto.storage_key).where(EventPhoto.event_id == event_id)))
    photo_ids = list(session.scalars(select(EventPhoto.id).where(EventPhoto.event_id == event_id)))
    recognition_ids = list(session.scalars(select(EventPhotoRecognition.id).where(
        EventPhotoRecognition.event_photo_id.in_(photo_ids)
    ))) if photo_ids else []
    if recognition_ids:
        session.query(FaceRecognitionCandidate).filter(
            FaceRecognitionCandidate.recognition_id.in_(recognition_ids)
        ).delete(synchronize_session=False)
        session.query(EventPhotoRecognition).filter(
            EventPhotoRecognition.id.in_(recognition_ids)
        ).delete(synchronize_session=False)
    session.query(AttendanceRecord).filter_by(event_id=event_id).delete(synchronize_session=False)
    session.query(EventDutyAssignment).filter_by(event_id=event_id).delete(synchronize_session=False)
    session.query(EventDutyFulfillment).filter_by(event_id=event_id).delete(synchronize_session=False)
    session.query(EventPhoto).filter_by(event_id=event_id).delete(synchronize_session=False)
    session.delete(event)
    session.commit()
    if photo_keys:
        storage = photo_storage()
        for storage_key in photo_keys:
            try:
                storage.delete(storage_key)
            except Exception:
                logger.exception("failed to delete event photo from storage", extra={"storage_key": storage_key})


@app.get("/events/{event_id}/attendance")
def get_attendance(event_id: str, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[dict[str, str | None]]:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    records = session.scalars(select(AttendanceRecord).where(AttendanceRecord.event_id == event_id))
    return [
        {
            "id": record.id,
            "event_id": record.event_id,
            "member_id": record.member_id,
            "status": record.status.value,
            "source": record.source.value,
            "source_reference_id": record.source_reference_id,
            "confirmed_by": record.confirmed_by,
            "confirmed_at": record.confirmed_at.isoformat() if record.confirmed_at else None,
        }
        for record in records
    ]


@app.put("/events/{event_id}/attendance")
def save_attendance(event_id: str, payload: AttendanceBatch, actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> dict[str, int]:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    ensure_event_is_not_future(event)
    for item in payload.records:
        member = session.get(Member, item.member_id)
        if member is None:
            raise HTTPException(status_code=404, detail=f"member not found: {item.member_id}")
        if member.status not in (MemberStatus.ACTIVE, MemberStatus.RESTING):
            raise HTTPException(status_code=409, detail="활동 또는 휴식 중인 회원만 출석을 입력할 수 있습니다.")
        record = session.scalar(select(AttendanceRecord).where(AttendanceRecord.event_id == event_id, AttendanceRecord.member_id == item.member_id))
        if record is None:
            record = AttendanceRecord(event_id=event_id, member_id=item.member_id, status=item.status)
            session.add(record)
        else:
            record.status = item.status
        if payload.confirm:
            record.confirmed_by = actor.id
            record.confirmed_at = datetime.now(timezone.utc)
        else:
            record.confirmed_by = None
            record.confirmed_at = None
    session.commit()
    return {"saved": len(payload.records)}


@app.get("/events/{event_id}/duties", response_model=DutyOverview)
def get_event_duties(event_id: str, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> DutyOverview:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    assignments = list(session.scalars(select(EventDutyAssignment).where(EventDutyAssignment.event_id == event_id)))
    fulfillments = list(session.scalars(select(EventDutyFulfillment).where(EventDutyFulfillment.event_id == event_id)))
    return DutyOverview(assignments=assignments, fulfillments=fulfillments)


@app.post("/events/{event_id}/duties/fulfillments", status_code=status.HTTP_201_CREATED)
def add_duty_fulfillment(event_id: str, payload: DutyFulfillmentCreate, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> DutyFulfillmentResponse:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    ensure_event_is_not_future(event)
    member = session.get(Member, payload.member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")
    if member.status != MemberStatus.ACTIVE:
        raise HTTPException(status_code=409, detail="휴식 중인 회원은 당번 수행자로 기록할 수 없습니다.")
    fulfillment = EventDutyFulfillment(event_id=event_id, duty_type=payload.duty_type, member_id=payload.member_id, recorded_by=actor.id)
    session.add(fulfillment)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="fulfillment already recorded") from error
    session.refresh(fulfillment)
    return DutyFulfillmentResponse.model_validate(fulfillment)


@app.put("/events/{event_id}/duties/{duty_type}/fulfillments")
def set_duty_fulfillments(
    event_id: str,
    duty_type: DutyType,
    payload: DutyMembers,
    actor: Member = Depends(current_member),
    session: Session = Depends(get_session),
) -> dict[str, int]:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    ensure_event_is_not_future(event)
    if not payload.member_ids:
        raise HTTPException(status_code=422, detail="수행자를 한 명 이상 선택해주세요.")
    current = list(session.scalars(select(EventDutyFulfillment).where(
        EventDutyFulfillment.event_id == event_id,
        EventDutyFulfillment.duty_type == duty_type,
    )))
    member_ids = set(payload.member_ids)
    existing_member_ids = set(session.scalars(select(Member.id).where(Member.id.in_(member_ids)))) if member_ids else set()
    if existing_member_ids != member_ids:
        raise HTTPException(status_code=404, detail="one or more members not found")
    current_member_ids = {item.member_id for item in current}
    new_member_ids = member_ids - current_member_ids
    active_new_member_ids = set(session.scalars(select(Member.id).where(
        Member.id.in_(new_member_ids),
        Member.status == MemberStatus.ACTIVE,
    ))) if new_member_ids else set()
    if active_new_member_ids != new_member_ids:
        raise HTTPException(status_code=409, detail="휴식 중인 회원은 당번 수행자로 기록할 수 없습니다.")
    removals = [item for item in current if item.member_id not in member_ids]
    if actor.system_role == SystemRole.MEMBER and any(item.recorded_by != actor.id for item in removals):
        raise HTTPException(status_code=403, detail="cannot remove another member's record")

    for item in removals:
        session.delete(item)
    session.add_all(
        EventDutyFulfillment(
            event_id=event_id,
            duty_type=duty_type,
            member_id=member_id,
            recorded_by=actor.id,
        )
        for member_id in member_ids - current_member_ids
    )
    session.commit()
    return {"recorded": len(member_ids)}


@app.delete("/events/{event_id}/duties/fulfillments/{fulfillment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_duty_fulfillment(event_id: str, fulfillment_id: str, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> None:
    fulfillment = session.get(EventDutyFulfillment, fulfillment_id)
    if fulfillment is None or fulfillment.event_id != event_id:
        raise HTTPException(status_code=404, detail="fulfillment not found")
    if fulfillment.recorded_by != actor.id and actor.system_role not in (SystemRole.ADMIN, SystemRole.OPERATOR):
        raise HTTPException(status_code=403, detail="cannot remove another member's record")
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    ensure_event_is_not_future(event)
    session.delete(fulfillment)
    session.commit()


@app.post("/events/{event_id}/photos", status_code=status.HTTP_201_CREATED)
async def upload_event_photo(event_id: str, file: UploadFile = File(...), actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> dict[str, str]:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=415, detail="image files only")
    suffix = (file.filename or "photo.jpg").rsplit(".", 1)[-1].lower()
    suffix = suffix if suffix in {"jpg", "jpeg", "png", "webp", "heic"} else "jpg"
    key = f"{event_id}/{uuid4()}.{suffix}"
    limit = max_photo_bytes()
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(status_code=413, detail=f"photo exceeds {limit} byte limit")
    photo_storage().put(key, content, file.content_type or "image/jpeg")
    photo = EventPhoto(event_id=event_id, storage_key=key, uploaded_by=actor.id)
    session.add(photo)
    session.commit()
    return {"id": photo.id, "storage_key": key}


@app.get("/events/{event_id}/photos", response_model=list[EventPhotoResponse])
def list_event_photos(event_id: str, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[EventPhoto]:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    return list(session.scalars(select(EventPhoto).where(EventPhoto.event_id == event_id).order_by(EventPhoto.created_at.desc())))


@app.delete("/events/{event_id}/photos/{photo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event_photo(
    event_id: str,
    photo_id: str,
    actor: Member = Depends(current_member),
    session: Session = Depends(get_session),
) -> None:
    photo = session.get(EventPhoto, photo_id)
    if photo is None or photo.event_id != event_id:
        raise HTTPException(status_code=404, detail="photo not found")
    if photo.uploaded_by != actor.id and actor.system_role not in (SystemRole.ADMIN, SystemRole.OPERATOR):
        raise HTTPException(status_code=403, detail="cannot delete another member's photo")
    recognition_ids = list(session.scalars(select(EventPhotoRecognition.id).where(
        EventPhotoRecognition.event_photo_id == photo.id
    )))
    if recognition_ids:
        session.query(FaceRecognitionCandidate).filter(
            FaceRecognitionCandidate.recognition_id.in_(recognition_ids)
        ).delete(synchronize_session=False)
        session.query(EventPhotoRecognition).filter(
            EventPhotoRecognition.id.in_(recognition_ids)
        ).delete(synchronize_session=False)
        session.flush()
        reconcile_face_review_attendance(session, event_id)
    storage_key = photo.storage_key
    session.delete(photo)
    session.commit()
    try:
        photo_storage().delete(storage_key)
    except Exception:
        logger.exception("failed to delete event photo from storage", extra={"storage_key": storage_key})


@app.get("/photos/{photo_id}/content")
def get_photo_content(photo_id: str, _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)):
    photo = session.get(EventPhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="photo not found")
    storage = photo_storage()
    local_path = storage.local_path(photo.storage_key)
    if local_path is not None:
        return FileResponse(local_path)
    url = storage.signed_url(photo.storage_key)
    if url is None:
        raise HTTPException(status_code=404, detail="photo content not found")
    return RedirectResponse(url, status_code=307)


@app.post("/face-labeling/import")
def import_face_dataset(
    _: Member = Depends(require_roles(SystemRole.ADMIN)), session: Session = Depends(get_session)
) -> dict[str, int]:
    ensure_face_labeling_enabled()
    try:
        paths = list_source_photos(face_dataset_path())
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    existing_names = set(session.scalars(select(FaceDatasetPhoto.source_filename)))
    imported = 0
    failed = 0
    for path in paths:
        if path.name in existing_names:
            continue
        try:
            width, height = image_dimensions(path)
        except ValueError:
            failed += 1
            continue
        session.add(FaceDatasetPhoto(source_filename=path.name, width=width, height=height))
        imported += 1
    session.commit()
    return {"found": len(paths), "imported": imported, "failed": failed}


@app.get("/face-labeling/photos", response_model=list[FaceDatasetPhotoResponse])
def list_face_dataset(
    _: Member = Depends(require_roles(SystemRole.ADMIN)), session: Session = Depends(get_session)
) -> list[FaceDatasetPhotoResponse]:
    ensure_face_labeling_enabled()
    photos = list(session.scalars(select(FaceDatasetPhoto).order_by(FaceDatasetPhoto.source_filename)))
    return [face_dataset_photo_response(session, photo) for photo in photos]


@app.post(
    "/face-labeling/photos",
    response_model=FaceDatasetPhotoResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_face_dataset_photo(
    file: UploadFile = File(...),
    _: Member = Depends(require_roles(SystemRole.ADMIN)),
    session: Session = Depends(get_session),
) -> FaceDatasetPhotoResponse:
    ensure_face_labeling_enabled()
    source_name = Path(file.filename or "").name
    suffix = Path(source_name).suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png"} or not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=415, detail="JPG 또는 PNG 이미지만 추가할 수 있습니다.")
    limit = max_photo_bytes()
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(status_code=413, detail=f"photo exceeds {limit} byte limit")
    try:
        image = decode_image(content)
        faces = detect_faces_in_image(image, face_detector_model_path())
    except (FileNotFoundError, ValueError, cv2.error) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    dataset = face_dataset_path()
    dataset.mkdir(parents=True, exist_ok=True)
    stem = Path(source_name).stem[:160].strip() or "training-photo"
    stored_name = f"{stem}{suffix}"
    existing_names = set(session.scalars(select(FaceDatasetPhoto.source_filename)))
    while stored_name in existing_names or (dataset / stored_name).exists():
        stored_name = f"{stem}-{str(uuid4())[:8]}{suffix}"
    target = dataset / stored_name
    temporary = dataset / f".{uuid4()}.upload"
    try:
        temporary.write_bytes(content)
        temporary.chmod(0o600)
        temporary.replace(target)
        photo = FaceDatasetPhoto(
            source_filename=stored_name,
            width=int(image.shape[1]),
            height=int(image.shape[0]),
            detection_completed_at=datetime.now(timezone.utc),
        )
        session.add(photo)
        session.flush()
        session.add_all(
            FaceAnnotation(
                dataset_photo_id=photo.id,
                face_index=index,
                x=face.x,
                y=face.y,
                width=face.width,
                height=face.height,
                confidence=face.confidence,
            )
            for index, face in enumerate(faces)
        )
        session.commit()
        session.refresh(photo)
    except Exception:
        session.rollback()
        target.unlink(missing_ok=True)
        temporary.unlink(missing_ok=True)
        raise
    return face_dataset_photo_response(session, photo)


@app.get("/face-labeling/photos/{photo_id}/content")
def get_face_dataset_photo(
    photo_id: str,
    _: Member = Depends(require_roles(SystemRole.ADMIN)),
    session: Session = Depends(get_session),
):
    ensure_face_labeling_enabled()
    photo = session.get(FaceDatasetPhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="face dataset photo not found")
    try:
        path = resolve_source_photo(face_dataset_path(), photo.source_filename)
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(status_code=404, detail="face dataset photo content not found") from error
    return FileResponse(path)


@app.post("/face-labeling/detect-all")
def detect_all_dataset_faces(
    _: Member = Depends(require_roles(SystemRole.ADMIN)), session: Session = Depends(get_session)
) -> dict[str, int]:
    ensure_face_labeling_enabled()
    photos = list(session.scalars(select(FaceDatasetPhoto).order_by(FaceDatasetPhoto.source_filename)))
    processed = 0
    skipped = 0
    failed = 0
    detected = 0
    for photo in photos:
        if photo.detection_completed_at is not None:
            skipped += 1
            continue
        try:
            path = resolve_source_photo(face_dataset_path(), photo.source_filename)
            faces = detect_faces(path, face_detector_model_path())
            for index, face in enumerate(faces):
                session.add(FaceAnnotation(
                    dataset_photo_id=photo.id,
                    face_index=index,
                    x=face.x,
                    y=face.y,
                    width=face.width,
                    height=face.height,
                    confidence=face.confidence,
                ))
            photo.detection_completed_at = datetime.now(timezone.utc)
            photo.detection_error = None
            detected += len(faces)
            processed += 1
        except (FileNotFoundError, ValueError, cv2.error) as error:
            photo.detection_error = str(error)
            failed += 1
        session.commit()
    return {"processed": processed, "skipped": skipped, "failed": failed, "detected": detected}


@app.put(
    "/face-labeling/photos/{photo_id}/annotations/{annotation_id}",
    response_model=FaceAnnotationResponse,
)
def update_face_annotation(
    photo_id: str,
    annotation_id: str,
    payload: FaceAnnotationUpdate,
    _: Member = Depends(require_roles(SystemRole.ADMIN)),
    session: Session = Depends(get_session),
) -> FaceAnnotation:
    ensure_face_labeling_enabled()
    annotation = session.get(FaceAnnotation, annotation_id)
    if annotation is None or annotation.dataset_photo_id != photo_id:
        raise HTTPException(status_code=404, detail="face annotation not found")
    if payload.member_id is not None:
        member = session.get(Member, payload.member_id)
        if member is None or member.status in (MemberStatus.INACTIVE, MemberStatus.LEFT):
            raise HTTPException(status_code=409, detail="active member not found")
        duplicate = session.scalar(select(FaceAnnotation).where(
            FaceAnnotation.dataset_photo_id == photo_id,
            FaceAnnotation.member_id == payload.member_id,
            FaceAnnotation.label_status == FaceLabelStatus.LABELED,
            FaceAnnotation.id != annotation.id,
        ))
        if duplicate is not None:
            raise HTTPException(status_code=409, detail="한 사진에서 같은 회원을 두 번 지정할 수 없습니다.")
    annotation.member_id = payload.member_id
    annotation.label_status = payload.label_status
    session.query(FaceModelVersion).filter_by(is_active=True).update(
        {FaceModelVersion.is_active: False}, synchronize_session=False
    )
    session.commit()
    session.refresh(annotation)
    try:
        write_face_label_backup(session)
    except Exception:
        logger.exception("failed to back up face labels")
    return annotation


@app.post(
    "/face-labeling/photos/{photo_id}/annotations",
    response_model=FaceAnnotationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_manual_face_annotation(
    photo_id: str,
    payload: FaceAnnotationCreate,
    _: Member = Depends(require_roles(SystemRole.ADMIN)),
    session: Session = Depends(get_session),
) -> FaceAnnotation:
    ensure_face_labeling_enabled()
    photo = session.get(FaceDatasetPhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="face dataset photo not found")
    if payload.x + payload.width > photo.width or payload.y + payload.height > photo.height:
        raise HTTPException(status_code=422, detail="얼굴 영역이 사진 범위를 벗어났습니다.")
    last_index = session.scalar(
        select(FaceAnnotation.face_index)
        .where(FaceAnnotation.dataset_photo_id == photo.id)
        .order_by(FaceAnnotation.face_index.desc())
        .limit(1)
    )
    annotation = FaceAnnotation(
        dataset_photo_id=photo.id,
        face_index=(last_index + 1) if last_index is not None else 0,
        x=payload.x,
        y=payload.y,
        width=payload.width,
        height=payload.height,
        confidence=1.0,
        is_manual=True,
    )
    session.add(annotation)
    session.query(FaceModelVersion).filter_by(is_active=True).update(
        {FaceModelVersion.is_active: False}, synchronize_session=False
    )
    session.commit()
    session.refresh(annotation)
    write_face_label_backup(session)
    return annotation


@app.delete(
    "/face-labeling/photos/{photo_id}/annotations/{annotation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_manual_face_annotation(
    photo_id: str,
    annotation_id: str,
    _: Member = Depends(require_roles(SystemRole.ADMIN)),
    session: Session = Depends(get_session),
) -> None:
    ensure_face_labeling_enabled()
    annotation = session.get(FaceAnnotation, annotation_id)
    if annotation is None or annotation.dataset_photo_id != photo_id:
        raise HTTPException(status_code=404, detail="face annotation not found")
    if not annotation.is_manual:
        raise HTTPException(status_code=409, detail="자동 검출 얼굴은 삭제 대신 제외로 표시해주세요.")
    session.delete(annotation)
    session.query(FaceModelVersion).filter_by(is_active=True).update(
        {FaceModelVersion.is_active: False}, synchronize_session=False
    )
    session.commit()
    write_face_label_backup(session)


@app.get("/face-labeling/export")
def export_face_labels(
    _: Member = Depends(require_roles(SystemRole.ADMIN)), session: Session = Depends(get_session)
):
    ensure_face_labeling_enabled()
    write_face_label_backup(session)
    return FileResponse(
        face_label_backup_path(),
        media_type="application/json",
        filename=f"blossom-face-labels-{datetime.now(CLUB_TIMEZONE).date().isoformat()}.json",
    )


def capture_reviewed_face_feedback(
    session: Session, recognition: EventPhotoRecognition
) -> int:
    photo = session.get(EventPhoto, recognition.event_photo_id)
    if photo is None:
        return 0
    candidates = list(session.scalars(select(FaceRecognitionCandidate).where(
        FaceRecognitionCandidate.recognition_id == recognition.id,
        FaceRecognitionCandidate.review_status == FaceReviewStatus.CONFIRMED,
        FaceRecognitionCandidate.reviewed_member_id.is_not(None),
        FaceRecognitionCandidate.width > 0,
        FaceRecognitionCandidate.height > 0,
    )))
    feedback_candidates = [
        candidate for candidate in candidates
        if candidate.is_manual
        or candidate.predicted_member_id is None
        or candidate.reviewed_member_id != candidate.predicted_member_id
    ]
    if not feedback_candidates:
        return 0

    image = decode_image(photo_storage().read(photo.storage_key))
    detected_faces = detect_faces_in_image(image, face_detector_model_path())
    recognizer = create_sface_recognizer(face_recognizer_model_path())
    saved = 0
    for candidate in feedback_candidates:
        try:
            annotation_face = DetectedFace(
                candidate.x,
                candidate.y,
                candidate.width,
                candidate.height,
                candidate.detection_confidence,
            )
            face = match_detected_face(annotation_face, detected_faces)
            embedding = sface_embedding(
                image, face, face_recognizer_model_path(), recognizer
            )
        except (ValueError, cv2.error):
            logger.exception(
                "failed to create face learning feedback",
                extra={"candidate_id": candidate.id},
            )
            continue
        existing = session.scalar(select(FaceLearningFeedback).where(
            FaceLearningFeedback.source_candidate_id == candidate.id
        ))
        same_photo_member = session.scalar(select(FaceLearningFeedback).where(
            FaceLearningFeedback.source_photo_key == photo.id,
            FaceLearningFeedback.member_id == candidate.reviewed_member_id,
        ))
        if existing is not None and same_photo_member is not None and existing.id != same_photo_member.id:
            session.delete(existing)
            existing = same_photo_member
        elif existing is None:
            existing = same_photo_member
        if existing is None:
            existing = FaceLearningFeedback(
                member_id=candidate.reviewed_member_id,
                source_candidate_id=candidate.id,
                source_event_photo_id=photo.id,
                source_photo_key=photo.id,
                embedding_json="[]",
            )
            session.add(existing)
            changed = True
        else:
            changed = (
                existing.member_id != candidate.reviewed_member_id
                or existing.embedding_json != json.dumps(embedding.tolist())
            )
        existing.member_id = candidate.reviewed_member_id
        existing.source_candidate_id = candidate.id
        existing.source_event_photo_id = photo.id
        existing.embedding_json = json.dumps(embedding.tolist())
        saved += int(changed)
    return saved


def collect_face_training_examples(session: Session) -> list[FaceEmbeddingExample]:
    rows = session.execute(
        select(FaceAnnotation, FaceDatasetPhoto)
        .join(FaceDatasetPhoto, FaceDatasetPhoto.id == FaceAnnotation.dataset_photo_id)
        .where(
            FaceAnnotation.label_status == FaceLabelStatus.LABELED,
            FaceAnnotation.member_id.is_not(None),
            FaceAnnotation.member_id.in_(select(Member.id).where(
                Member.status.in_((MemberStatus.ACTIVE, MemberStatus.RESTING))
            )),
        )
    ).all()
    image_cache: dict[str, object] = {}
    detection_cache: dict[str, list[DetectedFace]] = {}
    examples = []
    recognizer = create_sface_recognizer(face_recognizer_model_path())
    for annotation, photo in rows:
        if photo.id not in image_cache:
            path = resolve_source_photo(face_dataset_path(), photo.source_filename)
            image_cache[photo.id] = cv2.imread(str(path))
            detection_cache[photo.id] = detect_faces(path, face_detector_model_path())
        image = image_cache[photo.id]
        if image is None:
            continue
        annotation_face = DetectedFace(
            annotation.x, annotation.y, annotation.width, annotation.height, annotation.confidence
        )
        face = match_detected_face(annotation_face, detection_cache[photo.id])
        examples.append(FaceEmbeddingExample(
            member_id=annotation.member_id,
            photo_id=photo.id,
            embedding=sface_embedding(image, face, face_recognizer_model_path(), recognizer),
        ))
    feedback_rows = session.execute(
        select(FaceLearningFeedback)
        .join(Member, Member.id == FaceLearningFeedback.member_id)
        .where(Member.status.in_((MemberStatus.ACTIVE, MemberStatus.RESTING)))
    ).scalars()
    for feedback in feedback_rows:
        try:
            embedding = np.asarray(json.loads(feedback.embedding_json), dtype=np.float32).reshape(-1)
            norm = float(np.linalg.norm(embedding))
            if norm == 0:
                raise ValueError("face learning feedback has zero length")
            embedding = embedding / norm
        except (TypeError, ValueError, json.JSONDecodeError, cv2.error):
            logger.exception(
                "invalid stored face learning feedback",
                extra={"feedback_id": feedback.id},
            )
            continue
        examples.append(FaceEmbeddingExample(
            member_id=feedback.member_id,
            photo_id=f"event:{feedback.source_photo_key}",
            embedding=embedding,
        ))
    return examples


@app.post("/face-labeling/suggestions", response_model=FaceLabelSuggestionBatchResponse)
def suggest_face_labels(
    _: Member = Depends(require_roles(SystemRole.ADMIN)),
    session: Session = Depends(get_session),
) -> FaceLabelSuggestionBatchResponse:
    ensure_face_labeling_enabled()
    examples = collect_face_training_examples(session)
    try:
        with TemporaryDirectory(prefix="blossom-face-suggestions-") as temporary_directory:
            artifact_directory = Path(temporary_directory)
            artifact_filename, metrics = train_sface_model(
                examples, artifact_directory, "suggestions"
            )
            distance_threshold = float(metrics["validation"]["recommended_threshold"])
            rows = session.execute(
                select(FaceAnnotation, FaceDatasetPhoto)
                .join(FaceDatasetPhoto, FaceDatasetPhoto.id == FaceAnnotation.dataset_photo_id)
                .where(FaceAnnotation.label_status == FaceLabelStatus.UNLABELED)
                .order_by(FaceDatasetPhoto.source_filename, FaceAnnotation.face_index)
            ).all()
            annotations_by_photo: dict[str, tuple[FaceDatasetPhoto, list[FaceAnnotation]]] = {}
            for annotation, photo in rows:
                annotations_by_photo.setdefault(photo.id, (photo, []))[1].append(annotation)

            suggestions = []
            for photo, annotations in annotations_by_photo.values():
                path = resolve_source_photo(face_dataset_path(), photo.source_filename)
                image = cv2.imread(str(path))
                if image is None:
                    continue
                detected_faces = detect_faces(path, face_detector_model_path())
                faces = [
                    match_detected_face(
                        DetectedFace(
                            annotation.x,
                            annotation.y,
                            annotation.width,
                            annotation.height,
                            annotation.confidence,
                        ),
                        detected_faces,
                    )
                    for annotation in annotations
                ]
                predictions = predict_sface_faces(
                    image,
                    faces,
                    face_recognizer_model_path(),
                    artifact_directory,
                    artifact_filename,
                    distance_threshold,
                )
                suggestions.extend(
                    FaceLabelSuggestionResponse(
                        annotation_id=annotation.id,
                        predicted_member_id=member_id,
                        distance=distance,
                    )
                    for annotation, (_, member_id, distance) in zip(annotations, predictions)
                )
    except (FileNotFoundError, ValueError, cv2.error) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return FaceLabelSuggestionBatchResponse(
        algorithm=str(metrics["algorithm"]),
        distance_threshold=distance_threshold,
        suggestions=suggestions,
    )


def create_face_model_version(session: Session, actor: Member) -> FaceModelVersion:
    examples = collect_face_training_examples(session)
    model = FaceModelVersion(
        algorithm="SFACE_CENTROID",
        status=FaceModelStatus.TRAINING,
        member_count=0,
        training_face_count=0,
        distance_threshold=0.32,
        metrics_json="{}",
        is_active=False,
        created_by=actor.id,
    )
    session.add(model)
    session.flush()
    try:
        artifact_filename, metrics = train_sface_model(
            examples, face_model_artifact_path(), model.id
        )
    except (FileNotFoundError, ValueError, cv2.error) as error:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(error)) from error
    session.query(FaceModelVersion).update({FaceModelVersion.is_active: False}, synchronize_session=False)
    model.artifact_filename = artifact_filename
    model.algorithm = str(metrics["algorithm"])
    model.status = FaceModelStatus.READY
    model.member_count = len(metrics["member_face_counts"])
    model.training_face_count = int(metrics["training_face_count"])
    model.distance_threshold = float(metrics["validation"]["recommended_threshold"])
    model.metrics_json = json.dumps(metrics, ensure_ascii=False, sort_keys=True)
    model.is_active = True
    session.commit()
    session.refresh(model)
    return model


def retrain_face_model_from_feedback(actor_id: str) -> None:
    with face_model_training_lock:
        with SessionLocal() as session:
            actor = session.get(Member, actor_id)
            if actor is None:
                return
            try:
                create_face_model_version(session, actor)
            except Exception:
                session.rollback()
                logger.exception("automatic face feedback training failed")


@app.post("/face-models/train", response_model=FaceModelResponse)
def train_face_model(
    actor: Member = Depends(require_roles(SystemRole.ADMIN)), session: Session = Depends(get_session)
) -> FaceModelVersion:
    ensure_face_labeling_enabled()
    return create_face_model_version(session, actor)


@app.get("/face-models/active", response_model=FaceModelResponse)
def get_active_face_model(
    _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> FaceModelVersion:
    model = session.scalar(select(FaceModelVersion).where(
        FaceModelVersion.is_active.is_(True), FaceModelVersion.status == FaceModelStatus.READY
    ))
    if model is None:
        raise HTTPException(status_code=404, detail="학습된 얼굴 인식 모델이 없습니다.")
    return model


@app.post("/photos/{photo_id}/recognitions", response_model=PhotoRecognitionResponse)
def recognize_event_photo(
    photo_id: str,
    actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> PhotoRecognitionResponse:
    photo = session.get(EventPhoto, photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="photo not found")
    model = session.scalar(select(FaceModelVersion).where(
        FaceModelVersion.is_active.is_(True), FaceModelVersion.status == FaceModelStatus.READY
    ))
    if model is None or model.artifact_filename is None:
        raise HTTPException(status_code=409, detail="먼저 얼굴 라벨링과 모델 학습을 완료해주세요.")
    existing = session.scalar(select(EventPhotoRecognition).where(
        EventPhotoRecognition.event_photo_id == photo.id,
        EventPhotoRecognition.model_version_id == model.id,
    ))
    if existing is not None and existing.status == FaceRecognitionStatus.READY:
        return photo_recognition_response(session, existing)
    if existing is not None:
        recognition = existing
        session.query(FaceRecognitionCandidate).filter_by(recognition_id=recognition.id).delete(
            synchronize_session=False
        )
        recognition.status = FaceRecognitionStatus.PROCESSING
        recognition.error = None
    else:
        recognition = EventPhotoRecognition(
            event_photo_id=photo.id,
            model_version_id=model.id,
            status=FaceRecognitionStatus.PROCESSING,
            created_by=actor.id,
        )
        session.add(recognition)
    session.flush()
    try:
        image = decode_image(photo_storage().read(photo.storage_key))
        recognition.image_height, recognition.image_width = image.shape[:2]
        faces = detect_faces_in_image(image, face_detector_model_path())
        if model.algorithm.startswith("SFACE_"):
            predictions = predict_sface_faces(
                image,
                faces,
                face_recognizer_model_path(),
                face_model_artifact_path(),
                model.artifact_filename,
                model.distance_threshold,
            )
        else:
            predictions = predict_lbph_faces(
                image, faces, face_model_artifact_path(), model.artifact_filename, model.distance_threshold
            )
        for index, (face, member_id, distance) in enumerate(predictions):
            session.add(FaceRecognitionCandidate(
                recognition_id=recognition.id,
                face_index=index,
                x=face.x,
                y=face.y,
                width=face.width,
                height=face.height,
                detection_confidence=face.confidence,
                predicted_member_id=member_id,
                distance=distance,
            ))
        recognition.status = FaceRecognitionStatus.READY
        recognition.error = None
        session.commit()
    except Exception as error:
        logger.exception("face recognition failed", extra={"photo_id": photo.id})
        recognition.status = FaceRecognitionStatus.FAILED
        recognition.error = str(error)
        session.commit()
    return photo_recognition_response(session, recognition)


@app.get("/events/{event_id}/recognitions", response_model=list[PhotoRecognitionResponse])
def list_event_recognitions(
    event_id: str,
    _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> list[PhotoRecognitionResponse]:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    recognitions = list(session.scalars(
        select(EventPhotoRecognition)
        .join(EventPhoto, EventPhoto.id == EventPhotoRecognition.event_photo_id)
        .where(EventPhoto.event_id == event_id)
        .order_by(EventPhotoRecognition.created_at.desc())
    ))
    return [photo_recognition_response(session, item) for item in recognitions]


@app.put(
    "/recognitions/{recognition_id}/candidates/{candidate_id}",
    response_model=FaceCandidateResponse,
)
def review_face_candidate(
    recognition_id: str,
    candidate_id: str,
    payload: FaceCandidateReview,
    actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> FaceRecognitionCandidate:
    candidate = session.get(FaceRecognitionCandidate, candidate_id)
    if candidate is None or candidate.recognition_id != recognition_id:
        raise HTTPException(status_code=404, detail="face candidate not found")
    if payload.member_id is not None:
        member = session.get(Member, payload.member_id)
        if member is None or member.status not in (MemberStatus.ACTIVE, MemberStatus.RESTING):
            raise HTTPException(status_code=409, detail="활동 또는 휴식 중인 회원만 출석 후보로 확인할 수 있습니다.")
        duplicate = session.scalar(select(FaceRecognitionCandidate).where(
            FaceRecognitionCandidate.recognition_id == recognition_id,
            FaceRecognitionCandidate.reviewed_member_id == payload.member_id,
            FaceRecognitionCandidate.review_status == FaceReviewStatus.CONFIRMED,
            FaceRecognitionCandidate.id != candidate.id,
        ))
        if duplicate is not None:
            raise HTTPException(status_code=409, detail="한 사진에서 같은 회원을 두 번 확인할 수 없습니다.")
    candidate.review_status = payload.review_status
    candidate.reviewed_member_id = payload.member_id
    candidate.reviewed_by = actor.id
    candidate.reviewed_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(candidate)
    return candidate


@app.post(
    "/recognitions/{recognition_id}/candidates",
    response_model=FaceCandidateResponse,
)
def create_manual_face_candidate(
    recognition_id: str,
    payload: ManualFaceCandidateCreate,
    actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> FaceRecognitionCandidate:
    recognition = session.get(EventPhotoRecognition, recognition_id)
    if recognition is None:
        raise HTTPException(status_code=404, detail="recognition not found")
    if recognition.status != FaceRecognitionStatus.READY:
        raise HTTPException(status_code=409, detail="완료된 얼굴 인식 결과에만 얼굴을 추가할 수 있습니다.")
    if recognition.image_width is None or recognition.image_height is None:
        raise HTTPException(status_code=409, detail="사진 크기 정보를 확인할 수 없습니다.")
    if payload.x + payload.width > recognition.image_width or payload.y + payload.height > recognition.image_height:
        raise HTTPException(status_code=422, detail="얼굴 영역이 사진 범위를 벗어났습니다.")
    member = session.get(Member, payload.member_id)
    if member is None or member.status not in (MemberStatus.ACTIVE, MemberStatus.RESTING):
        raise HTTPException(status_code=409, detail="활동 또는 휴식 중인 회원만 출석 후보로 추가할 수 있습니다.")
    candidates = list(session.scalars(
        select(FaceRecognitionCandidate)
        .where(FaceRecognitionCandidate.recognition_id == recognition.id)
        .order_by(FaceRecognitionCandidate.face_index)
    ))
    if any(
        candidate.review_status != FaceReviewStatus.REJECTED
        and (candidate.reviewed_member_id or candidate.predicted_member_id) == member.id
        for candidate in candidates
    ):
        raise HTTPException(status_code=409, detail="이미 참석 후보에 포함된 회원입니다.")
    candidate = FaceRecognitionCandidate(
        recognition_id=recognition.id,
        face_index=max((item.face_index for item in candidates), default=-1) + 1,
        x=payload.x,
        y=payload.y,
        width=payload.width,
        height=payload.height,
        detection_confidence=1.0,
        is_manual=True,
        predicted_member_id=None,
        distance=None,
        review_status=FaceReviewStatus.CONFIRMED,
        reviewed_member_id=member.id,
        reviewed_by=actor.id,
        reviewed_at=datetime.now(timezone.utc),
    )
    session.add(candidate)
    session.commit()
    session.refresh(candidate)
    return candidate


@app.put(
    "/recognitions/{recognition_id}/selection",
    response_model=PhotoRecognitionResponse,
)
def select_recognition_members(
    recognition_id: str,
    payload: FaceCandidateSelection,
    actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> PhotoRecognitionResponse:
    recognition = session.get(EventPhotoRecognition, recognition_id)
    if recognition is None:
        raise HTTPException(status_code=404, detail="recognition not found")
    if recognition.status != FaceRecognitionStatus.READY:
        raise HTTPException(status_code=409, detail="완료된 얼굴 인식 결과만 검토할 수 있습니다.")

    requested_member_ids = set(payload.member_ids)
    eligible_member_ids = set(session.scalars(select(Member.id).where(
        Member.id.in_(requested_member_ids),
        Member.status.in_((MemberStatus.ACTIVE, MemberStatus.RESTING)),
    ))) if requested_member_ids else set()
    if eligible_member_ids != requested_member_ids:
        raise HTTPException(status_code=409, detail="활동 또는 휴식 중인 회원만 참석 후보로 선택할 수 있습니다.")

    candidates = list(session.scalars(
        select(FaceRecognitionCandidate)
        .where(FaceRecognitionCandidate.recognition_id == recognition.id)
        .order_by(FaceRecognitionCandidate.face_index)
    ))
    used_member_ids: set[str] = set()
    now = datetime.now(timezone.utc)
    next_face_index = max((candidate.face_index for candidate in candidates), default=-1) + 1

    for candidate in candidates:
        candidate_member_id = (
            candidate.reviewed_member_id
            if candidate.review_status == FaceReviewStatus.CONFIRMED
            else candidate.predicted_member_id
        )
        should_confirm = (
            candidate_member_id in requested_member_ids
            and candidate_member_id not in used_member_ids
        )
        if candidate.is_manual and not should_confirm:
            session.delete(candidate)
            continue
        candidate.review_status = (
            FaceReviewStatus.CONFIRMED if should_confirm else FaceReviewStatus.REJECTED
        )
        candidate.reviewed_member_id = candidate_member_id if should_confirm else None
        candidate.reviewed_by = actor.id
        candidate.reviewed_at = now
        if should_confirm:
            used_member_ids.add(candidate_member_id)

    for member_id in payload.member_ids:
        if member_id in used_member_ids:
            continue
        session.add(FaceRecognitionCandidate(
            recognition_id=recognition.id,
            face_index=next_face_index,
            x=0,
            y=0,
            width=0,
            height=0,
            detection_confidence=0.0,
            is_manual=True,
            predicted_member_id=None,
            distance=None,
            review_status=FaceReviewStatus.CONFIRMED,
            reviewed_member_id=member_id,
            reviewed_by=actor.id,
            reviewed_at=now,
        ))
        used_member_ids.add(member_id)
        next_face_index += 1

    session.commit()
    session.refresh(recognition)
    return photo_recognition_response(session, recognition)


@app.post("/recognitions/{recognition_id}/stage-attendance")
def stage_recognized_attendance(
    recognition_id: str,
    _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> dict[str, int | str]:
    recognition = session.get(EventPhotoRecognition, recognition_id)
    if recognition is None:
        raise HTTPException(status_code=404, detail="recognition not found")
    if recognition.status != FaceRecognitionStatus.READY:
        raise HTTPException(status_code=409, detail="완료된 얼굴 인식 결과만 출석으로 전달할 수 있습니다.")
    pending = session.query(FaceRecognitionCandidate).filter_by(
        recognition_id=recognition.id, review_status=FaceReviewStatus.PENDING
    ).count()
    if pending:
        raise HTTPException(status_code=409, detail=f"검토하지 않은 얼굴 후보가 {pending}명 있습니다.")
    photo = session.get(EventPhoto, recognition.event_photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="photo not found")
    event = session.get(Event, photo.event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    ensure_event_is_not_future(event)
    staged, skipped_confirmed = reconcile_face_review_attendance(session, event.id)
    session.commit()
    return {"event_id": event.id, "staged": staged, "skipped_confirmed": skipped_confirmed}


@app.post("/recognitions/{recognition_id}/confirm-attendance")
def confirm_recognized_attendance(
    recognition_id: str,
    background_tasks: BackgroundTasks,
    actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)),
    session: Session = Depends(get_session),
) -> dict[str, int | str | bool]:
    recognition = session.get(EventPhotoRecognition, recognition_id)
    if recognition is None:
        raise HTTPException(status_code=404, detail="recognition not found")
    if recognition.status != FaceRecognitionStatus.READY:
        raise HTTPException(status_code=409, detail="완료된 얼굴 인식 결과만 출석으로 확정할 수 있습니다.")
    pending = session.query(FaceRecognitionCandidate).filter_by(
        recognition_id=recognition.id, review_status=FaceReviewStatus.PENDING
    ).count()
    if pending:
        raise HTTPException(status_code=409, detail=f"검토하지 않은 얼굴 후보가 {pending}명 있습니다.")
    photo = session.get(EventPhoto, recognition.event_photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="photo not found")
    event = session.get(Event, photo.event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    ensure_event_is_not_future(event)

    supporting_recognition_by_member: dict[str, str] = {}
    rows = session.execute(
        select(
            FaceRecognitionCandidate.reviewed_member_id,
            FaceRecognitionCandidate.recognition_id,
        )
        .join(EventPhotoRecognition, EventPhotoRecognition.id == FaceRecognitionCandidate.recognition_id)
        .join(EventPhoto, EventPhoto.id == EventPhotoRecognition.event_photo_id)
        .join(Member, Member.id == FaceRecognitionCandidate.reviewed_member_id)
        .where(
            EventPhoto.event_id == event.id,
            EventPhotoRecognition.status == FaceRecognitionStatus.READY,
            FaceRecognitionCandidate.review_status == FaceReviewStatus.CONFIRMED,
            FaceRecognitionCandidate.reviewed_member_id.is_not(None),
            Member.status.in_((MemberStatus.ACTIVE, MemberStatus.RESTING)),
        )
        .order_by(EventPhotoRecognition.created_at, FaceRecognitionCandidate.face_index)
    ).all()
    for member_id, supporting_recognition_id in rows:
        supporting_recognition_by_member.setdefault(member_id, supporting_recognition_id)

    eligible_members = list(session.scalars(select(Member).where(
        Member.status.in_((MemberStatus.ACTIVE, MemberStatus.RESTING))
    )))
    existing_records = {
        record.member_id: record
        for record in session.scalars(select(AttendanceRecord).where(AttendanceRecord.event_id == event.id))
    }
    confirmed_at = datetime.now(timezone.utc)
    present_count = 0
    for member in eligible_members:
        record = existing_records.get(member.id)
        if record is None:
            record = AttendanceRecord(event_id=event.id, member_id=member.id)
            session.add(record)
        is_present = member.id in supporting_recognition_by_member
        record.status = AttendanceStatus.PRESENT if is_present else AttendanceStatus.ABSENT
        record.source = AttendanceSource.FACE_REVIEW
        record.source_reference_id = supporting_recognition_by_member.get(member.id, recognition.id)
        record.confirmed_by = actor.id
        record.confirmed_at = confirmed_at
        present_count += int(is_present)
    session.commit()
    feedback_saved = 0
    try:
        feedback_saved = capture_reviewed_face_feedback(session, recognition)
        session.commit()
    except Exception:
        session.rollback()
        logger.exception(
            "automatic face feedback capture failed",
            extra={"recognition_id": recognition.id},
        )
    if feedback_saved:
        background_tasks.add_task(retrain_face_model_from_feedback, actor.id)
    return {
        "event_id": event.id,
        "confirmed": len(eligible_members),
        "present": present_count,
        "learning_feedback_saved": feedback_saved,
        "model_retraining_queued": bool(feedback_saved),
    }


@app.get("/statistics/attendance")
def attendance_statistics(year: int, month: int, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[dict[str, object]]:
    month_bounds(year, month)
    start_date, end_date = award_period_bounds(year, month)
    start = local_midnight_utc(start_date)
    end = local_midnight_utc(end_date + timedelta(days=1))
    events = list(session.scalars(select(Event).where(Event.start_at >= start, Event.start_at < end)))
    event_ids = [event.id for event in events]
    records = list(session.scalars(select(AttendanceRecord).where(
        AttendanceRecord.event_id.in_(event_ids),
        AttendanceRecord.confirmed_at.is_not(None),
    ))) if event_ids else []
    result = []
    for member in session.scalars(select(Member).where(Member.status == MemberStatus.ACTIVE)):
        member_records = {record.event_id: record.status for record in records if record.member_id == member.id}
        rate = calculate_attendance_rate(member.exclude_from_attendance_rate, [(event.id, event_local_date(event.start_at), event.is_official_attendance, event.status) for event in events], member_records)
        attended_by_date: dict[date, float] = {}
        if not member.exclude_from_attendance_rate:
            for event in events:
                if (
                    event.is_official_attendance
                    and event.status != EventStatus.CANCELLED
                    and member_records.get(event.id) == AttendanceStatus.PRESENT
                ):
                    attended_date = event_local_date(event.start_at)
                    points = 1.5 if event.lesson_enabled else 1.0
                    attended_by_date[attended_date] = max(attended_by_date.get(attended_date, 0.0), points)
        result.append({
            "member_id": member.id,
            "eligible_events": rate.eligible_events,
            "attended_events": rate.attended_events,
            "attendance_rate": rate.rate,
            "attendance_details": [
                {"date": attended_date.isoformat(), "points": points}
                for attended_date, points in sorted(attended_by_date.items())
            ],
        })
    return result


@app.get("/statistics/duties")
def duty_statistics(from_at: datetime | None = None, to_at: datetime | None = None, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[dict[str, object]]:
    event_statement = select(Event.id)
    if from_at:
        event_statement = event_statement.where(Event.start_at >= from_at)
    if to_at:
        event_statement = event_statement.where(Event.start_at < to_at)
    event_ids = set(session.scalars(event_statement))
    assignments = list(session.scalars(select(EventDutyAssignment).where(EventDutyAssignment.event_id.in_(event_ids)))) if event_ids else []
    fulfillments = list(session.scalars(select(EventDutyFulfillment).where(EventDutyFulfillment.event_id.in_(event_ids)))) if event_ids else []
    assigned_keys = {(item.event_id, item.duty_type, item.member_id) for item in assignments}
    result = []
    for member in session.scalars(select(Member).order_by(Member.nickname)):
        result.append({
            "member_id": member.id,
            "nickname": member.nickname,
            "assigned": {duty.value: sum(item.member_id == member.id and item.duty_type == duty for item in assignments) for duty in DutyType},
            "fulfilled": {duty.value: sum(item.member_id == member.id and item.duty_type == duty for item in fulfillments) for duty in DutyType},
            "substituted": {duty.value: sum(item.member_id == member.id and item.duty_type == duty and (item.event_id, duty, member.id) not in assigned_keys for item in fulfillments) for duty in DutyType},
        })
    return result


def month_bounds(year: int, month: int) -> tuple[date, date]:
    if not 1 <= month <= 12:
        raise HTTPException(status_code=422, detail="month must be between 1 and 12")
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def previous_month_start(value: date) -> date:
    return (value - timedelta(days=1)).replace(day=1)


def build_award_ranking(year: int, month: int, session: Session) -> tuple[list[dict[str, object]], set[str]]:
    award_month, _ = month_bounds(year, month)
    period_start, period_end = award_period_bounds(year, month)
    previous_award_month = previous_month_start(award_month)
    previous_start, previous_end = award_period_bounds(previous_award_month.year, previous_award_month.month)
    lookback_start = award_month
    for _ in range(3):
        lookback_start = previous_month_start(lookback_start)

    members = list(session.scalars(select(Member)))
    positions = list(session.scalars(select(MemberPosition).where(
        MemberPosition.started_at <= period_end,
        or_(MemberPosition.ended_at.is_(None), MemberPosition.ended_at >= period_start),
    )))
    excluded_position_ids = {item.member_id for item in positions if item.position in (Position.DIRECTOR, Position.COACH)}
    prior_winner_ids = set(session.scalars(select(AttendanceAward.member_id).where(
        AttendanceAward.award_month >= lookback_start,
        AttendanceAward.award_month < period_start,
    )))
    event_start = local_midnight_utc(previous_start)
    event_end = local_midnight_utc(period_end + timedelta(days=1))
    events = list(session.scalars(select(Event).where(Event.start_at >= event_start, Event.start_at < event_end)))
    event_ids = [event.id for event in events]
    records = list(session.scalars(select(AttendanceRecord).where(
        AttendanceRecord.event_id.in_(event_ids),
        AttendanceRecord.confirmed_at.is_not(None),
    ))) if event_ids else []
    award_members = [AwardMember(
        member.id,
        member.joined_at,
        active=member.status == MemberStatus.ACTIVE,
        excluded=member.exclude_from_award,
        is_director_or_coach=member.id in excluded_position_ids,
    ) for member in members]
    award_events = [AwardEvent(event.id, event_local_date(event.start_at), event.is_official_attendance, event.lesson_enabled, event.status) for event in events]
    award_records = [AwardAttendance(record.member_id, record.event_id, record.status) for record in records]
    previous_scores = {
        score.member_id: score.score for score in calculate_award_scores(
            award_members, award_events, award_records, previous_start, previous_end, set(), {}
        )
    }
    scores = calculate_award_scores(
        award_members, award_events, award_records, period_start, period_end, prior_winner_ids, previous_scores
    )
    member_by_id = {member.id: member for member in members}
    ranking = rank_award_candidates(scores)
    top_key = (ranking[0].score, ranking[0].previous_month_score) if ranking else None
    rank_by_member_id: dict[str, int] = {}
    tied_keys: set[tuple[float, float]] = set()
    key_counts: dict[tuple[float, float], int] = {}
    prior_key: tuple[float, float] | None = None
    current_rank = 0
    for index, item in enumerate(ranking):
        key = (item.score, item.previous_month_score)
        key_counts[key] = key_counts.get(key, 0) + 1
        if key != prior_key:
            current_rank = index + 1
            prior_key = key
        rank_by_member_id[item.member_id] = current_rank
    tied_keys = {key for key, count in key_counts.items() if count > 1}
    ranked_ids = {item.member_id for item in ranking}
    ordered = ranking + [item for item in scores if item.member_id not in ranked_ids]
    return [{
        "member_id": item.member_id,
        "nickname": member_by_id[item.member_id].nickname,
        "score": item.score,
        "previous_month_score": item.previous_month_score,
        "eligible": item.eligible,
        "selectable": item.eligible and top_key == (item.score, item.previous_month_score),
        "exclusion_reason": item.exclusion_reason,
        "rank": rank_by_member_id.get(item.member_id),
        "is_tied": item.eligible and (item.score, item.previous_month_score) in tied_keys,
    } for item in ordered], prior_winner_ids


@app.get("/awards/attendance")
def attendance_award_ranking(year: int, month: int, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> dict[str, object]:
    ranking, _ = build_award_ranking(year, month, session)
    award_month, _ = month_bounds(year, month)
    period_start, period_end = award_period_bounds(year, month)
    winners = list(session.scalars(select(AttendanceAward).where(AttendanceAward.award_month == award_month)))
    return {
        "year": year,
        "month": month,
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "candidates": ranking,
        "winners": [{"member_id": item.member_id, "score": float(item.calculated_score), "award_type": item.award_type.value, "decision_reason": item.decision_reason} for item in winners],
    }


@app.get("/awards/attendance/history")
def attendance_award_history(_: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[dict[str, object]]:
    awards = list(session.scalars(select(AttendanceAward).order_by(AttendanceAward.award_month.desc(), AttendanceAward.created_at)))
    member_ids = {award.member_id for award in awards}
    members = {
        member.id: member
        for member in session.scalars(select(Member).where(Member.id.in_(member_ids)))
    } if member_ids else {}
    grouped: dict[date, list[AttendanceAward]] = {}
    for award in awards:
        grouped.setdefault(award.award_month, []).append(award)
    return [
        {
            "year": award_month.year,
            "month": award_month.month,
            "period_start": award_period_bounds(award_month.year, award_month.month)[0].isoformat(),
            "period_end": award_period_bounds(award_month.year, award_month.month)[1].isoformat(),
            "winners": [
                {
                    "member_id": award.member_id,
                    "member_name": members[award.member_id].name if award.member_id in members else "탈퇴 회원",
                    "score": float(award.calculated_score),
                    "award_type": award.award_type.value,
                }
                for award in month_awards
            ],
        }
        for award_month, month_awards in grouped.items()
    ]


@app.put("/awards/attendance/{year}/{month}")
def decide_attendance_award(year: int, month: int, payload: AwardDecision, actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> dict[str, int]:
    ranking, _ = build_award_ranking(year, month, session)
    eligible = {item["member_id"]: item for item in ranking if item["selectable"]}
    winner_ids = set(payload.member_ids)
    if not winner_ids.issubset(eligible):
        raise HTTPException(status_code=422, detail="winners must be tied for the highest current and previous-month scores")
    award_month, _ = month_bounds(year, month)
    session.query(AttendanceAward).filter_by(award_month=award_month).delete()
    award_type = AwardType.CO_WINNER if len(winner_ids) > 1 else AwardType.SINGLE
    policy = json.dumps({"period": "previous_month_21_to_current_month_20", "present_score": 1.0, "lesson_bonus": 0.5, "cooldown_months": 3, "tie_breaker": "previous_award_period_score"}, ensure_ascii=False)
    for member_id in winner_ids:
        candidate = eligible[member_id]
        session.add(AttendanceAward(
            award_month=award_month,
            member_id=member_id,
            calculated_score=str(candidate["score"]),
            previous_month_score=str(candidate["previous_month_score"]),
            award_type=award_type,
            decision_reason=payload.decision_reason,
            decided_by=actor.id,
            policy_snapshot_json=policy,
        ))
    session.commit()
    return {"saved": len(winner_ids)}


@app.delete("/awards/attendance/{year}/{month}")
def cancel_attendance_award(year: int, month: int, _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> dict[str, int]:
    award_month, _ = month_bounds(year, month)
    deleted = session.query(AttendanceAward).filter_by(award_month=award_month).delete()
    session.commit()
    return {"deleted": deleted}
