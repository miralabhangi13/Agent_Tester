"""Agreement statistics for judge calibration."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Agreement:
    n: int
    agree: int
    accuracy: float | None
    kappa: float | None
    both_pass: int
    judge_pass_human_fail: int
    judge_fail_human_pass: int
    both_fail: int


def agreement(pairs: list[tuple[bool, bool]]) -> Agreement:
    """Compare judge verdicts with human labels. Each pair is (judge_passed, human_passed).

    Accuracy = how often they agree.
    Cohen's kappa = agreement *beyond what chance alone would give*:
        kappa = (p_observed - p_chance) / (1 - p_chance)
    where p_chance = P(both say pass by chance) + P(both say fail by chance).
    Example: if 90% of answers are "pass", a judge that always says "pass" gets 90% accuracy
    but kappa = 0, because it learned nothing. That is why kappa is the honest number.
    """
    n = len(pairs)
    both_pass = sum(1 for j, h in pairs if j and h)
    jp_hf = sum(1 for j, h in pairs if j and not h)
    jf_hp = sum(1 for j, h in pairs if not j and h)
    both_fail = sum(1 for j, h in pairs if not j and not h)
    agree = both_pass + both_fail
    if n == 0:
        return Agreement(0, 0, None, None, 0, 0, 0, 0)

    p_observed = agree / n
    judge_yes = (both_pass + jp_hf) / n
    human_yes = (both_pass + jf_hp) / n
    p_chance = judge_yes * human_yes + (1 - judge_yes) * (1 - human_yes)
    if p_chance == 1.0:
        # Both always gave the same single answer: kappa is undefined; call it perfect if equal.
        kappa = 1.0 if p_observed == 1.0 else 0.0
    else:
        kappa = (p_observed - p_chance) / (1 - p_chance)
    return Agreement(n, agree, p_observed, round(kappa, 4), both_pass, jp_hf, jf_hp, both_fail)


def kappa_meaning(kappa: float | None) -> str:
    """The usual Landis & Koch (1977) labels."""
    if kappa is None:
        return "not enough labels yet"
    if kappa < 0:
        return "worse than chance"
    for limit, label in [(0.2, "slight"), (0.4, "fair"), (0.6, "moderate"), (0.8, "substantial")]:
        if kappa <= limit:
            return f"{label} agreement"
    return "almost perfect agreement"
