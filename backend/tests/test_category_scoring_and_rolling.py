"""Comprehensive test suite for all 15 Category-Specific Scoring & Rolling Return scenarios."""

import math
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
from app.modules.market_data.models import MFNavHistory, MutualFundScheme
from app.modules.mf_intelligence.analytics import (
    compute_all_mf_metrics,
    compute_benchmark_relative_metrics,
    compute_detailed_rolling_returns,
    validate_and_clean_nav_series,
)
from app.modules.planner import models as _planner_models  # noqa: F401
from app.modules.planner.scoring import (
    CATEGORY_SCORING_MODELS,
    FundEvaluationInput,
    UserSuitabilityContext,
    evaluate_and_rank_category_peers,
    resolve_category_model_id,
)
from app.modules.portfolio import models as _portfolio_models  # noqa: F401
from app.modules.profile import models as _profile_models  # noqa: F401


def _build_synthetic_nav_series(
    *,
    start: date,
    years: float,
    annual_rate: float,
    oscillation_amp: float = 0.0,
) -> list[tuple[date, Decimal]]:
    """Build deterministic trading-day NAV series (~252 trading days/yr) with exact compounding."""
    total_days = int(years * 365)
    pts: list[tuple[date, Decimal]] = []
    for day_offset in range(0, total_days + 1):
        d = start + timedelta(days=day_offset)
        if d.weekday() >= 5:
            continue
        t_yrs = day_offset / 365.25
        base = 100.0 * ((1.0 + annual_rate) ** t_yrs)
        wave = 1.0 + oscillation_amp * math.sin(2.0 * math.pi * t_yrs)
        nav = Decimal(str(round(base * wave, 4)))
        pts.append((d, nav))
    return pts


# 1 & 4 & 5. Rolling return calculations & benchmark-relative rolling returns
def test_rolling_returns_1y_3y_5y_and_benchmark_outperformance() -> None:
    start = date(2019, 1, 1)
    bench = _build_synthetic_nav_series(start=start, years=7.0, annual_rate=0.12)
    steady_outperformer = _build_synthetic_nav_series(start=start, years=7.0, annual_rate=0.15)
    underperformer = _build_synthetic_nav_series(start=start, years=7.0, annual_rate=0.09)

    r1 = compute_detailed_rolling_returns(steady_outperformer, window_years=1, benchmark_series=bench)
    r3 = compute_detailed_rolling_returns(steady_outperformer, window_years=3, benchmark_series=bench)
    r5 = compute_detailed_rolling_returns(steady_outperformer, window_years=5, benchmark_series=bench)

    assert r1 is not None and r3 is not None and r5 is not None
    # Constant 15% annual compounding -> every rolling window is ~15.00% and beats 12% benchmark 100% of the time!
    assert abs(r1.median_pct - Decimal("15.00")) <= Decimal("0.25")
    assert abs(r3.median_pct - Decimal("15.00")) <= Decimal("0.25")
    assert abs(r5.median_pct - Decimal("15.00")) <= Decimal("0.25")
    assert r3.positive_pct == Decimal("100.00")
    assert r3.benchmark_beat_pct == Decimal("100.00")
    assert r3.std_dev_pct <= Decimal("0.25")

    r3_under = compute_detailed_rolling_returns(underperformer, window_years=3, benchmark_series=bench)
    assert r3_under is not None
    assert r3_under.benchmark_beat_pct == Decimal("0.00")

    bm = compute_benchmark_relative_metrics(
        steady_outperformer, bench, benchmark_name="Nifty 50 Proxy"
    )
    assert bm is not None
    assert bm.benchmark_alpha_3y is not None and abs(bm.benchmark_alpha_3y - Decimal("3.00")) <= Decimal("0.30")
    assert bm.tracking_error_3y is not None


