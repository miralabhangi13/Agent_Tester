"""Judge cache: never pay (in free quota) twice for the same judgement.

Key = SHA-256 of (judge model + full judge prompt). The prompt already contains the task,
rubric and the agent's output, so the same output graded with the same rubric and
judge model always gives the same key. Phase 3 adds a database-backed version.
"""

import hashlib
from typing import Any, Protocol


def judge_cache_key(judge_model: str, prompt: str) -> str:
    return hashlib.sha256(f"{judge_model}\n{prompt}".encode()).hexdigest()


class JudgeCache(Protocol):
    async def get(self, key: str) -> dict[str, Any] | None: ...

    async def set(self, key: str, value: dict[str, Any]) -> None: ...


class MemoryJudgeCache:
    """Simple in-process cache (used by the CLI and tests)."""

    def __init__(self) -> None:
        self._data: dict[str, dict[str, Any]] = {}

    async def get(self, key: str) -> dict[str, Any] | None:
        return self._data.get(key)

    async def set(self, key: str, value: dict[str, Any]) -> None:
        self._data[key] = value

    def __len__(self) -> int:
        return len(self._data)
