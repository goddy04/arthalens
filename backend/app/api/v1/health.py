"""Health-check endpoints.

- GET /api/v1/health           -> "Is the API process alive?" (no database needed)
- GET /api/v1/health/detailed  -> "Can the API also reach PostgreSQL?"
"""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db_session

router = APIRouter(prefix="/health", tags=["health"])

DbSession = Annotated[AsyncSession, Depends(get_db_session)]


def _meta() -> dict[str, str]:
    return {"timestamp": datetime.now(UTC).isoformat()}


@router.get("")
async def health() -> dict[str, Any]:
    settings = get_settings()
    return {
        "data": {
            "status": "ok",
            "service": settings.app_name,
            "environment": settings.environment,
        },
        "meta": _meta(),
    }


@router.get("/detailed")
async def health_detailed(session: DbSession, response: Response) -> dict[str, Any]:
    database: dict[str, Any]
    try:
        result = await session.execute(text("SELECT current_database(), version()"))
        db_name, version = result.one()
        database = {
            "status": "ok",
            "name": db_name,
            "version": version.split(",")[0],
        }
        overall = "ok"
    except (SQLAlchemyError, OSError):
        # Never leak raw error details (they can contain hostnames or usernames).
        database = {"status": "unreachable"}
        overall = "degraded"
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {"data": {"status": overall, "database": database}, "meta": _meta()}