# 6, 8, 10. Missing historical NAV data, insufficient rolling history, duplicate & corrupt NAV records
def test_nav_validation_duplicates_corrupt_spikes_and_insufficient_history() -> None:
    base = _build_synthetic_nav_series(start=date(2024, 6, 1), years=1.5, annual_rate=0.10)
    # Inject duplicate date, negative NAV, and an isolated 95% crash spike
    corrupted = list(base)
    corrupted.append((base[10][0], base[10][1]))  # duplicate
    corrupted.append((date(2024, 7, 15), Decimal("-5.00")))  # negative
    spike_idx = len(base) // 2
    corrupted[spike_idx] = (base[spike_idx][0], Decimal("1.0000"))  # 99% corrupt 1-day drop

    cleaned = validate_and_clean_nav_series(corrupted)
    assert cleaned.duplicates_removed == 1
    assert cleaned.anomalies_removed == 2  # 1 negative + 1 isolated spike
    assert all(nav > Decimal("50") for _, nav in cleaned.series)

    # 1.5 years of data -> 1Y rolling available, 3Y & 5Y rolling MUST be None (never 0!)
    metrics = compute_all_mf_metrics(corrupted)
    assert metrics is not None
    assert metrics.rolling_1y is not None
    assert metrics.rolling_3y is None
    assert metrics.rolling_5y is None
    assert metrics.cagr_3y is None
    assert metrics.cagr_5y is None

    # Completely empty / missing NAV history returns None safely
    assert compute_all_mf_metrics([]) is None


# 1, 2, 3, 12. Active equity evaluation: consistent fund beats higher point-to-point CAGR fund!
def test_active_equity_prefers_consistent_fund_over_raw_cagr_chaser() -> None:
    # Exact illustrative example from requirements:
    # Fund A: 19% 5Y CAGR, 55% benchmark beat consistency, 7% worst 3Y rolling, higher volatility
    # Fund B: 16% 5Y CAGR, 78% benchmark beat consistency, 10% worst 3Y rolling, better Sortino/Sharpe & lower cost
    fund_a = FundEvaluationInput(
        scheme_code="EQUITY_A",
        scheme_name="High Recent CAGR Equity Fund",
        amc_name="AMC A",
        asset_class="equity",
        sebi_category="Flexi Cap Fund",
        history_years=7.0,
        history_start_date="2019-11-01",
        as_of_date="2026-11-27",
        benchmark_name="Nifty 500 TRI",
        metrics={
            "cagr_5y": 19.0,
            "rolling_3y_median": 15.0,
            "rolling_3y_benchmark_beat_pct": 55.0,
            "rolling_3y_worst": 7.0,
            "rolling_3y_std_dev": 6.5,
            "sharpe_3y": 0.72,
            "sortino_3y": 0.95,
            "max_drawdown_5y": -24.0,
            "expense_ratio_pct": 1.05,
            "top10_concentration_pct": 58.0,
        },
    )
    fund_b = FundEvaluationInput(
        scheme_code="EQUITY_B",
        scheme_name="Consistent Risk-Adjusted Equity Fund",
        amc_name="AMC B",
        asset_class="equity",
        sebi_category="Flexi Cap Fund",
        history_years=7.0,
        history_start_date="2019-11-01",
        as_of_date="2026-11-27",
        benchmark_name="Nifty 500 TRI",
        metrics={
            "cagr_5y": 16.0,
            "rolling_3y_median": 14.5,
            "rolling_3y_benchmark_beat_pct": 78.0,
            "rolling_3y_worst": 10.0,
            "rolling_3y_std_dev": 3.1,
            "sharpe_3y": 1.15,
            "sortino_3y": 1.65,
            "max_drawdown_5y": -14.0,
            "expense_ratio_pct": 0.58,
            "top10_concentration_pct": 42.0,
        },
    )

    ranked = evaluate_and_rank_category_peers([fund_a, fund_b])
    assert ranked[0].category_model == "active_equity"
    assert ranked[0].scheme_code == "EQUITY_B"
    assert ranked[0].category_rank == 1
    assert ranked[1].scheme_code == "EQUITY_A"
    assert ranked[0].overall_score > ranked[1].overall_score
    # Verify metric weights sum to 100% and every contribution is transparent
    assert sum(m.weight for m in CATEGORY_SCORING_MODELS["active_equity"].metrics) == 100.0
    assert len(ranked[0].metric_contributions) == len(CATEGORY_SCORING_MODELS["active_equity"].metrics)


