from __future__ import annotations

import os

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


def max_photo_bytes() -> int:
    return int(os.getenv("MAX_PHOTO_BYTES", str(10 * 1024 * 1024)))


def club_timezone() -> str:
    return os.getenv("CLUB_TIMEZONE", "Asia/Seoul")
