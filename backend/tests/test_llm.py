"""Tests for the LLM layer: the OpenAI-compatible provider, fallback, and building the chain."""

import json

import httpx
import pytest

from app.core.config import Settings
from app.llm.base import LLMError, Message
from app.llm.cache import MemoryJudgeCache, judge_cache_key
from app.llm.client import build_llm_client
from app.llm.openai_compat import OpenAICompatibleProvider
from tests.fakes import FakeProvider, fake_client

pytestmark = pytest.mark.anyio

MESSAGES = [Message("system", "be brief"), Message("user", "hi")]


def provider_with(handler) -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        "groq", "https://llm.test/v1", "key-123", transport=httpx.MockTransport(handler)
    )


# ---------- OpenAICompatibleProvider ----------


async def test_provider_sends_openai_request_and_parses_reply() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "m-1",
                "choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            },
        )

    provider = provider_with(handler)
    reply = await provider.complete(
        MESSAGES, model="m-1", temperature=0, max_tokens=50, json_mode=True
    )
    await provider.aclose()

    assert seen["url"] == "https://llm.test/v1/chat/completions"
    assert seen["auth"] == "Bearer key-123"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["messages"][1] == {"role": "user", "content": "hi"}
    assert (reply.text, reply.provider, reply.input_tokens, reply.output_tokens) == (
        '{"ok": true}',
        "groq",
        12,
        3,
    )


@pytest.mark.parametrize(
    ("status", "retryable"), [(429, True), (503, True), (401, False), (400, False)]
)
async def test_provider_error_classification(status: int, retryable: bool) -> None:
    provider = provider_with(
        lambda r: httpx.Response(status, text="nope", headers={"Retry-After": "2"})
    )
    with pytest.raises(LLMError) as info:
        await provider.complete(MESSAGES, model="m")
    assert info.value.retryable is retryable
    assert info.value.status_code == status


async def test_provider_empty_reply_is_retryable() -> None:
    body = {"choices": [{"message": {"content": ""}, "finish_reason": "length"}]}
    provider = provider_with(lambda r: httpx.Response(200, json=body))
    with pytest.raises(LLMError, match="empty reply") as info:
        await provider.complete(MESSAGES, model="m")
    assert info.value.retryable


async def test_provider_timeout_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LLMError, match="timed out") as info:
        await provider_with(handler).complete(MESSAGES, model="m")
    assert info.value.retryable


# ---------- LLMClient fallback ----------


async def test_falls_back_to_next_provider_on_429() -> None:
    groq = FakeProvider("groq", [LLMError("rate limited", retryable=True, status_code=429)])
    gemini = FakeProvider("gemini", ["hello from gemini"])
    reply = await fake_client(groq, gemini).complete(MESSAGES, purpose="judge")
    assert reply.text == "hello from gemini"
    assert gemini.calls[0]["model"] == "gemini-judge"


async def test_non_retryable_error_does_not_fall_back() -> None:
    groq = FakeProvider("groq", [LLMError("bad key", status_code=401)])
    gemini = FakeProvider("gemini", ["unused"])
    with pytest.raises(LLMError, match="bad key"):
        await fake_client(groq, gemini).complete(MESSAGES, purpose="judge")
    assert gemini.calls == []


async def test_retries_whole_chain_with_backoff_then_gives_up() -> None:
    busy = LLMError("busy", retryable=True)
    groq = FakeProvider("groq", [busy, busy, "finally"])
    reply = await fake_client(groq, max_retries=2).complete(MESSAGES, purpose="agent")
    assert reply.text == "finally"
    assert len(groq.calls) == 3
    assert groq.calls[0]["model"] == "groq-agent"

    always_busy = FakeProvider("groq", [busy, busy])
    with pytest.raises(LLMError, match="All LLM providers failed"):
        await fake_client(always_busy, max_retries=1).complete(MESSAGES, purpose="agent")


async def test_unconfigured_client_raises() -> None:
    client = fake_client()
    assert not client.configured
    with pytest.raises(LLMError, match="No LLM provider"):
        await client.complete(MESSAGES, purpose="judge")


# ---------- building the chain from settings ----------


def test_build_chain_with_fallback() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="groq",
        judge_model="big",
        agent_model="small",
        groq_api_key="g",
        gemini_api_key="k",
        llm_fallback_providers="gemini",
        gemini_model="flash",
    )
    client = build_llm_client(settings)
    assert [s.provider.name for s in client.slots] == ["groq", "gemini"]
    assert client.slots[0].judge_model == "big"
    assert client.slots[0].agent_model == "small"
    assert client.slots[1].judge_model == "flash"
    assert client.describe() == "groq/big -> gemini/flash"


def test_build_chain_skips_providers_without_keys() -> None:
    settings = Settings(
        _env_file=None,
        llm_provider="groq",
        judge_model="big",
        groq_api_key="",
        gemini_api_key="",
        llm_fallback_providers="gemini",
        gemini_model="flash",
    )
    assert not build_llm_client(settings).configured


def test_build_chain_rejects_unknown_provider() -> None:
    with pytest.raises(ValueError, match="Unknown LLM provider"):
        build_llm_client(Settings(_env_file=None, llm_provider="openai", judge_model="x"))


# ---------- cache ----------


async def test_judge_cache_key_and_memory_cache() -> None:
    key = judge_cache_key("model-a", "prompt")
    assert key == judge_cache_key("model-a", "prompt")
    assert key != judge_cache_key("model-b", "prompt")
    assert len(key) == 64  # sha256 hex

    cache = MemoryJudgeCache()
    assert await cache.get(key) is None
    await cache.set(key, {"score": 1.0, "reason": "ok"})
    assert await cache.get(key) == {"score": 1.0, "reason": "ok"}
