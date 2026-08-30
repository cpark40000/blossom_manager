import pytest

from app.config import DEVELOPMENT_AUTH_SECRET, auth_secret, cors_origins


def test_production_rejects_default_auth_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("AUTH_SECRET", raising=False)
    with pytest.raises(RuntimeError):
        auth_secret()


def test_development_defaults_and_cors_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("AUTH_SECRET", raising=False)
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com, https://admin.example.com")
    assert auth_secret() == DEVELOPMENT_AUTH_SECRET
    assert cors_origins() == ["https://app.example.com", "https://admin.example.com"]
