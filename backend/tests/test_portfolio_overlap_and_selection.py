"""Comprehensive tests for Portfolio Overlap Analyzer, Concentration Analysis & AMC-Agnostic Selector."""

import math
from collections.abc import AsyncIterator
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.database import Base, build_engine, get_db_session
from app.main import app
from app.modules.auth import models as _auth_models  # noqa: F401
from app.modules.goals import models as _goals_models  # noqa: F401
from app.modules.market_data import models as _md_models  # noqa: F401
from app.modules.market_data.amc_parser import parse_amc_holdings_file
from app.modules.market_data.amfi import sync_amfi_nav_master
from app.modules.market_data.models import MFNavHistory, MFPortfolioHolding, MutualFundScheme
from app.modules.planner import models as _planner_models  # noqa: F401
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
from app.modules.planner.scoring import FundEvaluationResult
from app.modules.portfolio import models as _portfolio_models  # noqa: F401
from app.modules.profile import models as _profile_models  # noqa: F401
from app.modules.stock_intelligence import models as _stock_models  # noqa: F401


def _make_eval(
    *,
    code: str,
    name: str,
    amc: str,
    score: str,
    model: str = "active_equity",
    rank: int = 1,
    history_years: str = "6.00",
    coverage_pct: str = "85.0",
) -> FundEvaluationResult:
    return FundEvaluationResult(
        scheme_code=code,
        scheme_name=name,
        amc_name=amc,
        category_model=model,
        category_model_label=model,
        overall_score=Decimal(score),
        category_rank=rank,
        peer_count=3,
        data_sufficiency="high" if float(coverage_pct) >= 60 else "insufficient",
        weight_coverage_pct=Decimal(coverage_pct),
        history_years=Decimal(history_years),
        history_start_date="2020-01-01",
        as_of_date="2026-11-27",
        data_source="AMFI",
        benchmark_name="Nifty 50",
        metric_contributions=[],
        rolling_summary={},
        strengths=["Consistent 3Y rolling performance"],
        weaknesses=[],
        data_limitation_note=None,
    )


def _fresh_month() -> date:
    today = date.today()
    prev = today.replace(day=1) - timedelta(days=1)
    return date(prev.year, prev.month, 1)


def _stale_month() -> date:
    old = date.today() - timedelta(days=120)
    return date(old.year, old.month, 1)


def _synthetic_nav(start: date, years: float, annual_rate: float, amp: float = 0.02) -> list[tuple[date, Decimal]]:
    total_days = int(years * 365)
    pts: list[tuple[date, Decimal]] = []
    for day_offset in range(0, total_days + 1):
        d = start + timedelta(days=day_offset)
        if d.weekday() >= 5:
            continue
        t_yrs = day_offset / 365.25
        val = 100.0 * ((1.0 + annual_rate) ** t_yrs) * (1.0 + amp * math.sin(2.0 * math.pi * t_yrs))
        pts.append((d, Decimal(str(round(val, 4)))))
    return pts


# =====================================================================
# 1. PORTFOLIO OVERLAP TESTS
# =====================================================================


