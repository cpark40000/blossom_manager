from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.main import app, get_session
from app.models import Account, AttendanceRecord, DefaultDutyAssignment, EventDutyAssignment, EventDutyFulfillment, EventPhoto, Member, MemberPosition, MemberStatus, SystemRole
from app.security import hash_password


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = Session(engine)

    def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    return TestClient(app), session


def add_account(
    session: Session,
    *,
    name: str,
    nickname: str | None,
    login_id: str,
    role: SystemRole,
) -> Member:
    member = Member(name=name, nickname=nickname, joined_at=date(2026, 8, 1), system_role=role)
    session.add(member)
    session.flush()
    session.add(
        Account(
            member_id=member.id,
            login_id=login_id,
            password_hash=hash_password("password123"),
            must_change_password=False,
        )
    )
    session.commit()
    return member


def auth_headers(client: TestClient, login_id: str) -> dict[str, str]:
    response = client.post("/auth/login", json={"login_id": login_id, "password": "password123"})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_admin_can_complete_event_and_attendance_flow() -> None:
    client, session = make_client()
    try:
        admin = add_account(
            session,
            name="관리자",
            nickname="관리자",
            login_id="admin",
            role=SystemRole.ADMIN,
        )
        member = add_account(
            session,
            name="김멤버",
            nickname="멤버",
            login_id="member",
            role=SystemRole.MEMBER,
        )
        low_score_member = add_account(
            session,
            name="낮은 점수 회원",
            nickname="낮은점수",
            login_id="low-score",
            role=SystemRole.MEMBER,
        )
        next_captain_member = add_account(
            session,
            name="다음 주장",
            nickname="다음주장",
            login_id="next-captain",
            role=SystemRole.MEMBER,
        )
        headers = auth_headers(client, "admin")

        default_duty = client.put(
            "/duties/defaults/WATER",
            headers=headers,
            json={"member_ids": [low_score_member.id]},
        )
        assert default_duty.status_code == 200
        assert default_duty.json()["member_ids"] == [low_score_member.id]
        saved_default = session.scalar(select(DefaultDutyAssignment).where(
            DefaultDutyAssignment.duty_type == "WATER",
            DefaultDutyAssignment.member_id == low_score_member.id,
        ))
        assert saved_default is not None
        default_vest = client.put(
            "/duties/defaults/VEST",
            headers=headers,
            json={"member_ids": [member.id]},
        )
        assert default_vest.status_code == 200

        me = client.get("/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["member"]["system_role"] == "ADMIN"

        duplicate_member = client.post(
            "/members",
            headers=headers,
            json={
                "name": "중복 회원", "nickname": "멤버", "joined_at": "2026-08-01",
                "login_id": "010-1111-1111",
            },
        )
        assert duplicate_member.status_code == 409

        pending_member = client.post(
            "/members",
            headers=headers,
            json={"name": "전화번호 미정 회원"},
        )
        assert pending_member.status_code == 201
        assert session.scalar(select(Account).where(Account.member_id == pending_member.json()["id"])) is None

        captain = client.post(
            f"/members/{member.id}/positions",
            headers=headers,
            json={"position": "CAPTAIN", "started_at": "2026-01-01"},
        )
        assert captain.status_code == 201
        next_captain = client.put(
            f"/members/{next_captain_member.id}/position",
            headers=headers,
            json={"position": "CAPTAIN"},
        )
        assert next_captain.status_code == 200
        positions = client.get("/positions", headers=headers).json()
        prior = next(item for item in positions if item["id"] == captain.json()["id"])
        assert prior["ended_at"] == (date.today() - timedelta(days=1)).isoformat()
        refreshed_members = client.get("/members", headers=headers).json()
        assert next(item for item in refreshed_members if item["id"] == member.id)["system_role"] == "MEMBER"
        assert next(item for item in refreshed_members if item["id"] == next_captain_member.id)["system_role"] == "OPERATOR"
        assert client.put(
            f"/members/{admin.id}/position", headers=headers, json={"position": "PRESIDENT"}
        ).status_code == 409
        assert client.post(
            f"/members/{member.id}/positions",
            headers=headers,
            json={"position": "DIRECTOR", "started_at": date.today().isoformat()},
        ).status_code == 409

        created = client.post(
            "/events",
            headers=headers,
            json={
                "title": "수요일 훈련",
                "event_type": "TRAINING",
                "start_at": "2026-09-02T20:00:00+09:00",
                "end_at": "2026-09-02T22:00:00+09:00",
                "venue_text": "블라썸 풋살장",
                "description": "수정 전 메모",
                "is_official_attendance": True,
                "lesson_enabled": True,
            },
        )
        assert created.status_code == 201
        assert created.json()["start_at"] == "2026-09-02T11:00:00Z"
        event_id = created.json()["id"]
        automatic_assignment = session.scalar(select(EventDutyAssignment).where(
            EventDutyAssignment.event_id == event_id,
            EventDutyAssignment.duty_type == "WATER",
            EventDutyAssignment.member_id == low_score_member.id,
        ))
        assert automatic_assignment is not None
        updated = client.patch(
            f"/events/{event_id}",
            headers=headers,
            json={"venue_text": "나노파크", "description": None},
        )
        assert updated.status_code == 200
        assert updated.json()["venue_text"] == "나노파크"
        assert updated.json()["description"] is None

        duplicate = client.post(
            "/events",
            headers=headers,
            json={
                "title": "수요일 훈련",
                "event_type": "TRAINING",
                "start_at": "2026-09-02T20:00:00+09:00",
                "end_at": "2026-09-02T22:00:00+09:00",
            },
        )
        assert duplicate.status_code == 409

        listed = client.get(
            "/events?from_at=2026-09-01T00:00:00%2B09:00&to_at=2026-10-01T00:00:00%2B09:00",
            headers=headers,
        )
        assert [event["id"] for event in listed.json()] == [event_id]

        saved = client.put(
            f"/events/{event_id}/attendance",
            headers=headers,
            json={"confirm": True, "records": [{"member_id": member.id, "status": "PRESENT"}, {"member_id": admin.id, "status": "PRESENT"}]},
        )
        assert saved.status_code == 200
        record = session.scalar(select(AttendanceRecord).where(AttendanceRecord.event_id == event_id, AttendanceRecord.member_id == member.id))
        assert record is not None
        assert record.confirmed_by == admin.id
        assert record.confirmed_at is not None

        member_headers = auth_headers(client, "member")
        low_score_headers = auth_headers(client, "low-score")
        forbidden_default = client.put(
            "/duties/defaults/WATER",
            headers=low_score_headers,
            json={"member_ids": [member.id]},
        )
        assert forbidden_default.status_code == 403
        privileged_account = client.post(
            "/members",
            headers=member_headers,
            json={
                "name": "권한 상승", "nickname": "권한상승", "joined_at": "2026-08-01",
                "system_role": "ADMIN", "login_id": "010-2222-2222",
            },
        )
        assert privileged_account.status_code == 403
        fulfilled = client.put(
            f"/events/{event_id}/duties/WATER/fulfillments",
            headers=low_score_headers,
            json={"member_ids": [member.id]},
        )
        assert fulfilled.status_code == 200
        assert fulfilled.json()["recorded"] == 1
        overview = client.get(f"/events/{event_id}/duties", headers=headers).json()
        assert len(overview["assignments"]) == 2
        assert len(overview["fulfillments"]) == 1
        stats = client.get("/statistics/duties", headers=headers).json()
        member_stats = next(item for item in stats if item["member_id"] == member.id)
        assert member_stats["assigned"]["VEST"] == 1
        assert member_stats["fulfilled"]["WATER"] == 1
        assert member_stats["substituted"]["WATER"] == 1

        award = client.get("/awards/attendance?year=2026&month=9", headers=headers)
        assert award.status_code == 200
        candidate = next(item for item in award.json()["candidates"] if item["member_id"] == member.id)
        assert candidate["score"] == 1.5
        assert candidate["selectable"] is True
        tied_leaders = [item for item in award.json()["candidates"] if item["score"] == 1.5]
        assert {item["rank"] for item in tied_leaders} == {1}
        assert all(item["is_tied"] for item in tied_leaders)
        invalid_decision = client.put(
            "/awards/attendance/2026/9",
            headers=headers,
            json={"member_ids": [low_score_member.id], "decision_reason": "낮은 순위 선택 시도"},
        )
        assert invalid_decision.status_code == 422
        decided = client.put(
            "/awards/attendance/2026/9",
            headers=headers,
            json={"member_ids": [member.id, admin.id], "decision_reason": "당월과 전달 점수가 모두 동점"},
        )
        assert decided.status_code == 200
        saved_award = client.get("/awards/attendance?year=2026&month=9", headers=headers).json()
        assert {item["member_id"] for item in saved_award["winners"]} == {member.id, admin.id}
        assert {item["award_type"] for item in saved_award["winners"]} == {"CO_WINNER"}
        award_history = client.get("/awards/attendance/history", headers=headers)
        assert award_history.status_code == 200
        assert award_history.json()[0]["year"] == 2026
        assert award_history.json()[0]["month"] == 9
        assert award_history.json()[0]["period_start"] == "2026-08-21"
        assert award_history.json()[0]["period_end"] == "2026-09-20"
        assert {item["member_name"] for item in award_history.json()[0]["winners"]} == {"김멤버", "관리자"}
        october = client.get("/awards/attendance?year=2026&month=10", headers=headers).json()
        cooled_down = next(item for item in october["candidates"] if item["member_id"] == member.id)
        assert cooled_down["exclusion_reason"] == "COOLDOWN"
        assert client.delete("/awards/attendance/2026/9", headers=low_score_headers).status_code == 403
        cancelled_award = client.delete("/awards/attendance/2026/9", headers=headers)
        assert cancelled_award.status_code == 200
        assert cancelled_award.json()["deleted"] == 2
        assert client.get("/awards/attendance?year=2026&month=9", headers=headers).json()["winners"] == []
        assert client.get("/awards/attendance/history", headers=headers).json() == []

        dashboard = client.get("/dashboard", headers=headers)
        assert dashboard.status_code == 200
        assert dashboard.json()["attendance_unconfirmed"] == 1
        assert "upcoming_events" in dashboard.json()
        assert event_id in {event["id"] for event in dashboard.json()["unconfirmed_events"]}
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_member_cannot_confirm_attendance() -> None:
    client, session = make_client()
    try:
        member = add_account(
            session,
            name="일반 회원",
            nickname="일반",
            login_id="member",
            role=SystemRole.MEMBER,
        )
        headers = auth_headers(client, "member")
        event = client.post(
            "/events",
            headers=headers,
            json={
                "title": "자율 훈련",
                "event_type": "TRAINING",
                "start_at": datetime(2026, 9, 3, 20, tzinfo=timezone.utc).isoformat(),
                "end_at": datetime(2026, 9, 3, 22, tzinfo=timezone.utc).isoformat(),
            },
        ).json()

        response = client.put(
            f"/events/{event['id']}/attendance",
            headers=headers,
            json={"records": [{"member_id": member.id, "status": "PRESENT"}]},
        )
        assert response.status_code == 403
        assert client.get("/photos/missing/content", headers=headers).status_code == 403
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_attendance_rejects_empty_duplicate_and_missing_event_requests() -> None:
    client, session = make_client()
    try:
        add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        member = add_account(session, name="회원", nickname="회원", login_id="member", role=SystemRole.MEMBER)
        headers = auth_headers(client, "admin")
        start = datetime.now(timezone.utc) - timedelta(days=1)
        event = client.post(
            "/events",
            headers=headers,
            json={
                "title": "출석 경계 검증",
                "event_type": "TRAINING",
                "start_at": start.isoformat(),
                "end_at": (start + timedelta(hours=2)).isoformat(),
                "is_official_attendance": True,
            },
        ).json()

        assert client.put(
            f"/events/{event['id']}/attendance",
            headers=headers,
            json={"records": []},
        ).status_code == 422
        duplicate = client.put(
            f"/events/{event['id']}/attendance",
            headers=headers,
            json={
                "records": [
                    {"member_id": member.id, "status": "PRESENT"},
                    {"member_id": member.id, "status": "ABSENT"},
                ]
            },
        )
        assert duplicate.status_code == 422
        assert session.query(AttendanceRecord).filter_by(event_id=event["id"]).count() == 0
        assert client.get(
            "/events/missing-event/attendance", headers=headers
        ).status_code == 404
        assert client.put(
            f"/events/{event['id']}/duties/WATER/fulfillments",
            headers=headers,
            json={"member_ids": []},
        ).status_code == 422
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_future_event_rejects_attendance_and_duty_fulfillment() -> None:
    client, session = make_client()
    try:
        admin = add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        member = add_account(session, name="일반 회원", nickname="일반", login_id="member", role=SystemRole.MEMBER)
        admin_headers = auth_headers(client, "admin")
        member_headers = auth_headers(client, "member")
        start_at = datetime.now(timezone.utc) + timedelta(days=2)
        event = client.post(
            "/events",
            headers=admin_headers,
            json={
                "title": "미래 훈련",
                "event_type": "TRAINING",
                "start_at": start_at.isoformat(),
                "end_at": (start_at + timedelta(hours=2)).isoformat(),
            },
        ).json()
        fixed_duty = client.put(
            "/duties/defaults/WATER",
            headers=admin_headers,
            json={"member_ids": [member.id]},
        )
        assert fixed_duty.status_code == 200
        assert session.scalar(select(EventDutyAssignment).where(
            EventDutyAssignment.event_id == event["id"],
            EventDutyAssignment.duty_type == "WATER",
            EventDutyAssignment.member_id == member.id,
        )) is not None

        attendance = client.put(
            f"/events/{event['id']}/attendance",
            headers=admin_headers,
            json={"confirm": True, "records": [{"member_id": member.id, "status": "PRESENT"}]},
        )
        assert attendance.status_code == 409

        fulfillment = client.post(
            f"/events/{event['id']}/duties/fulfillments",
            headers=member_headers,
            json={"member_id": member.id, "duty_type": "WATER"},
        )
        assert fulfillment.status_code == 409
        bulk_fulfillment = client.put(
            f"/events/{event['id']}/duties/WATER/fulfillments",
            headers=member_headers,
            json={"member_ids": [member.id]},
        )
        assert bulk_fulfillment.status_code == 409

        existing = EventDutyFulfillment(
            event_id=event["id"],
            duty_type="WATER",
            member_id=member.id,
            recorded_by=admin.id,
        )
        session.add(existing)
        session.commit()
        deletion = client.delete(
            f"/events/{event['id']}/duties/fulfillments/{existing.id}",
            headers=admin_headers,
        )
        assert deletion.status_code == 409
        assert session.get(EventDutyFulfillment, existing.id) is not None
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_protected_api_requires_login() -> None:
    client, session = make_client()
    try:
        assert client.get("/events").status_code == 401
        assert client.get("/members").status_code == 401
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_member_can_replace_temporary_password() -> None:
    client, session = make_client()
    try:
        member = add_account(session, name="신규 회원", nickname="신규", login_id="new-member", role=SystemRole.MEMBER)
        account = session.scalar(select(Account).where(Account.member_id == member.id))
        assert account is not None
        account.must_change_password = True
        session.commit()
        headers = auth_headers(client, "new-member")
        assert client.get("/events", headers=headers).status_code == 403

        wrong = client.post(
            "/auth/change-password",
            headers=headers,
            json={"current_password": "wrong-password", "new_password": "new-password123"},
        )
        assert wrong.status_code == 400
        changed = client.post(
            "/auth/change-password",
            headers=headers,
            json={"current_password": "password123", "new_password": "new-password123"},
        )
        assert changed.status_code == 204
        session.refresh(account)
        assert account.must_change_password is False
        assert client.get("/events", headers=headers).status_code == 200
        assert client.post("/auth/login", json={"login_id": "new-member", "password": "password123"}).status_code == 401
        assert client.post("/auth/login", json={"login_id": "new-member", "password": "new-password123"}).status_code == 200
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_admin_issues_phone_account_and_member_sets_unique_nickname() -> None:
    client, session = make_client()
    try:
        admin = add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        existing = add_account(session, name="기존 회원", nickname="해바라기", login_id="existing", role=SystemRole.MEMBER)
        headers = auth_headers(client, "admin")

        issued = client.post(
            "/members",
            headers=headers,
            json={"name": "김블라썸", "login_id": "010-1234-5678"},
        )
        assert issued.status_code == 201
        issued_member = issued.json()
        assert issued_member["nickname"] is None
        assert issued_member["joined_at"] == date.today().isoformat()

        second = client.post(
            "/members",
            headers=headers,
            json={"name": "이블라썸", "login_id": "010-8765-4321"},
        )
        assert second.status_code == 201
        assert second.json()["nickname"] is None

        login = client.post("/auth/login", json={"login_id": "01012345678", "password": "1234"})
        assert login.status_code == 200
        assert login.json()["must_change_password"] is False
        member_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        assert client.get("/events", headers=member_headers).status_code == 200

        unavailable = client.get(
            f"/members/nickname-availability?nickname=해바라기&exclude_member_id={issued_member['id']}",
            headers=member_headers,
        )
        assert unavailable.json() == {"available": False}
        assert client.patch(
            f"/members/{issued_member['id']}", headers=member_headers, json={"nickname": "해바라기"}
        ).status_code == 409

        available = client.get(
            f"/members/nickname-availability?nickname=블라썸&exclude_member_id={issued_member['id']}",
            headers=member_headers,
        )
        assert available.json() == {"available": True}
        updated = client.patch(
            f"/members/{issued_member['id']}", headers=member_headers, json={"nickname": " 블라썸 "}
        )
        assert updated.status_code == 200
        assert updated.json()["nickname"] == "블라썸"
        assert client.patch(
            f"/members/{existing.id}", headers=member_headers, json={"nickname": "다른닉네임"}
        ).status_code == 403
        assert client.patch(
            f"/members/{issued_member['id']}", headers=member_headers, json={"name": "이름변경"}
        ).status_code == 403

        duplicate_phone = client.post(
            "/members", headers=headers, json={"name": "중복 번호", "login_id": "010 1234 5678"}
        )
        assert duplicate_phone.status_code == 409
        assert admin.id != issued_member["id"]
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_existing_member_can_receive_phone_account_later() -> None:
    client, session = make_client()
    try:
        add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        ordinary_member = add_account(
            session,
            name="일반 회원",
            nickname="일반",
            login_id="ordinary",
            role=SystemRole.MEMBER,
        )
        pending_member = Member(
            name="전화번호 미정",
            nickname=None,
            joined_at=date(2026, 9, 1),
            system_role=SystemRole.MEMBER,
        )
        session.add(pending_member)
        session.commit()
        admin_headers = auth_headers(client, "admin")

        accounts = client.get("/member-accounts", headers=admin_headers)
        assert accounts.status_code == 200
        assert pending_member.id not in {item["member_id"] for item in accounts.json()}

        issued = client.post(
            f"/members/{pending_member.id}/account",
            headers=admin_headers,
            json={"login_id": "010-1234-5678"},
        )
        assert issued.status_code == 201
        assert issued.json() == {
            "member_id": pending_member.id,
            "login_id": "01012345678",
            "status": "ACTIVE",
        }
        assert client.post(
            "/auth/login", json={"login_id": "01012345678", "password": "1234"}
        ).status_code == 200
        assert client.post(
            f"/members/{pending_member.id}/account",
            headers=admin_headers,
            json={"login_id": "01099999999"},
        ).status_code == 409

        member_headers = auth_headers(client, "ordinary")
        assert client.get("/member-accounts", headers=member_headers).status_code == 403
        another_pending = Member(
            name="다른 미발급 회원",
            nickname=None,
            joined_at=date(2026, 9, 1),
            system_role=SystemRole.MEMBER,
        )
        session.add(another_pending)
        session.commit()
        assert client.post(
            f"/members/{another_pending.id}/account",
            headers=member_headers,
            json={"login_id": "01099999999"},
        ).status_code == 403
        assert ordinary_member.id != pending_member.id
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_only_admin_can_reset_an_active_member_password() -> None:
    client, session = make_client()
    try:
        add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        add_account(session, name="운영진", nickname="운영진", login_id="operator", role=SystemRole.OPERATOR)
        member = add_account(session, name="회원", nickname="회원", login_id="member", role=SystemRole.MEMBER)
        admin_headers = auth_headers(client, "admin")
        operator_headers = auth_headers(client, "operator")

        assert client.post(
            f"/members/{member.id}/account/reset-password", headers=operator_headers
        ).status_code == 403
        reset = client.post(
            f"/members/{member.id}/account/reset-password", headers=admin_headers
        )
        assert reset.status_code == 204
        assert client.post(
            "/auth/login", json={"login_id": "member", "password": "password123"}
        ).status_code == 401
        assert client.post(
            "/auth/login", json={"login_id": "member", "password": "1234"}
        ).status_code == 200

        member.status = MemberStatus.LEFT
        session.commit()
        assert client.post(
            f"/members/{member.id}/account/reset-password", headers=admin_headers
        ).status_code == 409
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_attendance_statistics_only_lists_active_members() -> None:
    client, session = make_client()
    try:
        add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        active = add_account(session, name="활동 회원", nickname="활동", login_id="active", role=SystemRole.MEMBER)
        resting = add_account(session, name="휴식 회원", nickname="휴식", login_id="resting", role=SystemRole.MEMBER)
        inactive = add_account(session, name="비활성 회원", nickname="비활성", login_id="inactive", role=SystemRole.MEMBER)
        left = add_account(session, name="탈퇴 회원", nickname="탈퇴", login_id="left", role=SystemRole.MEMBER)
        resting.status = MemberStatus.RESTING
        inactive.status = MemberStatus.INACTIVE
        left.status = MemberStatus.LEFT
        session.commit()

        stats = client.get(
            "/statistics/attendance?year=2026&month=9",
            headers=auth_headers(client, "admin"),
        )
        assert stats.status_code == 200
        member_ids = {item["member_id"] for item in stats.json()}
        assert active.id in member_ids
        assert resting.id not in member_ids
        assert inactive.id not in member_ids
        assert left.id not in member_ids
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_photo_upload_is_limited_and_content_is_operator_only(tmp_path, monkeypatch) -> None:
    client, session = make_client()
    try:
        admin = add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        member = add_account(session, name="일반 회원", nickname="일반", login_id="member", role=SystemRole.MEMBER)
        admin_headers = auth_headers(client, "admin")
        member_headers = auth_headers(client, "member")
        assert client.put(
            "/duties/defaults/VEST",
            headers=admin_headers,
            json={"member_ids": [member.id]},
        ).status_code == 200
        start_at = datetime.now(timezone.utc) - timedelta(days=2)
        event = client.post(
            "/events",
            headers=admin_headers,
            json={
                "title": "사진 업로드 검증", "event_type": "TRAINING",
                "start_at": start_at.isoformat(), "end_at": (start_at + timedelta(hours=2)).isoformat(),
            },
        ).json()
        monkeypatch.setenv("LOCAL_STORAGE_PATH", str(tmp_path))
        monkeypatch.setenv("MAX_PHOTO_BYTES", "100")
        uploaded = client.post(
            f"/events/{event['id']}/photos",
            headers=member_headers,
            files={"file": ("team.png", b"\x89PNG\r\n\x1a\n", "image/png")},
        )
        assert uploaded.status_code == 201
        photo_id = uploaded.json()["id"]
        assert len(client.get(f"/events/{event['id']}/photos", headers=member_headers).json()) == 1
        assert client.get(f"/photos/{photo_id}/content", headers=admin_headers).status_code == 200
        assert client.get(f"/photos/{photo_id}/content", headers=member_headers).status_code == 403

        monkeypatch.setenv("MAX_PHOTO_BYTES", "4")
        too_large = client.post(
            f"/events/{event['id']}/photos",
            headers=member_headers,
            files={"file": ("large.png", b"12345", "image/png")},
        )
        assert too_large.status_code == 413

        assert client.put(
            f"/events/{event['id']}/attendance",
            headers=admin_headers,
            json={"confirm": True, "records": [{"member_id": member.id, "status": "PRESENT"}]},
        ).status_code == 200
        assert client.post(
            f"/events/{event['id']}/duties/fulfillments",
            headers=member_headers,
            json={"member_id": member.id, "duty_type": "VEST"},
        ).status_code == 201

        deleted = client.delete(f"/events/{event['id']}", headers=admin_headers)
        assert deleted.status_code == 204
        assert client.get(f"/events/{event['id']}", headers=admin_headers).status_code == 404
        assert session.query(AttendanceRecord).filter_by(event_id=event["id"]).count() == 0
        assert session.query(EventDutyAssignment).filter_by(event_id=event["id"]).count() == 0
        assert session.query(EventDutyFulfillment).filter_by(event_id=event["id"]).count() == 0
        assert session.query(EventPhoto).filter_by(event_id=event["id"]).count() == 0
        assert not (tmp_path / uploaded.json()["storage_key"]).exists()
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_korean_month_boundary_is_used_for_statistics() -> None:
    client, session = make_client()
    try:
        add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        member = add_account(session, name="월초 가입", nickname="월초", login_id="month-start", role=SystemRole.MEMBER)
        member.joined_at = date(2026, 9, 1)
        session.commit()
        headers = auth_headers(client, "admin")
        event = client.post(
            "/events",
            headers=headers,
            json={
                "title": "9월 첫 일정", "event_type": "TRAINING",
                "start_at": "2026-09-01T00:30:00+09:00", "end_at": "2026-09-01T02:30:00+09:00",
                "is_official_attendance": True,
            },
        ).json()
        assert event["start_at"] == "2026-08-31T15:30:00Z"
        assert client.put(
            f"/events/{event['id']}/attendance",
            headers=headers,
            json={"confirm": True, "records": [{"member_id": member.id, "status": "PRESENT"}]},
        ).status_code == 200
        stats = client.get("/statistics/attendance?year=2026&month=9", headers=headers).json()
        member_stats = next(item for item in stats if item["member_id"] == member.id)
        assert member_stats["eligible_events"] == 1
        assert member_stats["attended_events"] == 1
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_attendance_statistics_include_attended_dates_and_points() -> None:
    client, session = make_client()
    try:
        add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        member = add_account(session, name="상세 회원", nickname="상세", login_id="detail", role=SystemRole.MEMBER)
        headers = auth_headers(client, "admin")
        events = []
        for title, start_at, lesson_enabled in [
            ("일반 훈련", "2026-09-01T19:00:00+09:00", False),
            ("강습 훈련", "2026-09-07T19:00:00+09:00", True),
        ]:
            event = client.post(
                "/events",
                headers=headers,
                json={
                    "title": title,
                    "event_type": "TRAINING",
                    "start_at": start_at,
                    "end_at": start_at.replace("19:00", "21:00"),
                    "is_official_attendance": True,
                    "lesson_enabled": lesson_enabled,
                },
            ).json()
            events.append(event)
            assert client.put(
                f"/events/{event['id']}/attendance",
                headers=headers,
                json={"confirm": True, "records": [{"member_id": member.id, "status": "PRESENT"}]},
            ).status_code == 200

        stats = client.get("/statistics/attendance?year=2026&month=9", headers=headers).json()
        member_stats = next(item for item in stats if item["member_id"] == member.id)
        assert member_stats["eligible_events"] == 2
        assert member_stats["attended_events"] == 2
        assert member_stats["attendance_details"] == [
            {"date": "2026-09-01", "points": 1.0},
            {"date": "2026-09-07", "points": 1.5},
        ]
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_resting_member_can_be_recorded_for_attendance_but_is_excluded_from_statistics_and_duties() -> None:
    client, session = make_client()
    try:
        admin = add_account(session, name="관리자", nickname="관리자", login_id="admin", role=SystemRole.ADMIN)
        member = add_account(session, name="휴식 회원", nickname="휴식", login_id="resting", role=SystemRole.MEMBER)
        operator = add_account(session, name="운영진", nickname="운영진", login_id="operator", role=SystemRole.OPERATOR)
        headers = auth_headers(client, "admin")
        assert client.put(
            "/duties/defaults/WATER",
            headers=headers,
            json={"member_ids": [member.id]},
        ).status_code == 200

        future_start = datetime.now(timezone.utc) + timedelta(days=2)
        future_event = client.post(
            "/events",
            headers=headers,
            json={
                "title": "휴식 이후 미래 일정",
                "event_type": "TRAINING",
                "start_at": future_start.isoformat(),
                "end_at": (future_start + timedelta(hours=2)).isoformat(),
            },
        ).json()
        assert session.scalar(select(EventDutyAssignment).where(
            EventDutyAssignment.event_id == future_event["id"],
            EventDutyAssignment.member_id == member.id,
        )) is not None

        past_start = datetime.now(timezone.utc) - timedelta(days=2)
        past_event = client.post(
            "/events",
            headers=headers,
            json={
                "title": "휴식 상태 입력 검증",
                "event_type": "TRAINING",
                "start_at": past_start.isoformat(),
                "end_at": (past_start + timedelta(hours=2)).isoformat(),
            },
        ).json()
        paused = client.patch(
            f"/members/{member.id}", headers=headers, json={"status": "RESTING"}
        )
        assert paused.status_code == 200
        assert paused.json()["status"] == "RESTING"
        member_headers = auth_headers(client, "resting")
        assert session.scalar(select(DefaultDutyAssignment).where(
            DefaultDutyAssignment.member_id == member.id,
        )) is not None
        assert session.scalar(select(EventDutyAssignment).where(
            EventDutyAssignment.event_id == future_event["id"],
            EventDutyAssignment.member_id == member.id,
        )) is None

        attendance = client.put(
            f"/events/{past_event['id']}/attendance",
            headers=headers,
            json={"confirm": True, "records": [{"member_id": member.id, "status": "PRESENT"}]},
        )
        assert attendance.status_code == 200
        fulfillment = client.put(
            f"/events/{past_event['id']}/duties/WATER/fulfillments",
            headers=headers,
            json={"member_ids": [member.id]},
        )
        assert fulfillment.status_code == 409

        attendance_stats = client.get(
            f"/statistics/attendance?year={past_start.year}&month={past_start.month}",
            headers=headers,
        )
        assert attendance_stats.status_code == 200
        assert member.id not in {item["member_id"] for item in attendance_stats.json()}

        resumed = client.patch(
            f"/members/{member.id}", headers=headers, json={"status": "ACTIVE"}
        )
        assert resumed.status_code == 200
        assert session.scalar(select(EventDutyAssignment).where(
            EventDutyAssignment.event_id == future_event["id"],
            EventDutyAssignment.member_id == member.id,
        )) is not None

        admin_paused = client.patch(
            f"/members/{admin.id}", headers=headers, json={"status": "RESTING"}
        )
        assert admin_paused.status_code == 200
        assert client.get("/members", headers=headers).status_code == 200
        assert client.patch(
            f"/members/{admin.id}", headers=headers, json={"status": "ACTIVE"}
        ).status_code == 200

        assert client.patch(
            f"/members/{operator.id}", headers=member_headers, json={"status": "LEFT"}
        ).status_code == 403
        operator_headers = auth_headers(client, "operator")
        assigned_by_operator = client.put(
            f"/members/{member.id}/position",
            headers=operator_headers,
            json={"position": "CAPTAIN"},
        )
        assert assigned_by_operator.status_code == 200
        withdrawn = client.patch(
            f"/members/{member.id}", headers=operator_headers, json={"status": "LEFT"}
        )
        assert withdrawn.status_code == 200
        assert withdrawn.json()["status"] == "LEFT"
        assert withdrawn.json()["system_role"] == "MEMBER"
        assert session.scalar(select(MemberPosition).where(
            MemberPosition.member_id == member.id,
            MemberPosition.ended_at.is_(None),
        )) is None
        assert client.post(
            "/auth/login", json={"login_id": "resting", "password": "password123"}
        ).status_code == 401
        restored = client.patch(
            f"/members/{member.id}", headers=operator_headers, json={"status": "ACTIVE"}
        )
        assert restored.status_code == 200
        assert client.delete(
            f"/members/{member.id}/permanent", headers=operator_headers
        ).status_code == 409
        assert client.put(
            f"/events/{past_event['id']}/attendance",
            headers=headers,
            json={"confirm": True, "records": [{"member_id": member.id, "status": "PRESENT"}]},
        ).status_code == 200
        assert client.put(
            f"/events/{past_event['id']}/duties/WATER/fulfillments",
            headers=operator_headers,
            json={"member_ids": [member.id]},
        ).status_code == 200
        assert client.patch(
            f"/members/{member.id}", headers=operator_headers, json={"status": "LEFT"}
        ).status_code == 200
        permanently_deleted = client.delete(
            f"/members/{member.id}/permanent", headers=operator_headers
        )
        assert permanently_deleted.status_code == 204
        assert session.get(Member, member.id) is None
        assert session.scalar(select(Account).where(Account.member_id == member.id)) is None
        assert session.scalar(select(AttendanceRecord).where(AttendanceRecord.member_id == member.id)) is None
        assert session.scalar(select(DefaultDutyAssignment).where(DefaultDutyAssignment.member_id == member.id)) is None
        assert session.scalar(select(EventDutyAssignment).where(EventDutyAssignment.member_id == member.id)) is None
        assert session.scalar(select(EventDutyFulfillment).where(EventDutyFulfillment.member_id == member.id)) is None
    finally:
        app.dependency_overrides.clear()
        session.close()
