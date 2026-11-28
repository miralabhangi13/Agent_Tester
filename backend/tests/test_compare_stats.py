"""Tests for run comparison and Cohen's kappa (pure functions, no database)."""

import pytest

from app.core.compare import CaseOutcome, classify, compare_cases
from app.core.stats import agreement, kappa_meaning


@pytest.mark.parametrize(
    ("a", "b", "change"),
    [
        ("passed", "failed", "regression"),
        ("passed", "error", "regression"),
        ("failed", "passed", "fixed"),
        ("passed", "passed", "still_passing"),
        ("failed", "error", "still_failing"),
        (None, "passed", "only_in_b"),
        ("passed", None, "only_in_a"),
    ],
)
def test_classify(a: str | None, b: str | None, change: str) -> None:
    assert classify(a, b) == change


def outcome(key: str, status: str, score: float, latency: float = 100.0) -> CaseOutcome:
    return CaseOutcome(key, f"input {key}", status, score, latency)


def test_compare_cases_puts_regressions_first_with_deltas() -> None:
    a = [outcome("x", "passed", 1.0, 100), outcome("y", "passed", 1.0), outcome("z", "failed", 0.0)]
    b = [
        outcome("x", "passed", 1.0, 150),
        outcome("y", "failed", 0.25),
        outcome("w", "passed", 1.0),
    ]
    rows = compare_cases(a, b)
    assert [(r.case_key, r.change) for r in rows] == [
        ("y", "regression"),
        ("z", "only_in_a"),
        ("w", "only_in_b"),
        ("x", "still_passing"),
    ]
    assert rows[0].score_delta == -0.75
    assert rows[3].latency_delta_ms == 50


def test_kappa_textbook_example() -> None:
    # judge/human: (T,T) (F,F) (F,T) -> po = 2/3, pe = 4/9, kappa = 0.4
    result = agreement([(True, True), (False, False), (False, True)])
    assert result.accuracy == pytest.approx(2 / 3)
    assert result.kappa == pytest.approx(0.4)
    assert (result.both_pass, result.both_fail, result.judge_fail_human_pass) == (1, 1, 1)


def test_kappa_catches_a_judge_that_always_says_pass() -> None:
    # 9 of 10 answers really pass. A lazy judge that always says "pass" scores 90% accuracy...
    pairs = [(True, True)] * 9 + [(True, False)]
    result = agreement(pairs)
    assert result.accuracy == pytest.approx(0.9)
    assert result.kappa == pytest.approx(0.0)  # ...but kappa shows it learned nothing


def test_kappa_perfect_and_empty() -> None:
    assert agreement([(True, True), (False, False)]).kappa == 1.0
    assert agreement([(True, True), (True, True)]).kappa == 1.0  # all agree on one class
    empty = agreement([])
    assert (empty.n, empty.accuracy, empty.kappa) == (0, None, None)


@pytest.mark.parametrize(
    ("kappa", "meaning"),
    [
        (None, "not enough labels yet"),
        (-0.1, "worse than chance"),
        (0.1, "slight agreement"),
        (0.5, "moderate agreement"),
        (0.7, "substantial agreement"),
        (0.95, "almost perfect agreement"),
    ],
)
def test_kappa_meaning(kappa: float | None, meaning: str) -> None:
    assert kappa_meaning(kappa) == meaning