def test_overlap_identical_disjoint_and_partial_weighted_formula() -> None:
    fm = _fresh_month()
    holdings_a = [
        RawHoldingInput("HDFC Bank Ltd.", Decimal("30"), "INE040A01034", "equity", "Banks", "large"),
        RawHoldingInput("Reliance Industries Ltd.", Decimal("40"), "INE002A01018", "equity", "Oil & Gas", "large"),
        RawHoldingInput("Infosys Ltd.", Decimal("30"), "INE009A01021", "equity", "IT - Software", "large"),
    ]
    # Case A: Identical holdings -> 100.00% overlap
    res_same = analyze_portfolio_diversification(
        [
            FundHoldingsInput("F1", "Fund One", "AMC A", "equity", "Flexi Cap", Decimal("50"), holdings_a, fm),
            FundHoldingsInput("F2", "Fund Two", "AMC B", "equity", "Large Cap", Decimal("50"), holdings_a, fm),
        ]
    )
    assert res_same["pairwise_matrix"][0]["overlap_pct"] == "100.00"
    assert res_same["pairwise_matrix"][0]["overlap_level"] == "high"
    assert res_same["status"] == "high_concentration"

    # Case B: Completely different holdings spread cleanly across sectors -> 0.00% overlap & well_diversified
    holdings_disjoint = [
        RawHoldingInput("Lupin Ltd", Decimal("25"), "INE326A01037", "equity", "Healthcare", "mid"),
        RawHoldingInput("Cummins India", Decimal("25"), "INE298A01020", "equity", "Capital Goods", "mid"),
        RawHoldingInput("NTPC Ltd", Decimal("25"), "INE733E01010", "equity", "Power & Utilities", "large"),
        RawHoldingInput("Maruti Suzuki", Decimal("25"), "INE585B01010", "equity", "Automobile", "large"),
    ]
    res_diff = analyze_portfolio_diversification(
        [
            FundHoldingsInput("F1", "Fund One", "AMC A", "equity", "Large Cap", Decimal("50"), holdings_a, fm),
            FundHoldingsInput("F3", "Fund Three", "AMC B", "equity", "Mid Cap", Decimal("50"), holdings_disjoint, fm),
        ]
    )
    assert res_diff["pairwise_matrix"][0]["overlap_pct"] == "0.00"
    assert res_diff["pairwise_matrix"][0]["common_stocks_count"] == 0
    assert res_diff["status"] == "well_diversified"

    # Case B2: Disjoint stocks but extreme sector concentration (50% IT + 35% Consumer Services) -> flagged!
    res_sec_conc = analyze_portfolio_diversification(
        [
            FundHoldingsInput(
                "S1", "Tech Heavy A", "AMC A", "equity", "Flexi Cap", Decimal("50"),
                [
                    RawHoldingInput("Infosys", Decimal("60"), "INE009A01021", "equity", "IT - Software", "large"),
                    RawHoldingInput("Titan", Decimal("40"), "INE280A01028", "equity", "Consumer Services", "large"),
                ],
                fm,
            ),
            FundHoldingsInput(
                "S2", "Tech Heavy B", "AMC B", "equity", "Mid Cap", Decimal("50"),
                [
                    RawHoldingInput("Persistent Systems", Decimal("60"), "INE262H01021", "equity", "IT - Software", "mid"),
                    RawHoldingInput("Indian Hotels", Decimal("40"), "INE148I01020", "equity", "Consumer Services", "mid"),
                ],
                fm,
            ),
        ]
    )
    assert res_sec_conc["pairwise_matrix"][0]["overlap_pct"] == "0.00"
    assert len(res_sec_conc["sector_analysis"]["disproportionate_sectors"]) == 2
    assert res_sec_conc["status"] == "high_concentration"

    # Case C: Partial overlap with different weights + merger ISIN alias & company name normalization
    # HDFC Ltd legacy ISIN (INE001A01036) must match HDFC Bank (INE040A01034): min(30, 15) = 15
    # Reliance matched by normalized name ("RIL" without ISIN vs "Reliance Industries Ltd." without ISIN)
    holdings_c1 = [
        RawHoldingInput("HDFC Bank Limited", Decimal("30"), "INE040A01034", "equity", "Banks", "large"),
        RawHoldingInput("Reliance Industries Ltd.", Decimal("40"), None, "equity", "Oil & Gas", "large"),
        RawHoldingInput("TCS Ltd", Decimal("30"), "INE467B01029", "equity", "IT", "large"),
    ]
    holdings_c2 = [
        RawHoldingInput("Housing Development Finance Corp", Decimal("15"), "INE001A01036", "equity", "Financial Services", "large"),
        RawHoldingInput("RIL", Decimal("25"), None, "equity", "Energy", "large"),
        RawHoldingInput("Persistent Systems", Decimal("60"), "INE262H01021", "equity", "IT", "mid"),
    ]
    res_part = analyze_portfolio_diversification(
        [
            FundHoldingsInput("C1", "Fund C1", "AMC A", "equity", "Flexi Cap", Decimal("60"), holdings_c1, fm),
            FundHoldingsInput("C2", "Fund C2", "AMC B", "equity", "Mid Cap", Decimal("40"), holdings_c2, fm),
        ]
    )
    # Exact formula: min(30, 15) + min(40, 25) = 15 + 25 = 40.00%
    assert res_part["pairwise_matrix"][0]["overlap_pct"] == "40.00"
    assert res_part["pairwise_matrix"][0]["common_stocks_count"] == 2
    # Combined weighted exposure for HDFC Bank: 0.60*30 + 0.40*15 = 18 + 6 = 24.00%
    hdfc_row = next(
        s for s in res_part["common_holdings_across_funds"] if s["isin"] == "INE040A01034"
    )
    assert hdfc_row["combined_portfolio_exposure_pct"] == "24.00"


