"""FastAPI entry point. Run with: uvicorn app.main:app --reload"""

from fastapi import FastAPI

from app.core.config import get_settings


def create_app() -> FastAPI:
    """Build the FastAPI app. A factory function makes it easy to create fresh apps in tests."""
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0")

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        """Liveness check. Render and the frontend call this to see if the server is awake."""
        return {"status": "ok", "app": settings.app_name, "environment": settings.environment}

    return app


app = create_app()
