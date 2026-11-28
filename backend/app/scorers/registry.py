"""Maps each check type to its scorer and runs all checks for a case.

Rule, trajectory and safety scorers are plain functions `(check, trace) -> Score`.
The LLM judge is async and also needs the case, an LLM client and the judge cache, which
are passed in a ScoringContext.
"""

from collections.abc import Callable
from dataclasses import dataclass

from app.core.models import Case, Check, Score, Trace
from app.llm.cache import JudgeCache
from app.llm.client import LLMClient
from app.scorers import rules
from app.scorers.llm_judge import score_llm_judge
from app.scorers.safety import score_safety
from app.scorers.trajectory import score_trajectory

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
    "trajectory": score_trajectory,
    "safety": score_safety,
}


@dataclass
class ScoringContext:
    """What scorers may need besides the check and the trace."""

    llm: LLMClient | None = None
    judge_cache: JudgeCache | None = None


async def score_check(
    check: Check, trace: Trace, case: Case | None = None, ctx: ScoringContext | None = None
) -> Score:
    """Run one check. Never raises: a bug in a scorer becomes a failed Score, not a crash."""
    ctx = ctx or ScoringContext()
    try:
        if check.type == "llm_judge":
            return await score_llm_judge(check, trace, case, ctx.llm, ctx.judge_cache)
        scorer = RULE_SCORERS.get(check.type)
        if scorer is None:
            return rules.skipped(check, f"No scorer for '{check.type}', so it was skipped")
        return scorer(check, trace)
    except Exception as exc:
        return Score(
            check_type=check.type,
            score=0.0,
            passed=False,
            reason=f"Scorer error: {type(exc).__name__}: {exc}",
        )


async def score_case(
    checks: list[Check], trace: Trace, case: Case | None = None, ctx: ScoringContext | None = None
) -> list[Score]:
    # One at a time on purpose: judge calls share a small free-tier rate limit anyway.
    return [await score_check(check, trace, case, ctx) for check in checks]