# 11. Index fund evaluation prioritizes tracking error, tracking difference & expense ratio
def test_index_fund_scoring_prioritizes_tracking_and_low_cost() -> None:
    tight_cheap = FundEvaluationInput(
        scheme_code="IDX_GOOD",
        scheme_name="Tight Low-Cost Nifty 50 Index",
        amc_name="UTI Mutual Fund",
        asset_class="equity",
        sebi_category="Index Fund - Nifty 50",
        history_years=8.0,
        history_start_date="2018-11-01",
        as_of_date="2026-11-27",
        metrics={
            "tracking_error_3y": 0.08,
            "abs_tracking_difference_3y": 0.18,
            "expense_ratio_pct": 0.18,
            "aum_crores": 18000.0,
            "rolling_3y_std_dev": 4.2,
        },
    )
    sloppy_expensive = FundEvaluationInput(
        scheme_code="IDX_BAD",
        scheme_name="High-TER Noisy Nifty 50 Index",
        amc_name="Small AMC",
        asset_class="equity",
        sebi_category="Index Fund - Nifty 50",
        history_years=8.0,
        history_start_date="2018-11-01",
        as_of_date="2026-11-27",
        metrics={
            "tracking_error_3y": 0.85,
            "abs_tracking_difference_3y": 0.92,
            "expense_ratio_pct": 0.65,
            "aum_crores": 150.0,
            "rolling_3y_std_dev": 6.1,
        },
    )
    ranked = evaluate_and_rank_category_peers([sloppy_expensive, tight_cheap])
    assert ranked[0].category_model == "index_fund"
    assert ranked[0].scheme_code == "IDX_GOOD"
    assert ranked[0].overall_score > ranked[1].overall_score


# 13. Debt fund evaluation uses credit quality, volatility, drawdown, expense & duration fit (NOT equity CAGR!)
def test_debt_fund_scoring_prioritizes_credit_quality_stability_and_duration_fit() -> None:
    safe_short = FundEvaluationInput(
        scheme_code="DEBT_SAFE",
        scheme_name="AAA Short Duration Debt Fund",
        amc_name="HDFC Mutual Fund",
        asset_class="debt",
        sebi_category="Short Duration Fund",
        history_years=6.0,
        history_start_date="2020-11-01",
        as_of_date="2026-11-27",
        metrics={
            "credit_quality_score": 98.0,
            "std_dev_3y": 0.55,
            "max_drawdown_5y": -0.40,
            "expense_ratio_pct": 0.25,
            "rolling_1y_positive_pct": 100.0,
            "rolling_1y_median": 7.1,
            "modified_duration_yrs": 0.8,
        },
    )
    risky_credit = FundEvaluationInput(
        scheme_code="DEBT_RISKY",
        scheme_name="Credit Risk Long Duration Fund",
        amc_name="Risky AMC",
        asset_class="debt",
        sebi_category="Short Duration Fund",
        history_years=6.0,
        history_start_date="2020-11-01",
        as_of_date="2026-11-27",
        metrics={
            "credit_quality_score": 55.0,
            "std_dev_3y": 3.80,
            "max_drawdown_5y": -6.20,
            "expense_ratio_pct": 0.90,
            "rolling_1y_positive_pct": 85.0,
            "rolling_1y_median": 8.4,
            "modified_duration_yrs": 5.5,
        },
    )
    ranked = evaluate_and_rank_category_peers(
        [risky_credit, safe_short],
        suitability=UserSuitabilityContext(horizon_bucket="short"),
    )
    assert ranked[0].category_model == "debt_fund"
    assert ranked[0].scheme_code == "DEBT_SAFE"


