from datetime import date, datetime, timedelta, timezone
import json
import stat

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import face_labeling, main
from app.database import Base
from app.face_labeling import DetectedFace, FaceEmbeddingExample, TrainingFaceExample, predict_lbph_faces, predict_sface_faces, resolve_source_photo, train_lbph_model, train_sface_model
from app.main import app, get_session
from app.models import Account, AttendanceRecord, AttendanceSource, Event, EventPhoto, EventPhotoRecognition, EventType, FaceLearningFeedback, FaceModelStatus, FaceModelVersion, FaceRecognitionCandidate, FaceRecognitionStatus, FaceReviewStatus, Member, SystemRole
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


def test_admin_can_upload_training_photos_with_immediate_detection(tmp_path, monkeypatch) -> None:
    dataset = tmp_path / "dataset"
    monkeypatch.setattr(main, "face_dataset_path", lambda: dataset)
    monkeypatch.setattr(main, "face_labeling_enabled", lambda: True)
    monkeypatch.setattr(main, "detect_faces_in_image", lambda *_: [DetectedFace(10, 12, 30, 32, 0.98)])

    client, session = make_client()
    try:
        add_account(session, "관리자", "admin", SystemRole.ADMIN)
        add_account(session, "회원", "member", SystemRole.MEMBER)
        admin_headers = headers(client, "admin")
        member_headers = headers(client, "member")
        success, encoded = cv2.imencode(".jpg", np.zeros((80, 120, 3), dtype=np.uint8))
        assert success
        content = encoded.tobytes()

        assert client.post(
            "/face-labeling/photos",
            headers=member_headers,
            files={"file": ("group.jpg", content, "image/jpeg")},
        ).status_code == 403
        assert client.post(
            "/face-labeling/photos",
            headers=admin_headers,
            files={"file": ("group.gif", content, "image/gif")},
        ).status_code == 415

        uploaded = client.post(
            "/face-labeling/photos",
            headers=admin_headers,
            files={"file": ("group.jpg", content, "image/jpeg")},
        )
        assert uploaded.status_code == 201
        assert uploaded.json()["source_filename"] == "group.jpg"
        assert uploaded.json()["width"] == 120
        assert uploaded.json()["height"] == 80
        assert uploaded.json()["detection_completed_at"] is not None
        assert len(uploaded.json()["annotations"]) == 1
        assert (dataset / "group.jpg").read_bytes() == content

        duplicate = client.post(
            "/face-labeling/photos",
            headers=admin_headers,
            files={"file": ("group.jpg", content, "image/jpeg")},
        )
        assert duplicate.status_code == 201
        assert duplicate.json()["source_filename"] != "group.jpg"
        assert len(list(dataset.glob("group*.jpg"))) == 2
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_admin_can_import_detect_and_label_but_member_cannot(tmp_path, monkeypatch) -> None:
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    image_path = dataset / "group.jpg"
    assert cv2.imwrite(str(image_path), np.zeros((80, 120, 3), dtype=np.uint8))
    monkeypatch.setattr(main, "face_dataset_path", lambda: dataset)
    backup_path = tmp_path / "face-labels.json"
    monkeypatch.setattr(main, "face_label_backup_path", lambda: backup_path)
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
        monkeypatch.setattr(main, "collect_face_training_examples", lambda *_: [])
        monkeypatch.setattr(
            main,
            "train_sface_model",
            lambda *_: (
                "suggestions.sface.json",
                {
                    "algorithm": "SFACE_CENTROID",
                    "validation": {"recommended_threshold": 0.3},
                },
            ),
        )
        monkeypatch.setattr(
            main,
            "predict_sface_faces",
            lambda _image, faces, *_: [(face, member.id, 0.1) for face in faces],
        )
        assert client.post("/face-labeling/suggestions", headers=member_headers).status_code == 403
        suggestions = client.post("/face-labeling/suggestions", headers=admin_headers)
        assert suggestions.status_code == 200
        assert suggestions.json()["suggestions"] == [{
            "annotation_id": annotation["id"],
            "predicted_member_id": member.id,
            "distance": 0.1,
        }]
        manual = client.post(
            f"/face-labeling/photos/{photo['id']}/annotations",
            headers=admin_headers,
            json={"x": 60, "y": 12, "width": 24, "height": 24},
        )
        assert manual.status_code == 201
        assert manual.json()["is_manual"] is True
        assert client.delete(
            f"/face-labeling/photos/{photo['id']}/annotations/{annotation['id']}", headers=admin_headers
        ).status_code == 409
        assert client.delete(
            f"/face-labeling/photos/{photo['id']}/annotations/{manual.json()['id']}", headers=admin_headers
        ).status_code == 204
        assert client.post(
            f"/face-labeling/photos/{photo['id']}/annotations",
            headers=admin_headers,
            json={"x": 110, "y": 70, "width": 24, "height": 24},
        ).status_code == 422
        saved = client.put(
            f"/face-labeling/photos/{photo['id']}/annotations/{annotation['id']}",
            headers=admin_headers,
            json={"member_id": member.id, "label_status": "LABELED"},
        )
        assert saved.status_code == 200
        assert saved.json()["member_id"] == member.id
        assert saved.json()["label_status"] == "LABELED"
        assert backup_path.is_file()
        assert stat.S_IMODE(backup_path.stat().st_mode) == 0o600
        exported = client.get("/face-labeling/export", headers=admin_headers)
        assert exported.status_code == 200
        assert exported.json()["version"] == 1
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_lbph_model_artifacts_can_predict_training_identity(tmp_path) -> None:
    first = np.zeros((128, 128), dtype=np.uint8)
    second = np.zeros((128, 128), dtype=np.uint8)
    cv2.circle(first, (38, 64), 24, 255, -1)
    cv2.rectangle(second, (68, 36), (112, 92), 255, -1)
    examples = [TrainingFaceExample("member-a", f"a-{index}", first.copy()) for index in range(4)] + [TrainingFaceExample("member-b", f"b-{index}", second.copy()) for index in range(4)]
    filename, metadata = train_lbph_model(examples, tmp_path, "model")
    color = cv2.cvtColor(first, cv2.COLOR_GRAY2BGR)
    prediction = predict_lbph_faces(
        color,
        [DetectedFace(0, 0, 128, 128, 0.99)],
        tmp_path,
        filename,
        distance_threshold=1000,
    )[0]
    assert metadata["training_face_count"] == 8
    assert metadata["validation"]["validation_samples"] > 0
    assert prediction[1] == "member-a"


