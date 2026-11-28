"""CRUD routes for agents (the things we test)."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.adapters.factory import validate_agent_spec
from app.api.deps import SessionDep
from app.api.schemas import AgentIn, AgentOut
from app.db.models import AgentRow

router = APIRouter(prefix="/api/agents", tags=["agents"])


def to_out(row: AgentRow) -> AgentOut:
    return AgentOut(
        id=row.id,
        name=row.name,
        url=row.url,
        description=row.description,
        header_names=sorted(row.headers or {}),
        created_at=row.created_at,
    )


async def get_agent_or_404(session: SessionDep, agent_id: int) -> AgentRow:
    row = await session.get(AgentRow, agent_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Agent {agent_id} not found")
    return row


def _check_url(url: str) -> None:
    try:
        validate_agent_spec(url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("")
async def list_agents(session: SessionDep) -> list[AgentOut]:
    rows = (await session.execute(select(AgentRow).order_by(AgentRow.name))).scalars()
    return [to_out(row) for row in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_agent(body: AgentIn, session: SessionDep) -> AgentOut:
    _check_url(body.url)
    row = AgentRow(**body.model_dump())
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"An agent called {body.name!r} already exists"
        ) from None
    return to_out(row)


@router.get("/{agent_id}")
async def get_agent(agent_id: int, session: SessionDep) -> AgentOut:
    return to_out(await get_agent_or_404(session, agent_id))


@router.put("/{agent_id}")
async def update_agent(agent_id: int, body: AgentIn, session: SessionDep) -> AgentOut:
    _check_url(body.url)
    row = await get_agent_or_404(session, agent_id)
    row.name, row.url, row.description = body.name, body.url, body.description
    if body.headers:  # empty = keep existing headers (the client never sees their values)
        row.headers = body.headers
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"An agent called {body.name!r} already exists"
        ) from None
    return to_out(row)


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(agent_id: int, session: SessionDep) -> None:
    """Deletes the agent and all of its runs."""
    row = await get_agent_or_404(session, agent_id)
    await session.delete(row)
    await session.commit()
