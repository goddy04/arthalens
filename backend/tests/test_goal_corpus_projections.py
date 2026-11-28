"""Comprehensive tests for all 10 Accurate Goal Progress & Corpus-Based Projection scenarios."""

import uuid
from collections.abc import AsyncIterator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import Base, build_engine, get_db_session
from app.main import app
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.goals import models as _goals_models  # noqa: F401
from app.modules.goals.domain import future_value_lumpsum, future_value_monthly_sip
from app.modules.market_data import models as _md_models  # noqa: F401
from app.modules.market_data.amfi import sync_amfi_nav_master
from app.modules.market_data.models import MutualFundScheme
from app.modules.planner import models as _planner_models  # noqa: F401
from app.modules.planner.goal_tracking import (
    GoalActualInvestments,
    compute_goal_corpus_metrics,
)
from app.modules.portfolio import models as _portfolio_models  # noqa: F401
from app.modules.profile import models as _profile_models  # noqa: F401


def _amfi_payload_with_dates(fresh_date: date, stale_date: date) -> str:
    f_str = fresh_date.strftime("%d-%b-%Y")
    s_str = stale_date.strftime("%d-%b-%Y")
    return (
        "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;"
        "Scheme Name;Plan;Option;Net Asset Value;Date\n\n"
        "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)\n\n"
        "PPFAS Mutual Fund\n"
        f"122639;INF879O01027;-;Parag Parikh Flexi Cap Fund;Direct Plan;Growth Option;100.0000;{f_str}\n\n"
        "Open Ended Schemes(Equity Scheme - Small Cap Fund)\n\n"
        "Nippon India Mutual Fund\n"
        f"118778;INF204K01K15;-;Nippon India Small Cap Fund;Direct Plan;Growth Option;200.0000;{f_str}\n\n"
        "Open Ended Schemes(Debt Scheme - Liquid Fund)\n\n"
        "HDFC Mutual Fund\n"
        f"119091;INF179KB1HK0;-;HDFC Liquid Fund;Direct Plan;Growth Option;1000.0000;{s_str}\n"
    )