# 14. Gold fund evaluation prioritizes tracking difference, tracking error, cost & AUM
def test_gold_fund_scoring_prioritizes_tracking_and_cost() -> None:
    efficient_gold = FundEvaluationInput(
        scheme_code="GOLD_GOOD",
        scheme_name="Efficient Gold Fund",
        amc_name="SBI Mutual Fund",
        asset_class="gold",
        sebi_category="Gold Fund",
        history_years=6.0,
        history_start_date="2020-11-01",
        as_of_date="2026-11-27",
        metrics={
            "abs_tracking_difference_3y": 0.22,
            "tracking_error_3y": 0.35,
            "expense_ratio_pct": 0.25,
            "aum_crores": 4500.0,
            "rolling_3y_median": 14.2,
        },
    )
    costly_gold = FundEvaluationInput(
        scheme_code="GOLD_BAD",
        scheme_name="Expensive Gold FoF",
        amc_name="Small AMC",
        asset_class="gold",
        sebi_category="Gold Fund",
        history_years=6.0,
        history_start_date="2020-11-01",
        as_of_date="2026-11-27",
        metrics={
            "abs_tracking_difference_3y": 1.45,
            "tracking_error_3y": 1.80,
            "expense_ratio_pct": 0.85,
            "aum_crores": 90.0,
            "rolling_3y_median": 13.5,
        },
    )
    ranked = evaluate_and_rank_category_peers([costly_gold, efficient_gold])
    assert ranked[0].category_model == "gold_fund"
    assert ranked[0].scheme_code == "GOLD_GOOD"


# 7 & 9. Newly launched funds & different historical periods cannot beat proven peers via missing risk metrics!
def test_newly_launched_fund_with_missing_risk_metrics_cannot_beat_proven_peer() -> None:
    proven = FundEvaluationInput(
        scheme_code="PROVEN_5Y",
        scheme_name="Proven 6-Year Flexi Cap",
        amc_name="PPFAS Mutual Fund",
        asset_class="equity",
        sebi_category="Flexi Cap Fund",
        history_years=6.5,
        history_start_date="2020-05-01",
        as_of_date="2026-11-27",
        metrics={
            "cagr_5y": 15.5,
            "rolling_3y_median": 14.8,
            "rolling_3y_benchmark_beat_pct": 75.0,
            "rolling_3y_worst": 8.2,
            "rolling_3y_std_dev": 3.5,
            "sharpe_3y": 1.05,
            "sortino_3y": 1.45,
            "max_drawdown_5y": -13.0,
            "expense_ratio_pct": 0.62,
        },
    )
    new_nfo = FundEvaluationInput(
        scheme_code="NEW_NFO",
        scheme_name="Brand New 6-Month Flexi Cap NFO",
        amc_name="New AMC",
        asset_class="equity",
        sebi_category="Flexi Cap Fund",
        history_years=0.5,
        history_start_date="2026-05-27",
        as_of_date="2026-11-27",
        metrics={
            # Missing all 3Y/5Y rolling & risk metrics — only low TER present!
            "expense_ratio_pct": 0.20,
        },
    )
    ranked = evaluate_and_rank_category_peers([new_nfo, proven])
    assert ranked[0].scheme_code == "PROVEN_5Y"
    assert ranked[1].scheme_code == "NEW_NFO"
    assert ranked[1].data_sufficiency == "insufficient"
    assert ranked[1].data_limitation_note is not None
    # Missing metrics must explicitly be marked unavailable (raw_value=None), NEVER 0!
    r3_contrib = next(
        c for c in ranked[1].metric_contributions if c["metric"] == "rolling_3y_median"
    )
    assert r3_contrib["raw_value"] is None
    assert r3_contrib["status"] == "unavailable"
    assert resolve_category_model_id("equity", "Index Fund - Nifty 50") == "index_fund"


