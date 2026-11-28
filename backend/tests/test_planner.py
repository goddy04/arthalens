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
    "119091;INF179KB1HK0;-;HDFC Liquid Fund;Direct Plan;Growth Option;5120.4500;27-Nov-2026\n\n"
    "Open Ended Schemes(Equity Scheme - Small Cap Fund)\n\n"
    "Nippon India Mutual Fund\n"
    "118778;INF204K01K15;-;Nippon India Small Cap Fund;Direct Plan;Growth Option;172.5000;27-Nov-2026\n"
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


@pytest.mark.integration
async def test_goal_linked_transactions_paying_now_and_other_investments_sync() -> None:
    """End-to-end verification of goal-linked transactions, Suggested vs Other Investments,
    consolidation, cross-goal isolation, unlinked exclusion, and live edit/delete sync.
    """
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
                    "email": "goaltracker@example.com",
                    "password": "StrongPassword123",
                    "full_name": "Goal Tracker User",
                },
            )
            assert reg.status_code == 201
            csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}

            await client.put(
                "/api/v1/profile",
                headers=csrf,
                json={
                    "dependants_count": 0,
                    "monthly_income_inr": "100000",
                    "monthly_expenses_inr": "35000",
                    "current_savings_inr": "100000",
                    "emergency_fund_inr": "250000",
                    "expected_income_growth_pct": "10.00",
                    "tax_slab_pct": "20.00",
                    "investment_experience": "beginner",
                    "privacy_ai_mode": "anonymized_cloud",
                },
            )

            # Create two goals: Marriage (long-term, moderate risk -> Flexi Cap suggested, NOT Small Cap)
            # and Car (short-term -> Liquid Fund suggested)
            target_10y = (date.today() + timedelta(days=365 * 10)).isoformat()
            target_2y = (date.today() + timedelta(days=365 * 2)).isoformat()
            marriage_goal = (
                await client.post(
                    "/api/v1/goals",
                    headers=csrf,
                    json={
                        "name": "Marriage",
                        "goal_category": "marriage",
                        "target_amount_today_inr": "1500000",
                        "inflation_rate_pct": "6.00",
                        "target_date": target_10y,
                        "current_saved_inr": "0",
                        "monthly_contribution_capacity_inr": "20000",
                        "priority": "essential",
                    },
                )
            ).json()["data"]
            car_goal = (
                await client.post(
                    "/api/v1/goals",
                    headers=csrf,
                    json={
                        "name": "Car",
                        "goal_category": "vehicle",
                        "target_amount_today_inr": "400000",
                        "inflation_rate_pct": "6.00",
                        "target_date": target_2y,
                        "current_saved_inr": "0",
                        "monthly_contribution_capacity_inr": "10000",
                        "priority": "important",
                    },
                )
            ).json()["data"]

            # Generate plan before any transactions -> Paying Right Now MUST be ₹0.00 (never manual capacity!)
            gen = await client.post("/api/v1/planner/generate", headers=csrf)
            assert gen.status_code == 201, gen.text
            rec_id = gen.json()["data"]["id"]
            marriage_gf_0 = next(
                g for g in gen.json()["data"]["goal_feasibility"] if g["goal_id"] == marriage_goal["id"]
            )
            assert marriage_gf_0["paying_now_monthly_inr"] == "0.00"
            assert marriage_gf_0["other_investments"] == []

            # Fetch default portfolio
            pid = (await client.get("/api/v1/portfolios")).json()["data"][0]["id"]

            # 1. Suggested fund (122639) linked to Marriage: ₹5,000
            t1 = await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "122639",
                    "goal_id": marriage_goal["id"],
                    "txn_type": "sip",
                    "txn_date": "2026-01-05",
                    "gross_amount_inr": "5000",
                    "manual_current_value_inr": "5400",
                },
            )
            assert t1.status_code == 201, t1.text

            # 2 & 3. Non-suggested fund (118778 Small Cap) linked to Marriage in TWO transactions (₹1,200 + ₹800 = ₹2,000)
            t2 = await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "118778",
                    "goal_id": marriage_goal["id"],
                    "txn_type": "buy",
                    "txn_date": "2026-01-10",
                    "gross_amount_inr": "1200",
                    "manual_current_value_inr": "1300",
                },
            )
            assert t2.status_code == 201, t2.text
            t2_id = t2.json()["data"]["id"]

            t3 = await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "118778",
                    "goal_id": marriage_goal["id"],
                    "txn_type": "sip",
                    "txn_date": "2026-02-10",
                    "gross_amount_inr": "800",
                    "manual_current_value_inr": "2200",
                },
            )
            assert t3.status_code == 201, t3.text
            t3_id = t3.json()["data"]["id"]

            # 4. Different goal (Car): ₹4,000 -> must NOT leak into Marriage
            t_car = await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "119091",
                    "goal_id": car_goal["id"],
                    "txn_type": "buy",
                    "txn_date": "2026-01-15",
                    "gross_amount_inr": "4000",
                },
            )
            assert t_car.status_code == 201

            # 5. Unlinked transaction (goal_id=None): ₹9,000 -> must NOT count toward ANY goal
            # Total holding in 122639 is now ₹14,000; valued at +8% = ₹15,120 -> Marriage's 5/14 share = ₹5,400
            t_unlinked = await client.post(
                f"/api/v1/portfolios/{pid}/transactions",
                headers=csrf,
                json={
                    "scheme_code": "122639",
                    "goal_id": None,
                    "txn_type": "buy",
                    "txn_date": "2026-01-20",
                    "gross_amount_inr": "9000",
                    "manual_current_value_inr": "15120",
                },
            )
            assert t_unlinked.status_code == 201

            # Verify live sync on GET /planner/recommendations/{rec_id} WITHOUT regenerating plan!
            live = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            marriage_gf = next(
                g for g in live["goal_feasibility"] if g["goal_id"] == marriage_goal["id"]
            )
            car_gf = next(g for g in live["goal_feasibility"] if g["goal_id"] == car_goal["id"])

            assert marriage_gf["total_invested_inr"] == "7000.00"
            assert marriage_gf["current_corpus_inr"] == "7600.00"
            assert marriage_gf["monthly_contribution_inr"] == "0.00"
            assert car_gf["total_invested_inr"] == "4000.00"
            assert car_gf["valuation_status"] == "unavailable"
            assert car_gf["current_corpus_inr"] == "0.00"

            # Suggested item 122639 matches ONLY the ₹5,000 linked to Marriage (not the ₹9,000 unlinked!)
            marriage_flexi = next(
                i
                for i in live["items"]
                if i["goal_id"] == marriage_goal["id"] and i["candidate_scheme_code"] == "122639"
            )
            assert marriage_flexi["actual_invested_inr"] == "5000.00"
            assert marriage_flexi["actual_txn_count"] == 1

            # Non-suggested 118778 consolidated into 1 Other Investments entry, NOT added to suggested items!
            assert not any(
                i["goal_id"] == marriage_goal["id"] and i["candidate_scheme_code"] == "118778"
                for i in live["items"]
            )
            assert len(marriage_gf["other_investments"]) == 1
            other = marriage_gf["other_investments"][0]
            assert other["scheme_code"] == "118778"
            assert other["invested_amount_inr"] == "2000.00"
            assert other["current_value_inr"] == "2200.00"
            assert other["transaction_count"] == 2

            # Verify /api/v1/goals also reflects live Current Corpus & Total Invested
            goals_list = (await client.get("/api/v1/goals")).json()["data"]
            g_mar = next(g for g in goals_list if g["id"] == marriage_goal["id"])
            g_car = next(g for g in goals_list if g["id"] == car_goal["id"])
            assert g_mar["total_invested_inr"] == "7000.00"
            assert g_mar["current_corpus_inr"] == "7600.00"
            assert g_car["total_invested_inr"] == "4000.00"

            # Edit t2 from ₹1,200 -> ₹2,200 -> live invested updates immediately to ₹8,000!
            edit_res = await client.patch(
                f"/api/v1/portfolios/{pid}/transactions/{t2_id}",
                headers=csrf,
                json={"gross_amount_inr": "2200"},
            )
            assert edit_res.status_code == 200
            live2 = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            marriage_gf2 = next(
                g for g in live2["goal_feasibility"] if g["goal_id"] == marriage_goal["id"]
            )
            assert marriage_gf2["total_invested_inr"] == "8000.00"
            assert marriage_gf2["other_investments"][0]["invested_amount_inr"] == "3000.00"

            # Delete t3 (₹800) -> live invested drops to ₹7,200 and txn_count drops to 1!
            del_res = await client.delete(
                f"/api/v1/portfolios/{pid}/transactions/{t3_id}", headers=csrf
            )
            assert del_res.status_code == 200
            live3 = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            marriage_gf3 = next(
                g for g in live3["goal_feasibility"] if g["goal_id"] == marriage_goal["id"]
            )
            assert marriage_gf3["total_invested_inr"] == "7200.00"
            assert marriage_gf3["other_investments"][0]["transaction_count"] == 1

            # Unlink t2 from goal (clear_goal=True) -> Other Investments clears, invested drops to ₹5,000!
            unlink_res = await client.patch(
                f"/api/v1/portfolios/{pid}/transactions/{t2_id}",
                headers=csrf,
                json={"clear_goal": True},
            )
            assert unlink_res.status_code == 200
            live4 = (await client.get(f"/api/v1/planner/recommendations/{rec_id}")).json()["data"]
            marriage_gf4 = next(
                g for g in live4["goal_feasibility"] if g["goal_id"] == marriage_goal["id"]
            )
            assert marriage_gf4["total_invested_inr"] == "5000.00"
            assert marriage_gf4["other_investments"] == []
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
