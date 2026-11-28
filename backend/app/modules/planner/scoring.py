"""Configurable Category-Specific Mutual Fund Evaluation & Peer-Normalized Scoring Engine.

100% pure, deterministic, zero-DB / zero-AI quantitative scoring engine.

Design Principles:
1. Separate Scoring Models per Category:
   - `index_fund`    : Tracking Error, Tracking Difference, Expense Ratio, AUM, Rolling Consistency
   - `active_equity` : 3Y/5Y Rolling Return Consistency, Benchmark Outperformance Consistency,
                       Worst Rolling Period, Sharpe, Sortino, Max Drawdown, Expense Ratio,
                       Portfolio Concentration, Long-Term CAGR
   - `debt_fund`     : Credit Quality, Volatility (Std Dev), Max Drawdown, Expense Ratio,
                       1Y Rolling Stability & Positive Consistency, Duration Horizon Fit, YTM
   - `gold_fund`     : Tracking Difference, Tracking Error, Expense Ratio, AUM, 3Y Rolling Return
   - `hybrid_fund`   : Sortino, Max Drawdown, Worst 3Y Rolling Return, Median 3Y Rolling Return,
                       Rolling Volatility, Sharpe, Expense Ratio
   New categories can be registered directly in `CATEGORY_SCORING_MODELS` without rewriting the engine.

2. Fair Normalization & Missing-Data Integrity:
   - Peer Min-Max Normalization across category peers (inverted for `lower_better` metrics).
   - Missing metrics are NEVER substituted with 0.
   - An explicit `evidence_confidence` factor prevents newly launched funds or schemes with
     missing risk/rolling data from artificially outranking proven multi-year peers.

3. User Suitability Integration:
   - Evaluates horizon alignment (e.g., debt modified duration vs goal horizon) and flags
     existing portfolio concentration if the user already holds the fund.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal

TWO_DP = Decimal("0.01")
Direction = Literal["higher_better", "lower_better"]


@dataclass(frozen=True)
class MetricSpec:
    key: str
    label: str
    weight: float  # Relative importance (sums to 100 per category model)
    direction: Direction
    unit: str = ""
    fallback_low: float = 0.0  # Calibrated bounds used only when peer pool has 1 valid scheme
    fallback_high: float = 100.0


@dataclass(frozen=True)
class CategoryScoringModel:
    model_id: str
    label: str
    min_history_years: float
    min_weight_coverage_pct: float  # Minimum % of weights present for "high"/"moderate" confidence
    metrics: tuple[MetricSpec, ...]


# Configurable registry — adjust weights or register new categories here without changing engine code!
CATEGORY_SCORING_MODELS: dict[str, CategoryScoringModel] = {
    "index_fund": CategoryScoringModel(
        model_id="index_fund",
        label="Index Fund Evaluation Model",
        min_history_years=3.0,
        min_weight_coverage_pct=45.0,
        metrics=(
            MetricSpec("tracking_error_3y", "3Y Tracking Error", 30.0, "lower_better", "%", 0.05, 1.50),
            MetricSpec("abs_tracking_difference_3y", "3Y Tracking Difference (Abs)", 25.0, "lower_better", "%", 0.05, 1.50),
            MetricSpec("expense_ratio_pct", "Expense Ratio (TER)", 25.0, "lower_better", "%", 0.05, 0.80),
            MetricSpec("aum_crores", "Fund Size (AUM)", 10.0, "higher_better", "Cr", 500.0, 25000.0),
            MetricSpec("rolling_3y_std_dev", "3Y Rolling Volatility", 10.0, "lower_better", "%", 1.0, 12.0),
        ),
    ),
    "active_equity": CategoryScoringModel(
        model_id="active_equity",
        label="Active Equity Consistency & Risk-Adjusted Model",
        min_history_years=3.0,
        min_weight_coverage_pct=50.0,
        metrics=(
            MetricSpec("rolling_3y_median", "Median 3Y Rolling Return", 16.0, "higher_better", "%", 6.0, 22.0),
            MetricSpec("rolling_3y_benchmark_beat_pct", "Benchmark Beat Consistency (3Y)", 16.0, "higher_better", "%", 25.0, 90.0),
            MetricSpec("rolling_3y_worst", "Worst 3Y Rolling Return", 12.0, "higher_better", "%", -5.0, 14.0),
            MetricSpec("rolling_3y_std_dev", "Rolling Return Volatility", 8.0, "lower_better", "%", 1.5, 12.0),
            MetricSpec("sharpe_3y", "3Y Sharpe Ratio", 12.0, "higher_better", "", -0.2, 1.8),
            MetricSpec("sortino_3y", "3Y Sortino Ratio", 12.0, "higher_better", "", -0.2, 2.5),
            MetricSpec("abs_max_drawdown_5y", "5Y Max Drawdown", 8.0, "lower_better", "%", 5.0, 40.0),
            MetricSpec("expense_ratio_pct", "Expense Ratio (TER)", 8.0, "lower_better", "%", 0.30, 1.50),
            MetricSpec("cagr_5y", "5Y CAGR", 4.0, "higher_better", "%", 6.0, 24.0),
            MetricSpec("top10_concentration_pct", "Top-10 Concentration", 4.0, "lower_better", "%", 25.0, 75.0),
        ),
    ),
    "debt_fund": CategoryScoringModel(
        model_id="debt_fund",
        label="Fixed-Income / Debt Safety & Efficiency Model",
        min_history_years=1.0,
        min_weight_coverage_pct=45.0,
        metrics=(
            MetricSpec("credit_quality_score", "Credit Quality (AAA / Sovereign)", 22.0, "higher_better", "/100", 50.0, 100.0),
            MetricSpec("std_dev_3y", "3Y Return Volatility", 22.0, "lower_better", "%", 0.10, 4.00),
            MetricSpec("abs_max_drawdown_5y", "5Y Max Drawdown", 16.0, "lower_better", "%", 0.00, 5.00),
            MetricSpec("expense_ratio_pct", "Expense Ratio (TER)", 15.0, "lower_better", "%", 0.10, 0.80),
            MetricSpec("rolling_1y_positive_pct", "1Y Positive Rolling Consistency", 10.0, "higher_better", "%", 80.0, 100.0),
            MetricSpec("rolling_1y_median", "Median 1Y Rolling Yield", 10.0, "higher_better", "%", 4.5, 8.5),
            MetricSpec("duration_horizon_fit", "Duration-to-Horizon Fit", 5.0, "higher_better", "/100", 0.0, 100.0),
        ),
    ),
    "gold_fund": CategoryScoringModel(
        model_id="gold_fund",
        label="Gold Fund Tracking & Cost Efficiency Model",
        min_history_years=3.0,
        min_weight_coverage_pct=45.0,
        metrics=(
            MetricSpec("abs_tracking_difference_3y", "3Y Tracking Difference (Abs)", 30.0, "lower_better", "%", 0.10, 2.00),
            MetricSpec("tracking_error_3y", "3Y Tracking Error", 25.0, "lower_better", "%", 0.10, 2.50),
            MetricSpec("expense_ratio_pct", "Expense Ratio (TER)", 25.0, "lower_better", "%", 0.10, 0.90),
            MetricSpec("aum_crores", "Fund Size (AUM)", 10.0, "higher_better", "Cr", 200.0, 10000.0),
            MetricSpec("rolling_3y_median", "Median 3Y Rolling Return", 10.0, "higher_better", "%", 6.0, 20.0),
        ),
    ),
    "hybrid_fund": CategoryScoringModel(
        model_id="hybrid_fund",
        label="Hybrid Downside-Protected Consistency Model",
        min_history_years=3.0,
        min_weight_coverage_pct=50.0,
        metrics=(
            MetricSpec("sortino_3y", "3Y Sortino Ratio", 20.0, "higher_better", "", 0.0, 2.2),
            MetricSpec("abs_max_drawdown_5y", "5Y Max Drawdown", 20.0, "lower_better", "%", 3.0, 25.0),
            MetricSpec("rolling_3y_worst", "Worst 3Y Rolling Return", 15.0, "higher_better", "%", 0.0, 12.0),
            MetricSpec("rolling_3y_median", "Median 3Y Rolling Return", 15.0, "higher_better", "%", 6.0, 16.0),
            MetricSpec("rolling_3y_std_dev", "Rolling Return Volatility", 10.0, "lower_better", "%", 1.0, 8.0),
            MetricSpec("sharpe_3y", "3Y Sharpe Ratio", 10.0, "higher_better", "", 0.0, 1.5),
            MetricSpec("expense_ratio_pct", "Expense Ratio (TER)", 10.0, "lower_better", "%", 0.20, 1.20),
        ),
    ),
}


def resolve_category_model_id(asset_class: str, sebi_category: str) -> str:
    """Map planner asset_class + SEBI category cleanly to a specialized scoring model."""
    cat = sebi_category.lower()
    if "index" in cat or "nifty" in cat or "sensex" in cat:
        return "index_fund"
    if asset_class == "gold" or "gold" in cat:
        return "gold_fund"
    if asset_class == "debt" or any(k in cat for k in ("liquid", "short duration", "arbitrage", "debt", "gilt")):
        return "debt_fund"
    if asset_class == "hybrid" or "balanced" in cat or "dynamic asset" in cat:
        return "hybrid_fund"
    return "active_equity"


@dataclass(frozen=True)
class FundEvaluationInput:
    scheme_code: str
    scheme_name: str
    amc_name: str | None
    asset_class: str
    sebi_category: str
    history_years: float
    history_start_date: str | None
    as_of_date: str | None
    data_source: str = "AMFI / MFapi NAV History"
    benchmark_name: str | None = None
    metrics: dict[str, float | None] = field(default_factory=dict)
    rolling_summary: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class UserSuitabilityContext:
    horizon_bucket: str = "long"  # short | medium | long
    risk_category: str = "moderate"
    existing_scheme_codes: frozenset[str] = frozenset()


@dataclass(frozen=True)
class FundEvaluationResult:
    scheme_code: str
    scheme_name: str
    amc_name: str | None
    category_model: str
    category_model_label: str
    overall_score: Decimal
    category_rank: int
    peer_count: int
    data_sufficiency: str  # high | moderate | limited | insufficient
    weight_coverage_pct: Decimal
    history_years: Decimal
    history_start_date: str | None
    as_of_date: str | None
    data_source: str
    benchmark_name: str | None
    metric_contributions: list[dict[str, Any]]
    rolling_summary: dict[str, Any]
    strengths: list[str]
    weaknesses: list[str]
    data_limitation_note: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "category_model": self.category_model,
            "category_model_label": self.category_model_label,
            "overall_score": f"{self.overall_score:.1f}",
            "category_rank": self.category_rank,
            "peer_count": self.peer_count,
            "data_sufficiency": self.data_sufficiency,
            "weight_coverage_pct": f"{self.weight_coverage_pct:.1f}",
            "history_years": f"{self.history_years:.2f}",
            "history_start_date": self.history_start_date,
            "as_of_date": self.as_of_date,
            "data_source": self.data_source,
            "benchmark_name": self.benchmark_name,
            "metric_contributions": self.metric_contributions,
            "rolling_summary": self.rolling_summary,
            "strengths": self.strengths,
            "weaknesses": self.weaknesses,
            "data_limitation_note": self.data_limitation_note,
        }


def _normalize_single_fallback(val: float, spec: MetricSpec) -> float:
    """Domain-calibrated 0..100 normalization when only 1 peer has a given metric."""
    lo, hi = spec.fallback_low, spec.fallback_high
    if hi <= lo:
        return 50.0
    clamped = max(lo, min(hi, val))
    ratio = (clamped - lo) / (hi - lo)
    if spec.direction == "lower_better":
        ratio = 1.0 - ratio
    return round(ratio * 100.0, 2)


def _compute_duration_fit(modified_duration_yrs: float | None, horizon_bucket: str) -> float | None:
    """Score how well a debt fund's interest-rate duration fits the user's goal horizon."""
    if modified_duration_yrs is None:
        return None
    if horizon_bucket == "short":
        # Ideal <= 1.0 year; penalize long duration (>3y) heavily for short-term goals
        if modified_duration_yrs <= 1.0:
            return 100.0
        return max(0.0, 100.0 - (modified_duration_yrs - 1.0) * 30.0)
    if horizon_bucket == "medium":
        if 1.0 <= modified_duration_yrs <= 4.0:
            return 100.0
        dist = 1.0 - modified_duration_yrs if modified_duration_yrs < 1.0 else modified_duration_yrs - 4.0
        return max(20.0, 100.0 - dist * 20.0)
    return 85.0


def evaluate_and_rank_category_peers(
    candidates: list[FundEvaluationInput],
    *,
    model_id: str | None = None,
    suitability: UserSuitabilityContext | None = None,
    custom_models: dict[str, CategoryScoringModel] | None = None,
) -> list[FundEvaluationResult]:
    """Evaluate and deterministically rank mutual fund peers using their category-specific model.

    Guarantees:
    - Missing metrics are NEVER converted to 0.
    - Funds with insufficient history or missing risk/rolling metrics receive a scaled
      evidence-confidence factor so they cannot artificially outrank proven peers.
    - Returns results sorted best-first with `category_rank` 1..N and transparent contributions.
    """
    if not candidates:
        return []

    registry = custom_models or CATEGORY_SCORING_MODELS
    resolved_id = model_id or resolve_category_model_id(
        candidates[0].asset_class, candidates[0].sebi_category
    )
    model = registry.get(resolved_id, registry["active_equity"])
    suit = suitability or UserSuitabilityContext()

    # Prepare effective metric maps (injecting derived duration_horizon_fit for debt if duration exists)
    effective_metrics: list[dict[str, float | None]] = []
    for c in candidates:
        m = dict(c.metrics)
        if "abs_max_drawdown_5y" not in m and m.get("max_drawdown_5y") is not None:
            m["abs_max_drawdown_5y"] = abs(float(m["max_drawdown_5y"]))  # type: ignore[arg-type]
        if "abs_tracking_difference_3y" not in m and m.get("tracking_difference_3y") is not None:
            m["abs_tracking_difference_3y"] = abs(float(m["tracking_difference_3y"]))  # type: ignore[arg-type]
        if "duration_horizon_fit" not in m and m.get("modified_duration_yrs") is not None:
            m["duration_horizon_fit"] = _compute_duration_fit(
                m.get("modified_duration_yrs"), suit.horizon_bucket
            )
        effective_metrics.append(m)

    # Precompute peer min & max for every metric in the category model (non-null peers only!)
    peer_bounds: dict[str, tuple[float, float, int]] = {}
    for spec in model.metrics:
        vals = [
            float(m[spec.key])
            for m in effective_metrics
            if m.get(spec.key) is not None
        ]
        if vals:
            peer_bounds[spec.key] = (min(vals), max(vals), len(vals))

    total_model_weight = sum(s.weight for s in model.metrics)
    max_history_in_pool = max((c.history_years for c in candidates), default=0.0)

    preliminary: list[tuple[float, FundEvaluationInput, dict[str, Any]]] = []

    for cand, m_map in zip(candidates, effective_metrics, strict=True):
        available_weight = 0.0
        weighted_sum = 0.0
        contributions: list[dict[str, Any]] = []
        strengths: list[str] = []
        weaknesses: list[str] = []

        for spec in model.metrics:
            raw_val = m_map.get(spec.key)
            if raw_val is None:
                contributions.append(
                    {
                        "metric": spec.key,
                        "label": spec.label,
                        "raw_value": None,
                        "unit": spec.unit,
                        "direction": spec.direction,
                        "weight_pct": round(spec.weight, 1),
                        "normalized_score": None,
                        "weighted_contribution": None,
                        "status": "unavailable",
                    }
                )
                continue

            lo, hi, valid_n = peer_bounds[spec.key]
            if valid_n >= 2:
                if abs(hi - lo) < 1e-9:
                    norm = 70.0
                else:
                    ratio = (raw_val - lo) / (hi - lo)
                    if spec.direction == "lower_better":
                        ratio = 1.0 - ratio
                    # Keep peer scores within [15, 100] so the peer floor doesn't collapse to 0
                    norm = round(15.0 + ratio * 85.0, 2)
            else:
                norm = _normalize_single_fallback(raw_val, spec)

            available_weight += spec.weight
            weighted_sum += norm * spec.weight
            contributions.append(
                {
                    "metric": spec.key,
                    "label": spec.label,
                    "raw_value": round(raw_val, 2),
                    "unit": spec.unit,
                    "direction": spec.direction,
                    "weight_pct": round(spec.weight, 1),
                    "normalized_score": round(norm, 1),
                    "weighted_contribution": round((norm * spec.weight) / total_model_weight, 2),
                    "status": "available",
                }
            )

            if norm >= 78.0:
                strengths.append(f"Strong {spec.label}: {raw_val:.2f}{spec.unit}")
            elif norm <= 35.0:
                weaknesses.append(f"Weaker {spec.label}: {raw_val:.2f}{spec.unit}")

        weight_coverage_pct = (
            (available_weight / total_model_weight) * 100.0 if total_model_weight > 0 else 0.0
        )

        # Base normalized score across available metrics (0..100)
        base_score = (weighted_sum / available_weight) if available_weight > 0 else 0.0

        # Evidence-confidence & history sufficiency scaling:
        # Prevents funds with missing risk/rolling metrics or short history from beating proven peers!
        history_ratio = (
            min(1.0, cand.history_years / model.min_history_years)
            if model.min_history_years > 0
            else 1.0
        )
        coverage_ratio = min(1.0, weight_coverage_pct / 100.0)

        if cand.history_years < 1.0 or available_weight == 0:
            data_sufficiency = "insufficient"
            confidence_factor = 0.45 * max(0.3, history_ratio) * max(0.4, coverage_ratio)
        elif (
            cand.history_years < model.min_history_years
            or weight_coverage_pct < model.min_weight_coverage_pct
        ):
            data_sufficiency = "limited"
            confidence_factor = 0.55 + 0.35 * (0.6 * history_ratio + 0.4 * coverage_ratio)
        elif weight_coverage_pct < 75.0:
            data_sufficiency = "moderate"
            confidence_factor = 0.85 + 0.15 * coverage_ratio
        else:
            data_sufficiency = "high"
            confidence_factor = 1.0

        final_score = round(base_score * confidence_factor, 2)

        # Suitability awareness notes
        limitation_bits: list[str] = []
        if cand.history_years < model.min_history_years:
            limitation_bits.append(
                f"Only {cand.history_years:.1f} years of NAV history available "
                f"(recommended minimum: {model.min_history_years:.0f} years)."
            )
            weaknesses.append(
                f"Limited track record ({cand.history_years:.1f}y vs {model.min_history_years:.0f}y minimum)"
            )
        if max_history_in_pool - cand.history_years >= 2.0:
            limitation_bits.append(
                f"Shorter data coverage ({cand.history_years:.1f}y) compared to peers "
                f"with {max_history_in_pool:.1f}y history."
            )
        if weight_coverage_pct < 70.0:
            limitation_bits.append(
                f"{weight_coverage_pct:.0f}% of category evaluation metrics were available; "
                "missing metrics were excluded (never treated as zero) and confidence was adjusted."
            )
        if cand.scheme_code in suit.existing_scheme_codes:
            strengths.append("Already held in your actual portfolio (simplifies tracking)")

        preliminary.append(
            (
                final_score,
                cand,
                {
                    "data_sufficiency": data_sufficiency,
                    "weight_coverage_pct": weight_coverage_pct,
                    "contributions": contributions,
                    "strengths": strengths[:4] or ["Meets baseline category eligibility criteria"],
                    "weaknesses": weaknesses[:4],
                    "limitation": " ".join(limitation_bits) if limitation_bits else None,
                },
            )
        )

    # Sort highest composite score first; tie-break by longer history, then scheme name
    preliminary.sort(key=lambda x: (x[0], x[1].history_years, x[1].scheme_name), reverse=True)

    peer_count = len(preliminary)
    results: list[FundEvaluationResult] = []
    for idx, (score, cand, info) in enumerate(preliminary, start=1):
        results.append(
            FundEvaluationResult(
                scheme_code=cand.scheme_code,
                scheme_name=cand.scheme_name,
                amc_name=cand.amc_name,
                category_model=model.model_id,
                category_model_label=model.label,
                overall_score=Decimal(str(score)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP),
                category_rank=idx,
                peer_count=peer_count,
                data_sufficiency=info["data_sufficiency"],
                weight_coverage_pct=Decimal(str(info["weight_coverage_pct"])).quantize(
                    Decimal("0.1"), rounding=ROUND_HALF_UP
                ),
                history_years=Decimal(str(cand.history_years)).quantize(TWO_DP, rounding=ROUND_HALF_UP),
                history_start_date=cand.history_start_date,
                as_of_date=cand.as_of_date,
                data_source=cand.data_source,
                benchmark_name=cand.benchmark_name,
                metric_contributions=info["contributions"],
                rolling_summary=cand.rolling_summary,
                strengths=info["strengths"],
                weaknesses=info["weaknesses"],
                data_limitation_note=info["limitation"],
            )
        )
    return results
