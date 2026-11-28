"""Judge cache stored in the database, so it survives restarts (Render wipes memory and disk)."""

from typing import Any

from sqlalchemy.exc import IntegrityError

from app.db.models import JudgeCacheRow
from app.db.session import SessionMaker


class SqlJudgeCache:
    def __init__(self, sessionmaker: SessionMaker) -> None:
        self._sessionmaker = sessionmaker

    async def get(self, key: str) -> dict[str, Any] | None:
        async with self._sessionmaker() as session:
            row = await session.get(JudgeCacheRow, key)
            return dict(row.value) if row else None

    async def set(self, key: str, value: dict[str, Any]) -> None:
        async with self._sessionmaker() as session:
            session.add(JudgeCacheRow(key=key, value=value))
            try:
                await session.commit()
            except IntegrityError:
                # Two cases graded the same output at the same moment; the first one won.
                await session.rollback()
