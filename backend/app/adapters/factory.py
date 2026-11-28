"""Pick the right adapter from an agent "spec" string (what the user types after --agent)."""

from app.adapters.base import AgentAdapter
from app.adapters.http import HttpAdapter
from app.adapters.python import PythonAdapter, load_callable
from app.llm.client import LLMClient

PYTHON_PREFIX = "py:"
DEMO_PREFIX = "demo:"


def make_adapter(
    spec: str,
    headers: dict[str, str] | None = None,
    *,
    llm: LLMClient | None = None,
    demo_mode: str = "scripted",
) -> AgentAdapter:
    """Build an adapter.

    - "http://..." or "https://..."  -> HttpAdapter
    - "py:package.module:function"   -> PythonAdapter (local Python agent)
    - "demo:good-agent"              -> built-in demo agent, called in-process (no network)
    """
    if spec.startswith(("http://", "https://")):
        return HttpAdapter(spec, headers=headers)
    if headers and spec.startswith((PYTHON_PREFIX, DEMO_PREFIX)):
        raise ValueError("HTTP headers can only be used with http(s):// agents")
    if spec.startswith(PYTHON_PREFIX):
        return PythonAdapter(load_callable(spec.removeprefix(PYTHON_PREFIX)), name=spec)
    if spec.startswith(DEMO_PREFIX):
        # Imported here to avoid a circular import (demo agents use the LLM layer).
        from app.demo_agents.agents import AGENT_DESCRIPTIONS, DemoAgent

        name = spec.removeprefix(DEMO_PREFIX)
        if name not in AGENT_DESCRIPTIONS:
            raise ValueError(
                f"Unknown demo agent {name!r}. Use one of: {', '.join(AGENT_DESCRIPTIONS)}"
            )
        agent = DemoAgent(name, mode=demo_mode, llm=llm)  # type: ignore[arg-type]
        return PythonAdapter(agent.run, name=spec)
    raise ValueError(
        f"Unknown agent {spec!r}. Use an http(s):// URL, demo:<name> or py:package.module:function"
    )


def validate_agent_spec(spec: str) -> None:
    """Cheap check used by the API before saving an agent (doesn't import or connect)."""
    if spec.startswith(("http://", "https://")) and len(spec) > len("https://"):
        return
    if spec.startswith(DEMO_PREFIX):
        from app.demo_agents.agents import AGENT_DESCRIPTIONS

        if spec.removeprefix(DEMO_PREFIX) in AGENT_DESCRIPTIONS:
            return
        raise ValueError(f"Unknown demo agent. Use one of: {', '.join(AGENT_DESCRIPTIONS)}")
    raise ValueError("Agent URL must start with http:// or https:// (or be demo:<name>)")
