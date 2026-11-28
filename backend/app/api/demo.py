"""Demo data: one call creates the built-in demo agents and the example suites.

Idempotent ("safe to call twice"): anything that already exists (same name) is left alone.
Used by the dashboard's empty state, and at startup in production (SEED_DEMO_ON_STARTUP=true)
so the live site never looks empty, even after the database is reset.
"""

from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import RunManagerDep, SessionDep
from app.api.suites import _case_rows
from app.core.config import get_settings
from app.core.suite_loader import load_suite, parse_suite
from app.db.models import AgentRow, RunRow, SuiteRow
from app.db.session import SessionMaker
from app.demo_agents.agents import AGENT_DESCRIPTIONS
from app.runner.manager import RunManager

router = APIRouter(prefix="/api/demo", tags=["demo"])


class SeedResult(BaseModel):
    agents_created: list[str]
    suites_created: list[str]
    runs_started: list[int] = []


def suites_dir() -> Path:
    configured = get_settings().suites_dir
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[3] / "suites"  # repo_root/suites


async def seed_demo_data(session: AsyncSession) -> SeedResult:
    existing_agents = set((await session.execute(select(AgentRow.name))).scalars())
    existing_suites = set((await session.execute(select(SuiteRow.name))).scalars())
    result = SeedResult(agents_created=[], suites_created=[])

    for name, description in AGENT_DESCRIPTIONS.items():
        if name not in existing_agents:
            session.add(AgentRow(name=name, url=f"demo:{name}", description=description))
            result.agents_created.append(name)

    for path in sorted(suites_dir().glob("*.yaml")):
        suite = load_suite(path)
        if suite.name not in existing_suites:
            session.add(
                SuiteRow(
                    name=suite.name,
                    description=suite.description or "",
                    yaml_text=path.read_text(encoding="utf-8"),
                    cases=_case_rows(suite),
                )
            )
            result.suites_created.append(suite.name)

    await session.commit()
    return result


async def start_demo_runs(session: AsyncSession, runs: RunManager) -> list[int]:
    """Start one run of every demo agent on every demo suite (in the background)."""
    agents = (
        await session.execute(select(AgentRow).where(AgentRow.url.startswith("demo:")))
    ).scalars()
    agent_rows = list(agents)
    suites = list((await session.execute(select(SuiteRow))).scalars())
    run_ids: list[int] = []
    for suite_row in suites:
        suite = parse_suite(suite_row.yaml_text, source=suite_row.name)
        for agent in agent_rows:
            row = RunRow(
                agent_id=agent.id,
                suite_id=suite_row.id,
                judge_enabled=True,
                concurrency=2,
                suite_snapshot=suite.model_dump(mode="json"),
                total_cases=len(suite.cases),
            )
            session.add(row)
            await session.flush()
            run_ids.append(row.id)
    await session.commit()
    for run_id in run_ids:
        runs.start(run_id)
    return run_ids


async def seed_if_empty(sessionmaker: SessionMaker, runs: RunManager) -> SeedResult | None:
    """Startup hook: seed demo data + runs only when the database has no agents at all."""
    async with sessionmaker() as session:
        if (await session.execute(select(func.count(AgentRow.id)))).scalar_one() > 0:
            return None
        result = await seed_demo_data(session)
        result.runs_started = await start_demo_runs(session, runs)
        return result


@router.post("/seed")
async def seed(session: SessionDep, runs: RunManagerDep, with_runs: bool = False) -> SeedResult:
    result = await seed_demo_data(session)
    if with_runs:
        result.runs_started = await start_demo_runs(session, runs)
    return result
