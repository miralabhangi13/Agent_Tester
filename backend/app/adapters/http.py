"""HTTP adapter: tests any agent that speaks the AgentProbe Trace Protocol over HTTP.

Request:  POST <url>  {"input": "...", "context": {...}}
Response: {"output": "...", "steps": [...], "usage": {...}}   (steps and usage optional)
"""

from types import TracebackType
from typing import Any

import httpx

from app.adapters.base import AgentCallError, parse_agent_response
from app.core.models import AgentResponse

_BODY_PREVIEW_CHARS = 200


class HttpAdapter:
    """Calls an agent over HTTP with one shared, reusable connection pool."""

    def __init__(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,  # tests pass a fake transport
    ) -> None:
        self.url = url
        self.name = url
        self._client = httpx.AsyncClient(headers=headers, transport=transport)

    async def run(
        self, input_text: str, context: dict[str, Any] | None, timeout_s: float
    ) -> AgentResponse:
        body: dict[str, Any] = {"input": input_text}
        if context is not None:
            body["context"] = context

        try:
            response = await self._client.post(self.url, json=body, timeout=timeout_s)
        # TimeoutException is a subclass of TransportError, so it must be caught first.
        except httpx.TimeoutException as exc:
            # Not retried: a slow agent will probably be slow again, and retrying
            # would multiply the wait.
            raise AgentCallError(f"Agent did not respond within {timeout_s:g}s") from exc
        except httpx.TransportError as exc:
            # Connection refused, DNS failure, reset... often temporary (e.g. a cold start).
            raise AgentCallError(
                f"Could not reach agent: {type(exc).__name__}: {exc}", retryable=True
            ) from exc

        status = response.status_code
        if status == 429 or status >= 500:
            raise AgentCallError(
                f"Agent returned HTTP {status}: {_preview(response)}",
                retryable=True,
                retry_after_s=_retry_after_seconds(response),
            )
        if status >= 400:
            raise AgentCallError(f"Agent returned HTTP {status}: {_preview(response)}")

        try:
            data = response.json()
        except ValueError:
            raise AgentCallError(
                f"Agent response is not valid JSON: {_preview(response)}"
            ) from None
        return parse_agent_response(data)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> "HttpAdapter":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()


def _preview(response: httpx.Response) -> str:
    text = response.text.strip()
    if len(text) > _BODY_PREVIEW_CHARS:
        return text[:_BODY_PREVIEW_CHARS] + "..."
    return text or "(empty body)"


def _retry_after_seconds(response: httpx.Response) -> float | None:
    """Read the Retry-After header if it is a number of seconds (the date form is ignored)."""
    value = response.headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None
