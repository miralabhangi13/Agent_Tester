"""FastAPI entry point. Run with: uvicorn app.main:app --reload"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import agents, demo, generate, insights, runs, suites
from app.api.schemas import MetaOut
from app.core.config import get_settings
from app.db.session import create_tables, make_engine, make_sessionmaker
from app.demo_agents.agents import AGENT_DESCRIPTIONS
from app.demo_agents.router import router as demo_agents_router
from app.llm.client import build_llm_client
from app.runner.manager import RunManager

VERSION = "0.1.0"
logger = logging.getLogger("agentprobe")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Runs once at startup (before `yield`) and once at shutdown (after it)."""
    settings = get_settings()
    engine = make_engine(settings.database_url)
    if settings.db_auto_create:
        await create_tables(engine)
    app.state.sessionmaker = make_sessionmaker(engine)
    app.state.llm = build_llm_client(settings)
    app.state.runs = RunManager(
        app.state.sessionmaker, llm=app.state.llm, demo_mode=settings.demo_agent_mode
    )
    recovered = await app.state.runs.recover_interrupted()
    if recovered:
        logger.warning("Marked %d unfinished run(s) as interrupted", recovered)
    if settings.seed_demo_on_startup:
        seeded = await demo.seed_if_empty(app.state.sessionmaker, app.state.runs)
        if seeded:
            logger.warning(
                "Empty database: seeded demo data, started %d runs", len(seeded.runs_started)
            )
    yield
    await app.state.runs.shutdown()  # active runs become 'interrupted' (resumable)
    await app.state.llm.aclose()
    await engine.dispose()


def create_app() -> FastAPI:
    """Build the FastAPI app. A factory function makes it easy to create fresh apps in tests."""
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=VERSION, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_list(),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        """Unexpected errors become a clear JSON error instead of a plain-text 500."""
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500, content={"detail": f"Internal error: {type(exc).__name__}"}
        )

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        """Liveness check. Render and the frontend call this to see if the server is awake."""
        return {"status": "ok", "app": settings.app_name, "environment": settings.environment}

    @app.get("/api/meta", tags=["meta"])
    async def meta(request: Request) -> MetaOut:
        llm = request.app.state.llm
        return MetaOut(
            app=settings.app_name,
            version=VERSION,
            environment=settings.environment,
            judge_configured=llm.configured,
            judge=llm.describe(),
            demo_agent_mode=settings.demo_agent_mode,
            demo_agents=[{"name": n, "description": d} for n, d in AGENT_DESCRIPTIONS.items()],
        )

    app.include_router(agents.router)
    app.include_router(suites.router)
    app.include_router(runs.router)
    app.include_router(demo.router)
    app.include_router(insights.router)
    app.include_router(generate.router)
    app.include_router(demo_agents_router)
    return app


app = create_app()
