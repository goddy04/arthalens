"""Unit & integration tests for Phase 2 Mutual Fund Data Engine and Quant Analytics."""

from collections.abc import AsyncIterator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import Base, build_engine, get_db_session
from app.main import app
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.goals import models as _goals_models  # noqa: F401
from app.modules.market_data import models as _md_models  # noqa: F401
from app.modules.market_data.amc_parser import parse_amc_holdings_file
from app.modules.market_data.amfi import (
    classify_nav_freshness,
    parse_amfi_nav_text,
    sync_amfi_nav_master,
)
from app.modules.mf_intelligence.analytics import (
    HoldingWeight,
    compute_all_mf_metrics,
    compute_portfolio_overlap,
)
from app.modules.profile import models as _profile_models  # noqa: F401

SAMPLE_AMFI_TEXT = """Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Scheme Name;Net Asset Value;Date

Open Ended Schemes(Equity Scheme - Flexi Cap Fund)

PPFAS Mutual Fund
122639;INF879O01027;-;Parag Parikh Flexi Cap Fund - Direct Plan - Growth;84.1234;27-Nov-2026
122640;INF879O01019;-;Parag Parikh Flexi Cap Fund - Regular Plan - Growth;78.5000;27-Nov-2026
999001;INF000000000;-;Corrupt Zero NAV Scheme;0.0000;27-Nov-2026
999002;INF000000001;-;Corrupt NA Scheme;N.A.;27-Nov-2026

Open Ended Schemes(Debt Scheme - Liquid Fund)

HDFC Mutual Fund
119091;INF179KB1HK0;-;HDFC Liquid Fund;Direct Plan;Growth Option;5120.4500;27-Nov-2026
"""


def test_amfi_parser_extracts_valid_rows_and_rejects_corrupt_navs() -> None:
    rows, rejected = parse_amfi_nav_text(SAMPLE_AMFI_TEXT, max_valid_date=date(2026, 11, 28))
    assert len(rows) == 3
    assert rejected == 2  # zero NAV and N.A. rejected cleanly

    ppfas = next(r for r in rows if r.amfi_scheme_code == "122639")
    assert ppfas.amc_name == "PPFAS Mutual Fund"
    assert ppfas.sebi_sub_category == "Flexi Cap Fund"
    assert ppfas.plan_type == "direct"
    assert ppfas.option_type == "growth"
    assert ppfas.tax_category == "equity_oriented"
    assert ppfas.latest_nav == Decimal("84.1234")

    liquid = next(r for r in rows if r.amfi_scheme_code == "119091")
    assert liquid.tax_category == "debt_50aa"


def test_nav_freshness_classification() -> None:
    today = date(2026, 11, 28)
    assert classify_nav_freshness(date(2026, 11, 27), today=today) == "current"
    assert classify_nav_freshness(date(2026, 11, 23), today=today) == "delayed"
    assert classify_nav_freshness(date(2026, 11, 10), today=today) == "stale"
    assert classify_nav_freshness(None, today=today) == "stale"


def test_quant_metrics_exact_compounding_and_drawdown() -> None:
    # Build synthetic 4-year daily NAV growing steadily ~12% p.a. with a 10% mid-series dip
    start = date(2022, 11, 28)
    series: list[tuple[date, Decimal]] = []
    nav = Decimal("100.0000")
    daily_factor = Decimal("1.00045")  # ~12% annualized over 252 trading days
    for i in range(1050):
        d = start + timedelta(days=int(i * 365 / 252))
        if i == 500:
            nav = nav * Decimal("0.90")  # 10% single-day drawdown
        else:
            nav = nav * daily_factor
        series.append((d, nav.quantize(Decimal("0.0001"))))

    metrics = compute_all_mf_metrics(series)
    assert metrics is not None
    assert metrics.cagr_1y is not None and metrics.cagr_1y > Decimal("10")
    assert metrics.cagr_3y is not None
    assert metrics.cagr_10y is None  # Fund is only 4 years old -> must NOT fabricate 10Y CAGR!
    assert metrics.max_drawdown_5y is not None and metrics.max_drawdown_5y <= Decimal("-9.5")
    assert metrics.std_dev_3y is not None and metrics.std_dev_3y > Decimal("0")
    assert metrics.sharpe_3y is not None