def test_multiple_funds_shared_stock_no_double_counting_and_unequal_weights() -> None:
    fm = _fresh_month()
    # 3 funds with UNEQUAL weights: 50%, 30%, 20%
    # HDFC Bank held in ALL 3 funds: 10%, 20%, 5%
    # Exact combined exposure = 0.50*10 + 0.30*20 + 0.20*5 = 5 + 6 + 1 = 12.00% (no double counting!)
    f1 = FundHoldingsInput(
        "F1", "Nifty 50 Index", "AMC A", "equity", "Index Fund - Nifty 50", Decimal("50"),
        [
            RawHoldingInput("HDFC Bank", Decimal("10"), "INE040A01034", "equity", "Banks", "large"),
            RawHoldingInput("TCS", Decimal("90"), "INE467B01029", "equity", "IT", "large"),
        ],
        fm,
    )
    f2 = FundHoldingsInput(
        "F2", "Flexi Cap", "AMC B", "equity", "Flexi Cap Fund", Decimal("30"),
        [
            RawHoldingInput("HDFC Bank", Decimal("20"), "INE040A01034", "equity", "Banks", "large"),
            RawHoldingInput("Persistent Systems", Decimal("50"), "INE262H01021", "equity", "IT", "mid"),
            RawHoldingInput("Blue Star", Decimal("30"), "INE472A01039", "equity", "Consumer Durables", "small"),
        ],
        fm,
    )
    f3 = FundHoldingsInput(
        "F3", "Hybrid Fund", "AMC C", "hybrid", "Balanced Advantage Fund", Decimal("20"),
        [
            RawHoldingInput("HDFC Bank", Decimal("5"), "INE040A01034", "equity", "Banks", "large"),
            RawHoldingInput("7.18% GOI 2033 Bond", Decimal("75"), "IN0020230085", "debt", None, None, "SOV"),
            RawHoldingInput("TREPS Reverse Repo", Decimal("20"), None, "cash", None, None),
        ],
        fm,
    )
    res = analyze_portfolio_diversification([f1, f2, f3])
    hdfc = next(s for s in res["common_holdings_across_funds"] if s["isin"] == "INE040A01034")
    assert hdfc["funds_holding_count"] == 3
    assert hdfc["combined_portfolio_exposure_pct"] == "12.00"

    # Overall asset exposure weighted by 50 / 30 / 20:
    # Equity: 50*1.0 + 30*1.0 + 20*0.05 = 81.00%
    # Debt: 20*0.75 = 15.00%
    # Cash: 20*0.20 = 4.00%
    assert res["overall_asset_exposure"]["equity_pct"] == "81.00"
    assert res["overall_asset_exposure"]["debt_pct"] == "15.00"
    assert res["overall_asset_exposure"]["cash_pct"] == "4.00"

    # Market-cap exposure strictly from underlying equity (total weighted equity = 81%):
    # Large = 50*100% + 30*20% + 20*5% = 50 + 6 + 1 = 57 / 81 = 70.37%
    # Mid   = 30*50% = 15 / 81 = 18.52%
    # Small = 30*30% = 9 / 81 = 11.11%
    assert res["market_cap_exposure"]["combined"]["large_pct"] == "70.37"
    assert res["market_cap_exposure"]["combined"]["mid_pct"] == "18.52"
    assert res["market_cap_exposure"]["combined"]["small_pct"] == "11.11"


