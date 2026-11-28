"""Routes to start runs, follow their progress, read results with traces, and manage runs."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.deps import RunManagerDep, SessionDep
from app.api.schemas import CaseResultOut, RunIn, RunOut
from app.core.models import Suite
from app.core.suite_loader import parse_suite
from app.db.models import ACTIVE_STATUSES, AgentRow, CaseResultRow, RunRow, SuiteRow

router = APIRouter(prefix="/api/runs", tags=["runs"])

RESUMABLE = ("interrupted", "failed", "cancelled")


def run_to_out(row: RunRow) -> RunOut:
    return RunOut(
        id=row.id,
        agent_id=row.agent_id,
        agent_name=row.agent.name,
        suite_id=row.suite_id,
        suite_name=row.suite.name,
        status=row.status,
        judge_enabled=row.judge_enabled,
        total_cases=row.total_cases,
        completed_cases=row.completed_cases,
        passed=row.passed,
        failed=row.failed,
        errored=row.errored,
        pass_rate=row.pass_rate,
        avg_score=row.avg_score,
        avg_latency_ms=row.avg_latency_ms,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        error=row.error,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def result_to_out(row: CaseResultRow, include_trace: bool) -> CaseResultOut:
    out = CaseResultOut.model_validate(row)
    if not include_trace:
        out.trace = None
    return out


async def load_run(session: SessionDep, run_id: int) -> RunRow:
    row = (
        await session.execute(
            select(RunRow)
            .where(RunRow.id == run_id)
            .options(selectinload(RunRow.agent), selectinload(RunRow.suite))
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Run {run_id} not found")
    return row


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def start_run(body: RunIn, session: SessionDep, runs: RunManagerDep) -> RunOut:
    """Start a run in the background and return at once (202 Accepted). Poll GET /runs/{id}."""
    agent = await session.get(AgentRow, body.agent_id)
    if agent is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Agent {body.agent_id} not found")
    suite_row = await session.get(SuiteRow, body.suite_id)
    if suite_row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Suite {body.suite_id} not found")

    suite: Suite = parse_suite(suite_row.yaml_text, source=suite_row.name)
    row = RunRow(
        agent_id=agent.id,
        suite_id=suite_row.id,
        judge_enabled=body.judge,
        concurrency=body.concurrency,
        suite_snapshot=suite.model_dump(mode="json"),
        total_cases=len(suite.cases),
    )
    session.add(row)
    await session.commit()
    runs.start(row.id)
    return run_to_out(await load_run(session, row.id))


@router.get("")
async def list_runs(
    session: SessionDep,
    agent_id: int | None = None,
    suite_id: int | None = None,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[RunOut]:
    query = (
        select(RunRow)
        .options(selectinload(RunRow.agent), selectinload(RunRow.suite))
        .order_by(RunRow.created_at.desc(), RunRow.id.desc())
        .limit(limit)
    )
    if agent_id is not None:
        query = query.where(RunRow.agent_id == agent_id)
    if suite_id is not None:
        query = query.where(RunRow.suite_id == suite_id)
    if status_filter is not None:
        query = query.where(RunRow.status == status_filter)
    return [run_to_out(row) for row in (await session.execute(query)).scalars()]


@router.get("/{run_id}")
async def get_run(run_id: int, session: SessionDep) -> RunOut:
    return run_to_out(await load_run(session, run_id))


@router.get("/{run_id}/results")
async def list_results(
    run_id: int,
    session: SessionDep,
    status_filter: Literal["passed", "failed", "error"] | None = Query(
        default=None, alias="status"
    ),
    tag: str | None = None,
    include_trace: bool = False,
) -> list[CaseResultOut]:
    await load_run(session, run_id)
    query = (
        select(CaseResultRow)
        .where(CaseResultRow.run_id == run_id)
        .options(selectinload(CaseResultRow.scores), selectinload(CaseResultRow.human_label))
        .order_by(CaseResultRow.position)
    )
    if status_filter is not None:
        query = query.where(CaseResultRow.status == status_filter)
    rows = list((await session.execute(query)).scalars())
    if tag is not None:  # tags are a JSON list; filtering in Python works on SQLite and Postgres
        rows = [row for row in rows if tag in (row.tags or [])]
    return [result_to_out(row, include_trace) for row in rows]


@router.get("/{run_id}/results/{case_key}")
async def get_result(run_id: int, case_key: str, session: SessionDep) -> CaseResultOut:
    """One case result with its full trace (for the trace viewer)."""
    row = (
        await session.execute(
            select(CaseResultRow)
            .where(CaseResultRow.run_id == run_id, CaseResultRow.case_key == case_key)
            .options(selectinload(CaseResultRow.scores), selectinload(CaseResultRow.human_label))
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"No result for case {case_key!r} in run {run_id}"
        )
    return result_to_out(row, include_trace=True)


@router.post("/{run_id}/resume", status_code=status.HTTP_202_ACCEPTED)
async def resume_run(run_id: int, session: SessionDep, runs: RunManagerDep) -> RunOut:
    """Continue an interrupted/failed/cancelled run: only cases without a result are run."""
    row = await load_run(session, run_id)
    if row.status not in RESUMABLE or runs.is_active(run_id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Run {run_id} is {row.status}; only {', '.join(RESUMABLE)} runs can be resumed",
        )
    row.status = "queued"
    row.finished_at = None
    await session.commit()
    runs.start(run_id)
    return run_to_out(row)


@router.post("/{run_id}/cancel")
async def cancel_run(run_id: int, session: SessionDep, runs: RunManagerDep) -> RunOut:
    row = await load_run(session, run_id)
    if row.status not in ACTIVE_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Run {run_id} is not running")
    if not await runs.cancel(run_id):
        row.status = "cancelled"  # queued but its task is gone (e.g. after a restart)
        await session.commit()
    session.expire_all()
    return run_to_out(await load_run(session, run_id))


@router.delete("/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_run(run_id: int, session: SessionDep, runs: RunManagerDep) -> None:
    row = await load_run(session, run_id)
    if runs.is_active(run_id):
        await runs.cancel(run_id)
    await session.delete(row)
    await session.commit()