def test_portfolio_overlap_and_amc_csv_parser() -> None:
    csv_a = (
        b"ISIN,Name of the Instrument,Industry / Sector,% to Net Assets\n"
        b"INE040A01034,HDFC Bank Ltd,Banks,8.50\n"
        b"INE009A01021,Infosys Ltd,IT - Software,6.00\n"
        b"INE002A01018,Reliance Industries Ltd,Petroleum,5.50\n"
    )
    csv_b = (
        b"ISIN,Name of the Instrument,Industry / Sector,% to Net Assets\n"
        b"INE040A01034,HDFC Bank Ltd,Banks,5.00\n"
        b"INE009A01021,Infosys Ltd,IT - Software,9.00\n"
        b"INE467B01029,TCS Ltd,IT - Software,7.00\n"
    )
    rows_a = parse_amc_holdings_file("fund_a.csv", csv_a)
    rows_b = parse_amc_holdings_file("fund_b.csv", csv_b)
    assert len(rows_a) == 3

    ov = compute_portfolio_overlap(
        [HoldingWeight(r.instrument_isin or r.instrument_name, r.instrument_name, r.weight_pct) for r in rows_a],
        [HoldingWeight(r.instrument_isin or r.instrument_name, r.instrument_name, r.weight_pct) for r in rows_b],
    )
    # min(8.5, 5.0) + min(6.0, 9.0) = 5.0 + 6.0 = 11.00%
    assert ov.overlap_pct == Decimal("11.00")
    assert ov.common_holdings_count == 2

    # Missing holdings must return None, never fake 0%
    missing_ov = compute_portfolio_overlap([], [HoldingWeight("X", "X", Decimal("10"))])
    assert missing_ov.overlap_pct is None


@pytest.mark.integration
async def test_mf_explorer_holdings_upload_and_compare_api() -> None:
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    # Seed sample AMFI schemes directly via our real sync engine (offline override)
    async with session_factory() as seed_session:
        res = await sync_amfi_nav_master(seed_session, raw_text_override=SAMPLE_AMFI_TEXT)
        assert res["schemes_upserted"] == 3

    app.dependency_overrides[get_db_session] = _override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "mfuser@example.com",
                    "password": "StrongPassword123",
                    "full_name": "MF Researcher",
                },
            )
            assert reg.status_code == 201
            csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}

            # Explorer search (Direct Growth)
            listed = await client.get("/api/v1/mutual-funds?q=Parag&plan=direct&option=growth")
            assert listed.status_code == 200
            items = listed.json()["data"]["items"]
            assert len(items) == 1
            assert items[0]["amfi_scheme_code"] == "122639"

            # Upload AMC holdings CSV for both schemes and verify overlap via /compare
            csv_a = b"ISIN,Name of the Instrument,Sector,% to Net Assets\nINE040A01034,HDFC Bank,Banks,8.00\n"
            csv_b = b"ISIN,Name of the Instrument,Sector,% to Net Assets\nINE040A01034,HDFC Bank,Banks,5.00\n"
            up_a = await client.post(
                "/api/v1/mutual-funds/122639/upload-holdings",
                headers=csrf,
                data={"disclosure_month": "2026-10-31"},
                files={"file": ("a.csv", csv_a, "text/csv")},
            )
            assert up_a.status_code == 200
            up_b = await client.post(
                "/api/v1/mutual-funds/119091/upload-holdings",
                headers=csrf,
                data={"disclosure_month": "2026-10-31"},
                files={"file": ("b.csv", csv_b, "text/csv")},
            )
            assert up_b.status_code == 200

            comp = await client.post(
                "/api/v1/mutual-funds/compare",
                headers=csrf,
                json={"scheme_codes": ["122639", "119091"]},
            )
            assert comp.status_code == 200, comp.text
            overlap = comp.json()["data"]["pairwise_overlap"][0]
            assert overlap["overlap_pct"] == "5.00"
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
