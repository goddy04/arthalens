"""Personalized Portfolio Builder routes (strictly hypothetical model proposals)."""

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession, write_audit_log
from app.modules.goals.models import FinancialGoal
from app.modules.market_data.mfapi import ensure_scheme_nav_history
from app.modules.market_data.models import (
    DataSource,
    MFMetricsCache,
    MFPortfolioHolding,
    MutualFundScheme,
)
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
from app.modules.planner.overlap_analyzer import (
    FundHoldingsInput,
    RawHoldingInput,
    analyze_portfolio_diversification,
)
from app.modules.planner.portfolio_selector import (
    CandidateFundOption,
    SlotCandidatePool,
    filter_eligible_candidates,
    select_optimal_portfolio_combination,
)
from app.modules.planner.scoring import (
    FundEvaluationInput,
    FundEvaluationResult,
    UserSuitabilityContext,
    evaluate_and_rank_category_peers,
    resolve_category_model_id,
)
from app.modules.portfolio.models import PortfolioHolding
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
from app.modules.stock_intelligence.models import Stock

router = APIRouter(prefix="/planner", tags=["planner"])

# Category matching: (sub_cat_kw, name_kw, excluded_name_substrings)
# NOTE: Candidate selection is strictly AMC-agnostic — zero large-AMC preference list!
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


# Category benchmark proxies (official Direct Growth index/category funds cached in MFNavHistory)
CATEGORY_BENCHMARK_PROXIES: dict[str, tuple[str, str]] = {
    "Index Fund - Nifty 50": ("Nifty 50 Index Proxy (UTI Nifty 50 Direct)", "UTI Nifty 50 Index"),
    "Flexi Cap Fund": ("Nifty 50 / Large-Cap Equity Benchmark Proxy", "UTI Nifty 50 Index"),
    "Mid Cap Fund": ("Nifty Midcap 150 Index Proxy", "Motilal Oswal Nifty Midcap 150 Index"),
    "Small Cap Fund": ("Nifty Smallcap 250 Index Proxy", "Motilal Oswal Nifty Smallcap 250 Index"),
    "Balanced Advantage Fund": ("Nifty 50 Equity Proxy", "UTI Nifty 50 Index"),
    "Gold Fund": ("Domestic Gold Benchmark Proxy", "SBI Gold"),
    "Liquid Fund": ("Liquid Benchmark Proxy", "HDFC Liquid Fund"),
    "Short Duration Fund": ("Short Duration Debt Proxy", "HDFC Short Term Debt"),
    "Arbitrage Fund": ("Arbitrage Category Proxy", "Kotak Equity Arbitrage"),
}


