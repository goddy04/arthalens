"""Deterministic Mutual Fund Quantitative Analytics & Portfolio Overlap Engine.

Zero database or HTTP imports — 100% pure unit-testable math.
Uses exact Decimal for NAVs/CAGR/Overlap and double-precision statistics for daily return volatility.
"""

import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median

# India 91-day T-Bill proxy risk-free rate (% p.a.) used for Sharpe & Sortino ratios
INDIA_RISK_FREE_RATE_PCT = Decimal("6.50")
TRADING_DAYS_PER_YEAR = 252
FOUR_DP = Decimal("0.0001")
TWO_DP = Decimal("0.01")


def _q2(val: float | Decimal) -> Decimal:
    return Decimal(str(val)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _find_nav_on_or_before(
    series: list[tuple[date, Decimal]],
    target_date: date,
    max_lookback_days: int = 12,
) -> tuple[date, Decimal] | None:
    """Binary search for the closest NAV on or before `target_date` within `max_lookback_days`."""
    lo, hi = 0, len(series) - 1
    best_idx = -1
    while lo <= hi:
        mid = (lo + hi) // 2
        if series[mid][0] <= target_date:
            best_idx = mid
            lo = mid + 1
        else:
            hi = mid - 1
    if best_idx == -1:
        return None
    found_date, found_nav = series[best_idx]
    if (target_date - found_date).days > max_lookback_days:
        return None
    return found_date, found_nav


def compute_trailing_cagr(
    series: list[tuple[date, Decimal]],
    years: int,
) -> Decimal | None:
    """Compute annualized CAGR over `years` ending on the latest available NAV date."""
    if len(series) < 2:
        return None
    end_date, end_nav = series[-1]
    target_start = date(end_date.year - years, end_date.month, min(end_date.day, 28))
    start_point = _find_nav_on_or_before(series, target_start)
    if start_point is None:
        return None
    start_date, start_nav = start_point
    elapsed_days = (end_date - start_date).days
    if elapsed_days < years * 350 or start_nav <= Decimal("0"):
        return None
    ratio = float(end_nav / start_nav)
    cagr = (ratio ** (365.25 / elapsed_days) - 1.0) * 100.0
    return _q2(cagr)


def compute_rolling_returns(
    series: list[tuple[date, Decimal]],
    window_years: int = 3,
) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Compute (min, median, max) annualized rolling returns across all `window_years` windows."""
    if len(series) < 30:
        return None, None, None
    window_days = int(window_years * 365.25)
    rolling_vals: list[float] = []

    # Sample weekly points (every 5th trading day) for fast, representative rolling distribution
    for i in range(0, len(series), 5):
        start_d, start_nav = series[i]
        if start_nav <= Decimal("0"):
            continue
        target_end = start_d + timedelta(days=window_days)
        if target_end > series[-1][0]:
            break
        end_point = _find_nav_on_or_before(series, target_end)
        if end_point is None:
            continue
        end_d, end_nav = end_point
        elapsed = (end_d - start_d).days
        if elapsed < window_days - 15:
            continue
        ann = (float(end_nav / start_nav) ** (365.25 / elapsed) - 1.0) * 100.0
        rolling_vals.append(ann)

    if not rolling_vals:
        return None, None, None
    return _q2(min(rolling_vals)), _q2(median(rolling_vals)), _q2(max(rolling_vals))


def compute_risk_metrics(
    series: list[tuple[date, Decimal]],
    *,
    risk_free_rate_pct: Decimal = INDIA_RISK_FREE_RATE_PCT,
) -> tuple[Decimal | None, Decimal | None, Decimal | None, Decimal | None]:
    """Compute (std_dev_3y_pct, sharpe_3y, sortino_3y, max_drawdown_5y_pct)."""
    if len(series) < 30:
        return None, None, None, None

    latest_date = series[-1][0]
    cutoff_3y = latest_date - timedelta(days=365 * 3)
    cutoff_5y = latest_date - timedelta(days=365 * 5)

    series_3y = [p for p in series if p[0] >= cutoff_3y]
    series_5y = [p for p in series if p[0] >= cutoff_5y]

    # Max drawdown over up to 5 years
    peak = Decimal("0")
    worst_dd = Decimal("0")
    for _, nav in series_5y:
        if nav > peak:
            peak = nav
        if peak > Decimal("0"):
            dd = ((nav - peak) / peak) * Decimal("100")
            if dd < worst_dd:
                worst_dd = dd
    max_dd_5y = _q2(worst_dd) if series_5y else None

    if len(series_3y) < 60:
        return None, None, None, max_dd_5y

    daily_returns: list[float] = []
    for i in range(1, len(series_3y)):
        prev_nav = float(series_3y[i - 1][1])
        curr_nav = float(series_3y[i][1])
        if prev_nav > 0:
            daily_returns.append((curr_nav - prev_nav) / prev_nav)

    if len(daily_returns) < 30:
        return None, None, None, max_dd_5y

    mean_r = sum(daily_returns) / len(daily_returns)
    variance = sum((r - mean_r) ** 2 for r in daily_returns) / (len(daily_returns) - 1)
    ann_std_pct = math.sqrt(variance) * math.sqrt(TRADING_DAYS_PER_YEAR) * 100.0

    cagr_3y = compute_trailing_cagr(series, 3)
    rf = float(risk_free_rate_pct)
    sharpe: Decimal | None = None
    sortino: Decimal | None = None

    if cagr_3y is not None and ann_std_pct > 0:
        sharpe = _q2((float(cagr_3y) - rf) / ann_std_pct)

    rf_daily = (1.0 + rf / 100.0) ** (1.0 / TRADING_DAYS_PER_YEAR) - 1.0
    downside_sq = [min(0.0, r - rf_daily) ** 2 for r in daily_returns]
    downside_dev_pct = math.sqrt(sum(downside_sq) / len(downside_sq)) * math.sqrt(TRADING_DAYS_PER_YEAR) * 100.0
    if cagr_3y is not None and downside_dev_pct > 0:
        sortino = _q2((float(cagr_3y) - rf) / downside_dev_pct)

    return _q2(ann_std_pct), sharpe, sortino, max_dd_5y


@dataclass(frozen=True)
class MFComputedMetrics:
    as_of_date: date
    cagr_1y: Decimal | None
    cagr_3y: Decimal | None
    cagr_5y: Decimal | None
    cagr_10y: Decimal | None
    rolling_3y_min: Decimal | None
    rolling_3y_median: Decimal | None
    rolling_3y_max: Decimal | None
    std_dev_3y: Decimal | None
    sharpe_3y: Decimal | None
    sortino_3y: Decimal | None
    max_drawdown_5y: Decimal | None


def compute_all_mf_metrics(series: list[tuple[date, Decimal]]) -> MFComputedMetrics | None:
    if not series:
        return None
    sorted_series = sorted(series, key=lambda x: x[0])
    r_min, r_med, r_max = compute_rolling_returns(sorted_series, window_years=3)
    std_3y, sharpe_3y, sortino_3y, max_dd_5y = compute_risk_metrics(sorted_series)
    return MFComputedMetrics(
        as_of_date=sorted_series[-1][0],
        cagr_1y=compute_trailing_cagr(sorted_series, 1),
        cagr_3y=compute_trailing_cagr(sorted_series, 3),
        cagr_5y=compute_trailing_cagr(sorted_series, 5),
        cagr_10y=compute_trailing_cagr(sorted_series, 10),
        rolling_3y_min=r_min,
        rolling_3y_median=r_med,
        rolling_3y_max=r_max,
        std_dev_3y=std_3y,
        sharpe_3y=sharpe_3y,
        sortino_3y=sortino_3y,
        max_drawdown_5y=max_dd_5y,
    )


@dataclass(frozen=True)
class HoldingWeight:
    key: str  # ISIN preferred, fallback normalized instrument name
    name: str
    weight_pct: Decimal


@dataclass(frozen=True)
class OverlapResult:
    overlap_pct: Decimal | None
    common_holdings_count: int
    top_common_holdings: list[dict[str, str]]
    note: str


def compute_portfolio_overlap(
    holdings_a: list[HoldingWeight],
    holdings_b: list[HoldingWeight],
) -> OverlapResult:
    """Exact pairwise portfolio overlap: sum(min(wA, wB)) across common holdings."""
    if not holdings_a or not holdings_b:
        return OverlapResult(
            overlap_pct=None,
            common_holdings_count=0,
            top_common_holdings=[],
            note="Monthly holdings disclosure not yet imported for one or both schemes.",
        )

    map_a: dict[str, tuple[str, Decimal]] = {}
    for h in holdings_a:
        prev_name, prev_w = map_a.get(h.key, (h.name, Decimal("0")))
        map_a[h.key] = (prev_name, prev_w + h.weight_pct)

    map_b: dict[str, tuple[str, Decimal]] = {}
    for h in holdings_b:
        prev_name, prev_w = map_b.get(h.key, (h.name, Decimal("0")))
        map_b[h.key] = (prev_name, prev_w + h.weight_pct)

    common_keys = set(map_a.keys()) & set(map_b.keys())
    overlap_total = Decimal("0")
    shared_details: list[tuple[Decimal, dict[str, str]]] = []

    for k in common_keys:
        name_a, w_a = map_a[k]
        _, w_b = map_b[k]
        shared_w = min(w_a, w_b)
        overlap_total += shared_w
        shared_details.append(
            (
                shared_w,
                {
                    "instrument_name": name_a,
                    "weight_a_pct": f"{w_a:.2f}",
                    "weight_b_pct": f"{w_b:.2f}",
                    "overlap_contribution_pct": f"{shared_w:.2f}",
                },
            )
        )

    shared_details.sort(key=lambda x: x[0], reverse=True)
    rounded = overlap_total.quantize(TWO_DP, rounding=ROUND_HALF_UP)

    if rounded >= Decimal("40"):
        note = "High portfolio overlap (>=40%) — holding both funds reduces true diversification."
    elif rounded >= Decimal("20"):
        note = "Moderate portfolio overlap (20–40%) — review whether both funds serve distinct roles."
    else:
        note = "Low portfolio overlap (<20%) — holdings are largely distinct."

    return OverlapResult(
        overlap_pct=rounded,
        common_holdings_count=len(common_keys),
        top_common_holdings=[item[1] for item in shared_details[:10]],
        note=note,
    )
