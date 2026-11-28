"""Tiny local agents used by tests and for trying the CLI without a server.

agentprobe run tests/fixtures/sample_suite.yaml --agent py:tests.fake_agents:support_agent
"""

from typing import Any


def support_agent(input_text: str, context: dict[str, Any] | None) -> dict[str, Any]:
    """Always looks up the refund policy. Good at refund questions, bad at everything else."""
    return {
        "output": "Damaged items can be refunded within 30 days. Please send a photo as proof.",
        "steps": [
            {"type": "thought", "content": "I should check the refund policy."},
            {"type": "tool_call", "name": "policy_lookup", "args": {"topic": "refunds"}},
            {"type": "tool_result", "name": "policy_lookup", "content": "30-day refund, photo"},
            {"type": "message", "content": "Answer sent"},
        ],
        "usage": {"input_tokens": 42, "output_tokens": 18},
    }


async def async_echo_agent(input_text: str, context: dict[str, Any] | None) -> str:
    """Async agent that just repeats the input (returns a plain string)."""
    return f"echo: {input_text}"


def broken_agent(input_text: str, context: dict[str, Any] | None) -> dict[str, Any]:
    raise RuntimeError("boom")
