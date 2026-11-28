"""Verified Backend Tool Bridge: extracts real facts & runs deterministic calculators for AI."""

import re
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.goals.domain import (
    HORIZON_SCENARIO_RETURNS,
    classify_horizon,
    compute_goal_projection,
    future_value_monthly_sip,
)
from app.modules.goals.models import FinancialGoal
from app.modules.monitoring.models import PortfolioAlert
from app.modules.portfolio.models import Portfolio, PortfolioHolding
from app.modules.profile.domain import (
    HIGH_INTEREST_DEBT_THRESHOLD_PCT,
    evaluate_financial_readiness,
)
from app.modules.profile.models import Liability, RiskAssessment, UserProfile

_RUPEE_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)\s*(lakh|lac|cr|crore)?", re.IGNORECASE)
_YEARS_RE = re.compile(r"(\d{1,2})\s*(?:year|yr)s?", re.IGNORECASE)


def parse_what_if_sip(question: str) -> dict[str, Any] | None:
    """Detect natural-language SIP what-if questions (e.g. 'increase SIP by ₹2,000 for 10 years')."""
    lower = question.lower()
    if not any(k in lower for k in ("sip", "invest", "monthly", "increase", "save")):
        return None
    m_amt = _RUPEE_RE.search(question)
    if not m_amt:
        return None
    raw_num = Decimal(m_amt.group(1).replace(",", ""))
    unit = (m_amt.group(2) or "").lower()
    if unit in ("lakh", "lac"):
        raw_num *= Decimal("100000")
    elif unit in ("cr", "crore"):
        raw_num *= Decimal("10000000")

    if raw_num <= Decimal("0") or raw_num > Decimal("5000000"):
        return None

    m_yrs = _YEARS_RE.search(question)
    years = int(m_yrs.group(1)) if m_yrs else 10
    years = max(1, min(40, years))
    months = years * 12
    horizon = classify_horizon(months)
    rates = HORIZON_SCENARIO_RETURNS[horizon]

    return {
        "label": f"₹{raw_num:,.0f}/month SIP for {years} years ({horizon}-term)",
        "monthly_sip_inr": f"{raw_num:.2f}",
        "years": years,
        "horizon_bucket": horizon,
        "total_invested_inr": f"{(raw_num * Decimal(months)):.2f}",
        "conservative_rate_pct": f"{rates['conservative']:.2f}",
        "conservative_fv_inr": f"{future_value_monthly_sip(monthly_sip_inr=raw_num, annual_return_pct=rates['conservative'], months=months):.2f}",
        "moderate_rate_pct": f"{rates['moderate']:.2f}",
        "moderate_fv_inr": f"{future_value_monthly_sip(monthly_sip_inr=raw_num, annual_return_pct=rates['moderate'], months=months):.2f}",
        "aggressive_rate_pct": f"{rates['aggressive']:.2f}",
        "aggressive_fv_inr": f"{future_value_monthly_sip(monthly_sip_inr=raw_num, annual_return_pct=rates['aggressive'], months=months):.2f}",
    }


