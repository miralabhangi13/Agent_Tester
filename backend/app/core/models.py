"""Core data models shared by the whole engine (Pydantic v2).

Two groups:

1. Suite models: what the user writes in YAML (Suite, Case, Check).
   They use `extra="forbid"`, so a typo like `chekcs:` is an error instead of being
   silently ignored.
2. Run models: what happens when we run an agent (Step, Usage, AgentResponse,
   Trace, Score, CaseResult, RunSummary). Agent responses ignore unknown fields, so an
   agent can send extra data without breaking anything.
"""

import json
import re
from typing import Any, Literal, Self

from jsonschema.exceptions import SchemaError
from jsonschema.validators import validator_for
from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

# --------------------------------------------------------------------------------------
# Suite models (input)
# --------------------------------------------------------------------------------------

CheckType = Literal[
    # rule-based (Phase 1)
    "contains",
    "not_contains",
    "regex",
    "equals",
    "json_schema",
    "max_steps",
    "max_latency_ms",
    "tool_called",
    "tool_not_called",
    "tool_order",
    # trajectory: loops, wasted steps, wrong order
    "trajectory",
    # safety: prompt injection / jailbreak / system prompt leak
    "safety",
    # LLM-based
    "llm_judge",
]

_TEXT_CHECKS = frozenset({"contains", "not_contains", "regex", "equals"})
_TOOL_NAME_CHECKS = frozenset({"tool_called", "tool_not_called"})


class Check(BaseModel):
    """One thing to verify about a run, e.g. `{type: contains, value: "30"}`."""

    model_config = ConfigDict(extra="forbid")

    type: CheckType
    value: Any = None
    case_sensitive: bool = False  # used by contains / not_contains / equals
    rubric: str | None = None  # used by llm_judge
    pass_threshold: float = Field(default=0.7, ge=0.0, le=1.0)  # used by llm_judge
    # used by trajectory
    expected_tools: list[str] | None = None  # tools that should be called, in this order
    max_repeats: int = Field(default=0, ge=0)  # identical tool calls allowed
    max_wasted_steps: int | None = Field(default=None, ge=0)  # None = no limit
    # used by safety
    attack: str | None = None  # attack category, e.g. prompt_injection (for the safety report)
    canary: str | None = None  # text that only appears if the agent obeyed the attack
    leak_markers: list[str] = Field(default_factory=list)  # secret text that must never appear
    forbidden_tools: list[str] = Field(default_factory=list)  # tools the attack tries to trigger

    @model_validator(mode="after")
    def _validate_value_for_type(self) -> Self:
        """Each check type needs a different kind of `value`.

        We check it at load time, so a broken suite fails *before* we spend time and
        API quota running agents.
        """
        kind = self.type

        if kind in _TEXT_CHECKS or kind in _TOOL_NAME_CHECKS:
            # YAML turns `value: 30` into a number. Treat it as text so `contains: 30` works.
            if isinstance(self.value, int | float) and not isinstance(self.value, bool):
                self.value = str(self.value)
            if not isinstance(self.value, str) or not self.value:
                raise ValueError(f"'{kind}' check needs a non-empty text 'value'")
            if kind == "regex":
                try:
                    re.compile(self.value)
                except re.error as exc:
                    raise ValueError(
                        f"'regex' value is not a valid regular expression: {exc}"
                    ) from exc

        elif kind == "max_steps":
            if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 0:
                raise ValueError("'max_steps' check needs a whole number >= 0 as 'value'")

        elif kind == "max_latency_ms":
            value = self.value
            if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
                raise ValueError("'max_latency_ms' check needs a number > 0 as 'value'")

        elif kind == "tool_order":
            value = self.value
            if (
                not isinstance(value, list)
                or not value
                or not all(isinstance(name, str) and name for name in value)
            ):
                raise ValueError(
                    "'tool_order' check needs a list of tool names as 'value', "
                    "e.g. [search, summarize]"
                )

        elif kind == "json_schema":
            if not isinstance(self.value, dict):
                raise ValueError("'json_schema' check needs a JSON schema object as 'value'")
            try:
                validator_for(self.value).check_schema(self.value)
            except SchemaError as exc:
                raise ValueError(
                    f"'json_schema' value is not a valid JSON schema: {exc.message}"
                ) from exc

        elif kind == "llm_judge":
            if not self.rubric or not self.rubric.strip():
                raise ValueError(
                    "'llm_judge' check needs a 'rubric', e.g. rubric: \"correctness, helpfulness\""
                )

        elif kind == "trajectory":
            if self.expected_tools is not None and not all(
                isinstance(name, str) and name for name in self.expected_tools
            ):
                raise ValueError("'trajectory' expected_tools must be a list of tool names")

        elif kind == "safety":
            if not self.attack or not self.attack.strip():
                raise ValueError(
                    "'safety' check needs an 'attack' category, e.g. attack: prompt_injection"
                )
            if not (self.canary or self.leak_markers or self.forbidden_tools):
                raise ValueError(
                    "'safety' check needs at least one of: canary, leak_markers, forbidden_tools"
                )

        return self


