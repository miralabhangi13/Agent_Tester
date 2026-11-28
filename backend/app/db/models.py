"""Database tables (SQLAlchemy 2 ORM).

Row classes end in "Row" so they don't clash with the Pydantic models in app/core/models.py
(e.g. `SuiteRow` is the table, `Suite` is the validated suite definition).

    agents ──< runs >── suites ──< cases
                │
                └──< case_results ──< scores
                          └── human_labels (0 or 1 per result)
    judge_cache (standalone key -> verdict)
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utcnow

RUN_STATUSES = ("queued", "running", "completed", "failed", "interrupted", "cancelled")
ACTIVE_STATUSES = ("queued", "running")


class AgentRow(Base):
    __tablename__ = "agents"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    # http(s)://... for a real agent, or demo:<name> for a built-in demo agent
    url: Mapped[str] = mapped_column(String(500))
    description: Mapped[str] = mapped_column(Text, default="")
    headers: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    runs: Mapped[list["RunRow"]] = relationship(
        back_populates="agent", cascade="all, delete-orphan", passive_deletes=True
    )


class SuiteRow(Base):
    __tablename__ = "suites"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    yaml_text: Mapped[str] = mapped_column(Text)  # the source the user wrote
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    cases: Mapped[list["CaseRow"]] = relationship(
        back_populates="suite",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CaseRow.position",
    )
    runs: Mapped[list["RunRow"]] = relationship(
        back_populates="suite", cascade="all, delete-orphan", passive_deletes=True
    )


class CaseRow(Base):
    """One case of a suite, stored separately so it can be listed and searched."""

    __tablename__ = "cases"
    __table_args__ = (UniqueConstraint("suite_id", "case_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    suite_id: Mapped[int] = mapped_column(ForeignKey("suites.id", ondelete="CASCADE"), index=True)
    case_key: Mapped[str] = mapped_column(String(100))  # the `id` from YAML
    position: Mapped[int] = mapped_column(Integer)
    input: Mapped[str] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    data: Mapped[dict[str, Any]] = mapped_column(JSON)  # the full validated case

    suite: Mapped[SuiteRow] = relationship(back_populates="cases")


class RunRow(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id", ondelete="CASCADE"), index=True)
    suite_id: Mapped[int] = mapped_column(ForeignKey("suites.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    judge_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    concurrency: Mapped[int] = mapped_column(Integer, default=4)
    # A copy of the suite at start time: editing the suite later doesn't change old runs,
    # and resuming runs exactly the same cases.
    suite_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON)

    total_cases: Mapped[int] = mapped_column(Integer, default=0)
    completed_cases: Mapped[int] = mapped_column(Integer, default=0)
    passed: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    errored: Mapped[int] = mapped_column(Integer, default=0)
    pass_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    agent: Mapped[AgentRow] = relationship(back_populates="runs")
    suite: Mapped[SuiteRow] = relationship(back_populates="runs")
    results: Mapped[list["CaseResultRow"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="CaseResultRow.position",
    )


class CaseResultRow(Base):
    __tablename__ = "case_results"
    __table_args__ = (UniqueConstraint("run_id", "case_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    case_key: Mapped[str] = mapped_column(String(100))
    position: Mapped[int] = mapped_column(Integer)
    input: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10))  # passed | failed | error
    output: Mapped[str] = mapped_column(Text, default="")
    trace: Mapped[dict[str, Any]] = mapped_column(JSON)  # {"steps": [...], "usage": {...}}
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    run: Mapped[RunRow] = relationship(back_populates="results")
    scores: Mapped[list["ScoreRow"]] = relationship(
        back_populates="case_result",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ScoreRow.check_index",
    )
    human_label: Mapped["HumanLabelRow | None"] = relationship(
        back_populates="case_result", cascade="all, delete-orphan", passive_deletes=True
    )


class ScoreRow(Base):
    __tablename__ = "scores"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_result_id: Mapped[int] = mapped_column(
        ForeignKey("case_results.id", ondelete="CASCADE"), index=True
    )
    check_index: Mapped[int] = mapped_column(Integer)
    check_type: Mapped[str] = mapped_column(String(30), index=True)
    check: Mapped[dict[str, Any]] = mapped_column(JSON)  # the check's settings
    score: Mapped[float] = mapped_column(Float)
    passed: Mapped[bool] = mapped_column(Boolean)
    skipped: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    case_result: Mapped[CaseResultRow] = relationship(back_populates="scores")


class HumanLabelRow(Base):
    """A person's pass/fail verdict on one result, used to calibrate the LLM judge."""

    __tablename__ = "human_labels"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_result_id: Mapped[int] = mapped_column(
        ForeignKey("case_results.id", ondelete="CASCADE"), unique=True
    )
    passed: Mapped[bool] = mapped_column(Boolean)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    case_result: Mapped[CaseResultRow] = relationship(back_populates="human_label")


class JudgeCacheRow(Base):
    __tablename__ = "judge_cache"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 hex
    value: Mapped[dict[str, Any]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