def test_missing_stale_incomplete_and_unclassified_holdings_edge_cases() -> None:
    fm = _fresh_month()
    sm = _stale_month()

    # Fund 1: NO holdings -> NEVER 0% overlap!
    # Fund 2: Stale holdings + missing weight row + sums to only 70% + unknown stock (Unclassified sector & cap)
    f_missing = FundHoldingsInput(
        "M1", "No Holdings Fund", "AMC A", "equity", "Flexi Cap Fund", Decimal("50"),
        [], None,
    )
    f_stale_partial = FundHoldingsInput(
        "M2", "Stale Partial Fund", "AMC B", "equity", "Mid Cap Fund", Decimal("50"),
        [
            RawHoldingInput("Unknown Niche Co", Decimal("70"), "INE999Z01999", "equity", None, None),
            RawHoldingInput("Missing Weight Stock", None, "INE888Z01888", "equity", "Chemicals", None),
        ],
        sm,
    )
    res = analyze_portfolio_diversification([f_missing, f_stale_partial])

    assert res["pairwise_matrix"][0]["status"] == "unavailable"
    assert res["pairwise_matrix"][0]["overlap_pct"] is None
    assert res["average_pairwise_overlap_pct"] is None
    assert res["status"] == "partial_data"
    assert res["confidence"] == "low"

    # Check stale + incomplete + missing-weight + missing-holdings warnings
    joined_warnings = " ".join(res["warnings"]).lower()
    assert "unavailable" in joined_warnings
    assert "stale" in joined_warnings
    assert "missing or non-positive" in joined_warnings
    assert "<95%" in joined_warnings

    # Unclassified market cap & residual undisclosed asset weight tracked honestly
    assert res["market_cap_exposure"]["combined"]["unclassified_pct"] == "100.00"
    # M1 (50% unavailable -> 50% unclassified) + M2 (50% * 30% undisclosed = 15% unclassified) = 65% unclassified, 35% equity
    assert res["overall_asset_exposure"]["equity_pct"] == "35.00"
    assert res["overall_asset_exposure"]["unclassified_pct"] == "65.00"

    # Also test AMC parser detects Cash/TREPS and market_cap column cleanly
    csv_bytes = (
        b"ISIN,Name of the Instrument,Industry / Sector,Market Cap,% to Net Assets\n"
        b"INE040A01034,HDFC Bank Ltd,Banks,Large Cap,8.50%\n"
        b",TREPS Reverse Repo,Cash,,4.25%\n"
    )
    parsed = parse_amc_holdings_file("disclosure.csv", csv_bytes)
    assert len(parsed) == 2
    assert parsed[0].market_cap_bucket == "large"
    assert parsed[0].asset_class == "equity"
    assert parsed[1].asset_class == "cash"
    assert fm <= date.today()


# =====================================================================
# 2. AMC SELECTION & PORTFOLIO-LEVEL COMBINATION TESTS
# =====================================================================


