"""Unit & integration tests for Phase 5 Stock Intelligence, NSE RSS & Red-Flag Detector."""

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
from app.modules.planner import models as _planner_models  # noqa: F401
from app.modules.portfolio import models as _portfolio_models  # noqa: F401
from app.modules.profile import models as _profile_models  # noqa: F401
from app.modules.stock_intelligence import models as _stock_models  # noqa: F401
from app.modules.stock_intelligence.domain import (
    FundamentalSnapshot,
    evaluate_fundamental_red_flags,
    is_unexplained_price_shock,
)
from app.modules.stock_intelligence.nse_rss import parse_nse_rss_xml, sync_nse_announcements

SAMPLE_NSE_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>NSE Corporate Announcements</title>
    <item>
      <title>RELIANCE - Board approves 1:1 Bonus Issue of Equity Shares</title>
      <link>https://nsearchives.nseindia.com/corporate/RELIANCE_bonus.pdf</link>
      <description>Bonus issue approved by Board</description>
      <pubDate>Thu, 27 Nov 2026 10:15:00 +0530</pubDate>
      <guid>nse-guid-001</guid>
    </item>
    <item>
      <title>TCS - Press Release on Quarterly Financial Results</title>
      <link>https://nsearchives.nseindia.com/corporate/TCS_q3.pdf</link>
      <description>Financial results filed</description>
      <pubDate>Thu, 27 Nov 2026 11:00:00 +0530</pubDate>
      <guid>nse-guid-002</guid>
    </item>
  </channel>
</rss>
"""


def test_fundamental_red_flags_detects_cfo_divergence_and_leverage() -> None:
    snap = FundamentalSnapshot(
        sector="Industrials",
        pe_ratio=Decimal("75.0"),
        pb_ratio=Decimal("8.0"),
        roe_pct=Decimal("7.5"),
        debt_to_equity=Decimal("2.4"),
        revenue_cr=Decimal("800"),
        prev_revenue_cr=Decimal("1000"),
        net_profit_cr=Decimal("120"),
        operating_cash_flow_cr=Decimal("-40"),
    )
    flags = evaluate_fundamental_red_flags(snap)
    codes = {f.code for f in flags}
    assert "NEGATIVE_CFO_POSITIVE_PAT" in codes
    assert "HIGH_LEVERAGE" in codes
    assert "LOW_ROE" in codes
    assert "REVENUE_CONTRACTION" in codes
    assert "STRETCHED_VALUATION" in codes

    # Financial sector (Banks/NBFCs) must NOT trigger industrial Debt/Equity leverage flags
    bank_snap = FundamentalSnapshot(
        sector="Financial Services",
        pe_ratio=Decimal("18.0"),
        pb_ratio=Decimal("2.5"),
        roe_pct=Decimal("16.0"),
        debt_to_equity=Decimal("5.5"),
        revenue_cr=Decimal("50000"),
        net_profit_cr=Decimal("15000"),
        operating_cash_flow_cr=Decimal("12000"),
    )
    assert evaluate_fundamental_red_flags(bank_snap) == []


def test_corporate_action_guard_prevents_false_split_crash_alert() -> None:
    assert is_unexplained_price_shock(
        daily_change_pct=Decimal("-50.0"), has_recent_corporate_action=True
    ) is False
    assert is_unexplained_price_shock(
        daily_change_pct=Decimal("-25.0"), has_recent_corporate_action=False
    ) is True
    assert is_unexplained_price_shock(
        daily_change_pct=Decimal("-3.5"), has_recent_corporate_action=False
    ) is False


def test_nse_rss_parser_detects_symbol_and_corporate_actions() -> None:
    parsed = parse_nse_rss_xml(SAMPLE_NSE_RSS)
    assert len(parsed) == 2
    rel = parsed[0]
    assert rel.nse_symbol == "RELIANCE"
    assert rel.is_corporate_action is True
    tcs = parsed[1]
    assert tcs.nse_symbol == "TCS"
    assert tcs.is_corporate_action is False


@pytest.mark.integration
async def test_stock_explorer_and_nse_announcements_api() -> None:
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    async with session_factory() as seed_session:
        res = await sync_nse_announcements(seed_session, xml_override=SAMPLE_NSE_RSS)
        assert res["announcements_parsed"] == 2

    app.dependency_overrides[get_db_session] = _override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "stocks@example.com",
                    "password": "StrongPassword123",
                    "full_name": "Stock Analyst",
                },
            )
            assert reg.status_code == 201

            stocks = (await client.get("/api/v1/stocks?q=RELIANCE")).json()["data"]
            assert len(stocks) == 1
            assert stocks[0]["nse_symbol"] == "RELIANCE"

            anns = (await client.get("/api/v1/stocks/announcements/recent?symbol=RELIANCE")).json()["data"]
            assert len(anns) == 1
            assert anns[0]["is_corporate_action"] is True
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
