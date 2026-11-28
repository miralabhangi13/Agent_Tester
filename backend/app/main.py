"""FastAPI entry point. Run with: uvicorn app.main:app --reload"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import get_settings
from app.demo_agents.router import router as demo_agents_router
from app.llm.client import build_llm_client


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Runs once at startup (before `yield`) and once at shutdown (after it)."""
    app.state.llm = build_llm_client(get_settings())
    yield
    await app.state.llm.aclose()


def create_app() -> FastAPI:
    """Build the FastAPI app. A factory function makes it easy to create fresh apps in tests."""
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        """Liveness check. Render and the frontend call this to see if the server is awake."""
        return {"status": "ok", "app": settings.app_name, "environment": settings.environment}

    app.include_router(demo_agents_router)
    return app


app = create_app()
