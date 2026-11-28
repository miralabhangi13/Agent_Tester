"""Tests for the runner: retries, timeouts, concurrency, rate limiting, error isolation."""

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from app.adapters.base import AgentCallError
from app.core.models import AgentResponse, Case, CaseResult, Check, Suite
from app.runner.limits import RateLimiter, backoff_delay
from app.runner.runner import RunnerConfig, run_suite

pytestmark = pytest.mark.anyio

# Tiny backoff so retry tests run in milliseconds, and no rate limit.
FAST = RunnerConfig(
    concurrency=4,
    requests_per_minute=None,
    max_retries=2,
    backoff_base_s=0.001,
    backoff_cap_s=0.005,
)

Behaviour = Callable[[str], Awaitable[AgentResponse]]


class FakeAdapter:
    """An adapter whose behaviour is a small async function, so each test can script it."""

    name = "fake"

    def __init__(self, behaviour: Behaviour) -> None:
        self.behaviour = behaviour
        self.calls = 0

    async def run(
        self, input_text: str, context: dict[str, Any] | None, timeout_s: float
    ) -> AgentResponse:
        self.calls += 1
        return await self.behaviour(input_text)

    async def aclose(self) -> None:
        pass


def make_suite(n: int = 1, checks: list[Check] | None = None, timeout_s: float = 5.0) -> Suite:
    cases = [Case(id=f"case-{i}", input=f"task {i}", checks=checks or []) for i in range(n)]
    return Suite(name="test-suite", agent_defaults={"timeout_s": timeout_s}, cases=cases)


async def answer(text: str = "ok") -> AgentResponse:
    return AgentResponse(output=text)


# ---------- normal runs ----------


async def test_all_cases_pass_and_results_keep_suite_order() -> None:
    async def behaviour(input_text: str) -> AgentResponse:
        return await answer(f"answer to {input_text}")

    suite = make_suite(5, checks=[Check(type="contains", value="answer")])
    summary = await run_suite(suite, FakeAdapter(behaviour), FAST)

    assert [r.case_id for r in summary.results] == [f"case-{i}" for i in range(5)]
    assert (summary.total, summary.passed, summary.pass_rate) == (5, 5, 1.0)
    assert summary.agent_name == "fake"
    assert all(r.trace.latency_ms >= 0 for r in summary.results)


async def test_failed_check_marks_case_failed() -> None:
    suite = make_suite(1, checks=[Check(type="contains", value="refund")])
    summary = await run_suite(suite, FakeAdapter(lambda _: answer("no idea")), FAST)
    result = summary.results[0]
    assert result.status == "failed"
    assert summary.failed == 1
    assert summary.pass_rate == 0.0


async def test_skipped_checks_do_not_fail_a_case() -> None:
    suite = make_suite(1, checks=[Check(type="llm_judge", rubric="correctness")])
    summary = await run_suite(suite, FakeAdapter(lambda _: answer()), FAST)
    result = summary.results[0]
    assert result.status == "passed"
    assert result.scores[0].skipped
    assert result.score is None


# ---------- retries ----------


def flaky(failures: int, retryable: bool = True) -> FakeAdapter:
    """Fails `failures` times, then answers."""
    state = {"left": failures}

    async def behaviour(_: str) -> AgentResponse:
        if state["left"] > 0:
            state["left"] -= 1
            raise AgentCallError("HTTP 503: busy", retryable=retryable)
        return await answer()

    return FakeAdapter(behaviour)


async def test_retryable_error_is_retried_until_success() -> None:
    adapter = flaky(failures=2)
    summary = await run_suite(make_suite(), adapter, FAST)
    result = summary.results[0]
    assert result.status == "passed"
    assert result.attempts == 3
    assert result.trace.error is None
    assert adapter.calls == 3


async def test_gives_up_after_max_retries() -> None:
    adapter = flaky(failures=10)
    summary = await run_suite(make_suite(), adapter, FAST)
    result = summary.results[0]
    assert result.status == "error"
    assert result.attempts == 3  # 1 try + 2 retries
    assert "HTTP 503" in (result.trace.error or "")
    assert summary.errored == 1