def test_sface_model_compares_classifiers_with_separated_embeddings(tmp_path) -> None:
    examples = []
    for index in range(4):
        first = np.asarray([1.0, 0.01 * index], dtype=np.float32)
        first /= np.linalg.norm(first)
        second = np.asarray([0.01 * index, 1.0], dtype=np.float32)
        second /= np.linalg.norm(second)
        examples.extend([
            FaceEmbeddingExample("member-a", f"a-{index}", first),
            FaceEmbeddingExample("member-b", f"b-{index}", second),
        ])
    filename, metadata = train_sface_model(examples, tmp_path, "sface-model")
    assert filename.endswith(".sface.json")
    assert (tmp_path / filename).is_file()
    assert stat.S_IMODE((tmp_path / filename).stat().st_mode) == 0o600
    assert metadata["training_face_count"] == 8
    assert metadata["validation"]["top1_accuracy"] == 1.0
    assert metadata["validation"]["precision"] == 1.0
    assert "recommended_margin" in metadata["validation"]
    assert metadata["validation"]["accepted_confusions"] == []
    assert set(metadata["classifier_comparison"]) == {
        "SFACE_CENTROID",
        "SFACE_NEAREST_SAMPLE",
        "SFACE_TOP3_SAMPLE_MEAN",
    }


