from datetime import date

import cv2
import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import main
from app.database import Base
from app.face_labeling import DetectedFace, resolve_source_photo
from app.main import app, get_session
from app.models import Account, Member, SystemRole
from app.security import hash_password


def make_client() -> tuple[TestClient, Session]:
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = Session(engine)

    def override_session():
        yield session

    app.dependency_overrides[get_session] = override_session
    return TestClient(app), session


def add_account(session: Session, name: str, login_id: str, role: SystemRole) -> Member:
    member = Member(name=name, joined_at=date(2024, 1, 1), system_role=role)
    session.add(member)
    session.flush()
    session.add(Account(
        member_id=member.id,
        login_id=login_id,
        password_hash=hash_password("password123"),
        must_change_password=False,
    ))
    session.commit()
    return member


def headers(client: TestClient, login_id: str) -> dict[str, str]:
    response = client.post("/auth/login", json={"login_id": login_id, "password": "password123"})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_source_photo_resolution_blocks_path_traversal(tmp_path) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    try:
        resolve_source_photo(dataset, "../private.jpg")
    except ValueError:
        pass
    else:
        raise AssertionError("path traversal must be rejected")


def test_admin_can_import_detect_and_label_but_member_cannot(tmp_path, monkeypatch) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    image_path = dataset / "group.jpg"
    assert cv2.imwrite(str(image_path), np.zeros((80, 120, 3), dtype=np.uint8))
    monkeypatch.setattr(main, "face_dataset_path", lambda: dataset)
    monkeypatch.setattr(main, "face_labeling_enabled", lambda: True)
    monkeypatch.setattr(main, "detect_faces", lambda *_: [DetectedFace(10, 12, 30, 32, 0.98)])

    client, session = make_client()
    try:
        add_account(session, "관리자", "admin", SystemRole.ADMIN)
        member = add_account(session, "회원", "member", SystemRole.MEMBER)
        admin_headers = headers(client, "admin")
        member_headers = headers(client, "member")

        assert client.post("/face-labeling/import", headers=member_headers).status_code == 403
        imported = client.post("/face-labeling/import", headers=admin_headers)
        assert imported.status_code == 200
        assert imported.json() == {"found": 1, "imported": 1, "failed": 0}

        detected = client.post("/face-labeling/detect-all", headers=admin_headers)
        assert detected.status_code == 200
        assert detected.json()["detected"] == 1
        photo = client.get("/face-labeling/photos", headers=admin_headers).json()[0]
        annotation = photo["annotations"][0]
        saved = client.put(
            f"/face-labeling/photos/{photo['id']}/annotations/{annotation['id']}",
            headers=admin_headers,
            json={"member_id": member.id, "label_status": "LABELED"},
        )
        assert saved.status_code == 200
        assert saved.json()["member_id"] == member.id
        assert saved.json()["label_status"] == "LABELED"
    finally:
        app.dependency_overrides.clear()
        session.close()
