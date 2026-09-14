from __future__ import annotations

import os
from pathlib import Path

DEVELOPMENT_AUTH_SECRET = "development-only-change-me-before-deployment-2026"


def database_url() -> str:
    """Return the configured database URL, with a local-safe development default."""
    return os.getenv("DATABASE_URL", "sqlite:///./blossom.db")


def auth_secret() -> str:
    value = os.getenv("AUTH_SECRET", DEVELOPMENT_AUTH_SECRET)
    if os.getenv("APP_ENV") == "production" and (value == DEVELOPMENT_AUTH_SECRET or len(value) < 32):
        raise RuntimeError("production AUTH_SECRET must be set to at least 32 characters")
    return value


def cors_origins() -> list[str]:
    configured = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [origin.strip() for origin in configured.split(",") if origin.strip()]


def cors_origin_regex() -> str | None:
    configured = os.getenv("CORS_ORIGIN_REGEX")
    if configured is not None:
        return configured or None
    if os.getenv("APP_ENV", "development") == "production":
        return None
    return r"^https?://(?:localhost|127\.0\.0\.1|(?:\d{1,3}\.){3}\d{1,3})(?::\d+)?$"


def max_photo_bytes() -> int:
    return int(os.getenv("MAX_PHOTO_BYTES", str(10 * 1024 * 1024)))


def club_timezone() -> str:
    return os.getenv("CLUB_TIMEZONE", "Asia/Seoul")


def face_labeling_enabled() -> bool:
    configured = os.getenv("FACE_LABELING_ENABLED")
    if configured is not None:
        return configured.lower() in {"1", "true", "yes", "on"}
    return os.getenv("APP_ENV", "development") != "production"


def face_dataset_path() -> Path:
    configured = os.getenv("FACE_DATASET_PATH")
    if configured:
        return Path(configured).expanduser().resolve()
    return (Path(__file__).resolve().parents[3] / "블라썸 출석사진").resolve()


def face_detector_model_path() -> Path:
    configured = os.getenv("FACE_DETECTOR_MODEL_PATH")
    if configured:
        return Path(configured).expanduser().resolve()
    return (
        Path(__file__).resolve().parents[3]
        / "services"
        / "face-recognition"
        / "models"
        / "face_detection_yunet_2023mar.onnx"
    ).resolve()


def face_recognizer_model_path() -> Path:
    configured = os.getenv("FACE_RECOGNIZER_MODEL_PATH")
    if configured:
        return Path(configured).expanduser().resolve()
    return (
        Path(__file__).resolve().parents[3]
        / "services"
        / "face-recognition"
        / "models"
        / "face_recognition_sface_2021dec.onnx"
    ).resolve()


def face_model_artifact_path() -> Path:
    configured = os.getenv("FACE_MODEL_ARTIFACT_PATH")
    if configured:
        return Path(configured).expanduser().resolve()
    return (Path(__file__).resolve().parents[3] / "services" / "face-recognition" / "artifacts").resolve()


def face_label_backup_path() -> Path:
    configured = os.getenv("FACE_LABEL_BACKUP_PATH")
    if configured:
        return Path(configured).expanduser().resolve()
    return face_model_artifact_path() / "face-labels.json"
