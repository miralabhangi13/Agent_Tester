"""Runs a suite against an agent: concurrency limit, rate limit, retries, per-case timeout.

Flow for each case:
    wait for a free slot (semaphore) -> wait for the rate limiter -> call the agent
    (with a timeout) -> on a retryable error, back off and try again -> score the trace.
"""

import asyncio
import inspect
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from app.adapters.base import AgentAdapter, AgentCallError
from app.core.limits import RateLimiter, backoff_delay
from app.core.models import AgentResponse, Case, CaseResult, RunSummary, Suite, Trace
from app.scorers.registry import ScoringContext, score_case

# Called after every finished case. Phase 3 will use it to save progress to the DB.
ResultCallback = Callable[[CaseResult], Awaitable[None] | None]


@dataclass(frozen=True)
class RunnerConfig:
    concurrency: int = 4  # max cases running at the same time
    requests_per_minute: int | None = 30  # None = no rate limit
    max_retries: int = 2  # extra attempts after the first one, for retryable errors only
    backoff_base_s: float = 0.5
    backoff_cap_s: float = 10.0

    def __post_init__(self) -> None:
        if self.concurrency < 1:
            raise ValueError("concurrency must be at least 1")
        if self.requests_per_minute is not None and self.requests_per_minute < 1:
            raise ValueError("requests_per_minute must be at least 1 (or None for no limit)")
        if self.max_retries < 0:
            raise ValueError("max_retries cannot be negative")


async def run_suite(
    suite: Suite,
    adapter: AgentAdapter,
    config: RunnerConfig | None = None,
    on_result: ResultCallback | None = None,
    scoring: ScoringContext | None = None,
    cases: list[Case] | None = None,
) -> RunSummary:
    """Run the suite's cases (or only `cases`, e.g. when resuming) and return the summary.

    Results come back in suite order.
    """
    config = config or RunnerConfig()
    semaphore = asyncio.Semaphore(config.concurrency)
    limiter = RateLimiter(config.requests_per_minute) if config.requests_per_minute else None
    started = time.perf_counter()
    to_run = suite.cases if cases is None else cases

    async def run_one(case: Case) -> CaseResult:
        async with semaphore:
            result = await run_case(
                case,
                adapter,
                timeout_s=suite.timeout_for(case),
                config=config,
                limiter=limiter,
                scoring=scoring,
            )
        if on_result is not None:
            maybe_awaitable = on_result(result)
            if inspect.isawaitable(maybe_awaitable):
                await maybe_awaitable
        return result

    # gather() runs all cases concurrently (the semaphore limits how many at once)
    # and returns results in the same order as the cases.
    results = await asyncio.gather(*(run_one(case) for case in to_run))
    return RunSummary(
        suite_name=suite.name,
        agent_name=adapter.name,
        results=list(results),
        duration_ms=(time.perf_counter() - started) * 1000,
    )


async def run_case(
    case: Case,
    adapter: AgentAdapter,
    *,
    timeout_s: float,
    config: RunnerConfig,
    limiter: RateLimiter | None = None,
    scoring: ScoringContext | None = None,
) -> CaseResult:
    """Run one case with retries. Never raises: any failure becomes an "error" result."""
    attempts = 0
    response: AgentResponse | None = None
    error: str | None = None
    latency_ms = 0.0

    while True:
        attempts += 1
        if limiter is not None:
            await limiter.acquire()
        start = time.perf_counter()
        try:
            # wait_for is the hard limit on total time, whatever the adapter does inside.
            response = await asyncio.wait_for(
                adapter.run(case.input, case.context, timeout_s), timeout=timeout_s
            )
            latency_ms = _ms_since(start)
            error = None
            break
        except TimeoutError:
            latency_ms = _ms_since(start)
            error = f"Agent did not respond within {timeout_s:g}s"
            break
        except AgentCallError as exc:
            latency_ms = _ms_since(start)
            error = str(exc)
            if exc.retryable and attempts <= config.max_retries:
                delay = backoff_delay(
                    attempts - 1,
                    base_s=config.backoff_base_s,
                    cap_s=config.backoff_cap_s,
                    retry_after_s=exc.retry_after_s,
                )
                await asyncio.sleep(delay)
                continue
            break
        except Exception as exc:  # a bug in an adapter must not crash the whole run
            latency_ms = _ms_since(start)
            error = f"Unexpected error: {type(exc).__name__}: {exc}"
            break

    if response is None:
        return CaseResult(
            case_id=case.id,
            input=case.input,
            status="error",
            trace=Trace(latency_ms=latency_ms, error=error),
            attempts=attempts,
            tags=case.tags,
        )

    trace = Trace(
        output=response.output,
        steps=response.steps,
        usage=response.usage,
        latency_ms=latency_ms,
    )
    scores = await score_case(case.checks, trace, case, scoring)
    # Skipped checks don't count. A case with no (runnable) checks passes if the call worked.
    passed = all(score.passed for score in scores if not score.skipped)
    return CaseResult(
        case_id=case.id,
        input=case.input,
        status="passed" if passed else "failed",
        trace=trace,
        scores=scores,
        attempts=attempts,
        tags=case.tags,
    )


def _ms_since(start: float) -> float:
    return (time.perf_counter() - start) * 1000
