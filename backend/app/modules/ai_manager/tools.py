"""Verified Backend Tool Bridge: extracts real facts & runs deterministic calculators for AI."""

import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.ai_manager.knowledge import match_financial_knowledge
from app.modules.goals.domain import (
    HORIZON_SCENARIO_RETURNS,
    classify_horizon,
    compute_goal_projection,
    future_value_monthly_sip,
)
from app.modules.goals.models import FinancialGoal
from app.modules.market_data.models import MFMetricsCache, MutualFundScheme
from app.modules.monitoring.models import PortfolioAlert
from app.modules.planner.models import PortfolioRecommendation
from app.modules.portfolio.models import Portfolio, PortfolioHolding
from app.modules.profile.domain import (
    HIGH_INTEREST_DEBT_THRESHOLD_PCT,
    evaluate_financial_readiness,
)
from app.modules.profile.models import Liability, RiskAssessment, UserProfile

_RUPEE_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)\s*(lakh|lakhs|lac|lacs|cr|crore|crores|k)?",
    re.IGNORECASE,
)
_YEARS_RE = re.compile(r"(\d{1,2})\s*(?:year|yr)s?", re.IGNORECASE)
_SCHEME_CODE_RE = re.compile(r"\b(1\d{5})\b")


def _extract_inr_amount(question: str) -> Decimal | None:
    m_amt = _RUPEE_RE.search(question)
    if not m_amt:
        return None
    raw_num = Decimal(m_amt.group(1).replace(",", ""))
    unit = (m_amt.group(2) or "").lower()
    if unit in ("lakh", "lakhs", "lac", "lacs"):
        raw_num *= Decimal("100000")
    elif unit in ("cr", "crore", "crores"):
        raw_num *= Decimal("10000000")
    elif unit == "k":
        raw_num *= Decimal("1000")
    return raw_num if raw_num > Decimal("0") else None


def parse_what_if_sip(question: str) -> dict[str, Any] | None:
    """Detect natural-language SIP what-if questions (e.g. 'increase SIP by ₹2,000 for 10 years')."""
    lower = question.lower()
    # Don't confuse a goal-target query ("save ₹5 lakh in 3 years") with a monthly SIP query
    if any(k in lower for k in ("save ", "target ", "need ", "accumulate ", "corpus ")):
        if "sip" not in lower and "monthly" not in lower and "per month" not in lower:
            return None
    if not any(k in lower for k in ("sip", "invest", "monthly", "increase", "per month")):
        return None

    raw_num = _extract_inr_amount(question)
    if raw_num is None or raw_num > Decimal("5000000"):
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


def parse_goal_target_query(question: str) -> dict[str, Any] | None:
    """Detect target-corpus questions like 'I want to save ₹5 lakh in 3 years'."""
    lower = question.lower()
    if not any(k in lower for k in ("save ", "target", "need ", "reach ", "accumulate", "corpus", "goal of")):
        return None
    if "sip" in lower and "monthly" in lower:
        return None

    target_today = _extract_inr_amount(question)
    if target_today is None or target_today < Decimal("1000"):
        return None

    m_yrs = _YEARS_RE.search(question)
    if not m_yrs:
        return None
    years = max(1, min(40, int(m_yrs.group(1))))
    target_dt = date.today() + timedelta(days=years * 365)

    proj = compute_goal_projection(
        target_amount_today_inr=target_today,
        inflation_rate_pct=Decimal("6.00"),
        current_saved_inr=Decimal("0"),
        monthly_contribution_capacity_inr=Decimal("0"),
        target_date=target_dt,
    )
    scenarios = {
        s.label: {
            "assumed_return_pct": f"{s.assumed_annual_return_pct:.2f}",
            "required_monthly_sip_inr": f"{s.required_monthly_sip_inr:.2f}",
        }
        for s in proj.scenarios
    }
    return {
        "label": f"Target ₹{target_today:,.0f} (today's value) in {years} years",
        "years": years,
        "horizon_bucket": proj.horizon_bucket,
        "horizon_guidance": proj.horizon_guidance,
        "target_today_inr": f"{target_today:.2f}",
        "inflation_adjusted_target_inr": f"{proj.inflation_adjusted_target_inr:.2f}",
        "scenarios": scenarios,
    }


