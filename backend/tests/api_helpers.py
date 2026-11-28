"""Helpers for API tests (the `api` fixture itself lives in conftest.py)."""

from fastapi import FastAPI
from httpx import AsyncClient

from app.llm.client import LLMClient

MINI_SUITE = """
name: mini
cases:
  - id: math
    input: "What is 2 + 2?"
    checks:
      - { type: contains, value: "4" }
      - { type: tool_called, value: calculator }
  - id: weather
    input: "What is the weather in Pune?"
    checks:
      - { type: contains, value: "sunny" }
  - id: judge-only
    input: "How long does shipping take?"
    checks:
      - { type: llm_judge, rubric: "correct shipping times" }
"""


class Api:
    """Small helper so tests read like a story."""

    def __init__(self, client: AsyncClient, app: FastAPI) -> None:
        self.client = client
        self.app = app

    async def agent(self, name: str = "good", url: str = "demo:good-agent") -> dict:
        response = await self.client.post("/api/agents", json={"name": name, "url": url})
        assert response.status_code == 201, response.text
        return response.json()

    async def suite(self, text: str = MINI_SUITE) -> dict:
        response = await self.client.post("/api/suites", json={"yaml": text})
        assert response.status_code == 201, response.text
        return response.json()

    async def run_and_wait(self, agent_id: int, suite_id: int, **extra) -> dict:
        response = await self.client.post(
            "/api/runs", json={"agent_id": agent_id, "suite_id": suite_id, **extra}
        )
        assert response.status_code == 202, response.text
        run_id = response.json()["id"]
        await self.app.state.runs.wait(run_id)
        return (await self.client.get(f"/api/runs/{run_id}")).json()

    def use_llm(self, llm: LLMClient) -> None:
        """Swap in a fake LLM for both the API routes and the background runs."""
        self.app.state.llm = llm
        self.app.state.runs.llm = llm