def test_sface_model_uses_underrepresented_members_as_open_set_negatives(tmp_path) -> None:
    examples = []
    for index in range(4):
        examples.extend([
            FaceEmbeddingExample("member-a", f"a-{index}", np.asarray([1.0, 0.0], dtype=np.float32)),
            FaceEmbeddingExample("member-b", f"b-{index}", np.asarray([0.0, 1.0], dtype=np.float32)),
        ])
    ambiguous = np.asarray([1.0, 1.0], dtype=np.float32)
    ambiguous /= np.linalg.norm(ambiguous)
    examples.extend([
        FaceEmbeddingExample("member-with-too-few-labels", "unknown-1", ambiguous),
        FaceEmbeddingExample("member-with-too-few-labels", "unknown-2", ambiguous),
    ])

    _, metadata = train_sface_model(examples, tmp_path, "open-set-model")

    assert metadata["validation"]["unknown_validation_samples"] == 2
    assert metadata["validation"]["precision"] == 1.0
    assert metadata["validation"]["accepted_confusions"] == []


def test_sface_predictor_uses_selected_sample_classifier(tmp_path, monkeypatch) -> None:
    artifact = {
        "algorithm": "SFACE_NEAREST_SAMPLE",
        "centroids": {"member-a": [0.0, 1.0], "member-b": [1.0, 0.0]},
        "samples": {"member-a": [[1.0, 0.0]], "member-b": [[0.0, 1.0]]},
    }
    artifact_path = tmp_path / "nearest.sface.json"
    artifact_path.write_text(json.dumps(artifact), encoding="utf-8")
    monkeypatch.setattr(face_labeling, "create_sface_recognizer", lambda *_: object())
    monkeypatch.setattr(
        face_labeling,
        "sface_embedding",
        lambda *_: np.asarray([1.0, 0.0], dtype=np.float32),
    )

    prediction = predict_sface_faces(
        np.zeros((32, 32, 3), dtype=np.uint8),
        [DetectedFace(0, 0, 32, 32, 0.99)],
        tmp_path / "recognizer.onnx",
        tmp_path,
        artifact_path.name,
        distance_threshold=1.0,
    )[0]
    assert prediction[1] == "member-a"


def test_sface_predictor_applies_safe_margin_to_legacy_artifact(tmp_path, monkeypatch) -> None:
    artifact = {
        "algorithm": "SFACE_CENTROID",
        "centroids": {
            "member-a": [1.0, 0.0],
            "member-b": [0.9998, 0.019999],
        },
        "samples": {},
    }
    artifact_path = tmp_path / "legacy.sface.json"
    artifact_path.write_text(json.dumps(artifact), encoding="utf-8")
    monkeypatch.setattr(face_labeling, "create_sface_recognizer", lambda *_: object())
    monkeypatch.setattr(
        face_labeling,
        "sface_embedding",
        lambda *_: np.asarray([1.0, 0.0], dtype=np.float32),
    )

    prediction = predict_sface_faces(
        np.zeros((32, 32, 3), dtype=np.uint8),
        [DetectedFace(0, 0, 32, 32, 0.99)],
        tmp_path / "recognizer.onnx",
        tmp_path,
        artifact_path.name,
        distance_threshold=1.0,
    )[0]
    assert prediction[1] is None


def test_sface_predictor_rejects_ambiguous_top_two_match(tmp_path, monkeypatch) -> None:
    artifact = {
        "algorithm": "SFACE_CENTROID",
        "validation": {"recommended_margin": 0.1},
        "centroids": {
            "member-a": [1.0, 0.0],
            "member-b": [0.995, 0.0998749],
        },
        "samples": {},
    }
    artifact_path = tmp_path / "ambiguous.sface.json"
    artifact_path.write_text(json.dumps(artifact), encoding="utf-8")
    monkeypatch.setattr(face_labeling, "create_sface_recognizer", lambda *_: object())
    monkeypatch.setattr(
        face_labeling,
        "sface_embedding",
        lambda *_: np.asarray([1.0, 0.0], dtype=np.float32),
    )

    prediction = predict_sface_faces(
        np.zeros((32, 32, 3), dtype=np.uint8),
        [DetectedFace(0, 0, 32, 32, 0.99)],
        tmp_path / "recognizer.onnx",
        tmp_path,
        artifact_path.name,
        distance_threshold=1.0,
    )[0]
    assert prediction[1] is None


