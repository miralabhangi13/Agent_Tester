"""Shared pytest setup."""

import pytest


@pytest.fixture
def anyio_backend() -> str:
    """Run `@pytest.mark.anyio` tests on asyncio only (our runner uses asyncio primitives)."""
    return "asyncio"
