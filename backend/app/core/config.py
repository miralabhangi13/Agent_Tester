"""App configuration.

All settings come from environment variables (or a local `.env` file).
This is the ONLY place in the code that reads the environment, so the rest of
the app just does `from app.core.config import get_settings`.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed settings. Each field maps to an env var with the same name (case-insensitive)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # General
    app_name: str = "AgentProbe"
    environment: str = "development"  # development | production | test

    # Database: SQLite locally, Neon Postgres in production
    database_url: str = "sqlite:///./agentprobe.db"
    # Create missing tables at startup (handy for dev/tests). Production: false + Alembic.
    db_auto_create: bool = True

    # Frontend URL allowed by CORS (comma-separated if more than one)
    cors_origins: str = "http://localhost:3000"

    # LLM settings. Model names are never hardcoded in the code, they come from here,
    # because free model lists change often.
    llm_provider: str = "groq"  # main provider: groq | gemini | ollama
    judge_model: str = ""  # main provider's model for the LLM judge
    agent_model: str = ""  # main provider's model for the demo agents (llm mode)
    llm_fallback_providers: str = ""  # comma-separated, tried in order, e.g. "gemini,ollama"
    groq_model: str = ""  # model to use when groq is a *fallback* provider
    gemini_model: str = ""  # model to use when gemini is a *fallback* provider
    ollama_model: str = ""  # model to use when ollama is a *fallback* provider
    groq_api_key: str = ""
    gemini_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai"
    llm_rpm: int = 20  # client-side requests-per-minute limit, per provider
    llm_timeout_s: float = 60.0
    llm_max_retries: int = 2  # full passes over the provider chain after the first

    # Demo agents: "scripted" (deterministic, free) or "llm" (real LLM agent)
    demo_agent_mode: str = "scripted"
    # Folder with the example suites used by /api/demo/seed ("" = <repo>/suites)
    suites_dir: str = ""
    # Production: fill an EMPTY database with demo agents, suites and runs at startup
    seed_demo_on_startup: bool = False

    def fallback_list(self) -> list[str]:
        return [p.strip() for p in self.llm_fallback_providers.split(",") if p.strip()]

    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return one shared Settings object (created once, then cached)."""
    return Settings()
