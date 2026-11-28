"""Compare two runs case by case: what got worse (regressions), what got better (fixes).

Run A is the baseline (e.g. yesterday / the old agent), run B is the candidate (today / the new
agent). Used by the API (/api/compare) and the CLI (`agentprobe compare`) for CI regression gates.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

CaseChange = Literal[
    "regression", "fixed", "still_passing", "still_failing", "only_in_a", "only_in_b"
]


@dataclass(frozen=True)
class CaseOutcome:
    """The few facts about one case result that a comparison needs."""

    case_key: str
    input: str
    status: str  # passed | failed | error
    score: float | None
    latency_ms: float | None


class CaseComparison(BaseModel):
    case_key: str
    input: str
    change: CaseChange
    a_status: str | None
    b_status: str | None
    a_score: float | None
    b_score: float | None
    score_delta: float | None
    a_latency_ms: float | None
    b_latency_ms: float | None
    latency_delta_ms: float | None


def classify(a_status: str | None, b_status: str | None) -> CaseChange:
    if a_status is None:
        return "only_in_b"
    if b_status is None:
        return "only_in_a"
    a_pass, b_pass = a_status == "passed", b_status == "passed"
    if a_pass and not b_pass:
        return "regression"
    if b_pass and not a_pass:
        return "fixed"
    return "still_passing" if a_pass else "still_failing"


def _delta(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round(b - a, 4)


_ORDER = {
    "regression": 0,
    "fixed": 1,
    "still_failing": 2,
    "only_in_a": 3,
    "only_in_b": 4,
    "still_passing": 5,
}


def compare_cases(a: list[CaseOutcome], b: list[CaseOutcome]) -> list[CaseComparison]:
    """Match cases by key. Regressions come first, because they matter most."""
    a_by_key = {o.case_key: o for o in a}
    b_by_key = {o.case_key: o for o in b}
    keys = list(a_by_key) + [k for k in b_by_key if k not in a_by_key]
    rows: list[CaseComparison] = []
    for key in keys:
        old, new = a_by_key.get(key), b_by_key.get(key)
        rows.append(
            CaseComparison(
                case_key=key,
                input=(new or old).input,  # type: ignore[union-attr]
                change=classify(old.status if old else None, new.status if new else None),
                a_status=old.status if old else None,
                b_status=new.status if new else None,
                a_score=old.score if old else None,
                b_score=new.score if new else None,
                score_delta=_delta(old.score if old else None, new.score if new else None),
                a_latency_ms=old.latency_ms if old else None,
                b_latency_ms=new.latency_ms if new else None,
                latency_delta_ms=_delta(
                    old.latency_ms if old else None, new.latency_ms if new else None
                ),
            )
        )
    rows.sort(key=lambda row: _ORDER[row.change])
    return rows
