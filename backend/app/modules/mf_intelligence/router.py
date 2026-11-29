"""Mutual Fund Explorer, Detail, NAV History, Holdings Upload, and Comparison routes."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, distinct, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession
from app.modules.market_data.amc_parser import parse_amc_holdings_file
from app.modules.market_data.amfi import classify_nav_freshness, sync_amfi_nav_master
from app.modules.market_data.mfapi import ensure_scheme_nav_history
from app.modules.market_data.models import (
    IngestionRun,
    MFMetricsCache,
    MFPortfolioHolding,
    MutualFundScheme,
    TaxRuleConfig,
)
from app.modules.market_data.seed import ensure_reference_data
from app.modules.mf_intelligence.analytics import (
    HoldingWeight,
    compute_all_mf_metrics,
    compute_portfolio_overlap,
)

router = APIRouter(prefix="/mutual-funds", tags=["mutual-funds"])


def _envelope(data: Any, *, provenance: dict[str, Any] | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {"timestamp": datetime.now(UTC).isoformat()}
    if provenance:
        meta["data_provenance"] = provenance
    return {"data": data, "meta": meta}


def _fmt_dec(val: Decimal | None, places: int = 2) -> str | None:
    if val is None:
        return None
    return f"{val:.{places}f}"


def _serialize_scheme_summary(s: MutualFundScheme) -> dict[str, Any]:
    return {
        "amfi_scheme_code": s.amfi_scheme_code,
        "scheme_name": s.scheme_name,
        "amc_name": s.amc_name,
        "sebi_category": s.sebi_category,
        "sebi_sub_category": s.sebi_sub_category,
        "plan_type": s.plan_type,
        "option_type": s.option_type,
        "latest_nav": _fmt_dec(s.latest_nav, 4),
        "latest_nav_date": s.latest_nav_date.isoformat() if s.latest_nav_date else None,
        "freshness": classify_nav_freshness(s.latest_nav_date),
        "expense_ratio_pct": _fmt_dec(s.expense_ratio_pct, 2),
        "tax_category": s.tax_category,
        "isin_growth": s.isin_growth,
    }


async def _get_or_compute_metrics(
    session: DbSession,
    scheme: MutualFundScheme,
    *,
    fetch_history: bool = True,
) -> MFMetricsCache | None:
    res = await session.execute(
        select(MFMetricsCache).where(MFMetricsCache.scheme_id == scheme.id)
    )
    cached = res.scalar_one_or_none()
    if (
        cached is not None
        and scheme.latest_nav_date is not None
        and (scheme.latest_nav_date - cached.as_of_date).days <= 7
    ):
        return cached

    if not fetch_history:
        return cached

    series = await ensure_scheme_nav_history(session, scheme)
    computed = compute_all_mf_metrics(series)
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
    await session.commit()

    refreshed = await session.execute(
        select(MFMetricsCache).where(MFMetricsCache.scheme_id == scheme.id)
    )
    return refreshed.scalar_one_or_none()


@router.post("/sync-amfi", dependencies=[CsrfProtected])
async def trigger_amfi_sync(_user: CurrentUser, session: DbSession) -> dict[str, Any]:
    """Fetch official AMFI NAVAll.txt and upsert all Indian mutual fund schemes."""
    result = await sync_amfi_nav_master(session)
    return _envelope(
        result,
        provenance={
            "source": "AMFI India Official Daily NAV (NAVAll.txt)",
            "reliability": "official_primary",
            "license_scope": "personal_non_commercial",
        },
    )


@router.get("/filters")
async def get_mf_filters(_user: CurrentUser, session: DbSession) -> dict[str, Any]:
    total = (await session.execute(select(func.count(MutualFundScheme.id)))).scalar_one()
    cat_res = await session.execute(
        select(distinct(MutualFundScheme.sebi_sub_category))
        .where(MutualFundScheme.sebi_sub_category.is_not(None))
        .order_by(MutualFundScheme.sebi_sub_category.asc())
    )
    amc_res = await session.execute(
        select(distinct(MutualFundScheme.amc_name))
        .where(MutualFundScheme.amc_name.is_not(None))
        .order_by(MutualFundScheme.amc_name.asc())
    )
    last_run_res = await session.execute(
        select(IngestionRun)
        .where(IngestionRun.pipeline_name == "amfi_daily_nav")
        .order_by(IngestionRun.started_at.desc())
        .limit(1)
    )
    last_run = last_run_res.scalar_one_or_none()
    return _envelope(
        {
            "total_schemes": total,
            "categories": [r[0] for r in cat_res.all() if r[0]],
            "amcs": [r[0] for r in amc_res.all() if r[0]],
            "last_sync": (
                {
                    "status": last_run.status,
                    "records_processed": last_run.records_processed,
                    "completed_at": last_run.completed_at.isoformat()
                    if last_run.completed_at
                    else None,
                }
                if last_run
                else None
            ),
        }
    )


@router.get("")
async def list_mutual_funds(
    _user: CurrentUser,
    session: DbSession,
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=120),
    amc: str | None = Query(default=None, max_length=160),
    plan: str | None = Query(default="direct"),
    option: str | None = Query(default="growth"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
) -> dict[str, Any]:
    stmt = select(MutualFundScheme).where(MutualFundScheme.is_active.is_(True))
    count_stmt = select(func.count(MutualFundScheme.id)).where(MutualFundScheme.is_active.is_(True))

    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            MutualFundScheme.scheme_name.ilike(pattern)
            | MutualFundScheme.amfi_scheme_code.ilike(pattern)
        )
        count_stmt = count_stmt.where(
            MutualFundScheme.scheme_name.ilike(pattern)
            | MutualFundScheme.amfi_scheme_code.ilike(pattern)
        )
    if category:
        stmt = stmt.where(MutualFundScheme.sebi_sub_category == category)
        count_stmt = count_stmt.where(MutualFundScheme.sebi_sub_category == category)
    if amc:
        stmt = stmt.where(MutualFundScheme.amc_name == amc)
        count_stmt = count_stmt.where(MutualFundScheme.amc_name == amc)
    if plan and plan != "all":
        stmt = stmt.where(MutualFundScheme.plan_type == plan)
        count_stmt = count_stmt.where(MutualFundScheme.plan_type == plan)
    if option and option != "all":
        stmt = stmt.where(MutualFundScheme.option_type == option)
        count_stmt = count_stmt.where(MutualFundScheme.option_type == option)

    total = (await session.execute(count_stmt)).scalar_one()
    res = await session.execute(
        stmt.order_by(MutualFundScheme.scheme_name.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = [_serialize_scheme_summary(s) for s in res.scalars().all()]
    return _envelope(
        {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
        },
        provenance={
            "source": "AMFI India Official Daily NAV (NAVAll.txt)",
            "reliability": "official_primary",
        },
    )


@router.get("/{scheme_code}")
async def get_mutual_fund_detail(
    scheme_code: str,
    _user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    res = await session.execute(
        select(MutualFundScheme).where(MutualFundScheme.amfi_scheme_code == scheme_code)
    )
    scheme = res.scalar_one_or_none()
    if scheme is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mutual fund scheme not found.")

    await ensure_reference_data(session)
    metrics = await _get_or_compute_metrics(session, scheme, fetch_history=True)

    tax_res = await session.execute(
        select(TaxRuleConfig)
        .where(TaxRuleConfig.tax_category == scheme.tax_category)
        .order_by(TaxRuleConfig.effective_from.desc())
        .limit(1)
    )
    tax_rule = tax_res.scalar_one_or_none()

    return _envelope(
        {
            "scheme": {
                **_serialize_scheme_summary(scheme),
                "aum_crores": _fmt_dec(scheme.aum_crores, 2),
                "fund_managers": scheme.fund_managers,
                "launch_date": scheme.launch_date.isoformat() if scheme.launch_date else None,
                "riskometer": scheme.riskometer,
                "exit_load_text": scheme.exit_load_text,
            },
            "metrics": (
                {
                    "as_of_date": metrics.as_of_date.isoformat(),
                    "cagr_1y": _fmt_dec(metrics.cagr_1y),
                    "cagr_3y": _fmt_dec(metrics.cagr_3y),
                    "cagr_5y": _fmt_dec(metrics.cagr_5y),
                    "cagr_10y": _fmt_dec(metrics.cagr_10y),
                    "rolling_3y_min": _fmt_dec(metrics.rolling_3y_min),
                    "rolling_3y_median": _fmt_dec(metrics.rolling_3y_median),
                    "rolling_3y_max": _fmt_dec(metrics.rolling_3y_max),
                    "std_dev_3y": _fmt_dec(metrics.std_dev_3y),
                    "sharpe_3y": _fmt_dec(metrics.sharpe_3y),
                    "sortino_3y": _fmt_dec(metrics.sortino_3y),
                    "max_drawdown_5y": _fmt_dec(metrics.max_drawdown_5y),
                }
                if metrics
                else None
            ),
            "tax_rule": (
                {
                    "tax_category": tax_rule.tax_category,
                    "ltcg_holding_months": tax_rule.ltcg_holding_months,
                    "stcg_rate_pct": _fmt_dec(tax_rule.stcg_rate_pct),
                    "ltcg_rate_pct": _fmt_dec(tax_rule.ltcg_rate_pct),
                    "ltcg_annual_exemption_inr": _fmt_dec(tax_rule.ltcg_annual_exemption_inr),
                    "taxed_at_slab": tax_rule.taxed_at_slab,
                    "notes": tax_rule.notes,
                }
                if tax_rule
                else None
            ),
        },
        provenance={
            "source": "AMFI India Daily NAV + MFapi.in Cached History",
            "as_of_date": scheme.latest_nav_date.isoformat() if scheme.latest_nav_date else None,
            "freshness": classify_nav_freshness(scheme.latest_nav_date),
            "reliability": "official_primary",
        },
    )


@router.get("/{scheme_code}/nav-history")
async def get_nav_history(
    scheme_code: str,
    _user: CurrentUser,
    session: DbSession,
    period: str = Query(default="5y", pattern="^(1y|3y|5y|10y|max)$"),
) -> dict[str, Any]:
    res = await session.execute(
        select(MutualFundScheme).where(MutualFundScheme.amfi_scheme_code == scheme_code)
    )
    scheme = res.scalar_one_or_none()
    if scheme is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mutual fund scheme not found.")

    series = await ensure_scheme_nav_history(session, scheme)
    if series and period != "max":
        years = int(period[:-1])
        cutoff = series[-1][0] - timedelta(days=365 * years)
        series = [p for p in series if p[0] >= cutoff]

    return _envelope(
        {
            "scheme_code": scheme.amfi_scheme_code,
            "period": period,
            "points": [{"date": d.isoformat(), "nav": f"{v:.4f}"} for d, v in series],
        },
        provenance={
            "source": "MFapi.in Cached AMFI Historical NAV",
            "reliability": "verified_community",
        },
    )


@router.get("/{scheme_code}/holdings")
async def get_scheme_holdings(
    scheme_code: str,
    _user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    res = await session.execute(
        select(MutualFundScheme).where(MutualFundScheme.amfi_scheme_code == scheme_code)
    )
    scheme = res.scalar_one_or_none()
    if scheme is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mutual fund scheme not found.")

    latest_month = (
        await session.execute(
            select(func.max(MFPortfolioHolding.disclosure_month)).where(
                MFPortfolioHolding.scheme_id == scheme.id
            )
        )
    ).scalar_one()

    if latest_month is None:
        return _envelope(
            {
                "available": False,
                "disclosure_month": None,
                "holdings": [],
                "sector_allocation": [],
                "top10_concentration_pct": None,
                "message": (
                    "Monthly portfolio holdings disclosure has not been imported for this scheme yet. "
                    "You can upload the official SEBI monthly Excel/CSV from the AMC website."
                ),
            }
        )

    rows = (
        await session.execute(
            select(MFPortfolioHolding)
            .where(
                MFPortfolioHolding.scheme_id == scheme.id,
                MFPortfolioHolding.disclosure_month == latest_month,
            )
            .order_by(MFPortfolioHolding.weight_pct.desc())
        )
    ).scalars().all()

    sector_totals: dict[str, Decimal] = {}
    for h in rows:
        sec = h.sector or "Unclassified"
        sector_totals[sec] = sector_totals.get(sec, Decimal("0")) + h.weight_pct

    top10 = sum((h.weight_pct for h in rows[:10]), Decimal("0"))
    sectors_sorted = sorted(sector_totals.items(), key=lambda x: x[1], reverse=True)

    return _envelope(
        {
            "available": True,
            "disclosure_month": latest_month.isoformat(),
            "top10_concentration_pct": f"{top10:.2f}",
            "holdings": [
                {
                    "instrument_isin": h.instrument_isin,
                    "instrument_name": h.instrument_name,
                    "asset_class": h.asset_class,
                    "sector": h.sector,
                    "market_cap_bucket": h.market_cap_bucket,
                    "credit_rating": h.credit_rating,
                    "weight_pct": f"{h.weight_pct:.2f}",
                }
                for h in rows
            ],
            "sector_allocation": [
                {"sector": sec, "weight_pct": f"{w:.2f}"} for sec, w in sectors_sorted
            ],
        },
        provenance={
            "source": "SEBI-Mandated AMC Monthly Portfolio Disclosure",
            "as_of_date": latest_month.isoformat(),
            "reliability": "official_primary",
        },
    )


@router.post("/{scheme_code}/upload-holdings", dependencies=[CsrfProtected])
async def upload_scheme_holdings(
    scheme_code: str,
    _user: CurrentUser,
    session: DbSession,
    file: Annotated[UploadFile, File(...)],
    disclosure_month: Annotated[date, Form(...)],
) -> dict[str, Any]:
    res = await session.execute(
        select(MutualFundScheme).where(MutualFundScheme.amfi_scheme_code == scheme_code)
    )
    scheme = res.scalar_one_or_none()
    if scheme is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mutual fund scheme not found.")

    content = await file.read()
    try:
        parsed_rows = parse_amc_holdings_file(file.filename or "upload.csv", content)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_HOLDINGS_FILE", "message": str(exc)},
        ) from exc

    if not parsed_rows:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "EMPTY_HOLDINGS", "message": "No valid holding rows found in this file."},
        )

    sources = await ensure_reference_data(session)
    normalized_month = date(disclosure_month.year, disclosure_month.month, 1)

    await session.execute(
        delete(MFPortfolioHolding).where(
            MFPortfolioHolding.scheme_id == scheme.id,
            MFPortfolioHolding.disclosure_month == normalized_month,
        )
    )
    for r in parsed_rows:
        session.add(
            MFPortfolioHolding(
                scheme_id=scheme.id,
                disclosure_month=normalized_month,
                instrument_isin=r.instrument_isin,
                instrument_name=r.instrument_name,
                asset_class=r.asset_class,
                sector=r.sector,
                market_cap_bucket=r.market_cap_bucket,
                credit_rating=r.credit_rating,
                weight_pct=r.weight_pct,
                source_id=sources["amc_disclosure"].id,
            )
        )
    await session.commit()
    return _envelope(
        {
            "scheme_code": scheme.amfi_scheme_code,
            "disclosure_month": normalized_month.isoformat(),
            "holdings_imported": len(parsed_rows),
        }
    )


class CompareFundsRequest(BaseModel):
    scheme_codes: list[str] = Field(min_length=2, max_length=4)


@router.post("/compare", dependencies=[CsrfProtected])
async def compare_mutual_funds(
    payload: CompareFundsRequest,
    _user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    unique_codes = list(dict.fromkeys(c.strip() for c in payload.scheme_codes if c.strip()))
    if len(unique_codes) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please provide at least 2 distinct mutual fund scheme codes to compare.",
        )

    res = await session.execute(
        select(MutualFundScheme).where(MutualFundScheme.amfi_scheme_code.in_(unique_codes))
    )
    schemes_map = {s.amfi_scheme_code: s for s in res.scalars().all()}
    missing = [c for c in unique_codes if c not in schemes_map]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scheme code(s) not found: {', '.join(missing)}",
        )

    funds_data: list[dict[str, Any]] = []
    holdings_by_code: dict[str, list[HoldingWeight]] = {}

    for code in unique_codes:
        scheme = schemes_map[code]
        metrics = await _get_or_compute_metrics(session, scheme, fetch_history=True)

        latest_month = (
            await session.execute(
                select(func.max(MFPortfolioHolding.disclosure_month)).where(
                    MFPortfolioHolding.scheme_id == scheme.id
                )
            )
        ).scalar_one()
        h_weights: list[HoldingWeight] = []
        if latest_month:
            h_rows = (
                await session.execute(
                    select(MFPortfolioHolding).where(
                        MFPortfolioHolding.scheme_id == scheme.id,
                        MFPortfolioHolding.disclosure_month == latest_month,
                    )
                )
            ).scalars().all()
            h_weights = [
                HoldingWeight(
                    key=(h.instrument_isin or h.instrument_name.lower()),
                    name=h.instrument_name,
                    weight_pct=h.weight_pct,
                )
                for h in h_rows
            ]
        holdings_by_code[code] = h_weights

        notes: list[str] = []
        if scheme.plan_type == "regular":
            notes.append("Regular plan carries ongoing distributor commissions; consider Direct plan.")
        if metrics and metrics.max_drawdown_5y is not None and metrics.max_drawdown_5y <= Decimal("-25"):
            notes.append(f"Experienced a steep historical drawdown ({metrics.max_drawdown_5y:.1f}%).")
        if metrics and metrics.sharpe_3y is not None and metrics.sharpe_3y >= Decimal("0.80"):
            notes.append(f"Strong 3-year risk-adjusted efficiency (Sharpe {metrics.sharpe_3y:.2f}).")

        funds_data.append(
            {
                "scheme": _serialize_scheme_summary(scheme),
                "metrics": (
                    {
                        "cagr_1y": _fmt_dec(metrics.cagr_1y),
                        "cagr_3y": _fmt_dec(metrics.cagr_3y),
                        "cagr_5y": _fmt_dec(metrics.cagr_5y),
                        "cagr_10y": _fmt_dec(metrics.cagr_10y),
                        "rolling_3y_median": _fmt_dec(metrics.rolling_3y_median),
                        "rolling_3y_min": _fmt_dec(metrics.rolling_3y_min),
                        "std_dev_3y": _fmt_dec(metrics.std_dev_3y),
                        "sharpe_3y": _fmt_dec(metrics.sharpe_3y),
                        "sortino_3y": _fmt_dec(metrics.sortino_3y),
                        "max_drawdown_5y": _fmt_dec(metrics.max_drawdown_5y),
                    }
                    if metrics
                    else None
                ),
                "holdings_available": bool(h_weights),
                "suitability_notes": notes,
            }
        )

    # Compute pairwise portfolio overlap matrix
    overlaps: list[dict[str, Any]] = []
    for i in range(len(unique_codes)):
        for j in range(i + 1, len(unique_codes)):
            c_a, c_b = unique_codes[i], unique_codes[j]
            ov = compute_portfolio_overlap(holdings_by_code[c_a], holdings_by_code[c_b])
            overlaps.append(
                {
                    "scheme_a": c_a,
                    "scheme_b": c_b,
                    "overlap_pct": _fmt_dec(ov.overlap_pct),
                    "common_holdings_count": ov.common_holdings_count,
                    "top_common_holdings": ov.top_common_holdings,
                    "note": ov.note,
                }
            )

    return _envelope(
        {
            "funds": funds_data,
            "pairwise_overlap": overlaps,
            "disclaimer": (
                "Comparison evaluates consistency, risk-adjusted ratios, drawdowns, and overlap — "
                "not just highest past returns. Past performance does not guarantee future results."
            ),
        }
    )
