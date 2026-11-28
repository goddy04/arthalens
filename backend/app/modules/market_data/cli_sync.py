"""CLI entry point to sync official AMFI daily NAVs into PostgreSQL.

Usage (from backend/):
    .\\.venv\\Scripts\\python.exe -m app.modules.market_data.cli_sync
"""

import asyncio

from app.core.database import SessionFactory, engine
from app.modules.market_data.amfi import sync_amfi_nav_master


async def run_sync() -> None:
    async with SessionFactory() as session:
        result = await sync_amfi_nav_master(session)
        print(f"AMFI sync completed: {result}")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(run_sync())
