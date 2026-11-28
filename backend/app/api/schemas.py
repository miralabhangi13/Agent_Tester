"""Request and response models for the REST API (separate from DB rows on purpose:
the API shape can stay stable even if the tables change)."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# ---------- agents ----------


class AgentIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(min_length=1, max_length=500)
    description: str = ""
    headers: dict[str, str] = Field(default_factory=dict)


class AgentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    url: str
    description: str
    # Header *names* only: values often hold API keys and must not be sent back to browsers.
    header_names: list[str] = Field(default_factory=list)
    created_at: datetime


# ---------- suites ----------


class SuiteIn(BaseModel):
    """Create/update a suite from YAML text, or from a structured `suite` object."""

    yaml: str | None = None
    suite: dict[str, Any] | None = None


class ValidateIn(BaseModel):
    yaml: str


class ValidateOut(BaseModel):
    valid: bool
    message: str
    errors: list[str] = Field(default_factory=list)
    case_count: int = 0
    check_count: int = 0


class CaseOut(BaseModel):
    id: str
    input: str
    expected: str | None = None
    tags: list[str] = Field(default_factory=list)
    checks: list[dict[str, Any]] = Field(default_factory=list)


class SuiteOut(BaseModel):
    id: int
    name: str
    description: str
    case_count: int
    created_at: datetime
    updated_at: datetime


class SuiteDetail(SuiteOut):
    yaml: str
    cases: list[CaseOut]


# ---------- runs ----------


class RunIn(BaseModel):
    agent_id: int
    suite_id: int
    judge: bool = True  # run llm_judge checks (uses free LLM quota)
    concurrency: int = Field(default=4, ge=1, le=16)


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    agent_id: int
    agent_name: str
    suite_id: int
    suite_name: str
    status: str
    judge_enabled: bool
    total_cases: int
    completed_cases: int
    passed: int
    failed: int
    errored: int
    pass_rate: float | None
    avg_score: float | None
    avg_latency_ms: float | None
    input_tokens: int
    output_tokens: int
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class ScoreOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    check_index: int
    check_type: str
    check: dict[str, Any]
    score: float
    passed: bool
    skipped: bool
    reason: str
    details: dict[str, Any]


class HumanLabelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    passed: bool
    note: str
    updated_at: datetime


class CaseResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    run_id: int
    case_key: str
    position: int
    input: str
    status: str
    output: str
    error: str | None
    latency_ms: float
    input_tokens: int
    output_tokens: int
    attempts: int
    score: float | None
    tags: list[str]
    scores: list[ScoreOut]
    human_label: HumanLabelOut | None = None
    trace: dict[str, Any] | None = None  # steps + usage; left out of list responses by default


class MetaOut(BaseModel):
    app: str
    version: str
    environment: str
    judge_configured: bool
    judge: str
    demo_agent_mode: str
    demo_agents: list[dict[str, str]]
