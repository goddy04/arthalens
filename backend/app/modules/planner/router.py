"""Personalized Portfolio Builder routes (strictly hypothetical model proposals)."""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession, write_audit_log
from app.modules.goals.models import FinancialGoal
from app.modules.market_data.mfapi import ensure_scheme_nav_history
from app.modules.market_data.models import MFMetricsCache, MutualFundScheme
from app.modules.mf_intelligence.analytics import compute_all_mf_metrics
from app.modules.planner.domain import GoalInput, build_personalized_portfolio_plan
from app.modules.planner.goal_tracking import (
    GoalInvestmentEntry,
    aggregate_goal_transactions,
    overlay_live_actuals_on_feasibility,
    split_suggested_and_other_investments,
)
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
    "HDFC Mutual Fund",
    "ICICI Prudential Mutual Fund",
    "SBI Mutual Fund",
    "PPFAS Mutual Fund",
    "UTI Mutual Fund",
    "Kotak Mahindra Mutual Fund",
    "Nippon India Mutual Fund",
    "Axis Mutual Fund",
    "Mirae Asset Mutual Fund",
    "DSP Mutual Fund",
)

# Category matching: (sub_cat_kw, name_kw, excluded_name_substrings)
CATEGORY_SEARCH_FILTERS: dict[str, tuple[str | None, str | None, tuple[str, ...]]] = {
    "Liquid Fund": ("Liquid Fund", "Liquid Fund", ("overnight", "ultra")),
    "Arbitrage Fund": ("Arbitrage Fund", "Arbitrage", ()),
    "Short Duration Fund": ("Short Duration", "Short Duration", ("ultra short", "overnight", "liquid")),
    "Balanced Advantage Fund": ("Dynamic Asset Allocation", "Balanced Advantage", ("arbitrage",)),
    "Index Fund - Nifty 50": (
        None,
        "Nifty 50 Index",
        ("next 50", "equal weight", "momentum", "value", "500", "elss", "alpha", "quality", "low vol"),
    ),
    "Flexi Cap Fund": ("Flexi Cap Fund", "Flexi Cap", ("fof", "fund of fund")),
    "Mid Cap Fund": ("Mid Cap Fund", "Mid Cap", ("index", "etf", "fof", "large & mid")),
    "Small Cap Fund": ("Small Cap Fund", "Small Cap", ("index", "etf", "fof")),
    "Gold Fund": (None, "Gold", ("silver", "etf", "equity", "mining", "world")),
}


def _envelope(data: Any) -> dict[str, Any]:
    return {"data": data, "meta": {"timestamp": datetime.now(UTC).isoformat()}}


def _fmt_dec(val: Decimal | None, places: int = 2) -> str | None:
    return f"{val:.{places}f}" if val is not None else None