# 15. End-to-end Plans ranking integration test verifying evaluation_json & consistent winner!
@pytest.mark.integration
async def test_plans_feature_uses_category_scoring_and_returns_transparent_evaluation() -> None:
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    sample_amfi = (
        "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;"
        "Scheme Name;Plan;Option;Net Asset Value;Date\n\n"
        "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)\n\n"
        "HDFC Mutual Fund\n"
        "118989;INF179K01UT0;-;HDFC Flexi Cap Fund;Direct Plan;Growth Option;210.0000;27-Nov-2026\n\n"
        "PPFAS Mutual Fund\n"
        "122639;INF879O01027;-;Parag Parikh Flexi Cap Fund;Direct Plan;Growth Option;180.0000;27-Nov-2026\n\n"
        "Open Ended Schemes(Other Scheme - Index Funds)\n\n"
        "UTI Mutual Fund\n"
        "120716;INF789F01XA0;-;UTI Nifty 50 Index Fund;Direct Plan;Growth Option;175.0000;27-Nov-2026\n"
    )

    async with session_factory() as seed_session:
        await sync_amfi_nav_master(seed_session, raw_text_override=sample_amfi)
        # Seed pre-cached historical NAV series locally (zero network calls!)
        # 120716 benchmark: 11% steady; 122639 consistent 14.5% low volatility; 118989 wild 15% high oscillation!
        from sqlalchemy import select

        schemes = {
            s.amfi_scheme_code: s
            for s in (await seed_session.execute(select(MutualFundScheme))).scalars().all()
        }
        schemes["122639"].expense_ratio_pct = Decimal("0.58")
        schemes["118989"].expense_ratio_pct = Decimal("1.15")
        schemes["120716"].expense_ratio_pct = Decimal("0.18")

        start = date(2020, 1, 1)
        series_map = {
            "120716": _build_synthetic_nav_series(start=start, years=6.8, annual_rate=0.11, oscillation_amp=0.02),
            "122639": _build_synthetic_nav_series(start=start, years=6.8, annual_rate=0.145, oscillation_amp=0.02),
            "118989": _build_synthetic_nav_series(start=start, years=6.8, annual_rate=0.145, oscillation_amp=0.22),
        }
        for code, pts in series_map.items():
            scheme = schemes[code]
            scheme.latest_nav_date = pts[-1][0]
            scheme.latest_nav = pts[-1][1]
            seed_session.add_all(
                [MFNavHistory(scheme_id=scheme.id, nav_date=d, nav_value=v) for d, v in pts]
            )
        await seed_session.commit()

    app.dependency_overrides[get_db_session] = _override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "scorer@example.com",
                    "password": "StrongPassword123",
                    "full_name": "Scorer Investor",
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
                    "investment_experience": "intermediate",
                    "privacy_ai_mode": "anonymized_cloud",
                },
            )
            target_10y = (date.today() + timedelta(days=365 * 10)).isoformat()
            await client.post(
                "/api/v1/goals",
                headers=csrf,
                json={
                    "name": "Retirement",
                    "goal_category": "retirement",
                    "target_amount_today_inr": "5000000",
                    "inflation_rate_pct": "6.00",
                    "target_date": target_10y,
                    "current_saved_inr": "0",
                    "monthly_contribution_capacity_inr": "30000",
                    "priority": "essential",
                },
            )

            gen = await client.post("/api/v1/planner/generate", headers=csrf)
            assert gen.status_code == 201, gen.text
            data = gen.json()["data"]

            flexi = next(i for i in data["items"] if i["sebi_category"] == "Flexi Cap Fund")
            # Consistent, lower-drawdown, lower-cost 122639 beats volatile 118989!
            assert flexi["candidate_scheme_code"] == "122639"
            ev = flexi["evaluation"]
            assert ev is not None
            assert ev["category_model"] == "active_equity"
            assert ev["category_rank"] == 1
            assert ev["peer_count"] == 2
            assert Decimal(ev["overall_score"]) > Decimal("50.0")
            assert ev["rolling_summary"]["rolling_3y"] is not None
            assert ev["rolling_summary"]["rolling_3y"]["benchmark_beat_pct"] is not None
            assert len(ev["metric_contributions"]) > 0
            assert len(ev["strengths"]) > 0
            assert flexi["alternatives"][0]["scheme_code"] == "118989"
            assert flexi["alternatives"][0]["overall_score"] is not None
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
