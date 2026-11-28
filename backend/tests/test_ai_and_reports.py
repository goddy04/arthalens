"""Unit & integration tests for Phase 7 & 8 AI Privacy, Offline Fallback, Research & Reports."""

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import Base, build_engine, get_db_session
from app.main import app
from app.modules.ai_manager import models as _ai_models  # noqa: F401
from app.modules.ai_manager.knowledge import match_financial_knowledge
from app.modules.ai_manager.privacy import (
    apply_privacy_mode_to_context,
    is_safe_public_url,
    scrub_pii_text,
)
from app.modules.ai_manager.tools import parse_goal_target_query, parse_what_if_sip
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.goals import models as _goals_models  # noqa: F401
from app.modules.market_data import models as _md_models  # noqa: F401
from app.modules.monitoring import models as _mon_models  # noqa: F401
from app.modules.planner import models as _planner_models  # noqa: F401
from app.modules.portfolio import models as _portfolio_models  # noqa: F401
from app.modules.profile import models as _profile_models  # noqa: F401
from app.modules.stock_intelligence import models as _stock_models  # noqa: F401


def test_pii_scrubber_redacts_name_email_pan_phone_and_ratio_mode() -> None:
    raw = "Hi I am Aarav Sharma, email aarav@example.com, PAN ABCDE1234F, phone +91 9876543210."
    cleaned = scrub_pii_text(raw, user_name="Aarav Sharma", user_email="aarav@example.com")
    assert "Aarav" not in cleaned
    assert "aarav@example.com" not in cleaned
    assert "ABCDE1234F" not in cleaned
    assert "9876543210" not in cleaned

    ctx = {"profile": {"monthly_income_inr": "85000.00", "savings_rate_pct": "35.00"}}
    masked = apply_privacy_mode_to_context(ctx, privacy_mode="ratio_only_cloud")
    assert masked["profile"]["monthly_income_inr"] == "[MASKED_RATIO_MODE]"
    assert masked["profile"]["savings_rate_pct"] == "35.00"


def test_ssrf_url_guard_blocks_private_and_localhost_ips() -> None:
    assert is_safe_public_url("https://www.sebi.gov.in/circulars.html") is True
    assert is_safe_public_url("http://127.0.0.1:8000/admin") is False
    assert is_safe_public_url("http://localhost:5432") is False
    assert is_safe_public_url("http://169.254.169.254/latest/meta-data/") is False
    assert is_safe_public_url("file:///etc/passwd") is False


def test_what_if_sip_parser_computes_exact_decimal_scenarios() -> None:
    sim = parse_what_if_sip("What happens if I increase my SIP by ₹2,000 for 10 years?")
    assert sim is not None
    assert sim["monthly_sip_inr"] == "2000.00"
    assert sim["years"] == 10
    assert sim["horizon_bucket"] == "long"
    assert float(sim["moderate_fv_inr"]) > float(sim["total_invested_inr"])


def test_goal_target_parser_and_indian_finance_knowledge_matching() -> None:
    goal_sim = parse_goal_target_query("I want to save ₹5 lakh in 3 years. What horizon rules apply?")
    assert goal_sim is not None
    assert goal_sim["horizon_bucket"] == "short"
    assert float(goal_sim["inflation_adjusted_target_inr"]) > 500000
    assert "moderate" in goal_sim["scenarios"]

    tax_topics = match_financial_knowledge("Explain STCG and LTCG mutual fund tax rules")
    assert len(tax_topics) >= 1
    assert tax_topics[0].id == "capital_gains_tax"


@pytest.mark.integration
async def test_ai_chat_offline_fallback_research_and_reports_api() -> None:
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "aiuser@example.com",
                    "password": "StrongPassword123",
                    "full_name": "AI Investor",
                },
            )
            assert reg.status_code == 201
            # Verify OWASP security headers on API responses
            assert reg.headers.get("x-content-type-options") == "nosniff"
            assert reg.headers.get("x-frame-options") == "DENY"
            csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}

            # Set privacy mode to disabled -> guarantees deterministic offline path
            await client.put(
                "/api/v1/profile",
                headers=csrf,
                json={
                    "dependants_count": 0,
                    "monthly_income_inr": "50000",
                    "monthly_expenses_inr": "25000",
                    "current_savings_inr": "50000",
                    "emergency_fund_inr": "150000",
                    "expected_income_growth_pct": "8.00",
                    "tax_slab_pct": "10.00",
                    "investment_experience": "beginner",
                    "privacy_ai_mode": "disabled",
                },
            )

            # Create conversation and send what-if question
            conv = (
                await client.post("/api/v1/ai/conversations", headers=csrf, json={"title": "Test"})
            ).json()["data"]
            reply = await client.post(
                f"/api/v1/ai/conversations/{conv['id']}/messages",
                headers=csrf,
                json={"content": "What happens if I invest ₹5,000 monthly SIP for 10 years?"},
            )
            assert reply.status_code == 201, reply.text
            msg = reply.json()["data"]
            assert msg["provider_used"] == "deterministic_offline"
            assert msg["verified_tool_data"]["what_if_simulation"]["monthly_sip_inr"] == "5000.00"

            # Generate structured research report
            rep = await client.post(
                "/api/v1/research/generate",
                headers=csrf,
                json={"entity_type": "topic", "query_topic": "Indian Equity LTCG Tax"},
            )
            assert rep.status_code == 201
            assert "verified_facts" in rep.json()["data"]
            assert "third_party_opinions" in rep.json()["data"]

            # Export portfolio CSV & capital gains JSON
            csv_res = await client.get("/api/v1/reports/portfolio-summary?format=csv")
            assert csv_res.status_code == 200
            assert "scheme_code" in csv_res.text

            cg_res = await client.get("/api/v1/reports/capital-gains")
            assert cg_res.status_code == 200
            assert "open_fifo_lots" in cg_res.json()["data"]
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