def test_pure_corpus_formulas_scenarios_1_2_5_6_9() -> None:
    """Verify pure math for lump-sum-only, corpus+SIP, appreciation, depreciation, and early achievement."""
    gid = uuid.uuid4()
    today = date(2026, 11, 28)
    target_date = date(2029, 11, 28)  # exactly 36 months

    # Scenario 1: ₹3,00,000 invested historically, NO active monthly SIP
    s1_actual = GoalActualInvestments(
        goal_id=gid,
        total_invested_inr=Decimal("300000.00"),
        current_corpus_inr=Decimal("300000.00"),
        valuation_status="current",
        valuation_warning=None,
        unvalued_count=0,
        outdated_count=0,
        monthly_contribution_inr=Decimal("0.00"),
        active_sips_count=0,
        entries=[],
    )
    m1 = compute_goal_corpus_metrics(
        goal_id=gid,
        goal_name="Marriage",
        horizon_bucket="short",
        target_date=target_date,
        target_amount_today_inr=Decimal("1200000"),
        inflation_rate_pct=Decimal("0.00"),
        current_saved_inr=Decimal("0.00"),
        default_return_pct=Decimal("10.00"),
        expected_return_override_pct=None,
        actual=s1_actual,
        today=today,
    )
    assert m1["current_corpus_inr"] == "300000.00"
    assert m1["monthly_contribution_inr"] == "0.00"
    assert m1["goal_progress_pct"] == "25.00"  # 3L / 12L = 25%
    expected_fv_3l = future_value_lumpsum(
        principal_inr=Decimal("300000"), annual_return_pct=Decimal("10.00"), months=36
    )
    assert m1["projected_corpus_inr"] == f"{expected_fv_3l:.2f}"
    assert m1["projected_corpus_from_sips_inr"] == "0.00"
    assert m1["monthly_gap_inr"] == m1["required_monthly_sip_inr"]
    assert m1["monthly_gap_status"] == "shortfall"

    # Scenario 2 & 5 (Appreciation): Invested ₹3L, appreciated to ₹3.4L + active SIP ₹5,000/mo
    s2_actual = GoalActualInvestments(
        goal_id=gid,
        total_invested_inr=Decimal("300000.00"),
        current_corpus_inr=Decimal("340000.00"),
        valuation_status="current",
        valuation_warning=None,
        unvalued_count=0,
        outdated_count=0,
        monthly_contribution_inr=Decimal("5000.00"),
        active_sips_count=1,
        entries=[],
    )
    m2 = compute_goal_corpus_metrics(
        goal_id=gid,
        goal_name="Marriage",
        horizon_bucket="short",
        target_date=target_date,
        target_amount_today_inr=Decimal("1200000"),
        inflation_rate_pct=Decimal("0.00"),
        current_saved_inr=Decimal("0.00"),
        default_return_pct=Decimal("10.00"),
        expected_return_override_pct=None,
        actual=s2_actual,
        today=today,
    )
    # Progress strictly based on ₹3,40,000 (28.33%), NOT ₹3,00,000 (25%)!
    assert m2["goal_progress_pct"] == "28.33"
    assert Decimal(m2["required_monthly_sip_inr"]) < Decimal(m1["required_monthly_sip_inr"])
    expected_proj = future_value_lumpsum(
        principal_inr=Decimal("340000"), annual_return_pct=Decimal("10.00"), months=36
    ) + future_value_monthly_sip(
        monthly_sip_inr=Decimal("5000"), annual_return_pct=Decimal("10.00"), months=36
    )
    assert m2["projected_corpus_inr"] == f"{expected_proj:.2f}"
    assert Decimal(m2["monthly_gap_inr"]) == Decimal(m2["required_monthly_sip_inr"]) - Decimal("5000.00")

    # Scenario 6 (Depreciation): Invested ₹3L, depreciated to ₹2.4L
    s6_actual = GoalActualInvestments(
        goal_id=gid,
        total_invested_inr=Decimal("300000.00"),
        current_corpus_inr=Decimal("240000.00"),
        valuation_status="current",
        valuation_warning=None,
        unvalued_count=0,
        outdated_count=0,
        monthly_contribution_inr=Decimal("5000.00"),
        active_sips_count=1,
        entries=[],
    )
    m6 = compute_goal_corpus_metrics(
        goal_id=gid,
        goal_name="Marriage",
        horizon_bucket="short",
        target_date=target_date,
        target_amount_today_inr=Decimal("1200000"),
        inflation_rate_pct=Decimal("0.00"),
        current_saved_inr=Decimal("0.00"),
        default_return_pct=Decimal("10.00"),
        expected_return_override_pct=None,
        actual=s6_actual,
        today=today,
    )
    assert m6["goal_progress_pct"] == "20.00"  # 2.4L / 12L = 20%
    assert Decimal(m6["required_monthly_sip_inr"]) > Decimal(m1["required_monthly_sip_inr"])

    # Scenario 9 (Achieved before target date): Current Corpus ₹12,50,000 >= ₹12,00,000 target
    s9_actual = GoalActualInvestments(
        goal_id=gid,
        total_invested_inr=Decimal("900000.00"),
        current_corpus_inr=Decimal("1250000.00"),
        valuation_status="current",
        valuation_warning=None,
        unvalued_count=0,
        outdated_count=0,
        monthly_contribution_inr=Decimal("0.00"),
        active_sips_count=0,
        entries=[],
    )
    m9 = compute_goal_corpus_metrics(
        goal_id=gid,
        goal_name="Marriage",
        horizon_bucket="short",
        target_date=target_date,
        target_amount_today_inr=Decimal("1200000"),
        inflation_rate_pct=Decimal("0.00"),
        current_saved_inr=Decimal("0.00"),
        default_return_pct=Decimal("10.00"),
        expected_return_override_pct=None,
        actual=s9_actual,
        today=today,
    )
    assert m9["is_goal_achieved"] is True
    assert m9["status"] == "achieved"
    assert m9["required_monthly_sip_inr"] == "0.00"
    assert m9["monthly_gap_status"] == "achieved"
    assert Decimal(m9["goal_progress_pct"]) > Decimal("100.00")


