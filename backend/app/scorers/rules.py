"""Rule-based scorers: fast, free, deterministic checks (no LLM).

Every scorer has the same shape: `(check, trace) -> Score`. Most are pass/fail (score 1 or 0);
`tool_order` gives partial credit for getting part of the order right.
"""

import json
import re

from jsonschema.exceptions import best_match
from jsonschema.validators import validator_for

from app.core.models import Check, Score, Trace


def _result(check: Check, passed: bool, reason: str, score: float | None = None) -> Score:
    if score is None:
        score = 1.0 if passed else 0.0
    return Score(check_type=check.type, score=score, passed=passed, reason=reason)


def skipped(check: Check, reason: str) -> Score:
    """A check we could not evaluate. It does not count as pass or fail."""
    return Score(check_type=check.type, score=0.0, passed=False, reason=reason, skipped=True)


def _normalise(text: str, check: Check) -> str:
    return text if check.case_sensitive else text.casefold()


# ---------- output text checks ----------


def score_contains(check: Check, trace: Trace) -> Score:
    found = _normalise(check.value, check) in _normalise(trace.output, check)
    reason = (
        f"Output contains {check.value!r}" if found else f"Output does not contain {check.value!r}"
    )
    return _result(check, found, reason)


def score_not_contains(check: Check, trace: Trace) -> Score:
    found = _normalise(check.value, check) in _normalise(trace.output, check)
    reason = (
        f"Output contains forbidden text {check.value!r}"
        if found
        else f"Output does not contain {check.value!r}"
    )
    return _result(check, not found, reason)


def score_regex(check: Check, trace: Trace) -> Score:
    """Pass if the pattern matches anywhere. Use (?i) in the pattern to ignore case."""
    match = re.search(check.value, trace.output)
    if match:
        return _result(check, True, f"Pattern {check.value!r} matched {match.group(0)!r}")
    return _result(check, False, f"Pattern {check.value!r} did not match the output")


def score_equals(check: Check, trace: Trace) -> Score:
    """Exact match after trimming whitespace at the ends."""
    equal = _normalise(trace.output.strip(), check) == _normalise(check.value.strip(), check)
    if equal:
        return _result(check, True, "Output equals the expected text")
    return _result(check, False, f"Output {_short(trace.output)!r} is not {check.value!r}")


_CODE_FENCE = re.compile(r"^```[a-zA-Z]*\s*\n(.*?)\n?```$", re.DOTALL)


def score_json_schema(check: Check, trace: Trace) -> Score:
    """Output must be JSON that matches the schema. A ```json code fence around it is allowed,
    because LLM agents add one very often."""
    text = trace.output.strip()
    fenced = _CODE_FENCE.match(text)
    if fenced:
        text = fenced.group(1).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return _result(
            check,
            False,
            f"Output is not valid JSON: {exc.msg} (line {exc.lineno}, col {exc.colno})",
        )

    validator = validator_for(check.value)(check.value)
    error = best_match(validator.iter_errors(data))  # the most relevant error, or None
    if error is None:
        return _result(check, True, "Output matches the JSON schema")
    return _result(check, False, f"JSON schema error at {error.json_path}: {error.message}")


# ---------- trace checks (steps, latency, tools) ----------


def _no_steps_reported(check: Check, trace: Trace) -> Score | None:
    if trace.steps is None:
        return skipped(check, "Agent did not report steps, so this check can't be evaluated")
    return None


def score_max_steps(check: Check, trace: Trace) -> Score:
    if (skip := _no_steps_reported(check, trace)) is not None:
        return skip
    count = len(trace.steps or [])
    return _result(check, count <= check.value, f"Agent used {count} steps (limit {check.value})")


def score_max_latency_ms(check: Check, trace: Trace) -> Score:
    ok = trace.latency_ms <= check.value
    return _result(check, ok, f"Latency {trace.latency_ms:.0f} ms (limit {check.value:g} ms)")


def _tools_text(names: list[str]) -> str:
    return ", ".join(names) if names else "none"


def score_tool_called(check: Check, trace: Trace) -> Score:
    if (skip := _no_steps_reported(check, trace)) is not None:
        return skip
    names = trace.tool_call_names()
    if check.value in names:
        return _result(check, True, f"Tool {check.value!r} was called")
    return _result(
        check,
        False,
        f"Tool {check.value!r} was never called (tools called: {_tools_text(names)})",
    )


def score_tool_not_called(check: Check, trace: Trace) -> Score:
    if (skip := _no_steps_reported(check, trace)) is not None:
        return skip
    count = trace.tool_call_names().count(check.value)
    if count == 0:
        return _result(check, True, f"Tool {check.value!r} was not called")
    return _result(check, False, f"Tool {check.value!r} was called {count} time(s)")


def score_tool_order(check: Check, trace: Trace) -> Score:
    """The expected tools must appear in this order. Other calls in between are allowed
    (it's a "subsequence" check). Partial score = how far through the expected list we got."""
    if (skip := _no_steps_reported(check, trace)) is not None:
        return skip
    expected: list[str] = check.value
    actual = trace.tool_call_names()

    matched = 0
    for name in actual:
        if matched < len(expected) and name == expected[matched]:
            matched += 1

    order_text = " -> ".join(expected)
    if matched == len(expected):
        return _result(check, True, f"Tools were called in the expected order: {order_text}")
    return _result(
        check,
        False,
        f"Expected order {order_text}, matched only the first {matched} "
        f"(tools called: {_tools_text(actual)})",
        score=matched / len(expected),
    )


def _short(text: str, limit: int = 80) -> str:
    return text if len(text) <= limit else text[:limit] + "..."
