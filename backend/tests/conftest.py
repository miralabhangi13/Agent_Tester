"""Shared pytest setup."""

from collections.abc import Iterator

import pytest

from app.core.config import get_settings


@pytest.fixture
def anyio_backend() -> str:
    """Run `@pytest.mark.anyio` tests on asyncio only (our runner uses asyncio primitives)."""
    return "asyncio"


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Tests must never call a real LLM or touch the real database.

    Environment variables beat the `.env` file in pydantic-settings, so blanking the keys
    here means "no LLM configured" even though the developer's .env has real keys.
    """
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDERS", "")
    monkeypatch.setenv("DEMO_AGENT_MODE", "scripted")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