async def gather_verified_user_context(
    session: AsyncSession,
    *,
    user_id: UUID,
    question: str,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Fetch verified financial profile, goals, actual holdings, active plan, alerts, funds & KB."""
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
            "tax_slab_pct": f"{profile.tax_slab_pct:.2f}",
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
                "months_remaining": proj.months_remaining,
                "target_date": g.target_date.isoformat(),
                "target_today_inr": f"{g.target_amount_today_inr:.2f}",
                "inflation_adjusted_target_inr": f"{proj.inflation_adjusted_target_inr:.2f}",
                "current_saved_inr": f"{g.current_saved_inr:.2f}",
                "planned_monthly_sip_inr": f"{g.monthly_contribution_capacity_inr:.2f}",
                "moderate_required_sip_inr": f"{mod.required_monthly_sip_inr:.2f}",
                "funding_gap_inr": f"{mod.funding_gap_inr:.2f}",
            }
        )
    if goals_ctx:
        citations.append({"source": "Deterministic Goal & SIP Calculator", "type": "internal_verified"})

    portfolio_ctx: dict[str, Any] = {"holdings_count": 0, "holdings": []}
    default_pf = (
        await session.execute(
            select(Portfolio)
            .where(Portfolio.user_id == user_id)
            .order_by(Portfolio.is_default.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if default_pf:
        holding_rows = (
            await session.execute(
                select(PortfolioHolding, MutualFundScheme)
                .join(MutualFundScheme, PortfolioHolding.scheme_id == MutualFundScheme.id)
                .where(
                    PortfolioHolding.portfolio_id == default_pf.id,
                    PortfolioHolding.invested_amount_inr > Decimal("0"),
                )
            )
        ).all()
        if holding_rows:
            inv = Decimal("0")
            curr = Decimal("0")
            holdings_list: list[dict[str, Any]] = []
            for h, s in holding_rows:
                if h.valuation_mode == "manual" and h.manual_current_value_inr is not None:
                    h_curr = h.manual_current_value_inr
                elif h.total_units is not None and s.latest_nav is not None:
                    h_curr = h.total_units * s.latest_nav
                else:
                    h_curr = h.current_value_inr or h.invested_amount_inr
                inv += h.invested_amount_inr
                curr += h_curr
                holdings_list.append(
                    {
                        "scheme_code": s.amfi_scheme_code,
                        "scheme_name": s.scheme_name,
                        "invested_inr": f"{h.invested_amount_inr:.2f}",
                        "current_value_inr": f"{h_curr:.2f}",
                        "unrealized_gain_inr": f"{(h_curr - h.invested_amount_inr):.2f}",
                        "valuation_mode": h.valuation_mode,
                        "xirr_pct": f"{h.xirr_pct:.2f}" if h.xirr_pct is not None else None,
                    }
                )
            unreal = curr - inv
            portfolio_ctx = {
                "holdings_count": len(holdings_list),
                "total_invested_inr": f"{inv:.2f}",
                "current_value_inr": f"{curr:.2f}",
                "unrealized_gain_inr": f"{unreal:.2f}",
                "xirr_pct": holdings_list[0]["xirr_pct"] if len(holdings_list) == 1 else None,
                "holdings": holdings_list[:10],
            }
            citations.append({"source": "Actual Portfolio Ledger (AMFI / Manual Valued)", "type": "internal_verified"})

    # Active Model Plan summary (if generated)
    active_plan = (
        await session.execute(
            select(PortfolioRecommendation)
            .where(
                PortfolioRecommendation.user_id == user_id,
                PortfolioRecommendation.is_active_plan.is_(True),
            )
            .order_by(PortfolioRecommendation.version_number.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    plan_ctx: dict[str, Any] | None = None
    if active_plan:
        plan_ctx = {
            "version_number": active_plan.version_number,
            "monthly_investable_inr": f"{active_plan.monthly_investable_inr:.2f}",
            "target_asset_allocation": active_plan.target_asset_allocation,
            "goal_feasibility": (active_plan.projections_json or {}).get("goal_feasibility", []),
        }
        citations.append({"source": f"Personalized Model Plan v{active_plan.version_number}", "type": "internal_verified"})

    open_alerts = (
        await session.execute(
            select(PortfolioAlert)
            .where(PortfolioAlert.user_id == user_id, PortfolioAlert.status == "open")
            .order_by(PortfolioAlert.created_at.desc())
            .limit(5)
        )
    ).scalars().all()
    alerts_ctx = [
        {"severity": a.severity, "title": a.title, "what_happened": a.what_happened}
        for a in open_alerts
    ]

    # Lookup mentioned AMFI scheme code in question (if any)
    mentioned_funds: list[dict[str, Any]] = []
    m_code = _SCHEME_CODE_RE.search(question)
    if m_code:
        scheme = (
            await session.execute(
                select(MutualFundScheme).where(MutualFundScheme.amfi_scheme_code == m_code.group(1))
            )
        ).scalar_one_or_none()
        if scheme:
            metrics = (
                await session.execute(
                    select(MFMetricsCache).where(MFMetricsCache.scheme_id == scheme.id)
                )
            ).scalar_one_or_none()
            mentioned_funds.append(
                {
                    "scheme_code": scheme.amfi_scheme_code,
                    "scheme_name": scheme.scheme_name,
                    "amc_name": scheme.amc_name,
                    "plan_type": scheme.plan_type,
                    "sebi_sub_category": scheme.sebi_sub_category,
                    "tax_category": scheme.tax_category,
                    "latest_nav": f"{scheme.latest_nav:.4f}" if scheme.latest_nav else None,
                    "latest_nav_date": scheme.latest_nav_date.isoformat() if scheme.latest_nav_date else None,
                    "cagr_1y": f"{metrics.cagr_1y:.2f}" if metrics and metrics.cagr_1y else None,
                    "cagr_3y": f"{metrics.cagr_3y:.2f}" if metrics and metrics.cagr_3y else None,
                    "cagr_5y": f"{metrics.cagr_5y:.2f}" if metrics and metrics.cagr_5y else None,
                    "sharpe_3y": f"{metrics.sharpe_3y:.2f}" if metrics and metrics.sharpe_3y else None,
                    "max_drawdown_5y": f"{metrics.max_drawdown_5y:.2f}" if metrics and metrics.max_drawdown_5y else None,
                }
            )
            citations.append({"source": f"AMFI Scheme {scheme.amfi_scheme_code} Official Record", "type": "official_filing"})

    what_if = parse_what_if_sip(question)
    if what_if:
        citations.append({"source": "Deterministic SIP What-If Engine", "type": "internal_verified"})

    goal_target_sim = parse_goal_target_query(question)
    if goal_target_sim:
        citations.append({"source": "Deterministic Goal-Target & Horizon Engine", "type": "internal_verified"})

    kb_topics = match_financial_knowledge(question, limit=2)
    kb_ctx = [
        {
            "title": t.title,
            "summary": t.summary,
            "key_points": list(t.key_points),
            "source": t.source_name,
        }
        for t in kb_topics
    ]
    for t in kb_topics:
        citations.append({"source": t.source_name, "type": "regulatory_knowledge"})

    context = {
        "profile": profile_ctx,
        "goals": goals_ctx,
        "portfolio": portfolio_ctx,
        "active_model_plan": plan_ctx,
        "open_alerts": alerts_ctx,
        "mentioned_funds": mentioned_funds,
        "what_if_simulation": what_if,
        "goal_target_simulation": goal_target_sim,
        "financial_knowledge": kb_ctx,
    }
    return context, citations
