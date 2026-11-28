"""Maps each check type to its scorer function and runs all checks for a case."""

from collections.abc import Callable

from app.core.models import Check, Score, Trace
from app.scorers import rules

ScorerFn = Callable[[Check, Trace], Score]

# A dict lookup instead of a long if/elif chain: adding a scorer = adding one line.
RULE_SCORERS: dict[str, ScorerFn] = {
    "contains": rules.score_contains,
    "not_contains": rules.score_not_contains,
    "regex": rules.score_regex,
    "equals": rules.score_equals,
    "json_schema": rules.score_json_schema,
    "max_steps": rules.score_max_steps,
    "max_latency_ms": rules.score_max_latency_ms,
    "tool_called": rules.score_tool_called,
    "tool_not_called": rules.score_tool_not_called,
    "tool_order": rules.score_tool_order,
}


def score_check(check: Check, trace: Trace) -> Score:
    """Run one check. Never raises: a bug in a scorer becomes a failed Score, not a crash."""
    scorer = RULE_SCORERS.get(check.type)
    if scorer is None:
        return rules.skipped(check, f"No scorer for '{check.type}' yet, so this check was skipped")
    try:
        return scorer(check, trace)
    except Exception as exc:
        return Score(
            check_type=check.type,
            score=0.0,
            passed=False,
            reason=f"Scorer error: {type(exc).__name__}: {exc}",
        )


def score_case(checks: list[Check], trace: Trace) -> list[Score]:
    return [score_check(check, trace) for check in checks]
