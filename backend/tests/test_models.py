"""Tests for the Pydantic models in app/core/models.py."""

import json
import re

import pytest
from pydantic import ValidationError

from app.core.models import AgentResponse, Case, CaseResult, Check, Score, Step, Suite, Trace

# ---------- Check ----------


def test_text_check_accepts_a_number_value_as_text() -> None:
    check = Check(type="contains", value=30)
    assert check.value == "30"


def test_valid_checks_of_every_kind() -> None:
    Check(type="regex", value=r"\d+ days")
    Check(type="max_steps", value=0)
    Check(type="max_latency_ms", value=1500.5)
    Check(type="tool_order", value=["search", "summarize"])
    Check(type="json_schema", value={"type": "object", "required": ["answer"]})
    judge = Check(type="llm_judge", rubric="correctness")
    assert judge.pass_threshold == 0.7


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"type": "contains"}, "needs a non-empty text 'value'"),
        ({"type": "tool_called", "value": ""}, "needs a non-empty text 'value'"),
        ({"type": "regex", "value": "(unclosed"}, "not a valid regular expression"),
        ({"type": "max_steps", "value": -1}, "whole number >= 0"),
        ({"type": "max_steps", "value": True}, "whole number >= 0"),
        ({"type": "max_latency_ms", "value": 0}, "number > 0"),
        ({"type": "tool_order", "value": []}, "list of tool names"),
        ({"type": "tool_order", "value": ["a", 3]}, "list of tool names"),
        ({"type": "json_schema", "value": "not a dict"}, "JSON schema object"),
        ({"type": "json_schema", "value": {"type": "banana"}}, "not a valid JSON schema"),
        ({"type": "llm_judge"}, "needs a 'rubric'"),
        ({"type": "llm_judge", "rubric": "x", "pass_threshold": 1.5}, "less than or equal to 1"),
        ({"type": "no_such_check", "value": "x"}, "Input should be"),
        ({"type": "contains", "value": "x", "valeu": "y"}, "Extra inputs are not permitted"),
    ],
)
def test_invalid_checks_are_rejected(data: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=re.escape(message)):
        Check.model_validate(data)


# ---------- Case / Suite ----------


def test_case_id_must_be_url_safe() -> None:
    with pytest.raises(ValidationError):
        Case(id="has spaces", input="hi")


def test_suite_rejects_duplicate_case_ids() -> None:
    with pytest.raises(ValidationError, match="duplicated: a"):
        Suite(name="s", cases=[Case(id="a", input="x"), Case(id="a", input="y")])


def test_suite_needs_at_least_one_case() -> None:
    with pytest.raises(ValidationError):
        Suite(name="s", cases=[])


def test_case_timeout_overrides_suite_default() -> None:
    fast = Case(id="fast", input="x", timeout_s=5)
    normal = Case(id="normal", input="y")
    suite = Suite(name="s", agent_defaults={"timeout_s": 30}, cases=[fast, normal])
    assert suite.timeout_for(fast) == 5
    assert suite.timeout_for(normal) == 30


# ---------- Agent response / trace ----------


def test_agent_response_only_needs_output() -> None:
    response = AgentResponse.model_validate({"output": "hi"})
    assert response.steps is None  # "not reported", which is different from []
    assert response.usage is None


def test_agent_response_converts_json_output_to_text() -> None:
    response = AgentResponse.model_validate({"output": {"answer": 42}})
    assert json.loads(response.output) == {"answer": 42}


def test_agent_response_ignores_unknown_fields() -> None:
    response = AgentResponse.model_validate({"output": "hi", "debug": {"x": 1}})
    assert response.output == "hi"


def test_step_with_null_args_becomes_empty_dict() -> None:
    assert Step(type="tool_call", name="search", args=None).args == {}


def test_step_rejects_unknown_type() -> None:
    with pytest.raises(ValidationError):
        Step(type="dance")


def test_trace_tool_call_names_in_order() -> None:
    trace = Trace(
        steps=[
            Step(type="thought", content="hmm"),
            Step(type="tool_call", name="search"),
            Step(type="tool_result", name="search"),
            Step(type="tool_call", name="summarize"),
        ]
    )
    assert trace.tool_call_names() == ["search", "summarize"]


def test_case_result_score_ignores_skipped_checks() -> None:
    result = CaseResult(
        case_id="c",
        input="x",
        status="passed",
        trace=Trace(),
        scores=[
            Score(check_type="contains", score=1.0, passed=True, reason=""),
            Score(check_type="tool_order", score=0.5, passed=False, reason=""),
            Score(check_type="llm_judge", score=0.0, passed=False, reason="", skipped=True),
        ],
    )
    assert result.score == 0.75
