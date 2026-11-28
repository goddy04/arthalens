"""Integration & security tests for Phase 1 Auth, Profile, Risk, and Goals APIs.

Runs against the dedicated `arthalens_test` PostgreSQL database (never touches `arthalens`).
"""

from collections.abc import AsyncIterator
from datetime import date, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import Base, build_engine, get_db_session
from app.main import app
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.goals import models as _goals_models  # noqa: F401
from app.modules.profile import models as _profile_models  # noqa: F401
from app.modules.profile.domain import RISK_QUESTIONNAIRE

pytestmark = pytest.mark.integration


@pytest.fixture
async def test_client() -> AsyncIterator[AsyncClient]:
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()


def _csrf_header(client: AsyncClient) -> dict[str, str]:
    token = client.cookies.get("csrf_token")
    assert token, "Expected csrf_token cookie to be set"
    return {"X-CSRF-Token": token}


async def test_auth_lifecycle_csrf_and_refresh_reuse_detection(test_client: AsyncClient) -> None:
    # 1. Weak password rejected
    weak = await test_client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "short", "full_name": "Alice Investor"},
    )
    assert weak.status_code == 422

    # 2. Strong registration succeeds and sets cookies
    reg = await test_client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "password": "StrongPassword123",
            "full_name": "Alice Investor",
        },
    )
    assert reg.status_code == 201, reg.text
    assert test_client.cookies.get("access_token")
    first_refresh = test_client.cookies.get("refresh_token")
    assert first_refresh

    # 3. Authenticated GET /me works
    me = await test_client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["data"]["email"] == "alice@example.com"

    # 4. State-changing request WITHOUT X-CSRF-Token is blocked (403)
    no_csrf = await test_client.post("/api/v1/auth/logout")
    assert no_csrf.status_code == 403

    # 5. Refresh token rotation issues a new refresh token
    ref = await test_client.post("/api/v1/auth/refresh")
    assert ref.status_code == 200
    second_refresh = test_client.cookies.get("refresh_token")
    assert second_refresh and second_refresh != first_refresh

    # 6. Replaying the OLD refresh token triggers reuse detection and revokes the whole family!
    test_client.cookies.set("refresh_token", first_refresh, path="/api/v1/auth")
    replay = await test_client.post("/api/v1/auth/refresh")
    assert replay.status_code == 401
    assert replay.json()["detail"]["code"] == "TOKEN_REUSE_DETECTED"

    # Even the previously valid second refresh token is now revoked!
    test_client.cookies.set("refresh_token", second_refresh, path="/api/v1/auth")
    after_revoke = await test_client.post("/api/v1/auth/refresh")
    assert after_revoke.status_code == 401


async def test_onboarding_goals_and_idor_isolation(test_client: AsyncClient) -> None:
    # Register User A
    reg_a = await test_client.post(
        "/api/v1/auth/register",
        json={
            "email": "usera@example.com",
            "password": "StrongPassword123",
            "full_name": "User A",
        },
    )
    assert reg_a.status_code == 201
    headers_a = _csrf_header(test_client)

    # Update profile
    prof = await test_client.put(
        "/api/v1/profile",
        headers=headers_a,
        json={
            "dependants_count": 1,
            "monthly_income_inr": "80000",
            "monthly_expenses_inr": "30000",
            "current_savings_inr": "100000",
            "emergency_fund_inr": "200000",
            "expected_income_growth_pct": "10.00",
            "tax_slab_pct": "20.00",
            "investment_experience": "beginner",
            "privacy_ai_mode": "anonymized_cloud",
        },
    )
    assert prof.status_code == 200, prof.text
    assert prof.json()["data"]["readiness"]["readiness_status"] == "ready"

    # Add a high-interest credit card liability -> readiness must switch to high_debt_warning
    liab = await test_client.post(
        "/api/v1/profile/liabilities",
        headers=headers_a,
        json={
            "liability_type": "credit_card",
            "lender_name": "Test Bank",
            "outstanding_principal_inr": "45000",
            "interest_rate_pct": "36.00",
            "monthly_emi_inr": "5000",
        },
    )
    assert liab.status_code == 201
    prof_after_debt = await test_client.get("/api/v1/profile")
    assert prof_after_debt.json()["data"]["readiness"]["readiness_status"] == "high_debt_warning"

    # Submit risk assessment
    answers = {q.id: 3 for q in RISK_QUESTIONNAIRE}
    risk = await test_client.post(
        "/api/v1/profile/risk-assessment",
        headers=headers_a,
        json={"answers": answers},
    )
    assert risk.status_code == 201
    assert risk.json()["data"]["risk_category"] == "moderately_aggressive"

    # Create a 3-year short-term goal
    target_3y = (date.today() + timedelta(days=365 * 2 + 180)).isoformat()
    goal = await test_client.post(
        "/api/v1/goals",
        headers=headers_a,
        json={
            "name": "Buy Car Down Payment",
            "goal_category": "vehicle",
            "target_amount_today_inr": "500000",
            "inflation_rate_pct": "6.00",
            "target_date": target_3y,
            "current_saved_inr": "50000",
            "monthly_contribution_capacity_inr": "12000",
            "priority": "important",
        },
    )
    assert goal.status_code == 201, goal.text
    goal_id = goal.json()["data"]["id"]
    assert goal.json()["data"]["horizon_bucket"] == "short"

    # Update the goal (extend target date to 8 years -> horizon reclassifies to long!)
    target_8y = (date.today() + timedelta(days=365 * 8)).isoformat()
    updated_goal = await test_client.patch(
        f"/api/v1/goals/{goal_id}",
        headers=headers_a,
        json={
            "name": "Buy Dream Car",
            "target_amount_today_inr": "800000",
            "target_date": target_8y,
            "monthly_contribution_capacity_inr": "15000",
        },
    )
    assert updated_goal.status_code == 200, updated_goal.text
    assert updated_goal.json()["data"]["name"] == "Buy Dream Car"
    assert updated_goal.json()["data"]["target_amount_today_inr"] == "800000.00"
    assert updated_goal.json()["data"]["horizon_bucket"] == "long"

    # Switch to User B and verify IDOR protection (User B cannot access User A's goal!)
    test_client.cookies.clear()
    reg_b = await test_client.post(
        "/api/v1/auth/register",
        json={
            "email": "userb@example.com",
            "password": "StrongPassword123",
            "full_name": "User B",
        },
    )
    assert reg_b.status_code == 201
    headers_b = _csrf_header(test_client)

    idor_get = await test_client.get(f"/api/v1/goals/{goal_id}")
    assert idor_get.status_code == 404

    idor_patch = await test_client.patch(
        f"/api/v1/goals/{goal_id}", headers=headers_b, json={"name": "Hacked"}
    )
    assert idor_patch.status_code == 404

    idor_delete = await test_client.delete(f"/api/v1/goals/{goal_id}", headers=headers_b)
    assert idor_delete.status_code == 404