def test_amc_selection_smaller_amc_wins_and_weak_giant_amc_rejected() -> None:
    fm = _fresh_month()
    # Small AMC outperforms Giant AMC objectively; Giant AMC #2 has excessive TER & poor Sharpe -> REJECTED!
    small_amc_star = CandidateFundOption(
        scheme_code="SM01",
        scheme_name="Boutique Small AMC Flexi Cap",
        amc_name="Boutique Mutual Fund",
        asset_class="equity",
        sebi_category="Flexi Cap Fund",
        evaluation=_make_eval(code="SM01", name="Boutique Small AMC Flexi Cap", amc="Boutique Mutual Fund", score="88.5"),
        expense_ratio_pct=0.45,
        sharpe_3y=1.35,
        rolling_3y_benchmark_beat_pct=82.0,
        benchmark_alpha_3y=3.2,
        disclosure_month=fm,
    )
    giant_amc_mediocre = CandidateFundOption(
        scheme_code="BG01",
        scheme_name="Giant Brand Flexi Cap",
        amc_name="HDFC Mutual Fund",
        asset_class="equity",
        sebi_category="Flexi Cap Fund",
        evaluation=_make_eval(code="BG01", name="Giant Brand Flexi Cap", amc="HDFC Mutual Fund", score="68.0", rank=2),
        expense_ratio_pct=1.10,
        sharpe_3y=0.75,
        rolling_3y_benchmark_beat_pct=55.0,
        benchmark_alpha_3y=0.4,
        disclosure_month=fm,
    )
    giant_amc_ineligible = CandidateFundOption(
        scheme_code="BG02",
        scheme_name="Famous Brand High-Fee Laggard",
        amc_name="SBI Mutual Fund",
        asset_class="equity",
        sebi_category="Flexi Cap Fund",
        evaluation=_make_eval(code="BG02", name="Famous Brand High-Fee Laggard", amc="SBI Mutual Fund", score="42.0", rank=3),
        expense_ratio_pct=2.35,  # Exceeds 2.00% mandatory cap!
        sharpe_3y=-0.40,  # Fails min Sharpe!
        rolling_3y_benchmark_beat_pct=20.0,
        benchmark_alpha_3y=-3.5,
        disclosure_month=fm,
    )

    filt = filter_eligible_candidates([giant_amc_mediocre, giant_amc_ineligible, small_amc_star])
    assert [c.scheme_code for c in filt.eligible] == ["SM01", "BG01"]
    assert [r.scheme_code for r in filt.rejected] == ["BG02"]
    assert not filt.fallback_used

    combo = select_optimal_portfolio_combination(
        [
            SlotCandidatePool(
                slot_id="slot-0",
                goal_id=None,
                goal_name="Wealth",
                asset_class="equity",
                sebi_category="Flexi Cap Fund",
                allocation_weight_pct=Decimal("100"),
                candidates=filt.eligible,
                rejected_candidates=filt.rejected,
            )
        ]
    )
    assert combo.selected_by_slot["slot-0"].scheme_code == "SM01"


def test_real_diversification_beats_fake_amc_diversity_and_same_amc_distinct_holdings_wins() -> None:
    fm = _fresh_month()
    # Slot 1: Nifty 50 Index (AMC A) holding Top Large Caps
    large_basket = [
        RawHoldingInput("HDFC Bank", Decimal("25"), "INE040A01034", "equity", "Banks", "large"),
        RawHoldingInput("Reliance", Decimal("25"), "INE002A01018", "equity", "Oil & Gas", "large"),
        RawHoldingInput("Infosys", Decimal("25"), "INE009A01021", "equity", "IT", "large"),
        RawHoldingInput("ICICI Bank", Decimal("25"), "INE090A01021", "equity", "Banks", "large"),
    ]
    # Slot 2 Candidate X (Different AMC B — "AMC diverse" — but 100% IDENTICAL stocks! Score 82.0)
    # Slot 2 Candidate Y (SAME AMC A — but 0% overlap, genuine Mid/Industrial/Healthcare diversification! Score 80.5)
    distinct_basket = [
        RawHoldingInput("Persistent Systems", Decimal("25"), "INE262H01021", "equity", "IT", "mid"),
        RawHoldingInput("Indian Hotels", Decimal("25"), "INE148I01020", "equity", "Consumer Services", "mid"),
        RawHoldingInput("Lupin", Decimal("25"), "INE326A01037", "equity", "Healthcare", "mid"),
        RawHoldingInput("Cummins India", Decimal("25"), "INE298A01020", "equity", "Capital Goods", "mid"),
    ]

    slot1_fund = CandidateFundOption(
        scheme_code="IDX1",
        scheme_name="Alpha AMC Nifty 50 Index",
        amc_name="Alpha AMC",
        asset_class="equity",
        sebi_category="Index Fund - Nifty 50",
        evaluation=_make_eval(code="IDX1", name="Alpha AMC Nifty 50 Index", amc="Alpha AMC", score="85.0", model="index_fund"),
        expense_ratio_pct=0.18,
        tracking_error_3y=0.05,
        holdings=large_basket,
        disclosure_month=fm,
    )
    cand_diff_amc_clone = CandidateFundOption(
        scheme_code="FLX_CLONE",
        scheme_name="Beta AMC Closet-Index Flexi Cap",
        amc_name="Beta AMC",  # Different AMC, but identical stocks!
        asset_class="equity",
        sebi_category="Flexi Cap Fund",
        evaluation=_make_eval(code="FLX_CLONE", name="Beta AMC Closet-Index Flexi Cap", amc="Beta AMC", score="82.0"),
        expense_ratio_pct=0.65,
        holdings=large_basket,
        disclosure_month=fm,
    )
    cand_same_amc_diverse = CandidateFundOption(
        scheme_code="FLX_DIV",
        scheme_name="Alpha AMC True Diversified Flexi Cap",
        amc_name="Alpha AMC",  # Same AMC, completely different stocks!
        asset_class="equity",
        sebi_category="Flexi Cap Fund",
        evaluation=_make_eval(code="FLX_DIV", name="Alpha AMC True Diversified Flexi Cap", amc="Alpha AMC", score="80.5", rank=2),
        expense_ratio_pct=0.65,
        holdings=distinct_basket,
        disclosure_month=fm,
    )

    pools = [
        SlotCandidatePool("s1", None, "Retirement", "equity", "Index Fund - Nifty 50", Decimal("50"), [slot1_fund]),
        SlotCandidatePool("s2", None, "Retirement", "equity", "Flexi Cap Fund", Decimal("50"), [cand_diff_amc_clone, cand_same_amc_diverse]),
    ]
    res1 = select_optimal_portfolio_combination(pools)
    res2 = select_optimal_portfolio_combination(pools)

    # Real stock diversification beats fake AMC diversity even though FLX_DIV is same AMC!
    assert res1.selected_by_slot["s2"].scheme_code == "FLX_DIV"
    assert res1.diversification_analysis["average_pairwise_overlap_pct"] == "0.00"
    assert res1.diversification_analysis["portfolio_selection"]["slots_adjusted_for_diversification"] == 1
    # 100% deterministic for identical inputs
    assert res1.selected_by_slot["s2"].scheme_code == res2.selected_by_slot["s2"].scheme_code
    assert res1.composite_score == res2.composite_score


