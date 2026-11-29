"""Objective Eligibility Filtering & Portfolio-Level Fund Combination Selector.

Cleanly separated from:
- `scoring.py` (individual category-specific fund evaluation)
- `overlap_analyzer.py` (stock overlap, sector concentration, market-cap & asset exposure)

Design Principles:
1. AMC-Agnostic Eligibility & Ranking:
   - Never rejects a fund because its AMC is small; never prefers a fund solely because
     its AMC is large or well-known.
   - Mandatory rejection criteria are objective, category-specific, and configurable.
2. Portfolio-Level Optimization:
   - Evaluates shortlisted candidates TOGETHER across all recommended slots.
   - Balances individual fund quality (52%), real underlying stock diversification (22%),
     sector & single-stock concentration control (14%), category-appropriate cost & tracking
     efficiency (7%), and AMC diversity strictly as a secondary tie-breaker (5%).
   - Missing holdings NEVER award fake diversification bonuses (neutral 50.0 score +
     explicit confidence caveat).
   - Quality guardrail prevents diversification from selecting fundamentally weak funds.
   - 100% deterministic for identical inputs.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.modules.planner.overlap_analyzer import (
    FundHoldingsInput,
    RawHoldingInput,
    analyze_portfolio_diversification,
)
from app.modules.planner.scoring import FundEvaluationResult

TWO_DP = Decimal("0.01")
ZERO = Decimal("0")


@dataclass(frozen=True)
class EligibilityConfig:
    """Configurable objective eligibility thresholds per category model (zero AMC bias)."""

    min_history_years_by_model: dict[str, float] = field(
        default_factory=lambda: {
            "index_fund": 3.0,
            "active_equity": 3.0,
            "debt_fund": 1.0,
            "gold_fund": 3.0,
            "hybrid_fund": 3.0,
        }
    )
    max_expense_ratio_by_model: dict[str, float] = field(
        default_factory=lambda: {
            "index_fund": 0.65,
            "active_equity": 2.00,
            "debt_fund": 1.25,
            "gold_fund": 1.00,
            "hybrid_fund": 1.75,
        }
    )
    max_tracking_error_by_model: dict[str, float] = field(
        default_factory=lambda: {
            "index_fund": 1.25,
            "gold_fund": 1.75,
        }
    )
    min_weight_coverage_pct: float = 40.0
    min_active_equity_benchmark_beat_pct: float = 30.0
    max_active_equity_negative_alpha_pct: float = -1.50
    min_sharpe_active_equity: float = -0.25


@dataclass(frozen=True)
class PortfolioSelectionConfig:
    """Configurable weights for portfolio-level combination scoring (sums to 100%)."""

    fund_quality_weight: float = 52.0
    overlap_diversification_weight: float = 22.0
    concentration_control_weight: float = 14.0
    cost_tracking_weight: float = 7.0
    amc_diversity_weight: float = 5.0  # Strictly secondary factor!
    max_quality_drop_vs_best: float = 12.0  # Guardrail: diversification cannot pick weak funds
    max_exact_combinations: int = 256
    shortlist_per_slot: int = 3


DEFAULT_ELIGIBILITY_CONFIG = EligibilityConfig()
DEFAULT_PORTFOLIO_SELECTION_CONFIG = PortfolioSelectionConfig()


@dataclass(frozen=True)
class CandidateFundOption:
    """A single evaluated candidate fund with its underlying holdings & metadata."""

    scheme_code: str
    scheme_name: str
    amc_name: str | None
    asset_class: str
    sebi_category: str
    evaluation: FundEvaluationResult
    expense_ratio_pct: float | None = None
    tracking_error_3y: float | None = None
    tracking_difference_3y: float | None = None
    benchmark_alpha_3y: float | None = None
    sharpe_3y: float | None = None
    rolling_3y_benchmark_beat_pct: float | None = None
    holdings: list[RawHoldingInput] = field(default_factory=list)
    disclosure_month: date | None = None
    data_source: str | None = None
    last_updated: str | None = None


@dataclass(frozen=True)
class RejectedCandidate:
    scheme_code: str
    scheme_name: str
    amc_name: str | None
    reasons: list[str]


@dataclass(frozen=True)
class EligibilityFilterResult:
    eligible: list[CandidateFundOption]
    rejected: list[RejectedCandidate]
    fallback_used: bool
    note: str | None = None


@dataclass(frozen=True)
class SlotCandidatePool:
    """One category slot in a plan (e.g. Flexi Cap Fund @ 40% weight) with its shortlisted candidates."""

    slot_id: str
    goal_id: str | None
    goal_name: str
    asset_class: str
    sebi_category: str
    allocation_weight_pct: Decimal  # Actual recommended portfolio weight (or monthly amount)
    candidates: list[CandidateFundOption]
    rejected_candidates: list[RejectedCandidate] = field(default_factory=list)


@dataclass(frozen=True)
class PortfolioCombinationResult:
    selected_by_slot: dict[str, CandidateFundOption]
    alternatives_by_slot: dict[str, list[CandidateFundOption]]
    composite_score: Decimal
    component_scores: dict[str, str]
    diversification_analysis: dict[str, Any]
    combinations_evaluated: int
    selection_summary: str
    selection_reasons_by_slot: dict[str, list[str]]
    rejected_summary: list[dict[str, Any]]
    methodology: dict[str, Any]


def check_candidate_eligibility(
    candidate: CandidateFundOption,
    config: EligibilityConfig = DEFAULT_ELIGIBILITY_CONFIG,
) -> list[str]:
    """Return list of mandatory eligibility failure reasons (empty = eligible). Zero AMC bias."""
    reasons: list[str] = []
    ev = candidate.evaluation
    model_id = ev.category_model

    # 1. Operating history check (when history is tracked)
    min_hist = config.min_history_years_by_model.get(model_id, 3.0)
    hist_yrs = float(ev.history_years)
    if hist_yrs < min_hist:
        reasons.append(
            f"Insufficient operating history ({hist_yrs:.1f} yrs < {min_hist:.1f} yrs minimum for {model_id})."
        )

    # 2. Data completeness / reliability check
    cov_pct = float(ev.weight_coverage_pct)
    if cov_pct < config.min_weight_coverage_pct:
        reasons.append(
            f"Inadequate quantitative metric coverage ({cov_pct:.1f}% < {config.min_weight_coverage_pct:.0f}% minimum)."
        )

    # 3. Excessive expense ratio relative to category peers
    max_ter = config.max_expense_ratio_by_model.get(model_id)
    if max_ter is not None and candidate.expense_ratio_pct is not None:
        if candidate.expense_ratio_pct > max_ter:
            reasons.append(
                f"Excessive expense ratio ({candidate.expense_ratio_pct:.2f}% > {max_ter:.2f}% category threshold)."
            )

    # 4. Inconsistent tracking quality (ONLY for index/gold funds — never active equity!)
    max_te = config.max_tracking_error_by_model.get(model_id)
    if max_te is not None and candidate.tracking_error_3y is not None:
        if candidate.tracking_error_3y > max_te:
            reasons.append(
                f"Inconsistent benchmark tracking (3Y tracking error {candidate.tracking_error_3y:.2f}% > {max_te:.2f}% limit)."
            )

    # 5. Persistent benchmark underperformance (ONLY for active equity!)
    if model_id == "active_equity":
        if (
            candidate.rolling_3y_benchmark_beat_pct is not None
            and candidate.rolling_3y_benchmark_beat_pct < config.min_active_equity_benchmark_beat_pct
            and candidate.benchmark_alpha_3y is not None
            and candidate.benchmark_alpha_3y < config.max_active_equity_negative_alpha_pct
        ):
            reasons.append(
                f"Persistent benchmark underperformance (beat benchmark in only "
                f"{candidate.rolling_3y_benchmark_beat_pct:.1f}% of 3Y windows; alpha {candidate.benchmark_alpha_3y:+.2f}%)."
            )

    # 6. Poor risk-adjusted performance (active equity & hybrid)
    if model_id in ("active_equity", "hybrid_fund") and candidate.sharpe_3y is not None:
        if candidate.sharpe_3y < config.min_sharpe_active_equity:
            reasons.append(
                f"Poor risk-adjusted performance (3Y Sharpe {candidate.sharpe_3y:.2f} < {config.min_sharpe_active_equity:.2f})."
            )

    return reasons


def filter_eligible_candidates(
    candidates: list[CandidateFundOption],
    *,
    config: EligibilityConfig = DEFAULT_ELIGIBILITY_CONFIG,
    allow_fallback_if_all_rejected: bool = True,
) -> EligibilityFilterResult:
    """Apply objective mandatory eligibility filters before portfolio-level selection.

    Guarantees:
    - Zero AMC size/brand preference.
    - Rejected funds are excluded whenever at least one eligible peer exists.
    - Deterministically sorted by individual overall_score desc, then scheme_code asc.
    """
    ordered = sorted(
        candidates,
        key=lambda c: (-float(c.evaluation.overall_score), c.scheme_code),
    )
    eligible: list[CandidateFundOption] = []
    rejected: list[RejectedCandidate] = []

    for c in ordered:
        failures = check_candidate_eligibility(c, config)
        if failures:
            rejected.append(
                RejectedCandidate(
                    scheme_code=c.scheme_code,
                    scheme_name=c.scheme_name,
                    amc_name=c.amc_name,
                    reasons=failures,
                )
            )
        else:
            eligible.append(c)

    if eligible:
        return EligibilityFilterResult(
            eligible=eligible,
            rejected=rejected,
            fallback_used=False,
            note=None,
        )

    if allow_fallback_if_all_rejected and ordered:
        # Graceful degradation when local catalog has no schemes meeting strict multi-year history yet
        return EligibilityFilterResult(
            eligible=ordered[:3],
            rejected=rejected,
            fallback_used=True,
            note=(
                "No candidate met all strict eligibility thresholds (e.g. limited cached NAV history); "
                "falling back to highest-ranked available Direct Growth candidates with explicit caution."
            ),
        )

    return EligibilityFilterResult(
        eligible=[],
        rejected=rejected,
        fallback_used=False,
        note="No eligible candidates passed mandatory filters.",
    )


def _score_cost_and_tracking(
    selected: list[tuple[SlotCandidatePool, CandidateFundOption]],
    total_weight: Decimal,
) -> float:
    """Category-appropriate cost & tracking efficiency score (0..100)."""
    if not selected or total_weight <= ZERO:
        return 50.0

    weighted_sum = 0.0
    weight_used = 0.0
    for slot, cand in selected:
        w = float(slot.allocation_weight_pct / total_weight)
        model_id = cand.evaluation.category_model
        sub_scores: list[float] = []

        if cand.expense_ratio_pct is not None:
            ter_ceiling = DEFAULT_ELIGIBILITY_CONFIG.max_expense_ratio_by_model.get(model_id, 1.50)
            ter_score = max(0.0, min(100.0, (1.0 - cand.expense_ratio_pct / max(ter_ceiling, 0.25)) * 100.0))
            sub_scores.append(ter_score)

        # Tracking error & tracking difference apply strictly to index & gold funds
        if model_id in ("index_fund", "gold_fund"):
            if cand.tracking_error_3y is not None:
                te_score = max(0.0, min(100.0, (1.0 - cand.tracking_error_3y / 1.50) * 100.0))
                sub_scores.append(te_score)
            if cand.tracking_difference_3y is not None:
                td_score = max(0.0, min(100.0, (1.0 - abs(cand.tracking_difference_3y) / 1.50) * 100.0))
                sub_scores.append(td_score)

        if sub_scores:
            weighted_sum += w * (sum(sub_scores) / len(sub_scores))
            weight_used += w

    if weight_used <= 0:
        return 50.0
    return round(weighted_sum / weight_used, 2)


def _score_combination(
    combo: list[tuple[SlotCandidatePool, CandidateFundOption]],
    *,
    config: PortfolioSelectionConfig,
    stock_enrichment_by_isin: dict[str, dict[str, str | None]] | None = None,
    as_of_date: date | None = None,
) -> tuple[float, dict[str, float], dict[str, Any]]:
    """Compute composite portfolio score and full diversification report for one combination."""
    total_w = sum((slot.allocation_weight_pct for slot, _ in combo), ZERO)
    if total_w <= ZERO:
        total_w = Decimal(len(combo) or 1)

    # 1. Allocation-weighted Individual Fund Quality Score (0..100)
    quality_score = sum(
        float(cand.evaluation.overall_score)
        * float((slot.allocation_weight_pct if slot.allocation_weight_pct > ZERO else Decimal("1")) / total_w)
        for slot, cand in combo
    )

    # 2. Build holdings inputs & run Portfolio Overlap Analyzer
    holdings_inputs = [
        FundHoldingsInput(
            scheme_code=cand.scheme_code,
            scheme_name=cand.scheme_name,
            amc_name=cand.amc_name,
            asset_class=cand.asset_class,
            sebi_category=cand.sebi_category,
            portfolio_weight_pct=(
                (slot.allocation_weight_pct / total_w) * Decimal("100")
                if slot.allocation_weight_pct > ZERO
                else Decimal("100") / Decimal(len(combo))
            ),
            holdings=cand.holdings,
            disclosure_month=cand.disclosure_month,
            data_source=cand.data_source,
            last_updated=cand.last_updated,
            history_years=float(cand.evaluation.history_years),
        )
        for slot, cand in combo
    ]
    div = analyze_portfolio_diversification(
        holdings_inputs,
        stock_enrichment_by_isin=stock_enrichment_by_isin,
        as_of_date=as_of_date,
    )

    # 3. Stock Overlap Diversification Score (0..100)
    # Neutral 50.0 when pairwise overlap cannot be computed (missing holdings NEVER award a free 100!)
    avg_ov_str = div.get("average_pairwise_overlap_pct")
    highest_pair = div.get("highest_overlapping_pair")
    rep_exp_str = div.get("repeated_stock_exposure_pct")
    if avg_ov_str is not None and highest_pair is not None:
        avg_ov = float(avg_ov_str)
        max_ov = float(highest_pair["overlap_pct"])
        rep_exp = float(rep_exp_str) if rep_exp_str is not None else avg_ov
        # Penalize both high max-pair overlap and overall repeated stock exposure
        overlap_penalty = (0.50 * max_ov) + (0.30 * avg_ov) + (0.20 * min(100.0, rep_exp))
        overlap_div_score = max(0.0, min(100.0, 100.0 - overlap_penalty))
    else:
        overlap_div_score = 50.0

    # 4. Sector & Single-Stock Concentration Control Score (0..100)
    funds_with_h = int(div.get("funds_with_holdings_count", 0))
    if funds_with_h > 0:
        conc_score = 100.0
        disprop = div["sector_analysis"]["disproportionate_sectors"]
        conc_score -= len(disprop) * 18.0
        top_stocks = div.get("top_combined_holdings") or []
        if top_stocks:
            max_stock_w = float(top_stocks[0]["combined_portfolio_exposure_pct"])
            if max_stock_w > 10.0:
                conc_score -= (max_stock_w - 10.0) * 4.0
        # Slight penalty for stale holdings so fresh reliable portfolios win close ties
        stale_funds = sum(
            1 for fs in div["fund_holdings_status"] if fs["freshness"] == "stale"
        )
        conc_score -= stale_funds * 5.0
        concentration_score = max(0.0, min(100.0, conc_score))
    else:
        concentration_score = 50.0

    # 5. Category-Appropriate Cost & Tracking Score (0..100)
    cost_tracking_score = _score_cost_and_tracking(combo, total_w)

    # 6. Secondary AMC Diversity Score (0..100, ONLY 5% weight!)
    distinct_schemes = {cand.scheme_code: cand for _, cand in combo}
    distinct_amcs = {
        (cand.amc_name or cand.scheme_code).strip().lower()
        for cand in distinct_schemes.values()
    }
    amc_div_score = (
        (len(distinct_amcs) / len(distinct_schemes)) * 100.0
        if len(distinct_schemes) > 1
        else 100.0
    )

    total_cfg_w = (
        config.fund_quality_weight
        + config.overlap_diversification_weight
        + config.concentration_control_weight
        + config.cost_tracking_weight
        + config.amc_diversity_weight
    )
    composite = (
        quality_score * config.fund_quality_weight
        + overlap_div_score * config.overlap_diversification_weight
        + concentration_score * config.concentration_control_weight
        + cost_tracking_score * config.cost_tracking_weight
        + amc_div_score * config.amc_diversity_weight
    ) / total_cfg_w

    components = {
        "fund_quality": round(quality_score, 2),
        "overlap_diversification": round(overlap_div_score, 2),
        "concentration_control": round(concentration_score, 2),
        "cost_tracking": round(cost_tracking_score, 2),
        "amc_diversity_secondary": round(amc_div_score, 2),
    }
    return round(composite, 4), components, div


def select_optimal_portfolio_combination(
    slots: list[SlotCandidatePool],
    *,
    config: PortfolioSelectionConfig = DEFAULT_PORTFOLIO_SELECTION_CONFIG,
    stock_enrichment_by_isin: dict[str, dict[str, str | None]] | None = None,
    as_of_date: date | None = None,
) -> PortfolioCombinationResult:
    """Select the best overall combination of funds across all recommended slots.

    - Evaluates combinations jointly for fund quality, stock overlap, sector/cap concentration,
      category-appropriate cost/tracking, and secondary AMC diversity.
    - Enforces a quality floor so diversification never selects fundamentally poor funds.
    - Deterministic for identical inputs.
    """
    active_slots = [s for s in slots if s.candidates]
    rejected_summary = [
        {
            "slot_id": s.slot_id,
            "sebi_category": s.sebi_category,
            "scheme_code": r.scheme_code,
            "scheme_name": r.scheme_name,
            "amc_name": r.amc_name,
            "reasons": r.reasons,
        }
        for s in slots
        for r in s.rejected_candidates
    ]

    if not active_slots:
        empty_div = analyze_portfolio_diversification([], as_of_date=as_of_date)
        return PortfolioCombinationResult(
            selected_by_slot={},
            alternatives_by_slot={},
            composite_score=ZERO,
            component_scores={},
            diversification_analysis=empty_div,
            combinations_evaluated=0,
            selection_summary="No eligible candidate funds available to form a portfolio.",
            selection_reasons_by_slot={},
            rejected_summary=rejected_summary,
            methodology=_selector_methodology(config),
        )

    # Cap each slot to top K shortlisted candidates (deterministically sorted by score desc, code asc)
    shortlisted: list[tuple[SlotCandidatePool, list[CandidateFundOption]]] = []
    total_cartesian = 1
    for slot in active_slots:
        top_k = sorted(
            slot.candidates,
            key=lambda c: (-float(c.evaluation.overall_score), c.scheme_code),
        )[: config.shortlist_per_slot]
        shortlisted.append((slot, top_k))
        total_cartesian *= len(top_k)

    # Baseline: highest-individual-quality combination (used for quality-floor guardrail & comparison)
    baseline_combo = [(slot, cands[0]) for slot, cands in shortlisted]
    baseline_score, baseline_components, baseline_div = _score_combination(
        baseline_combo,
        config=config,
        stock_enrichment_by_isin=stock_enrichment_by_isin,
        as_of_date=as_of_date,
    )
    max_quality = baseline_components["fund_quality"]
    quality_floor = max_quality - config.max_quality_drop_vs_best

    best_combo = baseline_combo
    best_score = baseline_score
    best_components = baseline_components
    best_div = baseline_div
    best_tie_key = tuple(c.scheme_code for _, c in baseline_combo)
    combos_evaluated = 1

    if total_cartesian <= config.max_exact_combinations:
        # Exact deterministic Cartesian evaluation across all shortlisted combinations
        slot_objs = [s for s, _ in shortlisted]
        cand_lists = [cands for _, cands in shortlisted]
        combos_evaluated = 0
        for choice in itertools.product(*cand_lists):
            combo = list(zip(slot_objs, choice, strict=True))
            score, comps, div = _score_combination(
                combo,
                config=config,
                stock_enrichment_by_isin=stock_enrichment_by_isin,
                as_of_date=as_of_date,
            )
            combos_evaluated += 1
            if comps["fund_quality"] < quality_floor:
                continue
            tie_key = tuple(c.scheme_code for _, c in combo)
            if (score > best_score + 1e-6) or (
                abs(score - best_score) <= 1e-6 and tie_key < best_tie_key
            ):
                best_combo = combo
                best_score = score
                best_components = comps
                best_div = div
                best_tie_key = tie_key
    else:
        # Deterministic coordinate ascent (2 passes) for very large multi-goal plans
        current = list(baseline_combo)
        for _ in range(2):
            improved = False
            for idx, (slot, cands) in enumerate(shortlisted):
                for cand in cands:
                    if cand.scheme_code == current[idx][1].scheme_code:
                        continue
                    trial = list(current)
                    trial[idx] = (slot, cand)
                    score, comps, div = _score_combination(
                        trial,
                        config=config,
                        stock_enrichment_by_isin=stock_enrichment_by_isin,
                        as_of_date=as_of_date,
                    )
                    combos_evaluated += 1
                    if comps["fund_quality"] < quality_floor:
                        continue
                    tie_key = tuple(c.scheme_code for _, c in trial)
                    if (score > best_score + 1e-6) or (
                        abs(score - best_score) <= 1e-6 and tie_key < best_tie_key
                    ):
                        best_combo = trial
                        best_score = score
                        best_components = comps
                        best_div = div
                        best_tie_key = tie_key
                        current = trial
                        improved = True
            if not improved:
                break

    selected_by_slot: dict[str, CandidateFundOption] = {}
    alternatives_by_slot: dict[str, list[CandidateFundOption]] = {}
    selection_reasons_by_slot: dict[str, list[str]] = {}

    for (slot, chosen), (_, all_cands) in zip(best_combo, shortlisted, strict=True):
        selected_by_slot[slot.slot_id] = chosen
        alts = [c for c in all_cands if c.scheme_code != chosen.scheme_code][:2]
        alternatives_by_slot[slot.slot_id] = alts
        reasons: list[str] = []
        top_individual = all_cands[0]
        if chosen.scheme_code != top_individual.scheme_code:
            reasons.append(
                f"Selected over individual Rank #1 ({top_individual.scheme_name}) to improve "
                f"portfolio-level diversification and lower stock/sector overlap across recommended funds."
            )
        else:
            reasons.append(
                f"Rank #1 in {slot.sebi_category} ({chosen.evaluation.overall_score:.1f}/100) "
                "and fits cleanly into the combined portfolio."
            )
        selection_reasons_by_slot[slot.slot_id] = reasons

    # Build concise portfolio-level selection summary
    changed_count = sum(
        1
        for (_, chosen), (_, base) in zip(best_combo, baseline_combo, strict=True)
        if chosen.scheme_code != base.scheme_code
    )
    if changed_count > 0:
        base_ov = baseline_div.get("average_pairwise_overlap_pct")
        best_ov = best_div.get("average_pairwise_overlap_pct")
        ov_note = (
            f" reducing average pairwise stock overlap from {base_ov}% to {best_ov}%"
            if base_ov is not None and best_ov is not None
            else ""
        )
        summary = (
            f"Evaluated {combos_evaluated} fund combination(s) across {len(active_slots)} slot(s). "
            f"Adjusted {changed_count} slot(s) from naive individual rank-1 picks{ov_note} "
            f"while preserving strong fund quality ({best_components['fund_quality']:.1f}/100)."
        )
    else:
        summary = (
            f"Evaluated {combos_evaluated} fund combination(s) across {len(active_slots)} slot(s). "
            f"The selected combination achieves the strongest balance of fund quality "
            f"({best_components['fund_quality']:.1f}/100) and portfolio diversification."
        )

    # Embed portfolio-level optimization metadata inside diversification_analysis for API/UI transparency
    enriched_div = dict(best_div)
    enriched_div["portfolio_selection"] = {
        "composite_score": f"{Decimal(str(best_score)).quantize(TWO_DP, rounding=ROUND_HALF_UP):.2f}",
        "component_scores": {k: f"{v:.1f}" for k, v in best_components.items()},
        "combinations_evaluated": combos_evaluated,
        "slots_adjusted_for_diversification": changed_count,
        "selection_summary": summary,
        "rejected_candidates_count": len(rejected_summary),
        "rejected_candidates": rejected_summary[:15],
        "methodology": _selector_methodology(config),
    }

    return PortfolioCombinationResult(
        selected_by_slot=selected_by_slot,
        alternatives_by_slot=alternatives_by_slot,
        composite_score=Decimal(str(best_score)).quantize(TWO_DP, rounding=ROUND_HALF_UP),
        component_scores={k: f"{v:.1f}" for k, v in best_components.items()},
        diversification_analysis=enriched_div,
        combinations_evaluated=combos_evaluated,
        selection_summary=summary,
        selection_reasons_by_slot=selection_reasons_by_slot,
        rejected_summary=rejected_summary,
        methodology=_selector_methodology(config),
    )


def _selector_methodology(config: PortfolioSelectionConfig) -> dict[str, Any]:
    return {
        "weights_pct": {
            "fund_quality_and_suitability": config.fund_quality_weight,
            "stock_overlap_diversification": config.overlap_diversification_weight,
            "sector_and_stock_concentration_control": config.concentration_control_weight,
            "cost_and_tracking_efficiency": config.cost_tracking_weight,
            "amc_diversity_secondary": config.amc_diversity_weight,
        },
        "amc_policy": (
            "AMC diversity is strictly a 5% secondary tie-breaker. Smaller AMCs are evaluated on "
            "identical objective criteria, and a same-AMC fund with better quality or lower real stock "
            "overlap always wins over a weaker or heavily overlapping fund from a different AMC."
        ),
        "quality_guardrail": (
            f"Portfolio diversification never overrides mandatory eligibility checks and cannot reduce "
            f"average fund quality by more than {config.max_quality_drop_vs_best:.0f} points below the top-ranked combination."
        ),
    }
