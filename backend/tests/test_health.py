"""Tests for the /health route.

We call the app in-memory with httpx.AsyncClient + ASGITransport (no real server needed).
`@pytest.mark.anyio` lets pytest run async test functions (anyio ships with FastAPI).
"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app


@pytest.mark.anyio
async def test_health_returns_ok() -> None:
    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "AgentProbe"