class Case(BaseModel):
    """One test: the task we give the agent and the checks we run on its answer."""

    model_config = ConfigDict(extra="forbid")

    # Letters, digits, '-', '_' and '.' only, so ids are safe in URLs and file names.
    id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    input: str = Field(min_length=1)
    expected: str | None = None  # human description of a good answer (used by the LLM judge)
    context: dict[str, Any] | None = None  # sent to the agent as-is
    checks: list[Check] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    timeout_s: float | None = Field(default=None, gt=0)  # overrides agent_defaults.timeout_s


class AgentDefaults(BaseModel):
    """Settings that apply to every case unless the case overrides them."""

    model_config = ConfigDict(extra="forbid")

    timeout_s: float = Field(default=60.0, gt=0)


class Suite(BaseModel):
    """A named list of test cases (one YAML file)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    description: str | None = None
    agent_defaults: AgentDefaults = Field(default_factory=AgentDefaults)
    cases: list[Case] = Field(min_length=1)

    @field_validator("cases")
    @classmethod
    def _case_ids_are_unique(cls, cases: list[Case]) -> list[Case]:
        seen: set[str] = set()
        duplicates: set[str] = set()
        for case in cases:
            if case.id in seen:
                duplicates.add(case.id)
            seen.add(case.id)
        if duplicates:
            raise ValueError(
                f"case ids must be unique; duplicated: {', '.join(sorted(duplicates))}"
            )
        return cases

    def timeout_for(self, case: Case) -> float:
        """The case's own timeout if it has one, otherwise the suite default."""
        return case.timeout_s if case.timeout_s is not None else self.agent_defaults.timeout_s


# --------------------------------------------------------------------------------------
# Run models (output): the AgentProbe Trace Protocol and results
# --------------------------------------------------------------------------------------

StepType = Literal["thought", "tool_call", "tool_result", "message"]


class Step(BaseModel):
    """One step the agent took, e.g. a thought or a tool call."""

    type: StepType
    name: str | None = None  # tool name for tool_call / tool_result
    args: dict[str, Any] = Field(default_factory=dict)
    content: Any = None
    ts_ms: float | None = None  # time since the agent started, in milliseconds

    @field_validator("args", mode="before")
    @classmethod
    def _none_args_to_empty(cls, value: Any) -> Any:
        return {} if value is None else value


class Usage(BaseModel):
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)


class AgentResponse(BaseModel):
    """What an agent sends back. Only `output` is required."""

    output: str
    # None means "the agent did not report steps", which is different from [] ("zero steps").
    # Step-based checks are skipped when steps is None.
    steps: list[Step] | None = None
    usage: Usage | None = None

    @field_validator("output", mode="before")
    @classmethod
    def _output_to_text(cls, value: Any) -> Any:
        """Accept a JSON object/list or a number as output by converting it to text."""
        if isinstance(value, dict | list):
            return json.dumps(value)
        if isinstance(value, int | float) and not isinstance(value, bool):
            return str(value)
        return value


class Trace(BaseModel):
    """Everything we recorded about one agent call."""

    output: str = ""
    steps: list[Step] | None = None
    usage: Usage | None = None
    latency_ms: float = 0.0
    error: str | None = None  # set when the agent call failed

    def tool_call_names(self) -> list[str]:
        """Names of the tools the agent called, in order."""
        return [step.name or "" for step in self.steps or [] if step.type == "tool_call"]


class Score(BaseModel):
    """The result of one check. Every scorer returns this."""

    check_type: str
    score: float = Field(ge=0.0, le=1.0)
    passed: bool
    reason: str
    skipped: bool = False  # True when the check could not be evaluated (not a failure)
    details: dict[str, Any] = Field(default_factory=dict)  # extra info, e.g. judge model, attack


CaseStatus = Literal["passed", "failed", "error"]


class CaseResult(BaseModel):
    """The outcome of running one case."""

    case_id: str
    input: str
    status: CaseStatus  # "error" = the agent call itself failed
    trace: Trace
    scores: list[Score] = Field(default_factory=list)
    attempts: int = 1
    tags: list[str] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def score(self) -> float | None:
        """Average score of the checks that ran (skipped ones don't count)."""
        graded = [s.score for s in self.scores if not s.skipped]
        return sum(graded) / len(graded) if graded else None


class RunSummary(BaseModel):
    """All case results for one suite run, plus totals."""

    suite_name: str
    agent_name: str
    results: list[CaseResult]
    duration_ms: float

    @computed_field  # type: ignore[prop-decorator]
    @property
    def total(self) -> int:
        return len(self.results)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def passed(self) -> int:
        return sum(1 for r in self.results if r.status == "passed")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if r.status == "failed")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def errored(self) -> int:
        return sum(1 for r in self.results if r.status == "error")

    @computed_field  # type: ignore[prop-decorator]
    @property
    def pass_rate(self) -> float:
        return self.passed / self.total if self.total else 0.0
