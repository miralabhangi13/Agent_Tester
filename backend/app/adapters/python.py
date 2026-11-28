"""Python-callable adapter: test an agent that is just a Python function (no server needed).

The function is called as `fn(input_text, context)` and may be sync or async. It can
return a dict following the AgentProbe contract, an AgentResponse, or a plain string.
"""

import asyncio
import importlib
import inspect
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.adapters.base import AgentCallError, parse_agent_response
from app.core.models import AgentResponse

AgentCallable = Callable[[str, dict[str, Any] | None], Any]


class PythonAdapter:
    def __init__(self, fn: AgentCallable, name: str | None = None) -> None:
        self._fn = fn
        self.name = name or getattr(fn, "__qualname__", repr(fn))

    async def run(
        self, input_text: str, context: dict[str, Any] | None, timeout_s: float
    ) -> AgentResponse:
        # timeout_s is enforced by the runner (asyncio.wait_for), not here.
        try:
            if inspect.iscoroutinefunction(self._fn):
                result = await self._fn(input_text, context)
            else:
                # Run sync code in a worker thread so it doesn't block other cases.
                # Note: on timeout the thread can't be killed; it finishes in the background.
                result = await asyncio.to_thread(self._fn, input_text, context)
        except AgentCallError:
            raise
        except Exception as exc:
            raise AgentCallError(f"Agent function raised {type(exc).__name__}: {exc}") from exc
        return parse_agent_response(result)

    async def aclose(self) -> None:
        """Nothing to clean up; exists so all adapters have the same interface."""


def load_callable(target: str) -> AgentCallable:
    """Import a function from a "package.module:function" string."""
    module_name, sep, attr = target.partition(":")
    if not sep or not module_name or not attr:
        raise ValueError(f"Expected 'module:function', got {target!r}")

    # Like uvicorn does: make modules in the current folder importable, even when we run
    # from the installed `agentprobe` script (whose sys.path doesn't include the cwd).
    cwd = str(Path.cwd())
    if cwd not in sys.path:
        sys.path.insert(0, cwd)

    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise ValueError(f"Could not import module {module_name!r}: {exc}") from exc

    fn = getattr(module, attr, None)
    if fn is None or not callable(fn):
        raise ValueError(f"Module {module_name!r} has no function named {attr!r}")
    return fn