async def _ensure_metrics_for_scheme(
    session: DbSession,
    scheme: MutualFundScheme,
) -> MFMetricsCache | None:
    """Return cached quantitative metrics or fetch/compute live AMFI/MFAPI history safely."""
    cached = (
        await session.execute(select(MFMetricsCache).where(MFMetricsCache.scheme_id == scheme.id))
    ).scalar_one_or_none()
    if (
        cached is not None
        and scheme.latest_nav_date is not None
        and (scheme.latest_nav_date - cached.as_of_date).days <= 14
    ):
        return cached

    try:
        series = await asyncio.wait_for(ensure_scheme_nav_history(session, scheme), timeout=8.0)
        computed = compute_all_mf_metrics(series)
    except Exception:
        return cached

    if computed is None:
        return cached

    stmt = pg_insert(MFMetricsCache).values(
        scheme_id=scheme.id,
        as_of_date=computed.as_of_date,
        cagr_1y=computed.cagr_1y,
        cagr_3y=computed.cagr_3y,
        cagr_5y=computed.cagr_5y,
        cagr_10y=computed.cagr_10y,
        rolling_3y_min=computed.rolling_3y_min,
        rolling_3y_median=computed.rolling_3y_median,
        rolling_3y_max=computed.rolling_3y_max,
        std_dev_3y=computed.std_dev_3y,
        sharpe_3y=computed.sharpe_3y,
        sortino_3y=computed.sortino_3y,
        max_drawdown_5y=computed.max_drawdown_5y,
        computed_at=datetime.now(UTC),
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[MFMetricsCache.scheme_id],
        set_={
            "as_of_date": stmt.excluded.as_of_date,
            "cagr_1y": stmt.excluded.cagr_1y,
            "cagr_3y": stmt.excluded.cagr_3y,
            "cagr_5y": stmt.excluded.cagr_5y,
            "cagr_10y": stmt.excluded.cagr_10y,
            "rolling_3y_min": stmt.excluded.rolling_3y_min,
            "rolling_3y_median": stmt.excluded.rolling_3y_median,
            "rolling_3y_max": stmt.excluded.rolling_3y_max,
            "std_dev_3y": stmt.excluded.std_dev_3y,
            "sharpe_3y": stmt.excluded.sharpe_3y,
            "sortino_3y": stmt.excluded.sortino_3y,
            "max_drawdown_5y": stmt.excluded.max_drawdown_5y,
            "computed_at": stmt.excluded.computed_at,
        },
    )
    await session.execute(stmt)
    await session.flush()
    return (
        await session.execute(select(MFMetricsCache).where(MFMetricsCache.scheme_id == scheme.id))
    ).scalar_one_or_none()


def _quant_score(
    *,
    asset_class: str,
    scheme: MutualFundScheme,
    metrics: MFMetricsCache | None,
) -> float:
    """Rank candidates deterministically using real historical CAGR, Sharpe, and Drawdown."""
    amc = (scheme.amc_name or "").lower()
    amc_bonus = 2.0 if any(p.lower() in amc for p in PREFERRED_AMCS) else 0.0
    if metrics is None:
        return amc_bonus

    c1 = float(metrics.cagr_1y) if metrics.cagr_1y is not None else None
    c3 = float(metrics.cagr_3y) if metrics.cagr_3y is not None else None
    c5 = float(metrics.cagr_5y) if metrics.cagr_5y is not None else None
    sharpe = float(metrics.sharpe_3y) if metrics.sharpe_3y is not None else 0.0
    mdd = abs(float(metrics.max_drawdown_5y)) if metrics.max_drawdown_5y is not None else 15.0
    std = float(metrics.std_dev_3y) if metrics.std_dev_3y is not None else 10.0

    # Strongly prefer funds with a real 3Y+ / 5Y+ track record over newly launched NFOs
    history_bonus = (10.0 if c3 is not None else 0.0) + (6.0 if c5 is not None else 0.0)

    if asset_class == "debt":
        ret = (c3 if c3 is not None else (c1 or 0.0))
        return history_bonus + amc_bonus + ret * 1.8 - std * 1.2 - mdd * 0.5
    if asset_class == "gold":
        ret = (c5 if c5 is not None else (c3 if c3 is not None else (c1 or 0.0)))
        return history_bonus + amc_bonus + ret * 1.0 - std * 0.2
    # Equity & Hybrid: reward strong 3Y/5Y CAGR + Sharpe ratio, penalize excessive drawdown
    ret = (
        (0.5 * c5 + 0.5 * c3)
        if (c5 is not None and c3 is not None)
        else (c3 if c3 is not None else (c1 or 0.0))
    )
    return history_bonus + amc_bonus + ret * 1.0 + sharpe * 4.5 - mdd * 0.2


