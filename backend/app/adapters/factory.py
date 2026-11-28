"""Pick the right adapter from an agent "spec" string (what the user types after --agent)."""

from app.adapters.base import AgentAdapter
from app.adapters.http import HttpAdapter
from app.adapters.python import PythonAdapter, load_callable

PYTHON_PREFIX = "py:"


def make_adapter(spec: str, headers: dict[str, str] | None = None) -> AgentAdapter:
    """Build an adapter.

    - "http://..." or "https://..."  -> HttpAdapter
    - "py:package.module:function"   -> PythonAdapter (local Python agent)
    """
    if spec.startswith(("http://", "https://")):
        return HttpAdapter(spec, headers=headers)
    if spec.startswith(PYTHON_PREFIX):
        if headers:
            raise ValueError("HTTP headers can only be used with http(s):// agents")
        return PythonAdapter(load_callable(spec.removeprefix(PYTHON_PREFIX)), name=spec)
    raise ValueError(f"Unknown agent {spec!r}. Use an http(s):// URL or py:package.module:function")
