"""Tests for the HTTP and Python adapters.

HTTP tests use httpx.MockTransport: a fake network layer that hands each request to our
`handler` function, so no real server is needed.
"""

import json
from collections.abc import Callable

import httpx
import pytest

from app.adapters.base import AgentCallError, parse_agent_response
from app.adapters.factory import make_adapter
from app.adapters.http import HttpAdapter
from app.adapters.python import PythonAdapter, load_callable
from tests import fake_agents

pytestmark = pytest.mark.anyio

URL = "http://agent.test/run"
Handler = Callable[[httpx.Request], httpx.Response]


def http_adapter(handler: Handler, **kwargs) -> HttpAdapter:
    return HttpAdapter(URL, transport=httpx.MockTransport(handler), **kwargs)


async def call(adapter: HttpAdapter, context: dict | None = None):
    async with adapter:
        return await adapter.run("task text", context, timeout_s=5)


# ---------- HTTP: success ----------


async def test_http_sends_contract_body_and_parses_full_response() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={
                "output": "done",
                "steps": [{"type": "tool_call", "name": "search", "args": {"q": "x"}}],
                "usage": {"input_tokens": 5, "output_tokens": 7},
            },
        )

    adapter = http_adapter(handler, headers={"Authorization": "Bearer secret"})
    response = await call(adapter, context={"user": "u1"})

    assert seen == {
        "method": "POST",
        "body": {"input": "task text", "context": {"user": "u1"}},
        "auth": "Bearer secret",
    }
    assert response.output == "done"
    assert response.steps is not None and response.steps[0].name == "search"
    assert response.usage is not None and response.usage.output_tokens == 7


async def test_http_omits_context_when_none_and_accepts_output_only() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"output": "hi"})

    response = await call(http_adapter(handler))
    assert seen["body"] == {"input": "task text"}
    assert response.steps is None


# ---------- HTTP: errors ----------


@pytest.mark.parametrize("status", [500, 502, 503])
async def test_http_server_errors_are_retryable(status: int) -> None:
    adapter = http_adapter(lambda request: httpx.Response(status, text="overloaded"))
    with pytest.raises(AgentCallError) as info:
        await call(adapter)
    assert info.value.retryable
    assert f"HTTP {status}: overloaded" in str(info.value)


async def test_http_429_is_retryable_and_reads_retry_after() -> None:
    adapter = http_adapter(lambda request: httpx.Response(429, headers={"Retry-After": "3"}))
    with pytest.raises(AgentCallError) as info:
        await call(adapter)
    assert info.value.retryable
    assert info.value.retry_after_s == 3.0


async def test_http_client_errors_are_not_retryable() -> None:
    adapter = http_adapter(lambda request: httpx.Response(404, text="no such agent"))
    with pytest.raises(AgentCallError) as info:
        await call(adapter)
    assert not info.value.retryable


async def test_http_invalid_json() -> None:
    adapter = http_adapter(lambda request: httpx.Response(200, text="<html>oops</html>"))
    with pytest.raises(AgentCallError, match="not valid JSON"):
        await call(adapter)


async def test_http_response_breaking_the_contract() -> None:
    adapter = http_adapter(lambda request: httpx.Response(200, json={"answer": "x"}))
    with pytest.raises(AgentCallError, match="contract") as info:
        await call(adapter)
    assert "output: Field required" in str(info.value)
    assert not info.value.retryable


async def test_http_timeout_is_not_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("too slow", request=request)

    with pytest.raises(AgentCallError, match="did not respond within 5s") as info:
        await call(http_adapter(handler))
    assert not info.value.retryable


async def test_http_connection_error_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(AgentCallError, match="Could not reach agent") as info:
        await call(http_adapter(handler))
    assert info.value.retryable


# ---------- Python adapter ----------


async def test_python_adapter_sync_function_returning_dict() -> None:
    response = await PythonAdapter(fake_agents.support_agent).run("refund?", None, timeout_s=5)
    assert "30 days" in response.output
    assert response.steps is not None and len(response.steps) == 4


async def test_python_adapter_async_function_returning_string() -> None:
    response = await PythonAdapter(fake_agents.async_echo_agent).run("hello", None, timeout_s=5)
    assert response.output == "echo: hello"
    assert response.steps is None


async def test_python_adapter_wraps_exceptions() -> None:
    with pytest.raises(AgentCallError, match="RuntimeError: boom") as info:
        await PythonAdapter(fake_agents.broken_agent).run("x", None, timeout_s=5)
    assert not info.value.retryable


def test_parse_agent_response_rejects_a_list() -> None:
    with pytest.raises(AgentCallError, match="contract"):
        parse_agent_response(["not", "a", "dict"])


# ---------- loading + factory ----------


def test_load_callable() -> None:
    assert load_callable("tests.fake_agents:support_agent") is fake_agents.support_agent


@pytest.mark.parametrize(
    ("target", "message"),
    [
        ("no_colon_here", "Expected 'module:function'"),
        ("no_such_module_xyz:fn", "Could not import module"),
        ("tests.fake_agents:missing", "has no function named"),
    ],
)
def test_load_callable_errors(target: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        load_callable(target)


def test_make_adapter_picks_the_right_adapter() -> None:
    assert isinstance(make_adapter("https://example.com/agent"), HttpAdapter)
    python_adapter = make_adapter("py:tests.fake_agents:support_agent")
    assert isinstance(python_adapter, PythonAdapter)
    assert python_adapter.name == "py:tests.fake_agents:support_agent"


def test_make_adapter_rejects_unknown_specs_and_headers_for_python() -> None:
    with pytest.raises(ValueError, match="Unknown agent"):
        make_adapter("ftp://example.com")
    with pytest.raises(ValueError, match="headers"):
        make_adapter("py:tests.fake_agents:support_agent", headers={"X": "1"})