def test_event_photo_recognition_keeps_ambiguous_faces_for_manual_review(monkeypatch) -> None:
    client, session = make_client()
    try:
        admin = add_account(session, "관리자", "admin", SystemRole.ADMIN)
        manually_added_member = add_account(session, "일반 회원", "member", SystemRole.MEMBER)
        manually_added_member.status = main.MemberStatus.RESTING
        session.commit()
        recognized_member = Member(
            name="인식 회원",
            joined_at=date(2024, 1, 1),
            system_role=SystemRole.MEMBER,
        )
        session.add(recognized_member)
        event = Event(
            title="얼굴 인식 점검",
            event_type=EventType.TRAINING,
            start_at=datetime.now(timezone.utc) - timedelta(days=1),
            end_at=datetime.now(timezone.utc) - timedelta(days=1) + timedelta(hours=2),
            is_official_attendance=True,
            created_by=admin.id,
        )
        session.add(event)
        session.flush()
        photo = EventPhoto(event_id=event.id, storage_key="test/group.jpg", uploaded_by=admin.id)
        model = FaceModelVersion(
            algorithm="SFACE_CENTROID",
            status=FaceModelStatus.READY,
            artifact_filename="active.sface.json",
            member_count=2,
            training_face_count=8,
            distance_threshold=0.5,
            metrics_json="{}",
            is_active=True,
            created_by=admin.id,
        )
        session.add_all([photo, model])
        session.commit()

        encoded = cv2.imencode(".jpg", np.zeros((80, 120, 3), dtype=np.uint8))[1].tobytes()

        class MemoryStorage:
            def read(self, _key):
                return encoded

        faces = [
            DetectedFace(10, 10, 24, 24, 0.99),
            DetectedFace(50, 10, 24, 24, 0.98),
        ]
        monkeypatch.setattr(main, "photo_storage", lambda: MemoryStorage())
        monkeypatch.setattr(main, "detect_faces_in_image", lambda *_: faces)
        monkeypatch.setattr(
            main,
            "predict_sface_faces",
            lambda _image, detected, *_: [
                (detected[0], recognized_member.id, 0.1),
                (detected[1], None, 0.2),
            ],
        )

        assert client.post(
            f"/photos/{photo.id}/recognitions", headers=headers(client, "member")
        ).status_code == 403
        response = client.post(
            f"/photos/{photo.id}/recognitions", headers=headers(client, "admin")
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "READY"
        assert [candidate["predicted_member_id"] for candidate in payload["candidates"]] == [
            recognized_member.id,
            None,
        ]
        assert all(candidate["review_status"] == "PENDING" for candidate in payload["candidates"])
        repeated = client.post(
            f"/photos/{photo.id}/recognitions", headers=headers(client, "admin")
        )
        assert repeated.json()["id"] == payload["id"]
        assert session.query(EventPhotoRecognition).count() == 1

        selected = client.put(
            f"/recognitions/{payload['id']}/selection",
            headers=headers(client, "admin"),
            json={"member_ids": [recognized_member.id, manually_added_member.id]},
        )
        assert selected.status_code == 200
        selected_candidates = selected.json()["candidates"]
        assert {
            candidate["reviewed_member_id"]
            for candidate in selected_candidates
            if candidate["review_status"] == "CONFIRMED"
        } == {recognized_member.id, manually_added_member.id}
        assert any(
            candidate["is_manual"]
            and candidate["reviewed_member_id"] == manually_added_member.id
            for candidate in selected_candidates
        )
        staged = client.post(
            f"/recognitions/{payload['id']}/stage-attendance",
            headers=headers(client, "admin"),
        )
        assert staged.status_code == 200
        assert set(session.scalars(select(AttendanceRecord.member_id).where(
            AttendanceRecord.event_id == event.id,
            AttendanceRecord.source == AttendanceSource.FACE_REVIEW,
            AttendanceRecord.confirmed_at.is_(None),
        ))) == {recognized_member.id, manually_added_member.id}

        removed = client.put(
            f"/recognitions/{payload['id']}/selection",
            headers=headers(client, "admin"),
            json={"member_ids": [recognized_member.id]},
        )
        assert removed.status_code == 200
        assert all(
            not candidate["is_manual"]
            for candidate in removed.json()["candidates"]
        )
        restaged = client.post(
            f"/recognitions/{payload['id']}/stage-attendance",
            headers=headers(client, "admin"),
        )
        assert restaged.status_code == 200
        assert set(session.scalars(select(AttendanceRecord.member_id).where(
            AttendanceRecord.event_id == event.id,
            AttendanceRecord.source == AttendanceSource.FACE_REVIEW,
            AttendanceRecord.confirmed_at.is_(None),
        ))) == {recognized_member.id}
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_admin_can_add_a_missed_face_to_recognition() -> None:
    client, session = make_client()
    try:
        admin = add_account(session, "관리자", "admin", SystemRole.ADMIN)
        member = add_account(session, "회원", "member", SystemRole.MEMBER)
        event = Event(
            title="지난 훈련",
            event_type=EventType.TRAINING,
            start_at=datetime.now(timezone.utc) - timedelta(days=2),
            end_at=datetime.now(timezone.utc) - timedelta(days=2) + timedelta(hours=2),
            is_official_attendance=True,
            created_by=admin.id,
        )
        session.add(event); session.flush()
        photo = EventPhoto(event_id=event.id, storage_key="event/group.jpg", uploaded_by=admin.id)
        model = FaceModelVersion(
            algorithm="LBPH",
            status=FaceModelStatus.READY,
            artifact_filename="model.yml",
            member_count=1,
            training_face_count=3,
            distance_threshold=75,
            metrics_json="{}",
            is_active=True,
            created_by=admin.id,
        )
        session.add_all([photo, model]); session.flush()
        recognition = EventPhotoRecognition(
            event_photo_id=photo.id,
            model_version_id=model.id,
            status=FaceRecognitionStatus.READY,
            image_width=120,
            image_height=80,
            created_by=admin.id,
        )
        session.add(recognition); session.commit()
        payload = {"x": 20, "y": 15, "width": 30, "height": 35, "member_id": member.id}

        assert client.post(
            f"/recognitions/{recognition.id}/candidates",
            headers=headers(client, "member"),
            json=payload,
        ).status_code == 403
        created = client.post(
            f"/recognitions/{recognition.id}/candidates",
            headers=headers(client, "admin"),
            json=payload,
        )
        assert created.status_code == 200
        assert created.json()["is_manual"] is True
        assert created.json()["review_status"] == "CONFIRMED"
        assert created.json()["reviewed_member_id"] == member.id
        assert {key: created.json()[key] for key in ("x", "y", "width", "height")} == {
            "x": 20, "y": 15, "width": 30, "height": 35,
        }
        assert client.post(
            f"/recognitions/{recognition.id}/candidates",
            headers=headers(client, "admin"),
            json=payload,
        ).status_code == 409
        assert client.post(
            f"/recognitions/{recognition.id}/candidates",
            headers=headers(client, "admin"),
            json={**payload, "member_id": admin.id, "x": 110, "width": 20},
        ).status_code == 422
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_photo_review_can_directly_confirm_official_attendance(monkeypatch) -> None:
    client, session = make_client()
    try:
        admin = add_account(session, "관리자", "admin", SystemRole.ADMIN)
        present_member = add_account(session, "참석 회원", "present", SystemRole.MEMBER)
        absent_member = add_account(session, "불참 회원", "absent", SystemRole.MEMBER)
        event = Event(
            title="지난 훈련",
            event_type=EventType.TRAINING,
            start_at=datetime.now(timezone.utc) - timedelta(days=2),
            end_at=datetime.now(timezone.utc) - timedelta(days=2) + timedelta(hours=2),
            is_official_attendance=True,
            created_by=admin.id,
        )
        session.add(event); session.flush()
        photo = EventPhoto(event_id=event.id, storage_key="event/group.jpg", uploaded_by=admin.id)
        model = FaceModelVersion(
            algorithm="LBPH",
            status=FaceModelStatus.READY,
            artifact_filename="model.yml",
            member_count=1,
            training_face_count=3,
            distance_threshold=75,
            metrics_json="{}",
            is_active=True,
            created_by=admin.id,
        )
        session.add_all([photo, model]); session.flush()
        recognition = EventPhotoRecognition(
            event_photo_id=photo.id,
            model_version_id=model.id,
            status=FaceRecognitionStatus.READY,
            image_width=120,
            image_height=80,
            created_by=admin.id,
        )
        session.add(recognition); session.flush()
        candidate = FaceRecognitionCandidate(
            recognition_id=recognition.id,
            face_index=0,
            x=10, y=10, width=30, height=30,
            detection_confidence=0.99,
            predicted_member_id=present_member.id,
            distance=40,
            review_status=FaceReviewStatus.CONFIRMED,
            reviewed_member_id=present_member.id,
            reviewed_by=admin.id,
            reviewed_at=datetime.now(timezone.utc),
        )
        session.add(candidate); session.commit()
        pipeline_calls = []
        monkeypatch.setattr(
            main,
            "capture_reviewed_face_feedback",
            lambda _session, reviewed: pipeline_calls.append(("feedback", reviewed.id)) or 1,
        )
        monkeypatch.setattr(
            main,
            "retrain_face_model_from_feedback",
            lambda actor_id: pipeline_calls.append(("train", actor_id)),
        )

        assert client.post(
            f"/recognitions/{recognition.id}/confirm-attendance",
            headers=headers(client, "present"),
        ).status_code == 403
        confirmed = client.post(
            f"/recognitions/{recognition.id}/confirm-attendance",
            headers=headers(client, "admin"),
        )
        assert confirmed.status_code == 200
        assert confirmed.json()["present"] == 1
        assert confirmed.json()["learning_feedback_saved"] == 1
        assert confirmed.json()["model_retraining_queued"] is True
        assert pipeline_calls == [("feedback", recognition.id), ("train", admin.id)]
        records = {
            record.member_id: record
            for record in session.scalars(select(AttendanceRecord).where(AttendanceRecord.event_id == event.id))
        }
        assert records[present_member.id].status.value == "PRESENT"
        assert records[absent_member.id].status.value == "ABSENT"
        assert all(record.confirmed_by == admin.id and record.confirmed_at is not None for record in records.values())
        assert records[present_member.id].source == AttendanceSource.FACE_REVIEW
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_corrected_and_manually_selected_faces_become_training_feedback(monkeypatch) -> None:
    client, session = make_client()
    try:
        admin = add_account(session, "관리자", "admin", SystemRole.ADMIN)
        member = add_account(session, "직접 지정 회원", "member", SystemRole.MEMBER)
        event = Event(
            title="지난 훈련",
            event_type=EventType.TRAINING,
            start_at=datetime.now(timezone.utc) - timedelta(days=2),
            end_at=datetime.now(timezone.utc) - timedelta(days=2) + timedelta(hours=2),
            is_official_attendance=True,
            created_by=admin.id,
        )
        session.add(event); session.flush()
        photo = EventPhoto(event_id=event.id, storage_key="event/feedback.jpg", uploaded_by=admin.id)
        model = FaceModelVersion(
            algorithm="SFACE_CENTROID",
            status=FaceModelStatus.READY,
            artifact_filename="model.sface.json",
            member_count=1,
            training_face_count=3,
            distance_threshold=0.3,
            metrics_json="{}",
            is_active=True,
            created_by=admin.id,
        )
        session.add_all([photo, model]); session.flush()
        recognition = EventPhotoRecognition(
            event_photo_id=photo.id,
            model_version_id=model.id,
            status=FaceRecognitionStatus.READY,
            image_width=120,
            image_height=80,
            created_by=admin.id,
        )
        session.add(recognition); session.flush()
        candidate = FaceRecognitionCandidate(
            recognition_id=recognition.id,
            face_index=0,
            x=10, y=10, width=30, height=30,
            detection_confidence=0.99,
            predicted_member_id=None,
            review_status=FaceReviewStatus.CONFIRMED,
            reviewed_member_id=member.id,
            reviewed_by=admin.id,
            reviewed_at=datetime.now(timezone.utc),
        )
        session.add(candidate); session.commit()
        encoded = cv2.imencode(".jpg", np.zeros((80, 120, 3), dtype=np.uint8))[1].tobytes()

        class MemoryStorage:
            def read(self, _key):
                return encoded

        monkeypatch.setattr(main, "photo_storage", lambda: MemoryStorage())
        monkeypatch.setattr(main, "detect_faces_in_image", lambda *_: [DetectedFace(10, 10, 30, 30, 0.99)])
        monkeypatch.setattr(main, "create_sface_recognizer", lambda *_: object())
        monkeypatch.setattr(
            main,
            "sface_embedding",
            lambda *_: np.asarray([0.6, 0.8], dtype=np.float32),
        )

        assert main.capture_reviewed_face_feedback(session, recognition) == 1
        session.commit()
        feedback = session.query(FaceLearningFeedback).one()
        assert feedback.member_id == member.id
        assert feedback.source_candidate_id == candidate.id
        assert json.loads(feedback.embedding_json) == pytest.approx([0.6, 0.8])
        assert main.capture_reviewed_face_feedback(session, recognition) == 0
        examples = main.collect_face_training_examples(session)
        assert [(item.member_id, item.photo_id) for item in examples] == [
            (member.id, f"event:{photo.id}")
        ]
        assert examples[0].embedding.tolist() == pytest.approx([0.6, 0.8])
    finally:
        app.dependency_overrides.clear()
        session.close()


def test_reviewed_face_candidates_are_staged_but_not_officially_confirmed() -> None:
    client, session = make_client()
    try:
        admin = add_account(session, "관리자", "admin", SystemRole.ADMIN)
        member = add_account(session, "회원", "member", SystemRole.MEMBER)
        event = Event(
            title="지난 훈련",
            event_type=EventType.TRAINING,
            start_at=datetime.now(timezone.utc) - timedelta(days=2),
            end_at=datetime.now(timezone.utc) - timedelta(days=2) + timedelta(hours=2),
            is_official_attendance=True,
            created_by=admin.id,
        )
        session.add(event); session.flush()
        photo = EventPhoto(event_id=event.id, storage_key="event/group.jpg", uploaded_by=admin.id)
        model = FaceModelVersion(
            algorithm="LBPH",
            status=FaceModelStatus.READY,
            artifact_filename="model.yml",
            member_count=2,
            training_face_count=6,
            distance_threshold=75,
            metrics_json="{}",
            is_active=True,
            created_by=admin.id,
        )
        session.add_all([photo, model]); session.flush()
        recognition = EventPhotoRecognition(
            event_photo_id=photo.id,
            model_version_id=model.id,
            status=FaceRecognitionStatus.READY,
            image_width=120,
            image_height=80,
            created_by=admin.id,
        )
        session.add(recognition); session.flush()
        candidate = FaceRecognitionCandidate(
            recognition_id=recognition.id,
            face_index=0,
            x=10, y=10, width=30, height=30,
            detection_confidence=0.99,
            predicted_member_id=member.id,
            distance=40,
        )
        session.add(candidate); session.commit()
        admin_headers = headers(client, "admin")
        member_headers = headers(client, "member")

        forbidden = client.put(
            f"/recognitions/{recognition.id}/candidates/{candidate.id}",
            headers=member_headers,
            json={"review_status": "CONFIRMED", "member_id": member.id},
        )
        assert forbidden.status_code == 403
        reviewed = client.put(
            f"/recognitions/{recognition.id}/candidates/{candidate.id}",
            headers=admin_headers,
            json={"review_status": "CONFIRMED", "member_id": member.id},
        )
        assert reviewed.status_code == 200
        staged = client.post(f"/recognitions/{recognition.id}/stage-attendance", headers=admin_headers)
        assert staged.status_code == 200
        record = session.query(AttendanceRecord).filter_by(event_id=event.id, member_id=member.id).one()
        assert record.source == AttendanceSource.FACE_REVIEW
        assert record.source_reference_id == recognition.id
        assert record.confirmed_at is None
        assert record.confirmed_by is None

        second_photo = EventPhoto(event_id=event.id, storage_key="event/group-2.jpg", uploaded_by=admin.id)
        session.add(second_photo); session.flush()
        second_recognition = EventPhotoRecognition(
            event_photo_id=second_photo.id,
            model_version_id=model.id,
            status=FaceRecognitionStatus.READY,
            image_width=120,
            image_height=80,
            created_by=admin.id,
        )
        session.add(second_recognition); session.flush()
        second_candidate = FaceRecognitionCandidate(
            recognition_id=second_recognition.id,
            face_index=0,
            x=12, y=12, width=30, height=30,
            detection_confidence=0.98,
            predicted_member_id=member.id,
            distance=42,
        )
        session.add(second_candidate); session.commit()
        assert client.put(
            f"/recognitions/{second_recognition.id}/candidates/{second_candidate.id}",
            headers=admin_headers,
            json={"review_status": "CONFIRMED", "member_id": member.id},
        ).status_code == 200
        assert client.post(
            f"/recognitions/{second_recognition.id}/stage-attendance", headers=admin_headers
        ).status_code == 200

        rejected = client.put(
            f"/recognitions/{recognition.id}/candidates/{candidate.id}",
            headers=admin_headers,
            json={"review_status": "REJECTED", "member_id": None},
        )
        assert rejected.status_code == 200
        restaged = client.post(f"/recognitions/{recognition.id}/stage-attendance", headers=admin_headers)
        assert restaged.status_code == 200
        assert restaged.json()["staged"] == 1
        record = session.query(AttendanceRecord).filter_by(event_id=event.id, member_id=member.id).one()
        assert record.source_reference_id == second_recognition.id
        event_id = event.id
        photo_id = photo.id
        recognition_id = recognition.id
        assert client.delete(
            f"/events/{event_id}/photos/{photo_id}", headers=member_headers
        ).status_code == 403
        assert client.delete(
            f"/events/{event_id}/photos/{photo_id}", headers=admin_headers
        ).status_code == 204
        assert session.get(EventPhoto, photo_id) is None
        assert session.get(EventPhotoRecognition, recognition_id) is None
        assert session.query(AttendanceRecord).filter_by(event_id=event.id, member_id=member.id).one_or_none() is not None
        assert client.delete(
            f"/events/{event_id}/photos/{second_photo.id}", headers=admin_headers
        ).status_code == 204
        assert session.query(AttendanceRecord).filter_by(event_id=event.id, member_id=member.id).one_or_none() is None
    finally:
        app.dependency_overrides.clear()
        session.close()