def test_amc_diversity_acts_as_secondary_tiebreaker_when_funds_equally_suitable() -> None:
    fm = _fresh_month()
    basket_a = [RawHoldingInput("HDFC Bank", Decimal("100"), "INE040A01034", "equity", "Banks", "large")]
    basket_b = [RawHoldingInput("Persistent Systems", Decimal("100"), "INE262H01021", "equity", "IT", "mid")]

    s1 = CandidateFundOption(
        scheme_code="A1", scheme_name="AMC A Index", amc_name="AMC A",
        asset_class="equity", sebi_category="Index Fund - Nifty 50",
        evaluation=_make_eval(code="A1", name="AMC A Index", amc="AMC A", score="84.0", model="index_fund"),
        expense_ratio_pct=0.20, holdings=basket_a, disclosure_month=fm,
    )
    # Two equally good, equally diversified Mid Cap candidates — one from AMC A, one from AMC B
    s2_same_amc = CandidateFundOption(
        scheme_code="A2", scheme_name="AMC A Mid Cap", amc_name="AMC A",
        asset_class="equity", sebi_category="Mid Cap Fund",
        evaluation=_make_eval(code="A2", name="AMC A Mid Cap", amc="AMC A", score="84.0"),
        expense_ratio_pct=0.60, holdings=basket_b, disclosure_month=fm,
    )
    s2_diff_amc = CandidateFundOption(
        scheme_code="B2", scheme_name="AMC B Mid Cap", amc_name="AMC B",
        asset_class="equity", sebi_category="Mid Cap Fund",
        evaluation=_make_eval(code="B2", name="AMC B Mid Cap", amc="AMC B", score="84.0"),
        expense_ratio_pct=0.60, holdings=basket_b, disclosure_month=fm,
    )

    res = select_optimal_portfolio_combination(
        [
            SlotCandidatePool("s1", None, "Goal", "equity", "Index Fund - Nifty 50", Decimal("50"), [s1]),
            SlotCandidatePool("s2", None, "Goal", "equity", "Mid Cap Fund", Decimal("50"), [s2_same_amc, s2_diff_amc]),
        ]
    )
    # Different AMC wins cleanly when quality & diversification are equal!
    assert res.selected_by_slot["s2"].scheme_code == "B2"


