"""LLMClient: one `complete()` call that hides providers, fallback, rate limits and retries.

Order of attempts for one call (example: groq main, gemini fallback, 2 retries):
    round 0: groq -> (429) -> gemini -> (503)
    wait (exponential backoff + jitter)
    round 1: groq -> ...
A non-retryable error (e.g. 401 bad key, 400 bad model name) stops immediately, because
it is a configuration problem that retrying would not fix.
"""

import asyncio
from dataclasses import dataclass

from app.core.config import Settings
from app.core.limits import RateLimiter, backoff_delay
from app.llm.base import LLMError, LLMProvider, LLMResponse, Message, Purpose
from app.llm.openai_compat import OpenAICompatibleProvider


@dataclass
class ProviderSlot:
    """A provider plus the models to use with it and its own rate limiter."""

    provider: LLMProvider
    judge_model: str
    agent_model: str
    limiter: RateLimiter | None = None

    def model_for(self, purpose: Purpose) -> str:
        return self.judge_model if purpose == "judge" else self.agent_model


class LLMClient:
    def __init__(
        self,
        slots: list[ProviderSlot],
        *,
        max_retries: int = 2,
        backoff_base_s: float = 1.0,
        backoff_cap_s: float = 20.0,
    ) -> None:
        self.slots = slots
        self.max_retries = max_retries
        self.backoff_base_s = backoff_base_s
        self.backoff_cap_s = backoff_cap_s

    @property
    def configured(self) -> bool:
        return bool(self.slots)

    def describe(self) -> str:
        """e.g. 'groq/openai/gpt-oss-120b -> gemini/gemini-flash-lite-latest' (for judge)."""
        return " -> ".join(f"{s.provider.name}/{s.judge_model}" for s in self.slots) or "none"

    def judge_model_id(self) -> str:
        """Identifies the judge setup; part of the judge cache key."""
        return self.slots[0].judge_model if self.slots else ""

    async def complete(
        self,
        messages: list[Message],
        *,
        purpose: Purpose,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        json_mode: bool = False,
    ) -> LLMResponse:
        slots = [slot for slot in self.slots if slot.model_for(purpose)]
        if not slots:
            raise LLMError(f"No LLM provider is configured for '{purpose}'")

        errors: list[str] = []
        for round_number in range(self.max_retries + 1):
            retry_after: float | None = None
            for slot in slots:
                if slot.limiter is not None:
                    await slot.limiter.acquire()
                try:
                    return await slot.provider.complete(
                        messages,
                        model=slot.model_for(purpose),
                        temperature=temperature,
                        max_tokens=max_tokens,
                        json_mode=json_mode,
                    )
                except LLMError as exc:
                    errors.append(str(exc))
                    if not exc.retryable:
                        raise
                    retry_after = exc.retry_after_s or retry_after
                    # retryable -> fall back to the next provider in the chain
            if round_number < self.max_retries:
                await asyncio.sleep(
                    backoff_delay(
                        round_number,
                        base_s=self.backoff_base_s,
                        cap_s=self.backoff_cap_s,
                        retry_after_s=retry_after,
                    )
                )
        raise LLMError("All LLM providers failed: " + " | ".join(errors[-3:]), retryable=True)

    async def aclose(self) -> None:
        for slot in self.slots:
            await slot.provider.aclose()


def build_llm_client(settings: Settings) -> LLMClient:
    """Build the provider chain from settings. Providers without a key/model are left out."""
    keys = {"groq": settings.groq_api_key, "gemini": settings.gemini_api_key, "ollama": ""}
    urls = {
        "groq": settings.groq_base_url,
        "gemini": settings.gemini_base_url,
        "ollama": settings.ollama_base_url.rstrip("/") + "/v1",
    }
    fallback_models = {
        "groq": settings.groq_model,
        "gemini": settings.gemini_model,
        "ollama": settings.ollama_model,
    }

    chain: list[tuple[str, str, str]] = [
        (settings.llm_provider, settings.judge_model, settings.agent_model)
    ]
    for name in settings.fallback_list():
        if name != settings.llm_provider:
            chain.append((name, fallback_models.get(name, ""), fallback_models.get(name, "")))

    slots: list[ProviderSlot] = []
    for name, judge_model, agent_model in chain:
        if name not in urls:
            raise ValueError(f"Unknown LLM provider {name!r} (use groq, gemini or ollama)")
        needs_key = name != "ollama"
        if (needs_key and not keys[name]) or not (judge_model or agent_model):
            continue  # not configured, skip it
        provider = OpenAICompatibleProvider(
            name, urls[name], keys[name], timeout_s=settings.llm_timeout_s
        )
        limiter = RateLimiter(settings.llm_rpm) if settings.llm_rpm > 0 else None
        slots.append(ProviderSlot(provider, judge_model, agent_model, limiter))
    return LLMClient(slots, max_retries=settings.llm_max_retries)
