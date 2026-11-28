"""Unit & integration tests for Phase 4 Actual Portfolio Ledger, Indian FIFO Lots, and XIRR."""

import uuid
from collections.abc import AsyncIterator
from datetime import date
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
from app.modules.planner import models as _planner_models  # noqa: F401
from app.modules.portfolio import models as _portfolio_models  # noqa: F401
from app.modules.portfolio.domain import (
    InsufficientUnitsError,
    LedgerTxn,
    compute_xirr,
    reconcile_fifo_lots,
)
from app.modules.profile import models as _profile_models  # noqa: F401

SAMPLE_AMFI_PORTFOLIO = (
    "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;"
    "Scheme Name;Plan;Option;Net Asset Value;Date\n\n"
    "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)\n\n"
    "PPFAS Mutual Fund\n"
    "122639;INF879O01027;-;Parag Parikh Flexi Cap Fund;Direct Plan;Growth Option;84.0000;27-Nov-2026\n"
)


def test_xirr_positive_negative_and_short_holding_guard() -> None:
    # Exact 1-year 12% gain: -10000 -> +11200 in 365 days = 12.00%
    xirr_pos = compute_xirr(
        [(date(2025, 1, 1), Decimal("-10000")), (date(2026, 1, 1), Decimal("11200"))]
    )
    assert xirr_pos == Decimal("12.00")

    # Negative return: -10000 -> +8000 in 365 days = -20.00%
    xirr_neg = compute_xirr(
        [(date(2025, 1, 1), Decimal("-10000")), (date(2026, 1, 1), Decimal("8000"))]
    )
    assert xirr_neg == Decimal("-20.00")

    # Short holding (< 30 days) must return None (never misleadingly annualized!)
    xirr_short = compute_xirr(
        [(date(2026, 11, 1), Decimal("-10000")), (date(2026, 11, 15), Decimal("10500"))]
    )
    assert xirr_short is None


def test_fifo_partial_redemption_and_insufficient_units_guard() -> None:
    txns = [
        # Lot 1: 100 units @ ₹50 = ₹5,000
        LedgerTxn(uuid.uuid4(), "sip", date(2024, 1, 5), Decimal("100"), Decimal("50"), Decimal("5000")),
        # Lot 2: 100 units @ ₹60 = ₹6,000
        LedgerTxn(uuid.uuid4(), "sip", date(2024, 6, 5), Decimal("100"), Decimal("60"), Decimal("6000")),
        # Partial Sell: 120 units @ ₹80 = ₹9,600 (consumes ALL 100 from Lot 1 + 20 from Lot 2!)
        LedgerTxn(uuid.uuid4(), "sell", date(2025, 7, 5), Decimal("120"), Decimal("80"), Decimal("9600")),
    ]
    rec = reconcile_fifo_lots(txns)
    assert rec.total_units == Decimal("80.000000")
    assert len(rec.open_lots) == 1
    assert rec.open_lots[0].cost_per_unit == Decimal("60.000000")
    # Remaining invested = 80 * 60 = ₹4,800
    assert rec.invested_amount_inr == Decimal("4800.00")
    # Realized gain = 100*(80-50) + 20*(80-60) = 3000 + 400 = ₹3,400
    assert rec.realized_gain_inr == Decimal("3400.00")

    # Attempting to sell 250 units when only 200 were bought raises InsufficientUnitsError
    with pytest.raises(InsufficientUnitsError):
        reconcile_fifo_lots(
            [
                LedgerTxn(uuid.uuid4(), "buy", date(2025, 1, 1), Decimal("10"), Decimal("50"), Decimal("500")),
                LedgerTxn(uuid.uuid4(), "sell", date(2025, 2, 1), Decimal("15"), Decimal("60"), Decimal("900")),
            ]
        )


@pytest.mark.integration
async def test_actual_portfolio_ledger_isolation_duplicates_and_sips() -> None:
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    async with session_factory() as seed_session:
        await sync_amfi_nav_master(seed_session, raw_text_override=SAMPLE_AMFI_PORTFOLIO)

    app.dependency_overrides[get_db_session] = _override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "ledger@example.com",
                    "password": "StrongPassword123",
                    "full_name": "Ledger Investor",
                },
            )
            assert reg.status_code == 201
            csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}

            # 1. Default actual portfolio starts at ₹0 even if we add a watchlist item
            portfolios = (await client.get("/api/v1/portfolios")).json()["data"]
            pid = portfolios[0]["id"]

            await client.post(
                "/api/v1/portfolios/watchlists/items",
                headers=csrf,
                json={"scheme_code": "122639", "thesis_notes": "Watching Flexi Cap"},
            )
            empty_sum = (await client.get(f"/api/v1/portfolios/{pid}/summary")).json()["data"]
            assert empty_sum["summary"]["total_invested_inr"] == "0.00"
            assert empty_sum["summary"]["holdings_count"] == 0

            # 2. Record a manual SIP of 100 units @ ₹70 = ₹7,000 (current NAV = ₹84 -> value = ₹8,400!)
            txn1 = await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "122639",
                    "txn_type": "sip",
                    "txn_date": "2025-11-27",
                    "units": "100",
                    "price_per_unit": "70",
                    "idempotency_key": "sip-2025-11-27-122639",
                },
            )
            assert txn1.status_code == 201, txn1.text

            # 3. Duplicate submission with same idempotency_key blocked with 409 Conflict!
            dup = await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "122639",
                    "txn_type": "sip",
                    "txn_date": "2025-11-27",
                    "units": "100",
                    "price_per_unit": "70",
                    "idempotency_key": "sip-2025-11-27-122639",
                },
            )
            assert dup.status_code == 409

            # 4. Selling more units than held blocked with 422!
            bad_sell = await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "122639",
                    "txn_type": "sell",
                    "txn_date": "2026-06-01",
                    "units": "150",
                    "price_per_unit": "80",
                },
            )
            assert bad_sell.status_code == 422

            # 5. Summary reflects exact invested (₹7,000), current value (₹8,400), gain (+₹1,400, +20%)
            summary = (await client.get(f"/api/v1/portfolios/{pid}/summary")).json()["data"]
            assert summary["summary"]["total_invested_inr"] == "7000.00"
            assert summary["summary"]["current_value_inr"] == "8400.00"
            assert summary["summary"]["unrealized_gain_inr"] == "1400.00"
            assert summary["summary"]["xirr_pct"] is not None

            # 6. Create and pause an active SIP plan
            sip_res = await client.post(
                f"/api/v1/portfolios/{pid}/sips",
                headers=csrf,
                json={
                    "scheme_code": "122639",
                    "amount_inr": "5000",
                    "day_of_month": 5,
                    "start_date": "2026-01-05",
                },
            )
            assert sip_res.status_code == 201
            sip_id = sip_res.json()["data"]["id"]
            pause = await client.patch(
                f"/api/v1/portfolios/{pid}/sips/{sip_id}",
                headers=csrf,
                json={"status": "paused"},
            )
            assert pause.status_code == 200
            assert pause.json()["data"]["status"] == "paused"
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