def test_quality_guardrail_prevents_diversification_from_picking_weak_fund() -> None:
    fm = _fresh_month()
    basket_a = [RawHoldingInput("HDFC Bank", Decimal("100"), "INE040A01034", "equity", "Banks", "large")]
    basket_b = [RawHoldingInput("Lupin", Decimal("100"), "INE326A01037", "equity", "Healthcare", "mid")]

    s1 = CandidateFundOption(
        scheme_code="IDX1", scheme_name="Index 1", amc_name="AMC A",
        asset_class="equity", sebi_category="Index Fund - Nifty 50",
        evaluation=_make_eval(code="IDX1", name="Index 1", amc="AMC A", score="88.0", model="index_fund"),
        expense_ratio_pct=0.18, holdings=basket_a, disclosure_month=fm,
    )
    strong_peer = CandidateFundOption(
        scheme_code="STRONG", scheme_name="Strong Flexi", amc_name="AMC B",
        asset_class="equity", sebi_category="Flexi Cap Fund",
        evaluation=_make_eval(code="STRONG", name="Strong Flexi", amc="AMC B", score="90.0"),
        expense_ratio_pct=0.55, holdings=basket_a, disclosure_month=fm,
    )
    # Very weak fund (45.0 vs 90.0 -> drops portfolio average quality by 22.5 pts > 12 pt guardrail!)
    weak_diverse = CandidateFundOption(
        scheme_code="WEAK", scheme_name="Weak Diverse Flexi", amc_name="AMC C",
        asset_class="equity", sebi_category="Flexi Cap Fund",
        evaluation=_make_eval(code="WEAK", name="Weak Diverse Flexi", amc="AMC C", score="45.0", rank=2),
        expense_ratio_pct=1.40, holdings=basket_b, disclosure_month=fm,
    )

    res = select_optimal_portfolio_combination(
        [
            SlotCandidatePool("s1", None, "Goal", "equity", "Index Fund - Nifty 50", Decimal("50"), [s1]),
            SlotCandidatePool("s2", None, "Goal", "equity", "Flexi Cap Fund", Decimal("50"), [strong_peer, weak_diverse]),
        ]
    )
    assert res.selected_by_slot["s2"].scheme_code == "STRONG"


# =====================================================================
# 3. END-TO-END PLANS API INTEGRATION TEST
# =====================================================================


