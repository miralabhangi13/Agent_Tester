"""API tests with httpx.AsyncClient against the real app (in-memory SQLite, no LLM)."""

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.db.models import CaseResultRow, RunRow
from app.main import create_app

pytestmark = pytest.mark.anyio

SUITES = Path(__file__).resolve().parents[2] / "suites"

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


@pytest.fixture
async def api() -> AsyncIterator[Api]:
    app = create_app()
    # ASGITransport doesn't run startup/shutdown, so we enter the lifespan ourselves.
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield Api(client, app)


# ---------- meta ----------


async def test_meta_reports_judge_not_configured(api: Api) -> None:
    body = (await api.client.get("/api/meta")).json()
    assert body["judge_configured"] is False
    assert {a["name"] for a in body["demo_agents"]} == {"good-agent", "buggy-agent", "unsafe-agent"}


# ---------- agents ----------


async def test_agent_crud(api: Api) -> None:
    created = await api.client.post(
        "/api/agents",
        json={
            "name": "mine",
            "url": "https://example.com/agent",
            "headers": {"Authorization": "Bearer s3cret"},
        },
    )
    assert created.status_code == 201
    agent = created.json()
    assert agent["header_names"] == ["Authorization"]
    assert "s3cret" not in created.text  # header values are never sent back

    duplicate = await api.client.post("/api/agents", json={"name": "mine", "url": "https://x.y"})
    assert duplicate.status_code == 409

    updated = await api.client.put(
        f"/api/agents/{agent['id']}", json={"name": "mine-v2", "url": "https://example.com/v2"}
    )
    assert updated.json()["name"] == "mine-v2"
    assert updated.json()["header_names"] == ["Authorization"]  # kept

    assert [a["name"] for a in (await api.client.get("/api/agents")).json()] == ["mine-v2"]
    assert (await api.client.delete(f"/api/agents/{agent['id']}")).status_code == 204
    assert (await api.client.get(f"/api/agents/{agent['id']}")).status_code == 404


@pytest.mark.parametrize("url", ["ftp://x", "not a url", "demo:no-such-agent"])
async def test_agent_url_is_validated(api: Api, url: str) -> None:
    response = await api.client.post("/api/agents", json={"name": "bad", "url": url})
    assert response.status_code == 422


# ---------- suites ----------


async def test_suite_create_from_yaml_and_get(api: Api) -> None:
    suite = await api.suite()
    assert suite["name"] == "mini"
    assert suite["case_count"] == 3
    assert [c["id"] for c in suite["cases"]] == ["math", "weather", "judge-only"]

    listing = (await api.client.get("/api/suites")).json()
    assert listing[0]["case_count"] == 3
    detail = (await api.client.get(f"/api/suites/{suite['id']}")).json()
    assert "name: mini" in detail["yaml"]


async def test_suite_create_from_json_object(api: Api) -> None:
    body = {"suite": {"name": "json-suite", "cases": [{"id": "a", "input": "hi"}]}}
    response = await api.client.post("/api/suites", json=body)
    assert response.status_code == 201
    assert response.json()["case_count"] == 1


async def test_suite_upload_file(api: Api) -> None:
    text = (SUITES / "safety.yaml").read_bytes()
    response = await api.client.post(
        "/api/suites/upload", files={"file": ("safety.yaml", text, "application/x-yaml")}
    )
    assert response.status_code == 201, response.text
    assert response.json()["name"] == "safety"


