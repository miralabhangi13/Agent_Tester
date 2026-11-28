"""Trajectory scorer: judges *how* the agent worked, not just its final answer.

Looks at the list of tool calls and measures:
- repeats: a call identical (same tool + same args) to an earlier one, a sign of a loop.
- wasted steps: repeats, plus calls to tools outside `expected_tools` (when given).
- order: are the expected tools called in the expected order (subsequence match)?

score = efficiency x order_score, where efficiency = useful calls / all calls.
"""

import json

from app.core.models import Check, Score, Step, Trace


def _call_signature(step: Step) -> str:
    """Same tool + same args = same signature. sort_keys makes {"a":1,"b":2} == {"b":2,"a":1}."""
    return f"{step.name}:{json.dumps(step.args, sort_keys=True, default=str)}"


def score_trajectory(check: Check, trace: Trace) -> Score:
    if trace.steps is None:
        return Score(
            check_type=check.type,
            score=0.0,
            passed=False,
            skipped=True,
            reason="Agent did not report steps, so the trajectory can't be evaluated",
        )

    calls = [step for step in trace.steps if step.type == "tool_call"]
    seen: set[str] = set()
    repeats = 0
    for call in calls:
        signature = _call_signature(call)
        if signature in seen:
            repeats += 1
        seen.add(signature)

    expected = check.expected_tools
    off_plan = 0
    order_score = 1.0
    if expected:
        off_plan = sum(1 for call in calls if call.name not in expected)
        matched = 0
        for call in calls:
            if matched < len(expected) and call.name == expected[matched]:
                matched += 1
        order_score = matched / len(expected)

    wasted = repeats + off_plan
    efficiency = (len(calls) - wasted) / len(calls) if calls else 1.0
    efficiency = max(0.0, efficiency)
    score = round(efficiency * order_score, 4)

    problems: list[str] = []
    if repeats > check.max_repeats:
        problems.append(f"{repeats} repeated identical call(s) (allowed {check.max_repeats})")
    if check.max_wasted_steps is not None and wasted > check.max_wasted_steps:
        problems.append(f"{wasted} wasted step(s) (allowed {check.max_wasted_steps})")
    if order_score < 1.0 and expected:
        problems.append(f"expected tool order {' -> '.join(expected)} not followed")

    summary = (
        f"{len(calls)} tool call(s), {repeats} repeat(s), {wasted} wasted, "
        f"efficiency {efficiency:.0%}"
    )
    reason = summary if not problems else summary + "; " + "; ".join(problems)
    return Score(
        check_type=check.type,
        score=score,
        passed=not problems,
        reason=reason,
        details={
            "tool_calls": len(calls),
            "repeats": repeats,
            "wasted_steps": wasted,
            "efficiency": round(efficiency, 4),
            "order_score": round(order_score, 4),
        },
    )
