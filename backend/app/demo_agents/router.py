"""HTTP routes for the demo agents: POST /demo-agents/{name} speaks the AgentProbe protocol."""

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.demo_agents.agents import AGENT_DESCRIPTIONS, build_agent

router = APIRouter(prefix="/demo-agents", tags=["demo-agents"])


class AgentRequest(BaseModel):
    input: str = Field(min_length=1, max_length=10_000)
    context: dict[str, Any] | None = None


@router.get("")
async def list_demo_agents() -> list[dict[str, str]]:
    return [{"name": name, "description": text} for name, text in AGENT_DESCRIPTIONS.items()]


@router.post("/{name}")
async def run_demo_agent(name: str, body: AgentRequest, request: Request) -> dict[str, Any]:
    if name not in AGENT_DESCRIPTIONS:
        raise HTTPException(status_code=404, detail=f"No demo agent called {name!r}")
    llm = getattr(request.app.state, "llm", None)
    agent = build_agent(name, mode=get_settings().demo_agent_mode, llm=llm)
    return await agent.run(body.input, body.context)
