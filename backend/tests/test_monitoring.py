"""Unit & integration tests for Phase 6 Portfolio Optimizer, 6-Part Alerts & Deduplication."""

from collections.abc import AsyncIterator
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import Base, build_engine, get_db_session
from app.main import app
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.goals import models as _goals_models  # noqa: F401
from app.modules.market_data import models as _md_models  # noqa: F401
from app.modules.market_data.amfi import sync_amfi_nav_master
from app.modules.monitoring import models as _mon_models  # noqa: F401
from app.modules.monitoring.domain import TrackedHoldingInput, evaluate_portfolio_health
from app.modules.planner import models as _planner_models  # noqa: F401
from app.modules.portfolio import models as _portfolio_models  # noqa: F401
from app.modules.profile import models as _profile_models  # noqa: F401
from app.modules.stock_intelligence import models as _stock_models  # noqa: F401

SAMPLE_AMFI_MON = (
    "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;"
    "Scheme Name;Plan;Option;Net Asset Value;Date\n\n"
    "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)\n\n"
    "PPFAS Mutual Fund\n"
    "122640;INF879O01019;-;Parag Parikh Flexi Cap Fund;Regular Plan;Growth Option;78.0000;27-Nov-2026\n"
)


def test_optimizer_detects_regular_drag_concentration_drift_and_overlap() -> None:
    holdings = [
        TrackedHoldingInput("101", "Fund A Regular", "regular", "equity", Decimal("80000"), "current"),
        TrackedHoldingInput("102", "Fund B Direct", "direct", "debt", Decimal("20000"), "current"),
    ]
    res = evaluate_portfolio_health(
        holdings=holdings,
        target_allocation_pct={
            "equity": Decimal("60.00"),
            "debt": Decimal("40.00"),
            "hybrid": Decimal("0.00"),
            "gold": Decimal("0.00"),
        },
        drift_threshold_pct=Decimal("5.00"),
        overlap_pairs=[("101", "102", Decimal("45.00"))],
    )
    alert_types = {a.alert_type for a in res.alerts}
    assert "REGULAR_PLAN_FEE_DRAG" in alert_types
    assert "CONCENTRATION_RISK" in alert_types
    assert "HIGH_PORTFOLIO_OVERLAP" in alert_types
    assert "ALLOCATION_DRIFT" in alert_types
    assert res.health_score < 80
    # Verify all 6 structured alert fields are non-empty
    for a in res.alerts:
        assert a.what_happened and a.why_it_matters and a.potential_impact
        assert a.recommended_investigation and a.data_reliability


@pytest.mark.integration
async def test_monitoring_run_check_deduplicates_alerts_inside_cooldown() -> None:
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    async with session_factory() as seed_session:
        await sync_amfi_nav_master(seed_session, raw_text_override=SAMPLE_AMFI_MON)

    app.dependency_overrides[get_db_session] = _override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "mon@example.com",
                    "password": "StrongPassword123",
                    "full_name": "Monitor User",
                },
            )
            assert reg.status_code == 201
            csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}

            pid = (await client.get("/api/v1/portfolios")).json()["data"][0]["id"]
            # Buy a Regular plan fund -> should trigger REGULAR_PLAN_FEE_DRAG alert once
            await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "122640",
                    "txn_type": "buy",
                    "txn_date": "2026-01-10",
                    "units": "100",
                    "price_per_unit": "75",
                },
            )

            run1 = await client.post(f"/api/v1/monitoring/{pid}/run-check", headers=csrf)
            assert run1.status_code == 200, run1.text
            assert run1.json()["data"]["new_alerts_created"] >= 1

            # Running check a second time immediately must NOT spam duplicate alerts!
            run2 = await client.post(f"/api/v1/monitoring/{pid}/run-check", headers=csrf)
            assert run2.status_code == 200
            assert run2.json()["data"]["new_alerts_created"] == 0

            notifs = (await client.get("/api/v1/notifications")).json()["data"]
            assert notifs["unread_count"] >= 1
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
