"""Миграция раздела «Балансы»: создаёт/дополняет mobnuis без загрузки данных."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from data.config import async_session_factory
from services.balances import ensure_balances_schema


async def main() -> None:
    async with async_session_factory() as session:
        await ensure_balances_schema(session)
        await session.commit()
        cols = [
            row[1] for row in
            (await session.execute(text("PRAGMA table_info('mobnuis')"))).all()
        ]
        rows = (await session.execute(text("SELECT COUNT(*) FROM mobnuis"))).scalar()
    print("mobnuis: схема готова")
    print("колонки:", ", ".join(cols))
    print(f"строк в таблице: {rows} (данные не загружались)")


if __name__ == "__main__":
    asyncio.run(main())
