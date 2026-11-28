"""The adapter interface: how the runner talks to an agent, whatever kind it is.

An adapter does exactly one thing: call the agent once and return its AgentResponse, or
raise AgentCallError. Retries, timeouts and latency measurement live in the runner, so
every adapter gets them for free.
"""

from typing import Any, Protocol

from pydantic import ValidationError

from app.core.models import AgentResponse


class AgentCallError(Exception):
    """Calling the agent failed.

    `retryable=True` means trying again might work (rate limit, server error, network
    problem). `retry_after_s` is how long the agent asked us to wait (HTTP Retry-After).
    """

    def __init__(
        self, message: str, *, retryable: bool = False, retry_after_s: float | None = None
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.retry_after_s = retry_after_s


class AgentAdapter(Protocol):
    """Anything with these methods can be tested (a Protocol = "duck typing" with type hints)."""

    name: str

    async def run(
        self, input_text: str, context: dict[str, Any] | None, timeout_s: float
    ) -> AgentResponse: ...

    async def aclose(self) -> None: ...


def parse_agent_response(data: Any) -> AgentResponse:
    """Validate raw agent output against the AgentProbe contract.

    Accepts an AgentResponse, a plain string (treated as the output), or a dict.
    """
    if isinstance(data, AgentResponse):
        return data
    if isinstance(data, str):
        return AgentResponse(output=data)
    try:
        return AgentResponse.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or 'response'}: {error['msg']}"
            for error in exc.errors()[:3]
        )
        raise AgentCallError(
            f"Agent response does not follow the AgentProbe contract ({problems})"
        ) from None