@pytest.mark.asyncio
async def test_plans_api_end_to_end_overlap_analysis_and_amc_agnostic_selection() -> None:
    test_engine = build_engine(test=True)
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)

    async def _override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    # Seed:
    # - UTI Nifty 50 Index (120716) -> Index slot holding HDFC Bank, Reliance, Infosys, ICICI Bank
    # - BigBrand Flexi Cap (200001, HDFC Mutual Fund) -> Same stocks as Nifty 50 (100% overlap!)
    # - SmallAMC Flexi Cap (200002, Quantum Boutique Mutual Fund) -> Distinct stocks (0% overlap) & great consistency!
    sample_amfi = (
        "Scheme Code;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;"
        "Scheme Name;Plan;Option;Net Asset Value;Date\n\n"
        "Open Ended Schemes(Other Scheme - Index Funds)\n\n"
        "UTI Mutual Fund\n"
        "120716;INF789F01XA0;-;UTI Nifty 50 Index Fund;Direct Plan;Growth Option;175.0000;27-Nov-2026\n\n"
        "Open Ended Schemes(Equity Scheme - Flexi Cap Fund)\n\n"
        "HDFC Mutual Fund\n"
        "200001;INF179K01XX1;-;HDFC Closet Index Flexi Cap Fund;Direct Plan;Growth Option;190.0000;27-Nov-2026\n\n"
        "Quantum Boutique Mutual Fund\n"
        "200002;INF082J01XX2;-;Quantum Boutique True Diversified Flexi Cap Fund;Direct Plan;Growth Option;185.0000;27-Nov-2026\n"
    )

    fm = _fresh_month()
    async with session_factory() as seed_session:
        await sync_amfi_nav_master(seed_session, raw_text_override=sample_amfi)
        schemes = {
            s.amfi_scheme_code: s
            for s in (await seed_session.execute(select(MutualFundScheme))).scalars().all()
        }
        schemes["120716"].expense_ratio_pct = Decimal("0.18")
        schemes["200001"].expense_ratio_pct = Decimal("0.70")
        schemes["200002"].expense_ratio_pct = Decimal("0.55")

        start = date(2020, 1, 1)
        series_map = {
            "120716": _synthetic_nav(start, 6.8, 0.115, 0.02),
            "200001": _synthetic_nav(start, 6.8, 0.140, 0.03),
            "200002": _synthetic_nav(start, 6.8, 0.145, 0.02),
        }
        for code, pts in series_map.items():
            sc = schemes[code]
            sc.latest_nav_date = pts[-1][0]
            sc.latest_nav = pts[-1][1]
            seed_session.add_all([MFNavHistory(scheme_id=sc.id, nav_date=d, nav_value=v) for d, v in pts])

        # Seed underlying holdings for all 3 schemes
        nifty_holdings = [
            ("INE040A01034", "HDFC Bank Ltd", "Banks", "large", Decimal("25.00")),
            ("INE002A01018", "Reliance Industries Ltd", "Oil & Gas", "large", Decimal("25.00")),
            ("INE009A01021", "Infosys Ltd", "IT - Software", "large", Decimal("25.00")),
            ("INE090A01021", "ICICI Bank Ltd", "Banks", "large", Decimal("25.00")),
        ]
        diverse_holdings = [
            ("INE262H01021", "Persistent Systems Ltd", "IT - Software", "mid", Decimal("30.00")),
            ("INE148I01020", "Indian Hotels Co Ltd", "Consumer Services", "mid", Decimal("25.00")),
            ("INE326A01037", "Lupin Ltd", "Pharmaceuticals", "mid", Decimal("25.00")),
            ("INE472A01039", "Blue Star Ltd", "Consumer Durables", "small", Decimal("20.00")),
        ]
        for code, h_list in (("120716", nifty_holdings), ("200001", nifty_holdings), ("200002", diverse_holdings)):
            sid = schemes[code].id
            for isin, name, sec, cap, w in h_list:
                seed_session.add(
                    MFPortfolioHolding(
                        scheme_id=sid,
                        disclosure_month=fm,
                        instrument_isin=isin,
                        instrument_name=name,
                        asset_class="equity",
                        sector=sec,
                        market_cap_bucket=cap,
                        weight_pct=w,
                    )
                )
        await seed_session.commit()

    app.dependency_overrides[get_db_session] = _override_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            reg = await client.post(
                "/api/v1/auth/register",
                json={"email": "overlap@example.com", "password": "StrongPassword123", "full_name": "Overlap Tester"},
            )
            assert reg.status_code == 201
            csrf = {"X-CSRF-Token": client.cookies["csrf_token"]}

            await client.put(
                "/api/v1/profile",
                headers=csrf,
                json={
                    "dependants_count": 0,
                    "monthly_income_inr": "120000",
                    "monthly_expenses_inr": "40000",
                    "current_savings_inr": "150000",
                    "emergency_fund_inr": "300000",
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
                    "monthly_contribution_capacity_inr": "40000",
                    "priority": "essential",
                },
            )

            gen = await client.post("/api/v1/planner/generate", headers=csrf)
            assert gen.status_code == 201, gen.text
            plan = gen.json()["data"]

            flexi = next(i for i in plan["items"] if i["sebi_category"] == "Flexi Cap Fund")
            # Smaller AMC diversified fund (200002) beats giant AMC closet-index fund (200001)!
            assert flexi["candidate_scheme_code"] == "200002"

            div = plan["portfolio_diversification"]
            assert div is not None
            assert div["funds_with_holdings_count"] >= 2
            assert div["average_pairwise_overlap_pct"] == "0.00"
            assert div["market_cap_exposure"]["combined"]["large_pct"] != "0.00"
            assert div["market_cap_exposure"]["combined"]["mid_pct"] != "0.00"
            assert div["overall_asset_exposure"]["equity_pct"] == "100.00"
            assert "Retirement" in div["by_goal"]
            assert div["portfolio_selection"]["combinations_evaluated"] >= 1
    finally:
        app.dependency_overrides.clear()
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await test_engine.dispose()
