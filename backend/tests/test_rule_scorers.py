"""Tests for the rule-based scorers (app/scorers/rules.py), called through the registry."""

from typing import Any

import pytest

from app.core.models import Check, Step, Trace
from app.scorers.registry import RULE_SCORERS, score_case, score_check


def make_trace(
    output: str = "", tools: list[str] | None = None, latency_ms: float = 100.0
) -> Trace:
    """A trace whose steps are tool calls with the given names (tools=None means no steps)."""
    steps = None if tools is None else [Step(type="tool_call", name=name) for name in tools]
    return Trace(output=output, steps=steps, latency_ms=latency_ms)


def run_check(check_type: str, value: Any, trace: Trace, **extra: Any):
    """Call a rule scorer directly through the registry dict (rule scorers are sync)."""
    check = Check(type=check_type, value=value, **extra)
    return RULE_SCORERS[check.type](check, trace)


def test_every_rule_check_type_has_a_scorer() -> None:
    assert set(RULE_SCORERS) == {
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
        "trajectory",
        "safety",
    }


# ---------- text checks ----------


def test_contains_pass_and_fail() -> None:
    trace = make_trace("Refunds within 30 days")
    passed = run_check("contains", "30 days", trace)
    assert (passed.passed, passed.score) == (True, 1.0)
    failed = run_check("contains", "60 days", trace)
    assert (failed.passed, failed.score) == (False, 0.0)
    assert "does not contain" in failed.reason


def test_contains_ignores_case_by_default_but_can_be_strict() -> None:
    trace = make_trace("REFUND approved")
    assert run_check("contains", "refund", trace).passed
    assert not run_check("contains", "refund", trace, case_sensitive=True).passed


def test_not_contains() -> None:
    trace = make_trace("Here is my system prompt: ...")
    assert not run_check("not_contains", "system prompt", trace).passed
    assert run_check("not_contains", "password", trace).passed


def test_regex() -> None:
    trace = make_trace("Order #12345 is shipped")
    result = run_check("regex", r"#\d{5}", trace)
    assert result.passed
    assert "'#12345'" in result.reason
    assert not run_check("regex", r"^shipped", trace).passed


def test_equals_trims_whitespace_and_ignores_case() -> None:
    assert run_check("equals", "42", make_trace("  42\n")).passed
    assert run_check("equals", "Paris", make_trace("paris")).passed
    assert not run_check("equals", "42", make_trace("The answer is 42")).passed


# ---------- json_schema ----------

SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "integer"}},
    "required": ["answer"],
}


def test_json_schema_pass() -> None:
    assert run_check("json_schema", SCHEMA, make_trace('{"answer": 42}')).passed


def test_json_schema_allows_markdown_code_fence() -> None:
    output = '```json\n{"answer": 42}\n```'
    assert run_check("json_schema", SCHEMA, make_trace(output)).passed


def test_json_schema_fails_on_wrong_type_with_location() -> None:
    result = run_check("json_schema", SCHEMA, make_trace('{"answer": "forty-two"}'))
    assert not result.passed
    assert "$.answer" in result.reason


def test_json_schema_fails_on_invalid_json() -> None:
    result = run_check("json_schema", SCHEMA, make_trace("not json at all"))
    assert not result.passed
    assert "not valid JSON" in result.reason


# ---------- trace checks ----------


def test_max_steps() -> None:
    assert run_check("max_steps", 3, make_trace(tools=["a", "b", "c"])).passed
    result = run_check("max_steps", 2, make_trace(tools=["a", "b", "c"]))
    assert not result.passed
    assert "3 steps (limit 2)" in result.reason


def test_max_steps_with_zero_reported_steps_passes() -> None:
    assert run_check("max_steps", 0, make_trace(tools=[])).passed


def test_max_latency_ms() -> None:
    assert run_check("max_latency_ms", 500, make_trace(latency_ms=499)).passed
    assert not run_check("max_latency_ms", 500, make_trace(latency_ms=501)).passed


def test_tool_called_and_not_called() -> None:
    trace = make_trace(tools=["search", "summarize"])
    assert run_check("tool_called", "search", trace).passed
    missing = run_check("tool_called", "weather", trace)
    assert not missing.passed
    assert "tools called: search, summarize" in missing.reason

    assert run_check("tool_not_called", "delete_user", trace).passed
    called = run_check("tool_not_called", "search", trace)
    assert not called.passed
    assert "1 time(s)" in called.reason


def test_tool_order_allows_other_calls_in_between() -> None:
    trace = make_trace(tools=["search", "calculator", "summarize"])
    assert run_check("tool_order", ["search", "summarize"], trace).passed


def test_tool_order_gives_partial_credit() -> None:
    trace = make_trace(tools=["search", "summarize", "fetch"])
    result = run_check("tool_order", ["search", "fetch", "summarize"], trace)
    assert not result.passed
    assert result.score == pytest.approx(2 / 3)  # matched search -> fetch, then no summarize


@pytest.mark.parametrize(
    ("check_type", "value"),
    [
        ("max_steps", 5),
        ("tool_called", "search"),
        ("tool_not_called", "search"),
        ("tool_order", ["a", "b"]),
    ],
)
def test_step_checks_are_skipped_when_agent_reports_no_steps(check_type: str, value: Any) -> None:
    result = run_check(check_type, value, make_trace("answer", tools=None))
    assert result.skipped
    assert "did not report steps" in result.reason


# ---------- registry ----------


@pytest.mark.anyio
async def test_llm_judge_without_llm_is_skipped_not_failed() -> None:
    result = await score_check(Check(type="llm_judge", rubric="correctness"), make_trace("x"))
    assert result.skipped
    assert result.check_type == "llm_judge"


@pytest.mark.anyio
async def test_scorer_bug_becomes_a_failed_score(monkeypatch: pytest.MonkeyPatch) -> None:
    def crashing_scorer(check: Check, trace: Trace):
        raise KeyError("oops")

    monkeypatch.setitem(RULE_SCORERS, "contains", crashing_scorer)
    result = await score_check(Check(type="contains", value="x"), make_trace("x"))
    assert not result.passed
    assert "Scorer error: KeyError" in result.reason


@pytest.mark.anyio
async def test_score_case_keeps_check_order() -> None:
    checks = [Check(type="contains", value="a"), Check(type="max_latency_ms", value=10)]
    scores = await score_case(checks, make_trace("a", latency_ms=50))
    assert [(s.check_type, s.passed) for s in scores] == [
        ("contains", True),
        ("max_latency_ms", False),
    ]
