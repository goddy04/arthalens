"""Unit & integration tests for Phase 3 Personalized Portfolio Builder."""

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
from app.modules.market_data.amfi import sync_amfi_nav_master
from app.modules.planner import models as _planner_models  # noqa: F401
from app.modules.planner.domain import (
    GoalInput,
    build_personalized_portfolio_plan,
    get_horizon_allocation_blueprint,
)
from app.modules.profile import models as _profile_models  # noqa: F401
from app.modules.profile.domain import evaluate_financial_readiness

SAMPLE_AMFI_FOR_PLANNER = (
    "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;"
    "Scheme Name;Plan;Option;Net Asset Value;Date\n\n"
    "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)\n\n"
    "PPFAS Mutual Fund\n"
    "122639;INF879O01027;-;Parag Parikh Flexi Cap Fund;Direct Plan;Growth Option;84.1234;27-Nov-2026\n\n"
    "Open Ended Schemes(Debt Scheme - Liquid Fund)\n\n"
    "HDFC Mutual Fund\n"
    "119091;INF179KB1HK0;-;HDFC Liquid Fund;Direct Plan;Growth Option;5120.4500;27-Nov-2026\n"
)


def test_short_term_blueprint_never_allocates_pure_equity() -> None:
    for risk in ("conservative", "moderate", "aggressive"):
        slots = get_horizon_allocation_blueprint(
            horizon_bucket="short", risk_category=risk, tax_slab_pct=Decimal("30")
        )
        assert all(asset != "equity" for asset, _, _, _, _ in slots)
        assert sum(pct for _, _, pct, _, _ in slots) == Decimal("100.00")


def test_readiness_gates_block_equity_when_negative_surplus_or_high_debt() -> None:
    neg = evaluate_financial_readiness(
        monthly_income_inr=Decimal("40000"),
        monthly_expenses_inr=Decimal("42000"),
        emergency_fund_inr=Decimal("0"),
        total_monthly_emi_inr=Decimal("0"),
        high_interest_debt_principal_inr=Decimal("0"),
    )
    plan_neg = build_personalized_portfolio_plan(
        readiness=neg, risk_category="aggressive", tax_slab_pct=Decimal("20"), goals=[]
    )
    assert plan_neg.monthly_investable_inr == Decimal("0.00")
    assert plan_neg.items == []

    debt = evaluate_financial_readiness(
        monthly_income_inr=Decimal("80000"),
        monthly_expenses_inr=Decimal("30000"),
        emergency_fund_inr=Decimal("200000"),
        total_monthly_emi_inr=Decimal("5000"),
        high_interest_debt_principal_inr=Decimal("60000"),
    )
    plan_debt = build_personalized_portfolio_plan(
        readiness=debt, risk_category="aggressive", tax_slab_pct=Decimal("20"), goals=[]
    )
    assert plan_debt.target_asset_allocation["equity"] == Decimal("0.00")
    assert plan_debt.target_asset_allocation["debt"] == Decimal("100.00")


def test_ready_long_and_short_goals_split_cleanly() -> None:
    ready = evaluate_financial_readiness(
        monthly_income_inr=Decimal("100000"),
        monthly_expenses_inr=Decimal("40000"),
        emergency_fund_inr=Decimal("300000"),
        total_monthly_emi_inr=Decimal("0"),
        high_interest_debt_principal_inr=Decimal("0"),
    )
    plan = build_personalized_portfolio_plan(
        readiness=ready,
        risk_category="moderate",
        tax_slab_pct=Decimal("20"),
        goals=[
            GoalInput(None, "Vacation", "short", "important", Decimal("10000")),
            GoalInput(None, "Retirement", "long", "essential", Decimal("30000")),
        ],
    )
    assert plan.readiness_status == "ready"
    assert plan.monthly_investable_inr > Decimal("0")
    assert "conservative" in plan.projections and "moderate" in plan.projections
    short_items = [i for i in plan.items if i.horizon_bucket == "short"]
    assert all(i.asset_class != "equity" for i in short_items)


@pytest.mark.integration
async def test_planner_generate_versioning_and_scheme_shortlisting() -> None:
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    async with session_factory() as seed_session:
        await sync_amfi_nav_master(seed_session, raw_text_override=SAMPLE_AMFI_FOR_PLANNER)

    app.dependency_overrides[get_db_session] = _override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "planner@example.com",
                    "password": "StrongPassword123",
                    "full_name": "Planner User",
                },
            )
            assert reg.status_code == 201
            csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}

            await client.put(
                "/api/v1/profile",
                headers=csrf,
                json={
                    "dependants_count": 0,
                    "monthly_income_inr": "90000",
                    "monthly_expenses_inr": "35000",
                    "current_savings_inr": "100000",
                    "emergency_fund_inr": "250000",
                    "expected_income_growth_pct": "10.00",
                    "tax_slab_pct": "20.00",
                    "investment_experience": "beginner",
                    "privacy_ai_mode": "anonymized_cloud",
                },
            )

            target_10y = (date.today() + timedelta(days=365 * 10)).isoformat()
            await client.post(
                "/api/v1/goals",
                headers=csrf,
                json={
                    "name": "Wealth Creation",
                    "goal_category": "wealth",
                    "target_amount_today_inr": "2500000",
                    "inflation_rate_pct": "6.00",
                    "target_date": target_10y,
                    "current_saved_inr": "0",
                    "monthly_contribution_capacity_inr": "25000",
                    "priority": "essential",
                },
            )

            gen1 = await client.post("/api/v1/planner/generate", headers=csrf)
            assert gen1.status_code == 201, gen1.text
            data1 = gen1.json()["data"]
            assert data1["is_hypothetical"] is True
            assert data1["version_number"] == 1
            assert len(data1["goal_feasibility"]) == 1
            gf = data1["goal_feasibility"][0]
            assert gf["goal_name"] == "Wealth Creation"
            assert Decimal(gf["inflation_adjusted_target_inr"]) > Decimal("2500000")
            assert Decimal(gf["required_monthly_sip_inr"]) > Decimal("0")
            assert gf["status"] in ("on_track", "partial_shortfall", "needs_action")
            assert gf["action_plan"]
            flexi = next(i for i in data1["items"] if i["sebi_category"] == "Flexi Cap Fund")
            assert flexi["candidate_scheme_code"] == "122639"
            assert flexi["candidate_metrics"] is not None
            assert flexi["candidate_metrics"]["latest_nav"] == "84.1234"

            # Second generation increments version and archives v1
            gen2 = await client.post("/api/v1/planner/generate", headers=csrf)
            assert gen2.status_code == 201
            assert gen2.json()["data"]["version_number"] == 2

            listed = await client.get("/api/v1/planner/recommendations")
            assert len(listed.json()["data"]) == 2
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