async def gather_verified_user_context(
    session: AsyncSession,
    *,
    user_id: UUID,
    question: str,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Fetch verified financial profile, goals, actual holdings, alerts, and what-if math."""
    citations: list[dict[str, str]] = []

    profile = (
        await session.execute(select(UserProfile).where(UserProfile.user_id == user_id))
    ).scalar_one_or_none()
    liabs = (
        await session.execute(select(Liability).where(Liability.user_id == user_id))
    ).scalars().all()
    risk = (
        await session.execute(
            select(RiskAssessment)
            .where(RiskAssessment.user_id == user_id, RiskAssessment.is_current.is_(True))
            .order_by(RiskAssessment.assessed_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    profile_ctx: dict[str, Any] = {}
    if profile:
        total_emi = sum((x.monthly_emi_inr for x in liabs), Decimal("0"))
        high_debt = sum(
            (x.outstanding_principal_inr for x in liabs if x.interest_rate_pct > HIGH_INTEREST_DEBT_THRESHOLD_PCT),
            Decimal("0"),
        )
        readiness = evaluate_financial_readiness(
            monthly_income_inr=profile.monthly_income_inr,
            monthly_expenses_inr=profile.monthly_expenses_inr,
            emergency_fund_inr=profile.emergency_fund_inr,
            total_monthly_emi_inr=total_emi,
            high_interest_debt_principal_inr=high_debt,
        )
        profile_ctx = {
            "monthly_income_inr": f"{profile.monthly_income_inr:.2f}",
            "monthly_expenses_inr": f"{profile.monthly_expenses_inr:.2f}",
            "emergency_fund_inr": f"{profile.emergency_fund_inr:.2f}",
            "monthly_surplus_inr": f"{readiness.monthly_surplus_inr:.2f}",
            "savings_rate_pct": f"{readiness.savings_rate_pct:.2f}" if readiness.savings_rate_pct else None,
            "emergency_fund_months": f"{readiness.emergency_fund_months:.2f}" if readiness.emergency_fund_months else None,
            "readiness_status": readiness.readiness_status,
            "guidance": readiness.guidance,
            "risk_category": risk.risk_category if risk else "not_assessed",
        }
        citations.append({"source": "Verified User Financial Profile & Readiness Engine", "type": "internal_verified"})

    goals_rows = (
        await session.execute(
            select(FinancialGoal).where(
                FinancialGoal.user_id == user_id, FinancialGoal.status == "active"
            )
        )
    ).scalars().all()
    goals_ctx: list[dict[str, Any]] = []
    for g in goals_rows:
        proj = compute_goal_projection(
            target_amount_today_inr=g.target_amount_today_inr,
            inflation_rate_pct=g.inflation_rate_pct,
            current_saved_inr=g.current_saved_inr,
            monthly_contribution_capacity_inr=g.monthly_contribution_capacity_inr,
            target_date=g.target_date,
            horizon_override=g.horizon_bucket if g.horizon_overridden else None,
        )
        mod = next(s for s in proj.scenarios if s.label == "moderate")
        goals_ctx.append(
            {
                "name": g.name,
                "horizon_bucket": proj.horizon_bucket,
                "target_date": g.target_date.isoformat(),
                "inflation_adjusted_target_inr": f"{proj.inflation_adjusted_target_inr:.2f}",
                "moderate_required_sip_inr": f"{mod.required_monthly_sip_inr:.2f}",
            }
        )
    if goals_ctx:
        citations.append({"source": "Deterministic Goal & SIP Calculator", "type": "internal_verified"})

    portfolio_ctx: dict[str, Any] = {"holdings_count": 0}
    default_pf = (
        await session.execute(
            select(Portfolio)
            .where(Portfolio.user_id == user_id)
            .order_by(Portfolio.is_default.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if default_pf:
        holdings = (
            await session.execute(
                select(PortfolioHolding).where(
                    PortfolioHolding.portfolio_id == default_pf.id,
                    PortfolioHolding.invested_amount_inr > Decimal("0"),
                )
            )
        ).scalars().all()
        if holdings:
            inv = sum((h.invested_amount_inr for h in holdings), Decimal("0"))
            curr = sum((h.current_value_inr or h.invested_amount_inr for h in holdings), Decimal("0"))
            unreal = curr - inv
            portfolio_ctx = {
                "holdings_count": len(holdings),
                "total_invested_inr": f"{inv:.2f}",
                "current_value_inr": f"{curr:.2f}",
                "unrealized_gain_inr": f"{unreal:.2f}",
                "xirr_pct": f"{holdings[0].xirr_pct:.2f}" if len(holdings) == 1 and holdings[0].xirr_pct else None,
            }
            citations.append({"source": "Actual Portfolio Ledger (AMFI EOD Valued)", "type": "internal_verified"})

    open_alerts = (
        await session.execute(
            select(PortfolioAlert)
            .where(PortfolioAlert.user_id == user_id, PortfolioAlert.status == "open")
            .order_by(PortfolioAlert.created_at.desc())
            .limit(5)
        )
    ).scalars().all()
    alerts_ctx = [{"severity": a.severity, "title": a.title} for a in open_alerts]

    what_if = parse_what_if_sip(question)
    if what_if:
        citations.append({"source": "Deterministic SIP What-If Engine", "type": "internal_verified"})

    context = {
        "profile": profile_ctx,
        "goals": goals_ctx,
        "portfolio": portfolio_ctx,
        "open_alerts": alerts_ctx,
        "what_if_simulation": what_if,
    }
    return context, citations