async def _shortlist_schemes_for_category(
    session: DbSession,
    *,
    asset_class: str,
    sebi_category: str,
    direct_only: bool,
) -> tuple[MutualFundScheme | None, MFMetricsCache | None, list[dict[str, Any]]]:
    """Shortlist 1 primary + up to 2 alternatives ranked by real AMFI/MFAPI historical metrics."""
    sub_cat_kw, name_kw, excluded = CATEGORY_SEARCH_FILTERS.get(
        sebi_category, (sebi_category, None, ())
    )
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

    res = await session.execute(stmt.limit(120))
    raw_candidates = list(res.scalars().all())

    # Apply strict exclusion filter (e.g., no Gold+Silver FoF when user wants Gold Fund)
    candidates = [
        c
        for c in raw_candidates
        if not any(bad in c.scheme_name.lower() for bad in excluded)
    ] or raw_candidates
    if not candidates:
        return None, None, []

    # Pre-select up to 5 distinct top-AMC candidates to evaluate with live historical NAV data
    def _amc_priority(s: MutualFundScheme) -> tuple[int, str]:
        amc = s.amc_name or ""
        try:
            idx = next(i for i, pref in enumerate(PREFERRED_AMCS) if pref.lower() in amc.lower())
        except StopIteration:
            idx = len(PREFERRED_AMCS)
        return (idx, s.scheme_name)

    candidates.sort(key=_amc_priority)
    pool: list[MutualFundScheme] = []
    seen_amcs: set[str] = set()
    for c in candidates:
        amc_key = (c.amc_name or c.amfi_scheme_code).lower()
        if amc_key not in seen_amcs:
            seen_amcs.add(amc_key)
            pool.append(c)
        if len(pool) >= 5:
            break

    # Fetch/compute real historical metrics sequentially on the shared AsyncSession
    scored: list[tuple[float, MutualFundScheme, MFMetricsCache | None]] = []
    for cand in pool:
        m = await _ensure_metrics_for_scheme(session, cand)
        score = _quant_score(asset_class=asset_class, scheme=cand, metrics=m)
        scored.append((score, cand, m))

    scored.sort(key=lambda x: x[0], reverse=True)
    _, primary, primary_metrics = scored[0]
    alternatives = [
        {
            "scheme_code": alt.amfi_scheme_code,
            "scheme_name": alt.scheme_name,
            "amc_name": alt.amc_name or "",
            "latest_nav": f"{alt.latest_nav:.4f}" if alt.latest_nav else "",
            "cagr_3y": _fmt_dec(alt_m.cagr_3y) if alt_m else None,
            "cagr_5y": _fmt_dec(alt_m.cagr_5y) if alt_m else None,
        }
        for _, alt, alt_m in scored[1:3]
    ]
    return primary, primary_metrics, alternatives