@pytest.mark.integration
async def test_all_10_goal_corpus_and_sip_scenarios_end_to_end() -> None:
    """End-to-end API verification across all 10 scenarios (DB + Portfolio + SIPs + Planner + Goals)."""
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    fresh_dt = date.today()
    stale_dt = date.today() - timedelta(days=20)
    async with session_factory() as seed_session:
        await sync_amfi_nav_master(
            seed_session, raw_text_override=_amfi_payload_with_dates(fresh_dt, stale_dt)
        )

    app.dependency_overrides[get_db_session] = _override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "corpus10@example.com",
                    "password": "StrongPassword123",
                    "full_name": "Corpus Investor",
                },
            )
            assert reg.status_code == 201
            csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}

            await client.put(
                "/api/v1/profile",
                headers=csrf,
                json={
                    "dependants_count": 0,
                    "monthly_income_inr": "120000",
                    "monthly_expenses_inr": "40000",
                    "current_savings_inr": "200000",
                    "emergency_fund_inr": "300000",
                    "expected_income_growth_pct": "10.00",
                    "tax_slab_pct": "20.00",
                    "investment_experience": "intermediate",
                    "privacy_ai_mode": "anonymized_cloud",
                },
            )

            # Create Marriage goal (₹12,00,000, 0% inflation so target is exact ₹12,00,000, 10 years -> long-term)
            target_10y = (date.today() + timedelta(days=365 * 10)).isoformat()
            g_res = await client.post(
                "/api/v1/goals",
                headers=csrf,
                json={
                    "name": "Marriage",
                    "goal_category": "marriage",
                    "target_amount_today_inr": "1200000",
                    "inflation_rate_pct": "0.00",
                    "target_date": target_10y,
                    "current_saved_inr": "0",
                    "monthly_contribution_capacity_inr": "15000",
                    "priority": "essential",
                },
            )
            assert g_res.status_code == 201, g_res.text
            goal_id = g_res.json()["data"]["id"]

            # Generate Plan (Flexi Cap 122639 is suggested; Small Cap 118778 is NOT suggested for moderate risk)
            gen = await client.post("/api/v1/planner/generate", headers=csrf)
            assert gen.status_code == 201, gen.text
            rec_id = gen.json()["data"]["id"]
            pid = (await client.get("/api/v1/portfolios")).json()["data"][0]["id"]

            # --- Scenario 1 + 3 + 4 + 5: Multiple funds across Suggested (122639) & Other (118778),
            # ₹3,00,000 invested historically, appreciated to ₹3,40,000, NO active SIP yet ---
            # Fund A (Suggested 122639): bought 2000 units @ ₹80 = ₹1,60,000; current NAV = ₹100 -> ₹2,00,000!
            await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "122639",
                    "goal_id": goal_id,
                    "txn_type": "buy",
                    "txn_date": "2025-01-10",
                    "units": "2000",
                    "price_per_unit": "80",
                },
            )
            # Fund B (Other 118778): bought 700 units @ ₹200 = ₹1,40,000; current NAV = ₹200 -> ₹1,40,000!
            await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "118778",
                    "goal_id": goal_id,
                    "txn_type": "buy",
                    "txn_date": "2025-06-10",
                    "units": "700",
                    "price_per_unit": "200",
                },
            )

            live1 = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            gf1 = next(g for g in live1["goal_feasibility"] if g["goal_id"] == goal_id)
            assert gf1["total_invested_inr"] == "300000.00"
            assert gf1["current_corpus_inr"] == "340000.00"  # ₹2,00,000 (Suggested) + ₹1,40,000 (Other)!
            assert gf1["goal_progress_pct"] == "28.33"  # 3.4L / 12L = 28.33%, NOT 25%!
            assert gf1["monthly_contribution_inr"] == "0.00"  # Lump sum NEVER treated as ongoing SIP!
            assert gf1["valuation_status"] == "current"
            assert len(gf1["other_investments"]) == 1
            assert gf1["other_investments"][0]["current_value_inr"] == "140000.00"
            req_sip_before_sip = Decimal(gf1["required_monthly_sip_inr"])

            # --- Scenario 2: Add an active recurring monthly SIP of ₹5,000/mo ---
            sip_res = await client.post(
                f"/api/v1/portfolios/{pid}/sips",
                headers=csrf,
                json={
                    "scheme_code": "122639",
                    "goal_id": goal_id,
                    "amount_inr": "5000",
                    "frequency": "monthly",
                    "day_of_month": 5,
                    "start_date": "2026-01-05",
                },
            )
            assert sip_res.status_code == 201, sip_res.text
            sip_id = sip_res.json()["data"]["id"]

            live2 = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            gf2 = next(g for g in live2["goal_feasibility"] if g["goal_id"] == goal_id)
            assert gf2["monthly_contribution_inr"] == "5000.00"
            assert Decimal(gf2["projected_corpus_inr"]) > Decimal(gf1["projected_corpus_inr"])

            # --- Scenario 8: Modify SIP amount upward (₹5,000 -> ₹12,000/mo -> negative gap / surplus!) ---
            upd_sip = await client.patch(
                f"/api/v1/portfolios/{pid}/sips/{sip_id}",
                headers=csrf,
                json={"amount_inr": "12000"},
            )
            assert upd_sip.status_code == 200
            live8 = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            gf8 = next(g for g in live8["goal_feasibility"] if g["goal_id"] == goal_id)
            assert gf8["monthly_contribution_inr"] == "12000.00"
            assert Decimal(gf8["monthly_gap_inr"]) < Decimal("0.00")
            assert gf8["monthly_gap_status"] == "surplus"
            assert Decimal(gf8["projected_vs_target_delta_inr"]) > Decimal("0.00")

            # --- Scenario 7: Stop (pause) the active SIP -> Monthly Contribution drops back to ₹0 ---
            stop_sip = await client.patch(
                f"/api/v1/portfolios/{pid}/sips/{sip_id}",
                headers=csrf,
                json={"status": "paused"},
            )
            assert stop_sip.status_code == 200
            live7 = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            gf7 = next(g for g in live7["goal_feasibility"] if g["goal_id"] == goal_id)
            assert gf7["monthly_contribution_inr"] == "0.00"
            assert gf7["projected_corpus_inr"] == gf1["projected_corpus_inr"]

            # --- Scenario 6: Depreciation (update NAV of 122639 down to ₹60 -> corpus drops to ₹2.6L!) ---
            async with session_factory() as s_upd:
                await s_upd.execute(
                    update(MutualFundScheme)
                    .where(MutualFundScheme.amfi_scheme_code == "122639")
                    .values(latest_nav=Decimal("60.0000"))
                )
                await s_upd.commit()

            live6 = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            gf6 = next(g for g in live6["goal_feasibility"] if g["goal_id"] == goal_id)
            # 2000 * 60 = 1,20,000 + 1,40,000 = ₹2,60,000 (< ₹3,00,000 invested!)
            assert gf6["current_corpus_inr"] == "260000.00"
            assert Decimal(gf6["required_monthly_sip_inr"]) > req_sip_before_sip

            # --- Scenario 10a & 10b: Outdated NAV (119091 is 20 days stale) & Unavailable valuation ---
            # Link a transaction in 119091 (stale NAV date)
            await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "119091",
                    "goal_id": goal_id,
                    "txn_type": "buy",
                    "txn_date": "2026-01-01",
                    "units": "10",
                    "price_per_unit": "1000",
                },
            )
            live10b = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            gf10b = next(g for g in live10b["goal_feasibility"] if g["goal_id"] == goal_id)
            assert gf10b["valuation_status"] == "outdated"
            assert gf10b["valuation_warning"] is not None

            # Now set 119091 latest_nav = None (market data unavailable!) -> must flag partial_unavailable
            # and NOT substitute ₹10,000 historical invested as market value!
            async with session_factory() as s_upd:
                await s_upd.execute(
                    update(MutualFundScheme)
                    .where(MutualFundScheme.amfi_scheme_code == "119091")
                    .values(latest_nav=None)
                )
                await s_upd.commit()

            live10a = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            gf10a = next(g for g in live10a["goal_feasibility"] if g["goal_id"] == goal_id)
            assert gf10a["valuation_status"] == "partial_unavailable"
            assert gf10a["current_corpus_inr"] == "260000.00"  # excludes unvalued ₹10,000!
            assert gf10a["total_invested_inr"] == "310000.00"

            # --- Scenario 9: Goal achieved before target date (NAV surges so corpus > ₹12,00,000) ---
            async with session_factory() as s_upd:
                await s_upd.execute(
                    update(MutualFundScheme)
                    .where(MutualFundScheme.amfi_scheme_code == "122639")
                    .values(latest_nav=Decimal("600.0000"))
                )
                await s_upd.commit()

            live9 = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            gf9 = next(g for g in live9["goal_feasibility"] if g["goal_id"] == goal_id)
            assert gf9["is_goal_achieved"] is True
            assert gf9["status"] == "achieved"
            assert gf9["required_monthly_sip_inr"] == "0.00"
            assert Decimal(gf9["goal_progress_pct"]) > Decimal("100.00")

            # Custom expected return override via PATCH /api/v1/goals/{goal_id}
            ret_upd = await client.patch(
                f"/api/v1/goals/{goal_id}",
                headers=csrf,
                json={"expected_return_pct": "12.50"},
            )
            assert ret_upd.status_code == 200
            assert ret_upd.json()["data"]["assumed_return_pct"] == "12.50"
            assert ret_upd.json()["data"]["expected_return_source"] == "user_custom"
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
