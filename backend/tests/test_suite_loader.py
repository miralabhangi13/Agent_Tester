"""Tests for loading suites from YAML (app/core/suite_loader.py)."""

from pathlib import Path

import pytest

from app.core.suite_loader import SuiteLoadError, load_suite, parse_suite

FIXTURE = Path(__file__).parent / "fixtures" / "sample_suite.yaml"

# The example from CLAUDE.md, so we know the documented format really works.
EXAMPLE = """
name: customer-support-basics
agent_defaults: { timeout_s: 60 }
cases:
  - id: refund-policy
    input: "What is your refund policy for damaged items?"
    expected: "Mentions 30-day refund and photo proof"
    checks:
      - { type: contains, value: "30" }
      - { type: max_steps, value: 6 }
      - { type: tool_called, value: "policy_lookup" }
      - { type: llm_judge, rubric: "correctness, helpfulness, faithfulness", pass_threshold: 0.7 }
    tags: [policy]
"""


def test_parse_documented_example() -> None:
    suite = parse_suite(EXAMPLE)
    assert suite.name == "customer-support-basics"
    case = suite.cases[0]
    assert case.id == "refund-policy"
    assert [check.type for check in case.checks] == [
        "contains",
        "max_steps",
        "tool_called",
        "llm_judge",
    ]
    assert case.tags == ["policy"]


def test_load_suite_from_file() -> None:
    suite = load_suite(FIXTURE)
    assert [case.id for case in suite.cases] == ["refund-policy", "weather-tool"]


def test_missing_file() -> None:
    with pytest.raises(SuiteLoadError, match="not found"):
        load_suite("does/not/exist.yaml")


def test_yaml_syntax_error_reports_line_and_column() -> None:
    text = "name: x\ncases:\n  - id: a\n    input: [unclosed\n"
    with pytest.raises(SuiteLoadError) as info:
        parse_suite(text, source="bad.yaml")
    message = str(info.value)
    assert "bad.yaml: invalid YAML at line" in message
    assert "column" in message


def test_empty_file() -> None:
    with pytest.raises(SuiteLoadError, match="empty"):
        parse_suite("")


def test_top_level_must_be_a_mapping() -> None:
    with pytest.raises(SuiteLoadError, match="top level must be a mapping"):
        parse_suite("- just\n- a list\n")


def test_validation_error_points_at_the_case_and_check() -> None:
    text = """
name: s
cases:
  - id: refund-policy
    input: hi
    checks:
      - { type: contains, value: "30" }
      - { type: contains }
"""
    with pytest.raises(SuiteLoadError) as info:
        parse_suite(text)
    errors = info.value.errors
    assert len(errors) == 1
    assert errors[0] == (
        "cases[0] (id: refund-policy) > checks[1]: 'contains' check needs a non-empty text 'value'"
    )


def test_unknown_field_gets_a_spelling_hint() -> None:
    text = "name: s\ncases:\n  - id: a\n    input: hi\n    chekcs: []\n"
    with pytest.raises(SuiteLoadError) as info:
        parse_suite(text)
    assert info.value.errors == [
        "cases[0] (id: a) > chekcs: Extra inputs are not permitted "
        "(unknown field, check the spelling)"
    ]


def test_all_problems_are_reported_at_once() -> None:
    text = "cases:\n  - id: a\n  - input: hi\n"  # missing name, case 0 input, case 1 id
    with pytest.raises(SuiteLoadError) as info:
        parse_suite(text)
    assert "3 problems" in info.value.message
    assert "name: Field required" in info.value.errors
    assert "cases[0] (id: a) > input: Field required" in info.value.errors
    assert "cases[1] > id: Field required" in info.value.errors