def _build_data_backed_reason(
    scheme: MutualFundScheme,
    metrics: MFMetricsCache | None,
) -> str:
    """Create a transparent, data-backed explanation using real AMFI/MFAPI numbers only."""
    nav_part = (
        f"Latest AMFI NAV: ₹{scheme.latest_nav:.2f} ({scheme.latest_nav_date.isoformat()})"
        if scheme.latest_nav is not None and scheme.latest_nav_date is not None
        else "Verified Direct Growth AMFI scheme"
    )
    if metrics is None:
        return f"Shortlisted Direct Growth scheme from {scheme.amc_name or 'AMFI catalog'} ({nav_part})."

    stats: list[str] = []
    if metrics.cagr_1y is not None:
        stats.append(f"1Y CAGR {metrics.cagr_1y:.2f}%")
    if metrics.cagr_3y is not None:
        stats.append(f"3Y CAGR {metrics.cagr_3y:.2f}%")
    if metrics.cagr_5y is not None:
        stats.append(f"5Y CAGR {metrics.cagr_5y:.2f}%")
    if metrics.sharpe_3y is not None:
        stats.append(f"3Y Sharpe {metrics.sharpe_3y:.2f}")
    if metrics.max_drawdown_5y is not None:
        stats.append(f"5Y Max Drawdown {metrics.max_drawdown_5y:.2f}%")

    if not stats:
        return f"Shortlisted Direct Growth scheme from {scheme.amc_name or 'AMFI catalog'} ({nav_part})."
    return f"Ranked #1 among shortlisted Direct Growth peers on actual NAV history: {', '.join(stats)}. ({nav_part})."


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

    # Batch-fetch live scheme + cached metrics for all shortlisted candidates
    scheme_ids = [it.candidate_scheme_id for it in items if it.candidate_scheme_id is not None]
    schemes_map: dict[UUID, MutualFundScheme] = {}
    metrics_map: dict[UUID, MFMetricsCache] = {}
    if scheme_ids:
        for s in (
            await session.execute(select(MutualFundScheme).where(MutualFundScheme.id.in_(scheme_ids)))
        ).scalars().all():
            schemes_map[s.id] = s
        for m in (
            await session.execute(select(MFMetricsCache).where(MFMetricsCache.scheme_id.in_(scheme_ids)))
        ).scalars().all():
            metrics_map[m.scheme_id] = m

    raw_proj = dict(rec.projections_json or {})
    stored_feasibility = list(raw_proj.pop("goal_feasibility", []))

    # Dynamically compute live actuals from user's real goal-linked portfolio transactions
    actual_by_goal = await aggregate_goal_transactions(session, user_id=rec.user_id)
    user_goals = (
        await session.execute(select(FinancialGoal).where(FinancialGoal.user_id == rec.user_id))
    ).scalars().all()
    goals_map: dict[UUID, FinancialGoal] = {g.id: g for g in user_goals}

    # Build per-goal suggested scheme code sets so transactions split cleanly into Suggested vs Other
    suggested_codes_by_goal: dict[UUID, set[str]] = {}
    for it in items:
        if it.goal_id is not None and it.candidate_scheme_code:
            suggested_codes_by_goal.setdefault(it.goal_id, set()).add(it.candidate_scheme_code)

    matched_by_goal: dict[UUID, dict[str, GoalInvestmentEntry]] = {}
    other_inv_by_goal: dict[UUID, list[dict[str, Any]]] = {}
    for gid in set(suggested_codes_by_goal.keys()) | set(actual_by_goal.keys()):
        matched, others = split_suggested_and_other_investments(
            actual_by_goal.get(gid), suggested_codes_by_goal.get(gid, set())
        )
        matched_by_goal[gid] = dict(matched)
        other_inv_by_goal[gid] = others

    items_out: list[dict[str, Any]] = []
    for it in items:
        s = schemes_map.get(it.candidate_scheme_id) if it.candidate_scheme_id else None
        m = metrics_map.get(it.candidate_scheme_id) if it.candidate_scheme_id else None
        candidate_metrics = (
            {
                "amc_name": s.amc_name,
                "latest_nav": _fmt_dec(s.latest_nav, 4),
                "latest_nav_date": s.latest_nav_date.isoformat() if s.latest_nav_date else None,
                "cagr_1y": _fmt_dec(m.cagr_1y) if m else None,
                "cagr_3y": _fmt_dec(m.cagr_3y) if m else None,
                "cagr_5y": _fmt_dec(m.cagr_5y) if m else None,
                "sharpe_3y": _fmt_dec(m.sharpe_3y) if m else None,
                "std_dev_3y": _fmt_dec(m.std_dev_3y) if m else None,
                "max_drawdown_5y": _fmt_dec(m.max_drawdown_5y) if m else None,
            }
            if s is not None
            else None
        )

        # Pop from working copy so the same scheme's transactions are never counted twice
        matched_entry: GoalInvestmentEntry | None = None
        if it.goal_id is not None and it.candidate_scheme_code:
            matched_entry = matched_by_goal.get(it.goal_id, {}).pop(
                it.candidate_scheme_code, None
            )

        items_out.append(
            {
                "id": str(it.id),
                "goal_id": str(it.goal_id) if it.goal_id else None,
                "goal_name": it.goal_name,
                "horizon_bucket": it.horizon_bucket,
                "asset_class": it.asset_class,
                "sebi_category": it.sebi_category,
                "candidate_scheme_code": it.candidate_scheme_code,
                "candidate_scheme_name": it.candidate_scheme_name,
                "candidate_metrics": candidate_metrics,
                "allocation_pct": f"{it.allocation_pct:.2f}",
                "monthly_amount_inr": f"{it.monthly_amount_inr:.2f}",
                "actual_invested_inr": (
                    f"{matched_entry.invested_amount_inr:.2f}"
                    if matched_entry is not None
                    else "0.00"
                ),
                "actual_current_value_inr": (
                    f"{matched_entry.current_value_inr:.2f}"
                    if matched_entry is not None and matched_entry.current_value_inr is not None
                    else None
                ),
                "actual_txn_count": matched_entry.transaction_count if matched_entry else 0,
                "rationale": it.rationale_json,
                "risks": it.risks_json,
                "alternatives": it.alternatives_json,
            }
        )

    # Overlay live actuals + Other Investments onto every goal feasibility card
    live_feasibility: list[dict[str, Any]] = []
    for gf in stored_feasibility:
        raw_gid = gf.get("goal_id")
        if raw_gid:
            try:
                gid = UUID(str(raw_gid))
            except ValueError:
                gid = None
            if gid is not None:
                goal_obj = goals_map.get(gid)
                live_feasibility.append(
                    overlay_live_actuals_on_feasibility(
                        feasibility=gf,
                        actual=actual_by_goal.get(gid),
                        other_investments=other_inv_by_goal.get(gid, []),
                        current_saved_inr=(
                            goal_obj.current_saved_inr if goal_obj else Decimal("0.00")
                        ),
                    )
                )
                continue
        entry_copy = dict(gf)
        entry_copy.setdefault("other_investments", [])
        live_feasibility.append(entry_copy)

    return {
        "id": str(rec.id),
        "is_hypothetical": True,
        "version_number": rec.version_number,
        "is_active_plan": rec.is_active_plan,
        "readiness_status": rec.readiness_status,
        "risk_category_used": rec.risk_category_used,
        "monthly_investable_inr": f"{rec.monthly_investable_inr:.2f}",
        "target_asset_allocation": rec.target_asset_allocation,
        "projections": raw_proj,
        "goal_feasibility": live_feasibility,
        "guidance_notes": rec.guidance_notes,
        "items": items_out,
        "created_at": rec.created_at.isoformat(),
        "disclaimer": (
            "Hypothetical Educational Model Portfolio — NOT SEBI-registered investment advice. "
            "This plan is strictly separate from your actual holdings and never executes trades. "
            "Past AMFI NAV performance does not guarantee future returns."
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

    actual_by_goal = await aggregate_goal_transactions(session, user_id=user.id)

    goal_inputs = [
        GoalInput(
            id=g.id,
            name=g.name,
            horizon_bucket=g.horizon_bucket,
            priority=g.priority,
            monthly_capacity_inr=g.monthly_contribution_capacity_inr,
            target_amount_today_inr=g.target_amount_today_inr,
            inflation_rate_pct=g.inflation_rate_pct,
            target_date=g.target_date,
            current_saved_inr=g.current_saved_inr,
            current_monthly_sip_inr=(
                actual_by_goal[g.id].total_invested_inr if g.id in actual_by_goal else Decimal("0.00")
            ),
        )
        for g in goals_rows
    ]

    draft = build_personalized_portfolio_plan(
        readiness=readiness,
        risk_category=risk_category,
        tax_slab_pct=profile.tax_slab_pct,
        goals=goal_inputs,
        emergency_fund_current_inr=profile.emergency_fund_inr,
        monthly_essential_expenses_inr=profile.monthly_expenses_inr + total_emi,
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
        primary, primary_metrics, alternatives = await _shortlist_schemes_for_category(
            session,
            asset_class=line.asset_class,
            sebi_category=line.sebi_category,
            direct_only=direct_only,
        )
        enriched_rationale = list(line.rationale)
        if primary is not None:
            enriched_rationale.insert(0, _build_data_backed_reason(primary, primary_metrics))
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
                rationale_json=enriched_rationale,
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
