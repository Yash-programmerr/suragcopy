"""Tests for configuration loading behavior."""

import os

from app.core.config import Settings, get_settings


def test_settings_load_with_defaults(monkeypatch):
    # Ensure no stray env vars leak into this test.
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = Settings(_env_file=None)
    assert settings.app_name == "Surag Satellite Intelligence Platform"
    assert settings.api_v1_prefix == "/api/v1"


def test_settings_respect_environment_override(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    settings = Settings(_env_file=None)
    assert settings.environment == "staging"


def test_get_settings_is_cached():
    first = get_settings()
    second = get_settings()
    assert first is second
