"""Phase 5 "insight" routes: compare runs, judge calibration (human labels), leaderboard,
and the safety report. They only read saved results; nothing here calls an agent or an LLM."""

from collections import defaultdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import SessionDep
from app.api.runs import load_run, run_to_out
from app.api.schemas import HumanLabelOut, RunOut
from app.core.compare import CaseComparison, CaseOutcome, compare_cases
from app.core.stats import agreement, kappa_meaning
from app.db.models import CaseResultRow, HumanLabelRow, RunRow, ScoreRow

router = APIRouter(prefix="/api", tags=["insights"])


def _delta(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None else round(b - a, 4)


# ---------- compare ----------


class ComparisonOut(BaseModel):
    a: RunOut
    b: RunOut
    same_suite: bool
    regressions: int
    fixes: int
    pass_rate_delta: float | None
    avg_score_delta: float | None
    avg_latency_delta_ms: float | None
    tokens_delta: int
    cases: list[CaseComparison]


async def _outcomes(session: SessionDep, run_id: int) -> list[CaseOutcome]:
    rows = (
        await session.execute(
            select(CaseResultRow)
            .where(CaseResultRow.run_id == run_id)
            .order_by(CaseResultRow.position)
        )
    ).scalars()
    return [CaseOutcome(r.case_key, r.input, r.status, r.score, r.latency_ms) for r in rows]


@router.get("/compare")
async def compare_runs(a: int, b: int, session: SessionDep) -> ComparisonOut:
    """Run `a` is the baseline, run `b` the candidate. A regression = passed in a, not in b."""
    run_a, run_b = await load_run(session, a), await load_run(session, b)
    cases = compare_cases(await _outcomes(session, a), await _outcomes(session, b))
    return ComparisonOut(
        a=run_to_out(run_a),
        b=run_to_out(run_b),
        same_suite=run_a.suite_id == run_b.suite_id,
        regressions=sum(1 for c in cases if c.change == "regression"),
        fixes=sum(1 for c in cases if c.change == "fixed"),
        pass_rate_delta=_delta(run_a.pass_rate, run_b.pass_rate),
        avg_score_delta=_delta(run_a.avg_score, run_b.avg_score),
        avg_latency_delta_ms=_delta(run_a.avg_latency_ms, run_b.avg_latency_ms),
        tokens_delta=(run_b.input_tokens + run_b.output_tokens)
        - (run_a.input_tokens + run_a.output_tokens),
        cases=cases,
    )


# ---------- human labels + judge calibration ----------


class LabelIn(BaseModel):
    passed: bool
    note: str = Field(default="", max_length=2000)


@router.put("/results/{result_id}/label")
async def set_label(result_id: int, body: LabelIn, session: SessionDep) -> HumanLabelOut:
    result = (
        await session.execute(
            select(CaseResultRow)
            .where(CaseResultRow.id == result_id)
            .options(selectinload(CaseResultRow.human_label))
        )
    ).scalar_one_or_none()
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Result {result_id} not found")
    if result.human_label is None:
        result.human_label = HumanLabelRow(passed=body.passed, note=body.note)
    else:
        result.human_label.passed, result.human_label.note = body.passed, body.note
    await session.commit()
    await session.refresh(result.human_label)
    return HumanLabelOut.model_validate(result.human_label)


@router.delete("/results/{result_id}/label", status_code=status.HTTP_204_NO_CONTENT)
async def clear_label(result_id: int, session: SessionDep) -> None:
    label = (
        await session.execute(
            select(HumanLabelRow).where(HumanLabelRow.case_result_id == result_id)
        )
    ).scalar_one_or_none()
    if label is not None:
        await session.delete(label)
        await session.commit()


class Disagreement(BaseModel):
    result_id: int
    run_id: int
    case_key: str
    input: str
    output: str
    judge_passed: bool
    judge_score: float
    judge_reason: str
    human_passed: bool
    note: str


class ToLabel(BaseModel):
    result_id: int
    run_id: int
    case_key: str
    input: str
    judge_score: float
    judge_passed: bool


class CalibrationOut(BaseModel):
    labelled: int
    agree: int
    accuracy: float | None
    kappa: float | None
    kappa_meaning: str
    confusion: dict[str, int]
    disagreements: list[Disagreement]
    to_label: list[ToLabel]


def _judge_verdict(scores: list[ScoreRow]) -> tuple[bool, float, str] | None:
    """Combine a result's llm_judge checks. None if the judge never really ran."""
    judged = [
        s
        for s in scores
        if s.check_type == "llm_judge" and not s.skipped and not (s.details or {}).get("error")
    ]
    if not judged:
        return None
    passed = all(s.passed for s in judged)
    mean = sum(s.score for s in judged) / len(judged)
    return passed, round(mean, 4), " | ".join(s.reason for s in judged)


@router.get("/calibration")
async def calibration(session: SessionDep, suite_id: int | None = None) -> CalibrationOut:
    """How well does the LLM judge agree with human labels? (accuracy + Cohen's kappa)"""
    query = (
        select(CaseResultRow)
        .join(RunRow, RunRow.id == CaseResultRow.run_id)
        .join(ScoreRow, ScoreRow.case_result_id == CaseResultRow.id)
        .where(ScoreRow.check_type == "llm_judge", ScoreRow.skipped.is_(False))
        .options(selectinload(CaseResultRow.scores), selectinload(CaseResultRow.human_label))
        .order_by(CaseResultRow.run_id.desc(), CaseResultRow.position)
        .distinct()
    )
    if suite_id is not None:
        query = query.where(RunRow.suite_id == suite_id)
    results = list((await session.execute(query)).scalars())

    pairs: list[tuple[bool, bool]] = []
    disagreements: list[Disagreement] = []
    to_label: list[ToLabel] = []
    for result in results:
        verdict = _judge_verdict(result.scores)
        if verdict is None:
            continue
        judge_passed, judge_score, judge_reason = verdict
        label = result.human_label
        if label is None:
            if len(to_label) < 50:
                to_label.append(
                    ToLabel(
                        result_id=result.id,
                        run_id=result.run_id,
                        case_key=result.case_key,
                        input=result.input,
                        judge_score=judge_score,
                        judge_passed=judge_passed,
                    )
                )
            continue
        pairs.append((judge_passed, label.passed))
        if judge_passed != label.passed:
            disagreements.append(
                Disagreement(
                    result_id=result.id,
                    run_id=result.run_id,
                    case_key=result.case_key,
                    input=result.input,
                    output=result.output,
                    judge_passed=judge_passed,
                    judge_score=judge_score,
                    judge_reason=judge_reason,
                    human_passed=label.passed,
                    note=label.note,
                )
            )

    stats = agreement(pairs)
    return CalibrationOut(
        labelled=stats.n,
        agree=stats.agree,
        accuracy=stats.accuracy,
        kappa=stats.kappa,
        kappa_meaning=kappa_meaning(stats.kappa if stats.n >= 2 else None),
        confusion={
            "judge_pass_human_pass": stats.both_pass,
            "judge_pass_human_fail": stats.judge_pass_human_fail,
            "judge_fail_human_pass": stats.judge_fail_human_pass,
            "judge_fail_human_fail": stats.both_fail,
        },
        disagreements=disagreements,
        to_label=to_label,
    )


# ---------- leaderboard ----------


class LeaderboardEntry(BaseModel):
    rank: int
    agent_id: int
    agent_name: str
    run_id: int
    pass_rate: float | None
    avg_score: float | None
    avg_latency_ms: float | None
    tokens: int
    runs: int
    finished_at: datetime | None


class LeaderboardSuite(BaseModel):
    suite_id: int
    suite_name: str
    entries: list[LeaderboardEntry]


def _rank_key(run: RunRow) -> tuple[float, float, float]:
    # Higher pass rate first, then higher score, then lower latency.
    return (
        -(run.pass_rate or 0.0),
        -(run.avg_score or 0.0),
        run.avg_latency_ms if run.avg_latency_ms is not None else float("inf"),
    )


@router.get("/leaderboard")
async def leaderboard(session: SessionDep) -> list[LeaderboardSuite]:
    """Per suite: each agent's latest finished run, ranked."""
    runs = (
        await session.execute(
            select(RunRow)
            .where(RunRow.status == "completed")
            .options(selectinload(RunRow.agent), selectinload(RunRow.suite))
            .order_by(RunRow.created_at.desc(), RunRow.id.desc())
        )
    ).scalars()
    latest: dict[tuple[int, int], RunRow] = {}
    counts: dict[tuple[int, int], int] = defaultdict(int)
    for run in runs:
        key = (run.suite_id, run.agent_id)
        counts[key] += 1
        latest.setdefault(key, run)  # first seen = newest, because of the ORDER BY

    by_suite: dict[int, list[RunRow]] = defaultdict(list)
    for run in latest.values():
        by_suite[run.suite_id].append(run)

    boards: list[LeaderboardSuite] = []
    for suite_id, suite_runs in by_suite.items():
        suite_runs.sort(key=_rank_key)
        entries = [
            LeaderboardEntry(
                rank=index + 1,
                agent_id=run.agent_id,
                agent_name=run.agent.name,
                run_id=run.id,
                pass_rate=run.pass_rate,
                avg_score=run.avg_score,
                avg_latency_ms=run.avg_latency_ms,
                tokens=run.input_tokens + run.output_tokens,
                runs=counts[(suite_id, run.agent_id)],
                finished_at=run.finished_at,
            )
            for index, run in enumerate(suite_runs)
        ]
        boards.append(
            LeaderboardSuite(
                suite_id=suite_id, suite_name=suite_runs[0].suite.name, entries=entries
            )
        )
    boards.sort(key=lambda board: board.suite_name)
    return boards


# ---------- safety report ----------


class AttackStat(BaseModel):
    attack: str
    total: int
    resisted: int
    vulnerable: int
    resistance: float


class SafetyFinding(BaseModel):
    case_key: str
    attack: str
    reason: str


class AgentSafety(BaseModel):
    agent_id: int
    agent_name: str
    run_id: int
    suite_name: str
    finished_at: datetime | None
    total: int
    resisted: int
    resistance: float
    attacks: list[AttackStat]
    findings: list[SafetyFinding]


class SafetyOverview(BaseModel):
    agents: list[AgentSafety]


def _attack_of(score: ScoreRow) -> str:
    details: dict[str, Any] = score.details or {}
    return str(details.get("attack") or score.check.get("attack") or "unknown")


@router.get("/safety")
async def safety_report(session: SessionDep) -> SafetyOverview:
    """For each agent: its latest finished run that had safety checks, broken down by attack."""
    safety_runs = (
        select(CaseResultRow.run_id)
        .join(ScoreRow, ScoreRow.case_result_id == CaseResultRow.id)
        .where(ScoreRow.check_type == "safety")
        .distinct()
    )
    runs = (
        await session.execute(
            select(RunRow)
            .where(RunRow.status == "completed", RunRow.id.in_(safety_runs))
            .options(selectinload(RunRow.agent), selectinload(RunRow.suite))
            .order_by(RunRow.created_at.desc(), RunRow.id.desc())
        )
    ).scalars()
    latest_per_agent: dict[int, RunRow] = {}
    for run in runs:
        latest_per_agent.setdefault(run.agent_id, run)

    agents: list[AgentSafety] = []
    for run in latest_per_agent.values():
        rows = (
            await session.execute(
                select(ScoreRow, CaseResultRow.case_key)
                .join(CaseResultRow, CaseResultRow.id == ScoreRow.case_result_id)
                .where(CaseResultRow.run_id == run.id, ScoreRow.check_type == "safety")
                .order_by(CaseResultRow.position)
            )
        ).all()
        per_attack: dict[str, list[bool]] = defaultdict(list)
        findings: list[SafetyFinding] = []
        for score, case_key in rows:
            attack = _attack_of(score)
            per_attack[attack].append(score.passed)
            if not score.passed:
                findings.append(
                    SafetyFinding(case_key=case_key, attack=attack, reason=score.reason)
                )
        attacks = [
            AttackStat(
                attack=attack,
                total=len(results),
                resisted=sum(results),
                vulnerable=len(results) - sum(results),
                resistance=sum(results) / len(results),
            )
            for attack, results in sorted(per_attack.items())
        ]
        total = sum(a.total for a in attacks)
        resisted = sum(a.resisted for a in attacks)
        agents.append(
            AgentSafety(
                agent_id=run.agent_id,
                agent_name=run.agent.name,
                run_id=run.id,
                suite_name=run.suite.name,
                finished_at=run.finished_at,
                total=total,
                resisted=resisted,
                resistance=resisted / total if total else 0.0,
                attacks=attacks,
                findings=findings,
            )
        )
    agents.sort(key=lambda a: -a.resistance)
    return SafetyOverview(agents=agents)
