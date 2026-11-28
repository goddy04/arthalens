"""Personalized Portfolio Builder routes (strictly hypothetical model proposals)."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select, update

from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession, write_audit_log
from app.modules.goals.models import FinancialGoal
from app.modules.market_data.models import MutualFundScheme
from app.modules.planner.domain import GoalInput, build_personalized_portfolio_plan
from app.modules.planner.models import (
    PortfolioRecommendation,
    RecommendationHistory,
    RecommendationItem,
)
from app.modules.profile.domain import (
    HIGH_INTEREST_DEBT_THRESHOLD_PCT,
    evaluate_financial_readiness,
)
from app.modules.profile.models import (
    InvestmentPreference,
    Liability,
    RiskAssessment,
    UserProfile,
)

router = APIRouter(prefix="/planner", tags=["planner"])

PREFERRED_AMCS = (
    "PPFAS Mutual Fund",
    "HDFC Mutual Fund",
    "UTI Mutual Fund",
    "ICICI Prudential Mutual Fund",
    "SBI Mutual Fund",
    "Kotak Mahindra Mutual Fund",
    "Nippon India Mutual Fund",
    "Mirae Asset Mutual Fund",
    "Axis Mutual Fund",
    "DSP Mutual Fund",
)

# Maps our clean planner SEBI categories to search keywords in AMFI scheme names / sub-categories
CATEGORY_SEARCH_FILTERS: dict[str, tuple[str | None, str | None]] = {
    "Liquid Fund": ("Liquid Fund", None),
    "Arbitrage Fund": ("Arbitrage Fund", None),
    "Short Duration Fund": ("Short Duration Fund", None),
    "Balanced Advantage Fund": ("Dynamic Asset Allocation", "Balanced Advantage"),
    "Index Fund - Nifty 50": (None, "Nifty 50 Index"),
    "Flexi Cap Fund": ("Flexi Cap Fund", None),
    "Mid Cap Fund": ("Mid Cap Fund", None),
    "Small Cap Fund": ("Small Cap Fund", None),
    "Gold Fund": (None, "Gold"),
}


def _envelope(data: Any) -> dict[str, Any]:
    return {"data": data, "meta": {"timestamp": datetime.now(UTC).isoformat()}}


async def _shortlist_schemes_for_category(
    session: DbSession,
    *,
    sebi_category: str,
    direct_only: bool,
) -> tuple[MutualFundScheme | None, list[dict[str, str]]]:
    """Query synced AMFI Direct-Growth schemes to shortlist 1 primary + up to 2 alternatives."""
    sub_cat_kw, name_kw = CATEGORY_SEARCH_FILTERS.get(sebi_category, (sebi_category, None))
    stmt = select(MutualFundScheme).where(
        MutualFundScheme.is_active.is_(True),
        MutualFundScheme.option_type == "growth",
        MutualFundScheme.latest_nav.is_not(None),
    )
    if direct_only:
        stmt = stmt.where(MutualFundScheme.plan_type == "direct")

    if sub_cat_kw and name_kw:
        stmt = stmt.where(
            MutualFundScheme.sebi_sub_category.ilike(f"%{sub_cat_kw}%")
            | MutualFundScheme.scheme_name.ilike(f"%{name_kw}%")
        )
    elif sub_cat_kw:
        stmt = stmt.where(MutualFundScheme.sebi_sub_category.ilike(f"%{sub_cat_kw}%"))
    elif name_kw:
        stmt = stmt.where(MutualFundScheme.scheme_name.ilike(f"%{name_kw}%"))

    res = await session.execute(stmt.limit(60))
    candidates = list(res.scalars().all())
    if not candidates:
        return None, []

    # Deterministically prioritize established Indian AMCs, then alphabetical stability
    def _rank(s: MutualFundScheme) -> tuple[int, str]:
        amc = s.amc_name or ""
        try:
            idx = next(i for i, pref in enumerate(PREFERRED_AMCS) if pref.lower() in amc.lower())
        except StopIteration:
            idx = len(PREFERRED_AMCS)
        return (idx, s.scheme_name)

    candidates.sort(key=_rank)

    # Deduplicate by AMC so alternatives represent genuinely different fund houses
    unique_amc_picks: list[MutualFundScheme] = []
    seen_amcs: set[str] = set()
    for c in candidates:
        amc_key = (c.amc_name or c.amfi_scheme_code).lower()
        if amc_key not in seen_amcs:
            seen_amcs.add(amc_key)
            unique_amc_picks.append(c)
        if len(unique_amc_picks) >= 3:
            break

    primary = unique_amc_picks[0]
    alternatives = [
        {
            "scheme_code": alt.amfi_scheme_code,
            "scheme_name": alt.scheme_name,
            "amc_name": alt.amc_name or "",
            "latest_nav": f"{alt.latest_nav:.4f}" if alt.latest_nav else "",
        }
        for alt in unique_amc_picks[1:3]
    ]
    return primary, alternatives


async def _serialize_recommendation(
    session: DbSession,
    rec: PortfolioRecommendation,
) -> dict[str, Any]:
    items_res = await session.execute(
        select(RecommendationItem)
        .where(RecommendationItem.recommendation_id == rec.id)
        .order_by(RecommendationItem.monthly_amount_inr.desc())
    )
    items = list(items_res.scalars().all())
    return {
        "id": str(rec.id),
        "is_hypothetical": True,
        "version_number": rec.version_number,
        "is_active_plan": rec.is_active_plan,
        "readiness_status": rec.readiness_status,
        "risk_category_used": rec.risk_category_used,
        "monthly_investable_inr": f"{rec.monthly_investable_inr:.2f}",
        "target_asset_allocation": rec.target_asset_allocation,
        "projections": rec.projections_json,
        "guidance_notes": rec.guidance_notes,
        "items": [
            {
                "id": str(it.id),
                "goal_id": str(it.goal_id) if it.goal_id else None,
                "goal_name": it.goal_name,
                "horizon_bucket": it.horizon_bucket,
                "asset_class": it.asset_class,
                "sebi_category": it.sebi_category,
                "candidate_scheme_code": it.candidate_scheme_code,
                "candidate_scheme_name": it.candidate_scheme_name,
                "allocation_pct": f"{it.allocation_pct:.2f}",
                "monthly_amount_inr": f"{it.monthly_amount_inr:.2f}",
                "rationale": it.rationale_json,
                "risks": it.risks_json,
                "alternatives": it.alternatives_json,
            }
            for it in items
        ],
        "created_at": rec.created_at.isoformat(),
        "disclaimer": (
            "Hypothetical Educational Model Portfolio — NOT SEBI-registered investment advice. "
            "This plan is strictly separate from your actual holdings and never executes trades. "
            "Projected values are mathematical illustrations, not guaranteed returns."
        ),
    }


@router.post("/generate", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected])
async def generate_portfolio_plan(
    request: Request,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    prof_res = await session.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    profile = prof_res.scalar_one_or_none()
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please complete your Financial Profile in Onboarding first.",
        )

    liabs = (
        await session.execute(select(Liability).where(Liability.user_id == user.id))
    ).scalars().all()
    total_emi = sum((x.monthly_emi_inr for x in liabs), Decimal("0"))
    high_debt = sum(
        (
            x.outstanding_principal_inr
            for x in liabs
            if x.interest_rate_pct > HIGH_INTEREST_DEBT_THRESHOLD_PCT
        ),
        Decimal("0"),
    )
    readiness = evaluate_financial_readiness(
        monthly_income_inr=profile.monthly_income_inr,
        monthly_expenses_inr=profile.monthly_expenses_inr,
        emergency_fund_inr=profile.emergency_fund_inr,
        total_monthly_emi_inr=total_emi,
        high_interest_debt_principal_inr=high_debt,
    )

    risk_res = await session.execute(
        select(RiskAssessment)
        .where(RiskAssessment.user_id == user.id, RiskAssessment.is_current.is_(True))
        .order_by(RiskAssessment.assessed_at.desc())
        .limit(1)
    )
    risk = risk_res.scalar_one_or_none()
    risk_category = risk.risk_category if risk else "moderate"

    prefs_res = await session.execute(
        select(InvestmentPreference).where(InvestmentPreference.user_id == user.id)
    )
    prefs = prefs_res.scalar_one_or_none()
    direct_only = prefs.direct_plans_only if prefs else True

    goals_rows = (
        await session.execute(
            select(FinancialGoal).where(
                FinancialGoal.user_id == user.id, FinancialGoal.status == "active"
            )
        )
    ).scalars().all()

    goal_inputs = [
        GoalInput(
            id=g.id,
            name=g.name,
            horizon_bucket=g.horizon_bucket,
            priority=g.priority,
            monthly_capacity_inr=g.monthly_contribution_capacity_inr,
        )
        for g in goals_rows
    ]

    draft = build_personalized_portfolio_plan(
        readiness=readiness,
        risk_category=risk_category,
        tax_slab_pct=profile.tax_slab_pct,
        goals=goal_inputs,
    )

    # Archive previous active plan and increment version
    prev_res = await session.execute(
        select(PortfolioRecommendation)
        .where(
            PortfolioRecommendation.user_id == user.id,
            PortfolioRecommendation.is_active_plan.is_(True),
        )
        .order_by(PortfolioRecommendation.version_number.desc())
        .limit(1)
    )
    prev_rec = prev_res.scalar_one_or_none()
    max_ver = (
        await session.execute(
            select(func.coalesce(func.max(PortfolioRecommendation.version_number), 0)).where(
                PortfolioRecommendation.user_id == user.id
            )
        )
    ).scalar_one()

    await session.execute(
        update(PortfolioRecommendation)
        .where(
            PortfolioRecommendation.user_id == user.id,
            PortfolioRecommendation.is_active_plan.is_(True),
        )
        .values(is_active_plan=False)
    )

    new_rec = PortfolioRecommendation(
        user_id=user.id,
        version_number=int(max_ver) + 1,
        readiness_status=draft.readiness_status,
        risk_category_used=draft.risk_category_used,
        monthly_investable_inr=draft.monthly_investable_inr,
        target_asset_allocation={k: f"{v:.2f}" for k, v in draft.target_asset_allocation.items()},
        projections_json=draft.projections,
        guidance_notes=draft.guidance_notes,
        is_active_plan=True,
    )
    session.add(new_rec)
    await session.flush()

    for line in draft.items:
        primary, alternatives = await _shortlist_schemes_for_category(
            session,
            sebi_category=line.sebi_category,
            direct_only=direct_only,
        )
        session.add(
            RecommendationItem(
                recommendation_id=new_rec.id,
                goal_id=line.goal_id,
                goal_name=line.goal_name,
                horizon_bucket=line.horizon_bucket,
                asset_class=line.asset_class,
                sebi_category=line.sebi_category,
                candidate_scheme_id=primary.id if primary else None,
                candidate_scheme_code=primary.amfi_scheme_code if primary else None,
                candidate_scheme_name=primary.scheme_name if primary else None,
                allocation_pct=line.allocation_pct,
                monthly_amount_inr=line.monthly_amount_inr,
                rationale_json=line.rationale,
                risks_json=line.risks,
                alternatives_json=alternatives,
            )
        )

    session.add(
        RecommendationHistory(
            user_id=user.id,
            previous_rec_id=prev_rec.id if prev_rec else None,
            new_rec_id=new_rec.id,
            change_reason=(
                "Initial model portfolio generated"
                if prev_rec is None
                else f"Regenerated model portfolio (v{new_rec.version_number})"
            ),
            diff_summary={
                "previous_monthly_inr": f"{prev_rec.monthly_investable_inr:.2f}" if prev_rec else None,
                "new_monthly_inr": f"{new_rec.monthly_investable_inr:.2f}",
                "readiness_status": new_rec.readiness_status,
            },
        )
    )
    await write_audit_log(
        session,
        action="PLANNER_RECOMMENDATION_GENERATED",
        entity_type="portfolio_recommendation",
        entity_id=str(new_rec.id),
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    await session.commit()
    await session.refresh(new_rec)
    return _envelope(await _serialize_recommendation(session, new_rec))


@router.get("/recommendations")
async def list_recommendations(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    res = await session.execute(
        select(PortfolioRecommendation)
        .where(PortfolioRecommendation.user_id == user.id)
        .order_by(PortfolioRecommendation.version_number.desc())
        .limit(10)
    )
    recs = list(res.scalars().all())
    serialized = [await _serialize_recommendation(session, r) for r in recs]
    return _envelope(serialized)


@router.get("/recommendations/{rec_id}")
async def get_recommendation(rec_id: UUID, user: CurrentUser, session: DbSession) -> dict[str, Any]:
    res = await session.execute(
        select(PortfolioRecommendation).where(
            PortfolioRecommendation.id == rec_id, PortfolioRecommendation.user_id == user.id
        )
    )
    rec = res.scalar_one_or_none()
    if rec is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found.")
    return _envelope(await _serialize_recommendation(session, rec))