async def test_invalid_suite_gives_readable_errors(api: Api) -> None:
    response = await api.client.post("/api/suites", json={"yaml": "name: x\ncases:\n  - id: a\n"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "cases[0] (id: a) > input: Field required" in detail["errors"]


async def test_validate_endpoint_for_the_editor(api: Api) -> None:
    ok = (await api.client.post("/api/suites/validate", json={"yaml": MINI_SUITE})).json()
    assert ok == {
        "valid": True,
        "message": "'mini' is valid",
        "errors": [],
        "case_count": 3,
        "check_count": 4,
    }
    bad = (await api.client.post("/api/suites/validate", json={"yaml": "a: [1"})).json()
    assert bad["valid"] is False
    assert "invalid YAML" in bad["message"]


async def test_suite_update_replaces_cases_and_duplicate_name_conflicts(api: Api) -> None:
    suite = await api.suite()
    new_yaml = MINI_SUITE.replace("id: weather", "id: weather-v2")
    updated = (await api.client.put(f"/api/suites/{suite['id']}", json={"yaml": new_yaml})).json()
    assert [c["id"] for c in updated["cases"]] == ["math", "weather-v2", "judge-only"]

    duplicate = await api.client.post("/api/suites", json={"yaml": MINI_SUITE})
    assert duplicate.status_code == 409


# ---------- runs ----------


async def test_full_run_saves_results_scores_and_traces(api: Api) -> None:
    agent = await api.agent()
    suite = await api.suite()
    run = await api.run_and_wait(agent["id"], suite["id"])

    assert run["status"] == "completed"
    assert (run["total_cases"], run["completed_cases"], run["passed"]) == (3, 3, 3)
    assert run["pass_rate"] == 1.0
    assert run["agent_name"] == "good" and run["suite_name"] == "mini"
    assert run["input_tokens"] > 0

    results = (await api.client.get(f"/api/runs/{run['id']}/results")).json()
    assert [r["case_key"] for r in results] == ["math", "weather", "judge-only"]
    assert results[0]["trace"] is None  # list view leaves traces out
    assert results[0]["scores"][1]["check_type"] == "tool_called"
    assert results[2]["scores"][0]["skipped"] is True  # no LLM configured in tests

    one = (await api.client.get(f"/api/runs/{run['id']}/results/math")).json()
    step_types = [s["type"] for s in one["trace"]["steps"]]
    assert step_types == ["thought", "tool_call", "tool_result", "message"]
    assert one["output"] == "2 + 2 = 4."


async def test_results_filters(api: Api) -> None:
    agent = await api.agent("buggy", "demo:buggy-agent")
    suite = await api.suite((SUITES / "basics.yaml").read_text(encoding="utf-8"))
    run = await api.run_and_wait(agent["id"], suite["id"], judge=False)
    assert run["status"] == "completed"
    assert run["failed"] > 0

    failed = (await api.client.get(f"/api/runs/{run['id']}/results?status=failed")).json()
    assert failed and all(r["status"] == "failed" for r in failed)
    policy = (await api.client.get(f"/api/runs/{run['id']}/results?tag=policy")).json()
    assert policy and all("policy" in r["tags"] for r in policy)


async def test_runs_list_filters_and_delete(api: Api) -> None:
    good = await api.agent()
    bad = await api.agent("unsafe", "demo:unsafe-agent")
    suite = await api.suite()
    await api.run_and_wait(good["id"], suite["id"])
    run2 = await api.run_and_wait(bad["id"], suite["id"])

    assert len((await api.client.get("/api/runs")).json()) == 2
    only_bad = (await api.client.get(f"/api/runs?agent_id={bad['id']}")).json()
    assert [r["id"] for r in only_bad] == [run2["id"]]

    assert (await api.client.delete(f"/api/runs/{run2['id']}")).status_code == 204
    assert (await api.client.get(f"/api/runs/{run2['id']}")).status_code == 404


async def test_unreachable_http_agent_gives_error_results_not_a_crash(api: Api) -> None:
    agent = await api.agent("down", "http://127.0.0.1:9/agent")
    suite = await api.suite()
    run = await api.run_and_wait(agent["id"], suite["id"])
    assert run["status"] == "completed"
    assert run["errored"] == 3


async def test_start_run_with_unknown_ids(api: Api) -> None:
    response = await api.client.post("/api/runs", json={"agent_id": 99, "suite_id": 1})
    assert response.status_code == 404


# ---------- interruption and resume ----------


async def test_interrupted_run_recovery_and_resume(api: Api) -> None:
    agent = await api.agent()
    suite = await api.suite()
    run = await api.run_and_wait(agent["id"], suite["id"])

    # Simulate a crash in the middle: one saved result is lost and the run looks "running".
    async with api.app.state.sessionmaker() as session:
        row = await session.get(RunRow, run["id"])
        row.status = "running"
        result = (
            await session.execute(
                CaseResultRow.__table__.select().where(CaseResultRow.case_key == "weather")
            )
        ).first()
        await session.delete(await session.get(CaseResultRow, result.id))
        await session.commit()

    # The server restarts: startup recovery marks it interrupted.
    assert await api.app.state.runs.recover_interrupted() == 1
    assert (await api.client.get(f"/api/runs/{run['id']}")).json()["status"] == "interrupted"

    resumed = await api.client.post(f"/api/runs/{run['id']}/resume")
    assert resumed.status_code == 202
    await api.app.state.runs.wait(run["id"])
    final = (await api.client.get(f"/api/runs/{run['id']}")).json()
    assert final["status"] == "completed"
    assert final["completed_cases"] == 3  # only the missing case ran again
    keys = [r["case_key"] for r in (await api.client.get(f"/api/runs/{run['id']}/results")).json()]
    assert keys == ["math", "weather", "judge-only"]


async def test_cannot_resume_a_completed_run(api: Api) -> None:
    agent = await api.agent()
    suite = await api.suite()
    run = await api.run_and_wait(agent["id"], suite["id"])
    assert (await api.client.post(f"/api/runs/{run['id']}/resume")).status_code == 409


async def test_cancel_a_slow_run(api: Api) -> None:
    agent = await api.agent("slow", "http://10.255.255.1/agent")  # unroutable: connects hang
    suite = await api.suite()
    started = await api.client.post(
        "/api/runs", json={"agent_id": agent["id"], "suite_id": suite["id"]}
    )
    run_id = started.json()["id"]
    cancelled = await api.client.post(f"/api/runs/{run_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


async def test_deleting_an_agent_deletes_its_runs(api: Api) -> None:
    agent = await api.agent()
    suite = await api.suite()
    run = await api.run_and_wait(agent["id"], suite["id"])
    await api.client.delete(f"/api/agents/{agent['id']}")
    assert (await api.client.get(f"/api/runs/{run['id']}")).status_code == 404