async def _resolve_category_benchmark_series(
    session: DbSession,
    sebi_category: str,
) -> tuple[list[tuple[date, Decimal]] | None, str | None]:
    """Fetch cached historical NAV series of an appropriate category benchmark proxy."""
    spec = CATEGORY_BENCHMARK_PROXIES.get(sebi_category)
    if not spec:
        return None, None
    label, name_kw = spec
    bench_scheme = (
        await session.execute(
            select(MutualFundScheme)
            .where(
                MutualFundScheme.is_active.is_(True),
                MutualFundScheme.plan_type == "direct",
                MutualFundScheme.option_type == "growth",
                MutualFundScheme.scheme_name.ilike(f"%{name_kw}%"),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if bench_scheme is None:
        return None, None
    try:
        series = await asyncio.wait_for(ensure_scheme_nav_history(session, bench_scheme), timeout=6.0)
        return (series if len(series) >= 60 else None), label
    except Exception:
        return None, None


async def _ensure_metrics_for_scheme(
    session: DbSession,
    scheme: MutualFundScheme,
    *,
    benchmark_series: list[tuple[date, Decimal]] | None = None,
    benchmark_name: str = "Category Benchmark",
) -> MFMetricsCache | None:
    """Return cached quantitative + rolling metrics or compute/cache live AMFI/MFAPI history safely."""
    cached = (
        await session.execute(select(MFMetricsCache).where(MFMetricsCache.scheme_id == scheme.id))
    ).scalar_one_or_none()
    has_rolling = cached is not None and cached.rolling_metrics_json is not None
    if (
        cached is not None
        and has_rolling
        and scheme.latest_nav_date is not None
        and (scheme.latest_nav_date - cached.as_of_date).days <= 14
    ):
        return cached

    try:
        series = await asyncio.wait_for(ensure_scheme_nav_history(session, scheme), timeout=8.0)
        computed = compute_all_mf_metrics(
            series,
            benchmark_series=benchmark_series,
            benchmark_name=benchmark_name,
        )
    except Exception:
        return cached

    if computed is None:
        return cached

    rolling_json = computed.to_rolling_json(data_source="AMFI / MFapi Validated NAV History")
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
        rolling_metrics_json=rolling_json,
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
            "rolling_metrics_json": stmt.excluded.rolling_metrics_json,
            "computed_at": stmt.excluded.computed_at,
        },
    )
    await session.execute(stmt)
    await session.flush()
    return (
        await session.execute(select(MFMetricsCache).where(MFMetricsCache.scheme_id == scheme.id))
    ).scalar_one_or_none()


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


async def _derive_credit_quality_score(
    session: DbSession, scheme: MutualFundScheme
) -> float | None:
    """Derive 0..100 credit quality score from scheme debt metadata or imported AMC holdings."""
    if scheme.debt_metrics_json and scheme.debt_metrics_json.get("credit_quality_score") is not None:
        return _to_float(scheme.debt_metrics_json.get("credit_quality_score"))
    latest_m = (
        await session.execute(
            select(func.max(MFPortfolioHolding.disclosure_month)).where(
                MFPortfolioHolding.scheme_id == scheme.id
            )
        )
    ).scalar_one()
    if latest_m is None:
        return None
    rows = (
        await session.execute(
            select(MFPortfolioHolding).where(
                MFPortfolioHolding.scheme_id == scheme.id,
                MFPortfolioHolding.disclosure_month == latest_m,
                MFPortfolioHolding.credit_rating.is_not(None),
            )
        )
    ).scalars().all()
    if not rows:
        return None
    total_w = sum(float(r.weight_pct) for r in rows)
    if total_w <= 0:
        return None
    high_grade = sum(
        float(r.weight_pct)
        for r in rows
        if any(tag in (r.credit_rating or "").upper() for tag in ("SOV", "AAA", "A1+", "TREPS", "CASH"))
    )
    return round(min(100.0, (high_grade / total_w) * 100.0), 2)


async def _load_stock_enrichment(session: DbSession) -> dict[str, dict[str, str | None]]:
    """Load local Stock master table (ISIN -> sector, market_cap_bucket) for holdings enrichment."""
    rows = (
        await session.execute(
            select(Stock.isin, Stock.sector, Stock.market_cap_bucket).where(Stock.isin.is_not(None))
        )
    ).all()
    return {
        str(isin).strip().upper(): {
            "sector": sector,
            "market_cap_bucket": cap_bucket,
        }
        for isin, sector, cap_bucket in rows
        if isin
    }


async def _load_latest_holdings_for_schemes(
    session: DbSession,
    scheme_ids: list[UUID],
) -> dict[UUID, tuple[list[RawHoldingInput], date | None, str | None, str | None]]:
    """Batch-load each scheme's latest disclosed monthly portfolio holdings & provenance."""
    if not scheme_ids:
        return {}

    latest_months_rows = (
        await session.execute(
            select(
                MFPortfolioHolding.scheme_id,
                func.max(MFPortfolioHolding.disclosure_month),
            )
            .where(MFPortfolioHolding.scheme_id.in_(scheme_ids))
            .group_by(MFPortfolioHolding.scheme_id)
        )
    ).all()
    latest_by_scheme: dict[UUID, date] = {
        sid: dm for sid, dm in latest_months_rows if dm is not None
    }
    if not latest_by_scheme:
        return {}

    rows = (
        await session.execute(
            select(MFPortfolioHolding, DataSource.name)
            .outerjoin(DataSource, MFPortfolioHolding.source_id == DataSource.id)
            .where(MFPortfolioHolding.scheme_id.in_(list(latest_by_scheme.keys())))
            .order_by(MFPortfolioHolding.weight_pct.desc())
        )
    ).all()

    grouped: dict[UUID, list[RawHoldingInput]] = {}
    meta_by_scheme: dict[UUID, tuple[str | None, str | None]] = {}
    for h, src_name in rows:
        if h.disclosure_month != latest_by_scheme.get(h.scheme_id):
            continue
        grouped.setdefault(h.scheme_id, []).append(
            RawHoldingInput(
                instrument_name=h.instrument_name,
                weight_pct=h.weight_pct,
                instrument_isin=h.instrument_isin,
                asset_class=h.asset_class,
                sector=h.sector,
                market_cap_bucket=h.market_cap_bucket,
                credit_rating=h.credit_rating,
            )
        )
        if h.scheme_id not in meta_by_scheme:
            meta_by_scheme[h.scheme_id] = (
                src_name or "SEBI AMC Monthly Portfolio Disclosure",
                h.fetched_at.isoformat() if h.fetched_at else None,
            )

    out: dict[UUID, tuple[list[RawHoldingInput], date | None, str | None, str | None]] = {}
    for sid, dm in latest_by_scheme.items():
        src_name, updated = meta_by_scheme.get(sid, (None, None))
        out[sid] = (grouped.get(sid, []), dm, src_name, updated)
    return out


async def _evaluate_and_shortlist_category_candidates(
    session: DbSession,
    *,
    asset_class: str,
    sebi_category: str,
    direct_only: bool,
    suitability: UserSuitabilityContext | None = None,
) -> tuple[
    list[CandidateFundOption],
    list[Any],
    dict[str, MutualFundScheme],
    dict[str, MFMetricsCache | None],
]:
    """Steps 1–3: AMC-agnostic candidate evaluation, objective eligibility filtering, and shortlisting."""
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

    candidates = [
        c for c in raw_candidates if not any(bad in c.scheme_name.lower() for bad in excluded)
    ] or raw_candidates
    if not candidates:
        return [], [], {}, {}

    # AMC-agnostic prioritization: favor schemes with real cached holdings/metrics across ALL AMCs
    # (large AND small), then deterministic alphabetical ordering — zero large-AMC brand bias!
    cand_ids = [c.id for c in candidates]
    schemes_with_holdings = {
        r[0]
        for r in (
            await session.execute(
                select(MFPortfolioHolding.scheme_id)
                .where(MFPortfolioHolding.scheme_id.in_(cand_ids))
                .distinct()
            )
        ).all()
    }
    schemes_with_metrics = {
        r[0]
        for r in (
            await session.execute(
                select(MFMetricsCache.scheme_id).where(MFMetricsCache.scheme_id.in_(cand_ids))
            )
        ).all()
    }

    candidates.sort(
        key=lambda s: (
            0 if s.id in schemes_with_holdings else 1,
            0 if s.id in schemes_with_metrics else 1,
            s.scheme_name.lower(),
            s.amfi_scheme_code,
        )
    )
    pool = candidates[:8]

    bench_series, bench_name = await _resolve_category_benchmark_series(session, sebi_category)
    model_id = resolve_category_model_id(asset_class, sebi_category)
    holdings_by_sid = await _load_latest_holdings_for_schemes(session, [c.id for c in pool])

    eval_inputs: list[FundEvaluationInput] = []
    scheme_by_code: dict[str, MutualFundScheme] = {}
    metrics_by_code: dict[str, MFMetricsCache | None] = {}
    raw_metric_maps: dict[str, dict[str, float | None]] = {}

    for cand in pool:
        m = await _ensure_metrics_for_scheme(
            session,
            cand,
            benchmark_series=bench_series,
            benchmark_name=bench_name or "Category Benchmark",
        )
        scheme_by_code[cand.amfi_scheme_code] = cand
        metrics_by_code[cand.amfi_scheme_code] = m

        rj = (m.rolling_metrics_json or {}) if m else {}
        r1 = rj.get("rolling_1y") or {}
        r3 = rj.get("rolling_3y") or {}
        r5 = rj.get("rolling_5y") or {}
        debt_meta = cand.debt_metrics_json or {}
        credit_score = (
            await _derive_credit_quality_score(session, cand) if model_id == "debt_fund" else None
        )

        # Derive top-10 concentration directly from latest holdings when available
        h_tuple = holdings_by_sid.get(cand.id)
        top10_conc = _to_float(m.top10_concentration_pct) if m else None
        if top10_conc is None and h_tuple and h_tuple[0]:
            sorted_h = sorted(
                (float(h.weight_pct) for h in h_tuple[0] if h.weight_pct is not None),
                reverse=True,
            )
            if sorted_h:
                top10_conc = round(sum(sorted_h[:10]), 2)

        metric_map: dict[str, float | None] = {
            "cagr_1y": _to_float(m.cagr_1y) if m else None,
            "cagr_3y": _to_float(m.cagr_3y) if m else None,
            "cagr_5y": _to_float(m.cagr_5y) if m else None,
            "sharpe_3y": _to_float(m.sharpe_3y) if m else None,
            "sortino_3y": _to_float(m.sortino_3y) if m else None,
            "std_dev_3y": _to_float(m.std_dev_3y) if m else None,
            "max_drawdown_5y": _to_float(m.max_drawdown_5y) if m else None,
            "expense_ratio_pct": _to_float(cand.expense_ratio_pct),
            "aum_crores": _to_float(cand.aum_crores),
            "top10_concentration_pct": top10_conc,
            "rolling_1y_median": _to_float(r1.get("median_pct")),
            "rolling_1y_positive_pct": _to_float(r1.get("positive_pct")),
            "rolling_3y_median": _to_float(r3.get("median_pct"))
            or (_to_float(m.rolling_3y_median) if m else None),
            "rolling_3y_worst": _to_float(r3.get("worst_pct"))
            or (_to_float(m.rolling_3y_min) if m else None),
            "rolling_3y_std_dev": _to_float(r3.get("std_dev_pct")),
            "rolling_3y_benchmark_beat_pct": _to_float(r3.get("benchmark_beat_pct")),
            "rolling_5y_median": _to_float(r5.get("median_pct")),
            "tracking_error_3y": _to_float(rj.get("tracking_error_3y")),
            "tracking_difference_3y": _to_float(rj.get("tracking_difference_3y")),
            "abs_tracking_difference_3y": _to_float(rj.get("abs_tracking_difference_3y")),
            "benchmark_alpha_3y": _to_float(rj.get("benchmark_alpha_3y")),
            "credit_quality_score": credit_score,
            "modified_duration_yrs": _to_float(debt_meta.get("modified_duration_yrs")),
            "ytm_pct": _to_float(debt_meta.get("ytm_pct")),
        }
        raw_metric_maps[cand.amfi_scheme_code] = metric_map

        eval_inputs.append(
            FundEvaluationInput(
                scheme_code=cand.amfi_scheme_code,
                scheme_name=cand.scheme_name,
                amc_name=cand.amc_name,
                asset_class=asset_class,
                sebi_category=sebi_category,
                history_years=_to_float(rj.get("history_years")) or 0.0,
                history_start_date=rj.get("history_start_date"),
                as_of_date=(
                    m.as_of_date.isoformat()
                    if m
                    else (cand.latest_nav_date.isoformat() if cand.latest_nav_date else None)
                ),
                data_source=rj.get("data_source") or "AMFI Official Daily NAV",
                benchmark_name=rj.get("benchmark_name") or bench_name,
                metrics=metric_map,
                rolling_summary={
                    "rolling_1y": r1 or None,
                    "rolling_3y": r3 or None,
                    "rolling_5y": r5 or None,
                    "tracking_error_3y": rj.get("tracking_error_3y"),
                    "tracking_difference_3y": rj.get("tracking_difference_3y"),
                    "benchmark_alpha_3y": rj.get("benchmark_alpha_3y"),
                },
            )
        )

    ranked = evaluate_and_rank_category_peers(
        eval_inputs, model_id=model_id, suitability=suitability
    )

    options: list[CandidateFundOption] = []
    for ev in ranked:
        cand = scheme_by_code[ev.scheme_code]
        mm = raw_metric_maps[ev.scheme_code]
        h_rows, d_month, h_source, h_updated = holdings_by_sid.get(cand.id, ([], None, None, None))
        options.append(
            CandidateFundOption(
                scheme_code=ev.scheme_code,
                scheme_name=ev.scheme_name,
                amc_name=ev.amc_name,
                asset_class=asset_class,
                sebi_category=sebi_category,
                evaluation=ev,
                expense_ratio_pct=mm.get("expense_ratio_pct"),
                tracking_error_3y=mm.get("tracking_error_3y"),
                tracking_difference_3y=mm.get("tracking_difference_3y"),
                benchmark_alpha_3y=mm.get("benchmark_alpha_3y"),
                sharpe_3y=mm.get("sharpe_3y"),
                rolling_3y_benchmark_beat_pct=mm.get("rolling_3y_benchmark_beat_pct"),
                holdings=h_rows,
                disclosure_month=d_month,
                data_source=h_source,
                last_updated=h_updated,
            )
        )

    filter_res = filter_eligible_candidates(options, allow_fallback_if_all_rejected=True)
    return filter_res.eligible, filter_res.rejected, scheme_by_code, metrics_by_code


def _build_data_backed_reason(
    scheme: MutualFundScheme,
    metrics: MFMetricsCache | None,
    evaluation: FundEvaluationResult | None = None,
) -> str:
    """Create a transparent, data-backed explanation using real category-specific scores & rolling stats."""
    nav_part = (
        f"AMFI NAV: ₹{scheme.latest_nav:.2f} ({scheme.latest_nav_date.isoformat()})"
        if scheme.latest_nav is not None and scheme.latest_nav_date is not None
        else "Verified Direct Growth AMFI scheme"
    )
    if evaluation is not None:
        r3 = evaluation.rolling_summary.get("rolling_3y") or {}
        highlights: list[str] = [
            f"Score {evaluation.overall_score:.1f}/100 (Rank #{evaluation.category_rank}/{evaluation.peer_count} via {evaluation.category_model_label})"
        ]
        if r3.get("median_pct"):
            highlights.append(f"3Y Rolling Median {r3['median_pct']}% (Worst {r3.get('worst_pct')}%)")
        if r3.get("benchmark_beat_pct"):
            highlights.append(f"Beat Benchmark {r3['benchmark_beat_pct']}% of 3Y windows")
        if metrics and metrics.sortino_3y is not None:
            highlights.append(f"3Y Sortino {metrics.sortino_3y:.2f}")
        if metrics and metrics.max_drawdown_5y is not None:
            highlights.append(f"5Y Max Drawdown {metrics.max_drawdown_5y:.2f}%")
        return f"{' · '.join(highlights)}. ({nav_part})."

    if metrics is None:
        return f"Shortlisted Direct Growth scheme from {scheme.amc_name or 'AMFI catalog'} ({nav_part})."
    return f"Shortlisted Direct Growth scheme from {scheme.amc_name or 'AMFI catalog'} ({nav_part})."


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
                "expense_ratio_pct": _fmt_dec(s.expense_ratio_pct),
                "aum_crores": _fmt_dec(s.aum_crores),
                "cagr_1y": _fmt_dec(m.cagr_1y) if m else None,
                "cagr_3y": _fmt_dec(m.cagr_3y) if m else None,
                "cagr_5y": _fmt_dec(m.cagr_5y) if m else None,
                "sharpe_3y": _fmt_dec(m.sharpe_3y) if m else None,
                "sortino_3y": _fmt_dec(m.sortino_3y) if m else None,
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
                "actual_valuation_status": (
                    matched_entry.valuation_status if matched_entry is not None else "current"
                ),
                "active_sip_monthly_inr": (
                    f"{matched_entry.active_sip_monthly_inr:.2f}"
                    if matched_entry is not None
                    else "0.00"
                ),
                "actual_txn_count": matched_entry.transaction_count if matched_entry else 0,
                "rationale": it.rationale_json,
                "risks": it.risks_json,
                "alternatives": it.alternatives_json,
                "evaluation": it.evaluation_json,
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
                        expected_return_override_pct=(
                            goal_obj.expected_return_pct if goal_obj else None
                        ),
                        target_amount_today_inr=(
                            goal_obj.target_amount_today_inr if goal_obj else None
                        ),
                        inflation_rate_pct=(
                            goal_obj.inflation_rate_pct if goal_obj else Decimal("6.00")
                        ),
                        target_date_obj=goal_obj.target_date if goal_obj else None,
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
        "portfolio_diversification": rec.diversification_json,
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
            current_saved_inr=(
                g.current_saved_inr
                + (actual_by_goal[g.id].current_corpus_inr if g.id in actual_by_goal else Decimal("0.00"))
            ),
            current_monthly_sip_inr=(
                actual_by_goal[g.id].monthly_contribution_inr
                if g.id in actual_by_goal
                else Decimal("0.00")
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

    # Gather existing portfolio scheme codes & stock enrichment for portfolio-level selection
    existing_holding_rows = (
        await session.execute(
            select(MutualFundScheme.amfi_scheme_code)
            .join(PortfolioHolding, PortfolioHolding.scheme_id == MutualFundScheme.id)
            .where(
                PortfolioHolding.user_id == user.id,
                PortfolioHolding.invested_amount_inr > Decimal("0"),
            )
        )
    ).all()
    existing_codes = frozenset(r[0] for r in existing_holding_rows if r[0])
    stock_enrichment = await _load_stock_enrichment(session)

    # Steps 1–3: Evaluate & shortlist eligible candidates per category (cached across goals)
    category_cache: dict[
        tuple[str, str, str],
        tuple[
            list[CandidateFundOption],
            list[Any],
            dict[str, MutualFundScheme],
            dict[str, MFMetricsCache | None],
        ],
    ] = {}
    all_schemes_by_code: dict[str, MutualFundScheme] = {}
    all_metrics_by_code: dict[str, MFMetricsCache | None] = {}
    slot_pools: list[SlotCandidatePool] = []

    for idx, line in enumerate(draft.items):
        slot_id = f"slot-{idx}"
        cat_key = (line.asset_class, line.sebi_category, line.horizon_bucket)
        if cat_key not in category_cache:
            suit = UserSuitabilityContext(
                horizon_bucket=line.horizon_bucket,
                risk_category=risk_category,
                existing_scheme_codes=existing_codes,
            )
            category_cache[cat_key] = await _evaluate_and_shortlist_category_candidates(
                session,
                asset_class=line.asset_class,
                sebi_category=line.sebi_category,
                direct_only=direct_only,
                suitability=suit,
            )
        eligible_opts, rejected_opts, s_map, m_map = category_cache[cat_key]
        all_schemes_by_code.update(s_map)
        all_metrics_by_code.update(m_map)
        slot_pools.append(
            SlotCandidatePool(
                slot_id=slot_id,
                goal_id=str(line.goal_id) if line.goal_id else None,
                goal_name=line.goal_name,
                asset_class=line.asset_class,
                sebi_category=line.sebi_category,
                allocation_weight_pct=line.monthly_amount_inr,
                candidates=eligible_opts,
                rejected_candidates=rejected_opts,
            )
        )

    # Steps 4–6: Joint portfolio-level combination selection (overlap, concentration, cost/tracking, secondary AMC)
    combo_res = select_optimal_portfolio_combination(
        slot_pools,
        stock_enrichment_by_isin=stock_enrichment,
    )

    # Also compute per-goal diversification breakdown so Goal Tabs show exact goal-specific overlap!
    goal_holdings_map: dict[str, list[FundHoldingsInput]] = {}
    for idx, line in enumerate(draft.items):
        slot_id = f"slot-{idx}"
        chosen = combo_res.selected_by_slot.get(slot_id)
        alts = combo_res.alternatives_by_slot.get(slot_id, [])
        primary = all_schemes_by_code.get(chosen.scheme_code) if chosen else None
        primary_metrics = all_metrics_by_code.get(chosen.scheme_code) if chosen else None

        if chosen is not None:
            goal_holdings_map.setdefault(line.goal_name, []).append(
                FundHoldingsInput(
                    scheme_code=chosen.scheme_code,
                    scheme_name=chosen.scheme_name,
                    amc_name=chosen.amc_name,
                    asset_class=chosen.asset_class,
                    sebi_category=chosen.sebi_category,
                    portfolio_weight_pct=line.monthly_amount_inr,
                    holdings=chosen.holdings,
                    disclosure_month=chosen.disclosure_month,
                    data_source=chosen.data_source,
                    last_updated=chosen.last_updated,
                    history_years=float(chosen.evaluation.history_years),
                )
            )

        enriched_rationale = list(line.rationale)
        fit_notes = combo_res.selection_reasons_by_slot.get(slot_id, [])
        for fn in reversed(fit_notes):
            enriched_rationale.insert(0, fn)
        if primary is not None and chosen is not None:
            enriched_rationale.insert(
                0, _build_data_backed_reason(primary, primary_metrics, chosen.evaluation)
            )

        alternatives_json = [
            {
                "scheme_code": alt.scheme_code,
                "scheme_name": alt.scheme_name,
                "amc_name": alt.amc_name or "",
                "latest_nav": (
                    f"{all_schemes_by_code[alt.scheme_code].latest_nav:.4f}"
                    if alt.scheme_code in all_schemes_by_code
                    and all_schemes_by_code[alt.scheme_code].latest_nav
                    else ""
                ),
                "cagr_3y": (
                    _fmt_dec(all_metrics_by_code[alt.scheme_code].cagr_3y)  # type: ignore[union-attr]
                    if all_metrics_by_code.get(alt.scheme_code)
                    else None
                ),
                "cagr_5y": (
                    _fmt_dec(all_metrics_by_code[alt.scheme_code].cagr_5y)  # type: ignore[union-attr]
                    if all_metrics_by_code.get(alt.scheme_code)
                    else None
                ),
                "overall_score": f"{alt.evaluation.overall_score:.1f}",
                "category_rank": alt.evaluation.category_rank,
                "rolling_3y_median": (
                    (alt.evaluation.rolling_summary.get("rolling_3y") or {}).get("median_pct")
                ),
            }
            for alt in alts
        ]

        eval_payload = chosen.evaluation.to_dict() if chosen else None
        if eval_payload is not None and fit_notes:
            eval_payload["portfolio_fit_notes"] = fit_notes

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
                alternatives_json=alternatives_json,
                evaluation_json=eval_payload,
            )
        )

    div_payload = dict(combo_res.diversification_analysis)
    div_payload["by_goal"] = {
        g_name: analyze_portfolio_diversification(
            g_funds, stock_enrichment_by_isin=stock_enrichment
        )
        for g_name, g_funds in goal_holdings_map.items()
    }
    new_rec.diversification_json = div_payload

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
