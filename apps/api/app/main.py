from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import jwt
from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Account, AccountStatus, AttendanceRecord, DutyType, Event, EventDutyAssignment, EventDutyFulfillment, EventPhoto, Member, SystemRole, Venue
from app.schemas import AttendanceBatch, DutyFulfillmentCreate, DutyFulfillmentResponse, DutyMembers, DutyOverview, EventCreate, EventPhotoResponse, EventResponse, EventUpdate, LoginRequest, MemberCreate, MemberResponse, MemberUpdate, SessionResponse, TokenResponse, VenueCreate, VenueResponse
from app.security import create_access_token, hash_password, read_access_token, verify_password
from app.statistics import calculate_attendance_rate

app = FastAPI(title="Blossom Manager API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
bearer = HTTPBearer()


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


def get_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def current_member(
    credentials: HTTPAuthorizationCredentials = Depends(bearer), session: Session = Depends(get_session)
) -> Member:
    try:
        member_id = read_access_token(credentials.credentials)
    except jwt.InvalidTokenError as error:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid token") from error
    member = session.get(Member, member_id)
    if member is None or member.status.value != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="inactive or missing member")
    return member


def require_roles(*roles: SystemRole):
    def dependency(member: Member = Depends(current_member)) -> Member:
        if member.system_role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="insufficient permission")
        return member
    return dependency


