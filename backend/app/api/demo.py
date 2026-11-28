"""Demo data: one call creates the built-in demo agents and the example suites.

Idempotent ("safe to call twice"): anything that already exists (same name) is left alone.
Used by the dashboard's empty state and by the production seed script.
"""

from pathlib import Path

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SessionDep
from app.api.suites import _case_rows
from app.core.config import get_settings
from app.core.suite_loader import load_suite
from app.db.models import AgentRow, SuiteRow
from app.demo_agents.agents import AGENT_DESCRIPTIONS

router = APIRouter(prefix="/api/demo", tags=["demo"])


class SeedResult(BaseModel):
    agents_created: list[str]
    suites_created: list[str]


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


@router.post("/seed")
async def seed(session: SessionDep) -> SeedResult:
    return await seed_demo_data(session)
