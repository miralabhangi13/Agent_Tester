"""Shared pytest setup."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from tests.api_helpers import Api


@pytest.fixture
def anyio_backend() -> str:
    """Run `@pytest.mark.anyio` tests on asyncio only (our runner uses asyncio primitives)."""
    return "asyncio"


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Tests must never call a real LLM or touch the real database.

    Environment variables beat the `.env` file in pydantic-settings, so blanking the keys
    here means "no LLM configured" even though the developer's .env has real keys.
    """
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_FALLBACK_PROVIDERS", "")
    monkeypatch.setenv("DEMO_AGENT_MODE", "scripted")
    # A real SQLite file per test (not :memory:): an in-memory DB is ONE shared connection,
    # which breaks when background cases write at the same time as API requests.
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
async def api() -> AsyncIterator[Api]:
    """A fresh app with an in-memory database, plus a client that talks to it."""
    from app.main import create_app

    app = create_app()
    # ASGITransport doesn't run startup/shutdown, so we enter the lifespan ourselves.
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield Api(client, app)