@app.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, session: Session = Depends(get_session)) -> TokenResponse:
    account = session.scalar(select(Account).where(Account.login_id == payload.login_id))
    if account is None or account.status != AccountStatus.ACTIVE or not verify_password(payload.password, account.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid credentials")
    account.last_login_at = datetime.now(timezone.utc)
    session.commit()
    return TokenResponse(access_token=create_access_token(account.member_id), must_change_password=account.must_change_password)


@app.get("/auth/me", response_model=SessionResponse)
def get_session_member(member: Member = Depends(current_member)) -> SessionResponse:
    return SessionResponse(member=MemberResponse.model_validate(member))


@app.get("/members", response_model=list[MemberResponse])
def list_members(_: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[Member]:
    return list(session.scalars(select(Member).order_by(Member.nickname)))


@app.post("/members", response_model=MemberResponse, status_code=status.HTTP_201_CREATED)
def create_member(payload: MemberCreate, _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> Member:
    member = Member(name=payload.name, nickname=payload.nickname, joined_at=payload.joined_at, system_role=payload.system_role)
    session.add(member)
    session.flush()
    session.add(Account(member_id=member.id, login_id=payload.login_id, password_hash=hash_password(payload.temporary_password)))
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="nickname or login ID already exists") from error
    session.refresh(member)
    return member


@app.patch("/members/{member_id}", response_model=MemberResponse)
def update_member(member_id: str, payload: MemberUpdate, actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> Member:
    member = session.get(Member, member_id)
    if member is None:
        raise HTTPException(status_code=404, detail="member not found")
    if payload.system_role is not None and actor.system_role != SystemRole.ADMIN:
        raise HTTPException(status_code=403, detail="only admins can change system roles")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(member, field, value)
    session.commit()
    session.refresh(member)
    return member


@app.get("/venues", response_model=list[VenueResponse])
def list_venues(_: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[Venue]:
    return list(session.scalars(select(Venue).order_by(Venue.name)))


@app.post("/venues", response_model=VenueResponse, status_code=status.HTTP_201_CREATED)
def create_venue(payload: VenueCreate, _: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> Venue:
    venue = Venue(**payload.model_dump())
    session.add(venue)
    session.commit()
    session.refresh(venue)
    return venue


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
    session.commit()
    session.refresh(event)
    return event


@app.patch("/events/{event_id}", response_model=EventResponse)
def update_event(event_id: str, payload: EventUpdate, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> Event:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    if event.created_by != actor.id and actor.system_role not in (SystemRole.ADMIN, SystemRole.OPERATOR):
        raise HTTPException(status_code=403, detail="cannot edit another member's event")
    for field, value in payload.model_dump(exclude_none=True).items():
        setattr(event, field, value)
    session.commit()
    session.refresh(event)
    return event


@app.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: str, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> None:
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="event not found")
    if event.created_by != actor.id and actor.system_role not in (SystemRole.ADMIN, SystemRole.OPERATOR):
        raise HTTPException(status_code=403, detail="cannot delete another member's event")
    session.delete(event)
    session.commit()


@app.get("/events/{event_id}/attendance")
def get_attendance(event_id: str, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[dict[str, str | None]]:
    records = session.scalars(select(AttendanceRecord).where(AttendanceRecord.event_id == event_id))
    return [
        {
            "id": record.id,
            "event_id": record.event_id,
            "member_id": record.member_id,
            "status": record.status.value,
            "source": record.source.value,
            "confirmed_by": record.confirmed_by,
            "confirmed_at": record.confirmed_at.isoformat() if record.confirmed_at else None,
        }
        for record in records
    ]


@app.put("/events/{event_id}/attendance")
def save_attendance(event_id: str, payload: AttendanceBatch, actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> dict[str, int]:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    for item in payload.records:
        if session.get(Member, item.member_id) is None:
            raise HTTPException(status_code=404, detail=f"member not found: {item.member_id}")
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


@app.put("/events/{event_id}/duties/{duty_type}/assignments")
def set_duty_assignments(event_id: str, duty_type: DutyType, payload: DutyMembers, actor: Member = Depends(require_roles(SystemRole.ADMIN, SystemRole.OPERATOR)), session: Session = Depends(get_session)) -> dict[str, int]:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    member_ids = set(payload.member_ids)
    existing_member_ids = set(session.scalars(select(Member.id).where(Member.id.in_(member_ids)))) if member_ids else set()
    if existing_member_ids != member_ids:
        raise HTTPException(status_code=404, detail="one or more members not found")
    session.query(EventDutyAssignment).filter_by(event_id=event_id, duty_type=duty_type).delete()
    session.add_all(EventDutyAssignment(event_id=event_id, duty_type=duty_type, member_id=member_id, assigned_by=actor.id) for member_id in member_ids)
    session.commit()
    return {"assigned": len(member_ids)}


@app.post("/events/{event_id}/duties/fulfillments", status_code=status.HTTP_201_CREATED)
def add_duty_fulfillment(event_id: str, payload: DutyFulfillmentCreate, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> DutyFulfillmentResponse:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    if session.get(Member, payload.member_id) is None:
        raise HTTPException(status_code=404, detail="member not found")
    fulfillment = EventDutyFulfillment(event_id=event_id, duty_type=payload.duty_type, member_id=payload.member_id, recorded_by=actor.id)
    session.add(fulfillment)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="fulfillment already recorded") from error
    session.refresh(fulfillment)
    return DutyFulfillmentResponse.model_validate(fulfillment)


@app.delete("/events/{event_id}/duties/fulfillments/{fulfillment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_duty_fulfillment(event_id: str, fulfillment_id: str, actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> None:
    fulfillment = session.get(EventDutyFulfillment, fulfillment_id)
    if fulfillment is None or fulfillment.event_id != event_id:
        raise HTTPException(status_code=404, detail="fulfillment not found")
    if fulfillment.recorded_by != actor.id and actor.system_role not in (SystemRole.ADMIN, SystemRole.OPERATOR):
        raise HTTPException(status_code=403, detail="cannot remove another member's record")
    session.delete(fulfillment)
    session.commit()


@app.post("/events/{event_id}/photos", status_code=status.HTTP_201_CREATED)
async def upload_event_photo(event_id: str, file: UploadFile = File(...), actor: Member = Depends(current_member), session: Session = Depends(get_session)) -> dict[str, str]:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=415, detail="image files only")
    suffix = Path(file.filename or "photo.jpg").suffix or ".jpg"
    key = f"{event_id}/{uuid4()}{suffix.lower()}"
    destination = Path("uploads") / key
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(await file.read())
    photo = EventPhoto(event_id=event_id, storage_key=key, uploaded_by=actor.id)
    session.add(photo)
    session.commit()
    return {"id": photo.id, "storage_key": key}


@app.get("/events/{event_id}/photos", response_model=list[EventPhotoResponse])
def list_event_photos(event_id: str, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[EventPhoto]:
    if session.get(Event, event_id) is None:
        raise HTTPException(status_code=404, detail="event not found")
    return list(session.scalars(select(EventPhoto).where(EventPhoto.event_id == event_id).order_by(EventPhoto.created_at.desc())))


@app.get("/statistics/attendance")
def attendance_statistics(year: int, month: int, _: Member = Depends(current_member), session: Session = Depends(get_session)) -> list[dict[str, object]]:
    from datetime import timezone
    start = datetime(year, month, 1, tzinfo=timezone.utc)
    end = datetime(year + (month == 12), month % 12 + 1, 1, tzinfo=timezone.utc)
    events = list(session.scalars(select(Event).where(Event.start_at >= start, Event.start_at < end)))
    records = list(session.scalars(select(AttendanceRecord)))
    result = []
    for member in session.scalars(select(Member)):
        member_records = {record.event_id: record.status for record in records if record.member_id == member.id}
        rate = calculate_attendance_rate(member.joined_at, member.exclude_from_attendance_rate, [(event.id, event.start_at.date(), event.is_official_attendance, event.status) for event in events], member_records)
        result.append({"member_id": member.id, "eligible_events": rate.eligible_events, "attended_events": rate.attended_events, "attendance_rate": rate.rate})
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
