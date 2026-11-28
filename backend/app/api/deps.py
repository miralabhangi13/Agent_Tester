"""FastAPI dependencies: things a route needs, provided per request.

Shared objects (DB sessionmaker, RunManager, LLM client) live on `app.state`, created once at
startup in `lifespan`. Routes ask for them with `Depends(...)` instead of importing globals,
which keeps tests isolated: each test app gets its own fresh objects.
"""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.client import LLMClient
from app.runner.manager import RunManager


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessionmaker() as session:
        yield session


def get_run_manager(request: Request) -> RunManager:
    return request.app.state.runs


def get_llm(request: Request) -> LLMClient:
    return request.app.state.llm


SessionDep = Annotated[AsyncSession, Depends(get_session)]
RunManagerDep = Annotated[RunManager, Depends(get_run_manager)]
LLMDep = Annotated[LLMClient, Depends(get_llm)]
