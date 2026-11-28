"""RunManager: runs suites in the background inside the API process and saves progress.

Why not a separate worker? Render's free plan has no background workers, so runs execute as
asyncio tasks inside the web service. To survive the service being stopped (it spins down after
15 minutes idle), every finished case is saved in its own transaction straight away:
a restart only loses the cases that were in flight.

Lifecycle of a run:  queued -> running -> completed | failed | cancelled | interrupted
  - interrupted: the server stopped mid-run (marked on shutdown, or on the next startup).
  - resume: runs only the cases that have no saved result yet.
"""

import asyncio
import contextlib
from typing import Any

from sqlalchemy import func, select, update

from app.adapters.factory import make_adapter
from app.core.models import Case, CaseResult, Suite
from app.db.base import utcnow
from app.db.judge_cache import SqlJudgeCache
from app.db.models import ACTIVE_STATUSES, AgentRow, CaseResultRow, RunRow, ScoreRow
from app.db.session import SessionMaker
from app.llm.client import LLMClient
from app.runner.runner import RunnerConfig, run_suite
from app.scorers.registry import ScoringContext


class RunManager:
    def __init__(
        self,
        sessionmaker: SessionMaker,
        *,
        llm: LLMClient | None = None,
        demo_mode: str = "scripted",
        agent_rpm: int | None = 60,
    ) -> None:
        self._sessionmaker = sessionmaker
        self.llm = llm
        self._demo_mode = demo_mode
        self._agent_rpm = agent_rpm
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self._write_lock = asyncio.Lock()  # one DB write at a time (SQLite allows one writer)
        self._shutting_down = False

    # ---------- public API ----------

    def is_active(self, run_id: int) -> bool:
        return run_id in self._tasks

    def start(self, run_id: int) -> None:
        """Start a run in the background. Returns immediately."""
        if run_id in self._tasks:
            return
        task = asyncio.create_task(self._execute(run_id), name=f"run-{run_id}")
        # Keep a reference: asyncio only keeps weak references to tasks, so an unreferenced
        # task can be garbage-collected while it is still running.
        self._tasks[run_id] = task
        task.add_done_callback(lambda _: self._tasks.pop(run_id, None))

    async def wait(self, run_id: int) -> None:
        """Wait until a run's task finishes (used by tests and the CLI)."""
        task = self._tasks.get(run_id)
        if task is not None:
            with contextlib.suppress(asyncio.CancelledError):
                await task

    async def wait_all(self) -> None:
        """Wait for every active run (tests, and the CLI-style seed)."""
        for run_id in list(self._tasks):
            await self.wait(run_id)

    async def cancel(self, run_id: int) -> bool:
        task = self._tasks.get(run_id)
        if task is None:
            return False
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
        return True

    async def shutdown(self) -> None:
        """Called when the server stops: active runs become 'interrupted' (resumable)."""
        self._shutting_down = True
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def recover_interrupted(self) -> int:
        """On startup: runs left 'queued'/'running' by a crash or restart are interrupted."""
        async with self._sessionmaker() as session:
            result = await session.execute(
                update(RunRow)
                .where(RunRow.status.in_(ACTIVE_STATUSES))
                .values(status="interrupted", error="The server restarted during this run.")
            )
            await session.commit()
            return result.rowcount or 0

    # ---------- the background task ----------

    async def _execute(self, run_id: int) -> None:
        adapter = None
        try:
            async with self._sessionmaker() as session:
                run = await session.get(RunRow, run_id)
                if run is None:
                    return
                agent = await session.get(AgentRow, run.agent_id)
                if agent is None:
                    raise ValueError(f"Agent {run.agent_id} no longer exists")
                suite = Suite.model_validate(run.suite_snapshot)
                done = set(
                    (
                        await session.execute(
                            select(CaseResultRow.case_key).where(CaseResultRow.run_id == run_id)
                        )
                    ).scalars()
                )
                remaining = [case for case in suite.cases if case.id not in done]
                judge_enabled = run.judge_enabled
                concurrency = run.concurrency
                run.status = "running"
                run.error = None
                run.started_at = run.started_at or utcnow()
                await session.commit()
                agent_url, agent_headers = agent.url, dict(agent.headers or {})

            adapter = make_adapter(
                agent_url, agent_headers or None, llm=self.llm, demo_mode=self._demo_mode
            )
            scoring = ScoringContext(
                llm=self.llm if judge_enabled else None,
                judge_cache=SqlJudgeCache(self._sessionmaker),
            )
            config = RunnerConfig(concurrency=concurrency, requests_per_minute=self._agent_rpm)
            positions = {case.id: index for index, case in enumerate(suite.cases)}
            cases_by_id = {case.id: case for case in suite.cases}

            async def save(result: CaseResult) -> None:
                await self._save_result(run_id, result, cases_by_id[result.case_id], positions)

            await run_suite(
                suite, adapter, config, on_result=save, scoring=scoring, cases=remaining
            )
            await self._finish(run_id, "completed")
        except asyncio.CancelledError:
            await self._finish(
                run_id,
                "interrupted" if self._shutting_down else "cancelled",
                "The server stopped during this run." if self._shutting_down else None,
            )
            raise
        except Exception as exc:  # e.g. a bad agent URL: the run fails, the server keeps going
            await self._finish(run_id, "failed", f"{type(exc).__name__}: {exc}")
        finally:
            if adapter is not None:
                await adapter.aclose()

    async def _save_result(
        self, run_id: int, result: CaseResult, case: Case, positions: dict[str, int]
    ) -> None:
        usage = result.trace.usage
        input_tokens = usage.input_tokens if usage else 0
        output_tokens = usage.output_tokens if usage else 0
        row = CaseResultRow(
            run_id=run_id,
            case_key=result.case_id,
            position=positions[result.case_id],
            input=result.input,
            status=result.status,
            output=result.trace.output,
            trace=result.trace.model_dump(mode="json", exclude={"output"}),
            error=result.trace.error,
            latency_ms=result.trace.latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            attempts=result.attempts,
            score=result.score,
            tags=result.tags,
            scores=[
                ScoreRow(
                    check_index=index,
                    check_type=score.check_type,
                    check=case.checks[index].model_dump(mode="json", exclude_defaults=True),
                    score=score.score,
                    passed=score.passed,
                    skipped=score.skipped,
                    reason=score.reason,
                    details=score.details,
                )
                for index, score in enumerate(result.scores)
            ],
        )
        async with self._write_lock, self._sessionmaker() as session:
            session.add(row)
            run = await session.get(RunRow, run_id)
            if run is not None:
                run.completed_cases += 1
                if result.status == "passed":
                    run.passed += 1
                elif result.status == "failed":
                    run.failed += 1
                else:
                    run.errored += 1
                run.input_tokens += input_tokens
                run.output_tokens += output_tokens
            await session.commit()

    async def _finish(self, run_id: int, status: str, error: str | None = None) -> None:
        """Set the final status and recompute totals from the saved results."""
        async with self._write_lock, self._sessionmaker() as session:
            run = await session.get(RunRow, run_id)
            if run is None:
                return
            stats: Any = (
                await session.execute(
                    select(
                        func.count(CaseResultRow.id),
                        func.avg(CaseResultRow.score),
                        func.avg(CaseResultRow.latency_ms),
                        func.coalesce(func.sum(CaseResultRow.input_tokens), 0),
                        func.coalesce(func.sum(CaseResultRow.output_tokens), 0),
                    ).where(CaseResultRow.run_id == run_id)
                )
            ).one()
            counts = dict(
                (
                    await session.execute(
                        select(CaseResultRow.status, func.count())
                        .where(CaseResultRow.run_id == run_id)
                        .group_by(CaseResultRow.status)
                    )
                ).all()
            )
            completed = stats[0]
            run.completed_cases = completed
            run.passed = counts.get("passed", 0)
            run.failed = counts.get("failed", 0)
            run.errored = counts.get("error", 0)
            run.pass_rate = run.passed / completed if completed else None
            run.avg_score = float(stats[1]) if stats[1] is not None else None
            run.avg_latency_ms = float(stats[2]) if stats[2] is not None else None
            run.input_tokens = int(stats[3])
            run.output_tokens = int(stats[4])
            run.status = status
            run.error = error
            run.finished_at = utcnow()
            await session.commit()
