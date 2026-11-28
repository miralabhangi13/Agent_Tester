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

    # Frontend URL allowed by CORS (comma-separated if more than one)
    cors_origins: str = "http://localhost:3000"

    # LLM settings. Model names are never hardcoded in the code, they come from here.
    llm_provider: str = "groq"  # groq | gemini | ollama
    judge_model: str = ""
    agent_model: str = ""
    groq_api_key: str = ""
    gemini_api_key: str = ""
    ollama_base_url: str = "http://localhost:11434"


@lru_cache
def get_settings() -> Settings:
    """Return one shared Settings object (created once, then cached)."""
    return Settings()
