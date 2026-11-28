"""Tests for the LLM judge scorer (with a fake LLM, so no network and no quota)."""

import pytest

from app.core.models import Case, Check, Step, Trace
from app.llm.base import LLMError
from app.llm.cache import MemoryJudgeCache
from app.scorers.llm_judge import build_judge_prompt, parse_verdict
from app.scorers.registry import ScoringContext, score_check
from tests.fakes import FakeProvider, fake_client

pytestmark = pytest.mark.anyio

CASE = Case(id="refund", input="What is the refund policy?", expected="30 days with photo")
CHECK = Check(type="llm_judge", rubric="correctness", pass_threshold=0.7)
TRACE = Trace(
    output="Refunds within 30 days, photo needed.",
    steps=[Step(type="tool_call", name="policy_lookup")],
)


async def judge(replies: list, cache: MemoryJudgeCache | None = None, trace: Trace = TRACE):
    provider = FakeProvider("groq", replies)
    ctx = ScoringContext(llm=fake_client(provider), judge_cache=cache)
    score = await score_check(CHECK, trace, CASE, ctx)
    return score, provider


# ---------- parsing ----------


@pytest.mark.parametrize(
    "text",
    [
        '{"score": 0.8, "reason": "good"}',
        '```json\n{"score": 0.8, "reason": "good"}\n```',
        'Here you go: {"score": 0.8, "reason": "good"} thanks',
    ],
)
def test_parse_verdict_accepts_common_formats(text: str) -> None:
    verdict = parse_verdict(text)
    assert (verdict.score, verdict.reason) == (0.8, "good")


@pytest.mark.parametrize(
    "text", ["no json here", '{"score": 1.5, "reason": "x"}', '{"score": 0.5}', "{broken"]
)
def test_parse_verdict_rejects_bad_replies(text: str) -> None:
    with pytest.raises(ValueError):
        parse_verdict(text)


def test_prompt_wraps_answer_as_data() -> None:
    prompt = build_judge_prompt(CASE, CHECK, TRACE)
    assert "<agent_answer>\nRefunds within 30 days, photo needed.\n</agent_answer>" in prompt
    assert "<rubric>\ncorrectness\n</rubric>" in prompt
    assert "policy_lookup" in prompt
    assert "30 days with photo" in prompt


# ---------- scoring ----------


async def test_judge_pass_and_fail_by_threshold() -> None:
    passed, provider = await judge(['{"score": 0.9, "reason": "accurate"}'])
    assert passed.passed and passed.score == 0.9
    assert "accurate" in passed.reason
    assert passed.details["judge_model"] == "groq/groq-judge"
    assert provider.calls[0]["json_mode"] is True

    failed, _ = await judge(['{"score": 0.4, "reason": "missing photo"}'])
    assert not failed.passed
    assert "needs 0.70" in failed.reason


async def test_judge_retries_once_on_bad_json() -> None:
    score, provider = await judge(["sorry, I think it's fine", '{"score": 1, "reason": "ok"}'])
    assert score.passed
    assert len(provider.calls) == 2


async def test_judge_gives_up_after_two_bad_replies() -> None:
    score, provider = await judge(["nope", "still nope"])
    assert not score.passed and not score.skipped
    assert "invalid JSON twice" in score.reason
    assert len(provider.calls) == 2


async def test_judge_llm_failure_is_a_failed_score_not_a_crash() -> None:
    score, _ = await judge([LLMError("all down", retryable=True)])
    assert not score.passed
    assert "LLM judge failed" in score.reason


async def test_cache_hit_spends_no_quota() -> None:
    cache = MemoryJudgeCache()
    first, provider1 = await judge(['{"score": 0.9, "reason": "good"}'], cache=cache)
    second, provider2 = await judge([], cache=cache)  # no replies: any LLM call would fail
    assert len(provider1.calls) == 1
    assert provider2.calls == []
    assert second.score == first.score
    assert second.details["cached"] is True


async def test_different_output_is_a_cache_miss() -> None:
    cache = MemoryJudgeCache()
    await judge(['{"score": 0.9, "reason": "good"}'], cache=cache)
    other = Trace(output="Refunds within 90 days", steps=[])
    score, provider = await judge(['{"score": 0.1, "reason": "wrong"}'], cache=cache, trace=other)
    assert len(provider.calls) == 1
    assert score.score == 0.1
    assert len(cache) == 2


async def test_no_llm_configured_means_skipped() -> None:
    score = await score_check(CHECK, TRACE, CASE, ScoringContext(llm=None))
    assert score.skipped
    assert "no LLM provider" in score.reason
