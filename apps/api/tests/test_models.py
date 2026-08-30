from datetime import date, datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.models import Event, EventType, Member, SystemRole


def make_session() -> Session:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_member_nickname_is_unique() -> None:
    session = make_session()
    session.add_all(
        [
            Member(name="김민수", nickname="민수", joined_at=date(2026, 1, 1)),
            Member(name="이민수", nickname="민수", joined_at=date(2026, 1, 1)),
        ]
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
    else:
        raise AssertionError("duplicate nicknames must be rejected")


def test_multiple_members_can_have_no_nickname() -> None:
    session = make_session()
    session.add_all(
        [
            Member(name="김신규", nickname=None, joined_at=date(2026, 1, 1)),
            Member(name="이신규", nickname=None, joined_at=date(2026, 1, 1)),
        ]
    )
    session.commit()
    assert session.query(Member).count() == 2


def test_event_can_be_official_lesson() -> None:
    session = make_session()
    admin = Member(name="관리자", nickname="admin", joined_at=date(2026, 1, 1), system_role=SystemRole.ADMIN)
    session.add(admin)
    session.flush()
    event = Event(
        title="수요일 훈련 및 강습",
        event_type=EventType.TRAINING,
        start_at=datetime(2026, 9, 2, 20, tzinfo=timezone.utc),
        end_at=datetime(2026, 9, 2, 22, tzinfo=timezone.utc),
        is_official_attendance=True,
        lesson_enabled=True,
        created_by=admin.id,
    )
    session.add(event)
    session.commit()
    saved = session.get(Event, event.id)
    assert saved is not None
    assert saved.is_official_attendance is True
    assert saved.lesson_enabled is True