async def test_non_retryable_error_is_not_retried() -> None:
    adapter = flaky(failures=1, retryable=False)
    summary = await run_suite(make_suite(), adapter, FAST)
    assert summary.results[0].status == "error"
    assert adapter.calls == 1


# ---------- timeouts and errors ----------


async def test_slow_agent_hits_the_case_timeout() -> None:
    async def slow(_: str) -> AgentResponse:
        await asyncio.sleep(5)
        return await answer()

    started = time.perf_counter()
    summary = await run_suite(make_suite(timeout_s=0.05), FakeAdapter(slow), FAST)
    assert time.perf_counter() - started < 2  # didn't wait the full 5s
    result = summary.results[0]
    assert result.status == "error"
    assert "did not respond within 0.05s" in (result.trace.error or "")


async def test_one_crashing_case_does_not_stop_the_run() -> None:
    async def behaviour(input_text: str) -> AgentResponse:
        if input_text == "task 1":
            raise ZeroDivisionError("bug in agent adapter")
        return await answer()

    summary = await run_suite(make_suite(3), FakeAdapter(behaviour), FAST)
    assert [r.status for r in summary.results] == ["passed", "error", "passed"]
    assert "ZeroDivisionError" in (summary.results[1].trace.error or "")


# ---------- concurrency and callbacks ----------


async def test_concurrency_limit_is_respected() -> None:
    in_flight = 0
    peak = 0

    async def behaviour(_: str) -> AgentResponse:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.02)
        in_flight -= 1
        return await answer()

    config = RunnerConfig(concurrency=3, requests_per_minute=None)
    await run_suite(make_suite(10), FakeAdapter(behaviour), config)
    assert peak == 3


@pytest.mark.parametrize("use_async_callback", [False, True])
async def test_on_result_is_called_for_every_case(use_async_callback: bool) -> None:
    seen: list[str] = []

    def sync_callback(result: CaseResult) -> None:
        seen.append(result.case_id)

    async def async_callback(result: CaseResult) -> None:
        seen.append(result.case_id)

    callback = async_callback if use_async_callback else sync_callback
    await run_suite(make_suite(4), FakeAdapter(lambda _: answer()), FAST, on_result=callback)
    assert sorted(seen) == ["case-0", "case-1", "case-2", "case-3"]


def test_runner_config_validation() -> None:
    with pytest.raises(ValueError):
        RunnerConfig(concurrency=0)
    with pytest.raises(ValueError):
        RunnerConfig(requests_per_minute=0)
    with pytest.raises(ValueError):
        RunnerConfig(max_retries=-1)


# ---------- rate limiter and backoff ----------


async def test_rate_limiter_waits_when_the_window_is_full() -> None:
    limiter = RateLimiter(max_calls=2, period_s=0.3)
    started = time.monotonic()
    await limiter.acquire()
    await limiter.acquire()
    assert time.monotonic() - started < 0.1  # the first two go straight through
    await limiter.acquire()  # the third must wait for the window to free up
    assert time.monotonic() - started >= 0.25


def test_rate_limiter_validation() -> None:
    with pytest.raises(ValueError):
        RateLimiter(max_calls=0)


def test_backoff_grows_exponentially_and_is_capped() -> None:
    rng = random.Random(0)
    for attempt, ceiling in [(0, 1.0), (1, 2.0), (2, 4.0), (5, 10.0)]:
        for _ in range(50):
            delay = backoff_delay(attempt, base_s=1.0, cap_s=10.0, rng=rng)
            assert 0.0 <= delay <= ceiling


def test_backoff_follows_retry_after_but_still_caps_it() -> None:
    assert backoff_delay(0, base_s=1.0, cap_s=10.0, retry_after_s=3.0) == 3.0
    assert backoff_delay(0, base_s=1.0, cap_s=10.0, retry_after_s=120.0) == 10.0
