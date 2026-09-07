import re

import pytest

from app.config import DEVELOPMENT_AUTH_SECRET, auth_secret, cors_origin_regex, cors_origins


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


def test_development_allows_ip_origins_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("CORS_ORIGIN_REGEX", raising=False)
    regex = cors_origin_regex()
    assert regex is not None
    assert re.match(regex, "http://192.168.0.10:3000")
    assert re.match(regex, "http://203.0.113.10:3000")
    assert not re.match(regex, "https://example.com")


def test_production_requires_explicit_origin_regex(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("CORS_ORIGIN_REGEX", raising=False)
    assert cors_origin_regex() is None
