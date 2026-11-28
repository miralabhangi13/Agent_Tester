"""One provider class for Groq, Gemini and Ollama.

All three offer an *OpenAI-compatible* chat API (`POST {base_url}/chat/completions`), so the
only differences are the base URL and the API key. One class = less code to test.
"""

from typing import Any

import httpx

from app.llm.base import LLMError, LLMResponse, Message


class OpenAICompatibleProvider:
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str = "",
        *,
        timeout_s: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,  # tests pass a fake transport
    ) -> None:
        self.name = name
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout_s, transport=transport
        )

    async def complete(
        self,
        messages: list[Message],
        *,
        model: str,
        temperature: float = 0.0,
        max_tokens: int = 1024,
        json_mode: bool = False,
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        try:
            response = await self._client.post("/chat/completions", json=body)
        except httpx.TimeoutException as exc:
            raise LLMError(f"{self.name}: request timed out", retryable=True) from exc
        except httpx.TransportError as exc:
            raise LLMError(f"{self.name}: network error: {exc}", retryable=True) from exc

        status = response.status_code
        if status == 429 or status >= 500:
            raise LLMError(
                f"{self.name}: HTTP {status}: {response.text[:200]}",
                retryable=True,
                status_code=status,
                retry_after_s=_retry_after(response),
            )
        if status >= 400:
            raise LLMError(f"{self.name}: HTTP {status}: {response.text[:300]}", status_code=status)

        try:
            data = response.json()
            choice = data["choices"][0]
            text = choice["message"].get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self.name}: unexpected response shape", retryable=True) from exc
        if not text.strip():
            # Reasoning models can use the whole token budget "thinking" and return nothing.
            reason = choice.get("finish_reason")
            raise LLMError(f"{self.name}: empty reply (finish_reason={reason})", retryable=True)

        usage = data.get("usage") or {}
        return LLMResponse(
            text=text,
            provider=self.name,
            model=data.get("model") or model,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
        )

    async def aclose(self) -> None:
        await self._client.aclose()


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    try:
        return max(0.0, float(value)) if value is not None else None
    except ValueError:
        return None
