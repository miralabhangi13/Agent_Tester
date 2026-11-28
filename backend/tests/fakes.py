"""Fake LLM provider for tests: returns scripted replies or raises scripted errors."""

from app.llm.base import LLMError, LLMResponse, Message
from app.llm.client import LLMClient, ProviderSlot


class FakeProvider:
    def __init__(self, name: str, replies: list[str | LLMError]) -> None:
        self.name = name
        self.replies = list(replies)
        self.calls: list[dict] = []

    async def complete(
        self,
        messages: list[Message],
        *,
        model: str,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        json_mode: bool = False,
    ) -> LLMResponse:
        self.calls.append({"messages": messages, "model": model, "json_mode": json_mode})
        reply = self.replies.pop(0) if self.replies else LLMError("no more replies")
        if isinstance(reply, LLMError):
            raise reply
        return LLMResponse(reply, self.name, model, input_tokens=10, output_tokens=5)

    async def aclose(self) -> None:
        pass


def fake_client(*providers: FakeProvider, max_retries: int = 0) -> LLMClient:
    slots = [
        ProviderSlot(p, judge_model=f"{p.name}-judge", agent_model=f"{p.name}-agent")
        for p in providers
    ]
    return LLMClient(slots, max_retries=max_retries, backoff_base_s=0.001, backoff_cap_s=0.002)
