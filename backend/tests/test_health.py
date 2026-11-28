"""Tests for the health-check endpoints."""

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError

from app.core.database import get_db_session
from app.main import app


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


async def test_basic_health_returns_ok_without_database(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["status"] == "ok"
    assert "timestamp" in body["meta"]


async def test_detailed_health_reports_503_when_database_down(client: AsyncClient) -> None:
    class BrokenSession:
        async def execute(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    async def broken_session():
        yield BrokenSession()

    app.dependency_overrides[get_db_session] = broken_session

    response = await client.get("/api/v1/health/detailed")

    assert response.status_code == 503
    body = response.json()
    assert body["data"]["status"] == "degraded"
    assert body["data"]["database"] == {"status": "unreachable"}
    # Raw error text must never leak to the client.
    assert "connection refused" not in response.text


@pytest.mark.integration
async def test_detailed_health_connects_to_real_postgres(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/detailed")

    assert response.status_code == 200, response.text
    database = response.json()["data"]["database"]
    assert database["status"] == "ok"
    assert database["version"].startswith("PostgreSQL")
