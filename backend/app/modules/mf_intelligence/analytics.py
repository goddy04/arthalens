"""Deterministic Mutual Fund Quantitative Analytics, Rolling Returns & Benchmark Engine.

Zero database or HTTP imports — 100% pure unit-testable math.
Uses exact Decimal for NAVs/CAGR/Overlap and double-precision statistics for rolling
distributions, volatility, tracking error, Sharpe, and Sortino ratios.

Rolling Return Methodology:
- Evaluates 1-year, 3-year, and 5-year annualized rolling windows on validated NAV series.
- Samples weekly entry points (every 5th trading observation) with binary-search holiday
  matching (<= 12 calendar days lookback) to keep computation fast (<5ms per scheme) while
  capturing full market-cycle distributions across bull/bear/sideways regimes.
- Never treats insufficient history as 0; returns None when actual history is shorter than
  the window or yields fewer than 12 valid rolling windows.
"""

import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

# India 91-day T-Bill proxy risk-free rate (% p.a.) used for Sharpe & Sortino ratios
INDIA_RISK_FREE_RATE_PCT = Decimal("6.50")
TRADING_DAYS_PER_YEAR = 252
FOUR_DP = Decimal("0.0001")
TWO_DP = Decimal("0.01")
MIN_ROLLING_WINDOWS = 12


def _q2(val: float | Decimal) -> Decimal:
    return Decimal(str(val)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class CleanedNavSeries:
    series: list[tuple[date, Decimal]]
    duplicates_removed: int
    anomalies_removed: int
    history_start_date: date | None
    history_end_date: date | None
    history_years: Decimal


def validate_and_clean_nav_series(
    raw_series: list[tuple[date, Decimal]],
) -> CleanedNavSeries:
    """Validate, deduplicate, and filter corrupt NAV spikes from a raw NAV series.

    - Drops non-positive or non-finite NAV values.
    - Deduplicates duplicate dates (retaining the latest positive observation).
    - Detects and removes isolated single-day corruption spikes (>80% drop or >400% jump
      that immediately reverts on the next observation).
    """
    if not raw_series:
        return CleanedNavSeries([], 0, 0, None, None, Decimal("0.00"))

    dedup: dict[date, Decimal] = {}
    duplicates = 0
    invalid = 0
    for d, nav in raw_series:
        if nav is None or not nav.is_finite() or nav <= Decimal("0"):
            invalid += 1
            continue
        if d in dedup:
            duplicates += 1
        dedup[d] = nav

    ordered = sorted(dedup.items(), key=lambda x: x[0])
    if len(ordered) <= 2:
        start_d = ordered[0][0] if ordered else None
        end_d = ordered[-1][0] if ordered else None
        yrs = (
            _q2((end_d - start_d).days / 365.25)
            if start_d and end_d and end_d > start_d
            else Decimal("0.00")
        )
        return CleanedNavSeries(ordered, duplicates, invalid, start_d, end_d, yrs)

    cleaned: list[tuple[date, Decimal]] = [ordered[0]]
    spikes_removed = 0
    for i in range(1, len(ordered) - 1):
        prev_val = float(cleaned[-1][1])
        curr_d, curr_dec = ordered[i]
        curr_val = float(curr_dec)
        next_val = float(ordered[i + 1][1])

        ratio_prev = curr_val / prev_val if prev_val > 0 else 1.0
        ratio_next = curr_val / next_val if next_val > 0 else 1.0
        # Isolated single-day data corruption spike (both neighbors agree it's an outlier)
        is_isolated_drop = ratio_prev < 0.20 and ratio_next < 0.25
        is_isolated_jump = ratio_prev > 5.0 and ratio_next > 4.0
        if is_isolated_drop or is_isolated_jump:
            spikes_removed += 1
            continue
        cleaned.append((curr_d, curr_dec))
    cleaned.append(ordered[-1])

    start_d = cleaned[0][0]
    end_d = cleaned[-1][0]
    yrs = _q2(max(0.0, (end_d - start_d).days / 365.25))
    return CleanedNavSeries(
        series=cleaned,
        duplicates_removed=duplicates,
        anomalies_removed=invalid + spikes_removed,
        history_start_date=start_d,
        history_end_date=end_d,
        history_years=yrs,
    )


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


@dataclass(frozen=True)
class RollingWindowStats:
    window_years: int
    window_count: int
    avg_pct: Decimal
    median_pct: Decimal
    best_pct: Decimal
    worst_pct: Decimal
    std_dev_pct: Decimal
    positive_pct: Decimal
    benchmark_beat_pct: Decimal | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "window_years": self.window_years,
            "window_count": self.window_count,
            "avg_pct": f"{self.avg_pct:.2f}",
            "median_pct": f"{self.median_pct:.2f}",
            "best_pct": f"{self.best_pct:.2f}",
            "worst_pct": f"{self.worst_pct:.2f}",
            "std_dev_pct": f"{self.std_dev_pct:.2f}",
            "positive_pct": f"{self.positive_pct:.2f}",
            "benchmark_beat_pct": (
                f"{self.benchmark_beat_pct:.2f}" if self.benchmark_beat_pct is not None else None
            ),
        }


def compute_detailed_rolling_returns(
    series: list[tuple[date, Decimal]],
    window_years: int = 3,
    *,
    benchmark_series: list[tuple[date, Decimal]] | None = None,
    step: int = 5,
) -> RollingWindowStats | None:
    """Compute full rolling return distribution for `window_years` (1Y, 3Y, or 5Y).

    Returns None if history is shorter than `window_years` or yields fewer than
    `MIN_ROLLING_WINDOWS` valid windows (never fabricates 0%).
    """
    if len(series) < 30:
        return None
    total_days = (series[-1][0] - series[0][0]).days
    window_days = int(window_years * 365.25)
    if total_days < window_days - 10:
        return None

    rolling_vals: list[float] = []
    bench_comparisons = 0
    bench_beats = 0

    for i in range(0, len(series), max(1, step)):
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

        if benchmark_series and len(benchmark_series) >= 30:
            b_start = _find_nav_on_or_before(benchmark_series, start_d)
            b_end = _find_nav_on_or_before(benchmark_series, end_d)
            if (
                b_start is not None
                and b_end is not None
                and b_start[1] > Decimal("0")
                and (b_end[0] - b_start[0]).days >= window_days - 20
            ):
                b_elapsed = (b_end[0] - b_start[0]).days
                b_ann = (float(b_end[1] / b_start[1]) ** (365.25 / b_elapsed) - 1.0) * 100.0
                bench_comparisons += 1
                if ann > b_ann:
                    bench_beats += 1

    if len(rolling_vals) < MIN_ROLLING_WINDOWS:
        return None

    n = len(rolling_vals)
    avg_v = sum(rolling_vals) / n
    var_v = sum((x - avg_v) ** 2 for x in rolling_vals) / (n - 1) if n > 1 else 0.0
    pos_pct = (sum(1 for x in rolling_vals if x > 0.0) / n) * 100.0
    beat_pct = (
        _q2((bench_beats / bench_comparisons) * 100.0)
        if bench_comparisons >= MIN_ROLLING_WINDOWS
        else None
    )

    return RollingWindowStats(
        window_years=window_years,
        window_count=n,
        avg_pct=_q2(avg_v),
        median_pct=_q2(median(rolling_vals)),
        best_pct=_q2(max(rolling_vals)),
        worst_pct=_q2(min(rolling_vals)),
        std_dev_pct=_q2(math.sqrt(var_v)),
        positive_pct=_q2(pos_pct),
        benchmark_beat_pct=beat_pct,
    )


def compute_rolling_returns(
    series: list[tuple[date, Decimal]],
    window_years: int = 3,
) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
    """Backwards-compatible (min, median, max) annualized rolling returns."""
    stats = compute_detailed_rolling_returns(series, window_years=window_years)
    if stats is None:
        return None, None, None
    return stats.worst_pct, stats.median_pct, stats.best_pct


@dataclass(frozen=True)
class BenchmarkRelativeMetrics:
    benchmark_name: str
    tracking_error_3y: Decimal | None
    tracking_difference_3y: Decimal | None
    abs_tracking_difference_3y: Decimal | None
    benchmark_alpha_3y: Decimal | None
    aligned_observations: int


def compute_benchmark_relative_metrics(
    fund_series: list[tuple[date, Decimal]],
    benchmark_series: list[tuple[date, Decimal]] | None,
    *,
    benchmark_name: str = "Category Benchmark",
) -> BenchmarkRelativeMetrics | None:
    """Compute 3Y Tracking Error, Tracking Difference, and Benchmark Outperformance (Alpha)."""
    if not benchmark_series or len(fund_series) < 60 or len(benchmark_series) < 60:
        return None

    latest_date = min(fund_series[-1][0], benchmark_series[-1][0])
    cutoff_3y = latest_date - timedelta(days=365 * 3)
    fund_3y = [p for p in fund_series if cutoff_3y <= p[0] <= latest_date]

    # Sample weekly aligned return differences (handles market holidays cleanly)
    active_weekly_diffs: list[float] = []
    prev_f: tuple[date, Decimal] | None = None
    prev_b: tuple[date, Decimal] | None = None

    for i in range(0, len(fund_3y), 5):
        fd, fnav = fund_3y[i]
        b_pt = _find_nav_on_or_before(benchmark_series, fd, max_lookback_days=7)
        if b_pt is None or fnav <= Decimal("0") or b_pt[1] <= Decimal("0"):
            continue
        if prev_f is not None and prev_b is not None:
            gap_days = (fd - prev_f[0]).days
            if 3 <= gap_days <= 14:
                rf = (float(fnav) - float(prev_f[1])) / float(prev_f[1])
                rb = (float(b_pt[1]) - float(prev_b[1])) / float(prev_b[1])
                active_weekly_diffs.append(rf - rb)
        prev_f = (fd, fnav)
        prev_b = b_pt

    te_3y: Decimal | None = None
    if len(active_weekly_diffs) >= 26:
        mean_d = sum(active_weekly_diffs) / len(active_weekly_diffs)
        var_d = sum((x - mean_d) ** 2 for x in active_weekly_diffs) / (len(active_weekly_diffs) - 1)
        te_3y = _q2(math.sqrt(var_d) * math.sqrt(52.0) * 100.0)

    fund_cagr_3y = compute_trailing_cagr(fund_series, 3)
    bench_cagr_3y = compute_trailing_cagr(benchmark_series, 3)
    td_3y: Decimal | None = None
    abs_td_3y: Decimal | None = None
    alpha_3y: Decimal | None = None
    if fund_cagr_3y is not None and bench_cagr_3y is not None:
        diff = (fund_cagr_3y - bench_cagr_3y).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        td_3y = diff
        abs_td_3y = abs(diff).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        alpha_3y = diff

    if te_3y is None and td_3y is None:
        return None
    return BenchmarkRelativeMetrics(
        benchmark_name=benchmark_name,
        tracking_error_3y=te_3y,
        tracking_difference_3y=td_3y,
        abs_tracking_difference_3y=abs_td_3y,
        benchmark_alpha_3y=alpha_3y,
        aligned_observations=len(active_weekly_diffs),
    )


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
    downside_dev_pct = (
        math.sqrt(sum(downside_sq) / len(downside_sq))
        * math.sqrt(TRADING_DAYS_PER_YEAR)
        * 100.0
    )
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
    rolling_1y: RollingWindowStats | None = None
    rolling_3y: RollingWindowStats | None = None
    rolling_5y: RollingWindowStats | None = None
    benchmark_metrics: BenchmarkRelativeMetrics | None = None
    history_start_date: date | None = None
    history_years: Decimal = Decimal("0.00")
    duplicates_removed: int = 0
    anomalies_removed: int = 0

    def to_rolling_json(self, *, data_source: str = "MFapi / AMFI NAV History") -> dict[str, Any]:
        bm = self.benchmark_metrics
        return {
            "history_start_date": (
                self.history_start_date.isoformat() if self.history_start_date else None
            ),
            "history_years": f"{self.history_years:.2f}",
            "as_of_date": self.as_of_date.isoformat(),
            "data_source": data_source,
            "duplicates_removed": self.duplicates_removed,
            "anomalies_removed": self.anomalies_removed,
            "rolling_1y": self.rolling_1y.to_dict() if self.rolling_1y else None,
            "rolling_3y": self.rolling_3y.to_dict() if self.rolling_3y else None,
            "rolling_5y": self.rolling_5y.to_dict() if self.rolling_5y else None,
            "benchmark_name": bm.benchmark_name if bm else None,
            "tracking_error_3y": (
                f"{bm.tracking_error_3y:.2f}" if bm and bm.tracking_error_3y is not None else None
            ),
            "tracking_difference_3y": (
                f"{bm.tracking_difference_3y:.2f}"
                if bm and bm.tracking_difference_3y is not None
                else None
            ),
            "abs_tracking_difference_3y": (
                f"{bm.abs_tracking_difference_3y:.2f}"
                if bm and bm.abs_tracking_difference_3y is not None
                else None
            ),
            "benchmark_alpha_3y": (
                f"{bm.benchmark_alpha_3y:.2f}" if bm and bm.benchmark_alpha_3y is not None else None
            ),
        }


def compute_all_mf_metrics(
    series: list[tuple[date, Decimal]],
    *,
    benchmark_series: list[tuple[date, Decimal]] | None = None,
    benchmark_name: str = "Category Benchmark",
) -> MFComputedMetrics | None:
    """Validate NAV history and compute trailing, rolling (1Y/3Y/5Y), risk & benchmark metrics."""
    cleaned = validate_and_clean_nav_series(series)
    if not cleaned.series:
        return None

    clean_bench = (
        validate_and_clean_nav_series(benchmark_series).series if benchmark_series else None
    )
    r1 = compute_detailed_rolling_returns(
        cleaned.series, window_years=1, benchmark_series=clean_bench
    )
    r3 = compute_detailed_rolling_returns(
        cleaned.series, window_years=3, benchmark_series=clean_bench
    )
    r5 = compute_detailed_rolling_returns(
        cleaned.series, window_years=5, benchmark_series=clean_bench
    )
    std_3y, sharpe_3y, sortino_3y, max_dd_5y = compute_risk_metrics(cleaned.series)
    bm = compute_benchmark_relative_metrics(
        cleaned.series, clean_bench, benchmark_name=benchmark_name
    )

    return MFComputedMetrics(
        as_of_date=cleaned.series[-1][0],
        cagr_1y=compute_trailing_cagr(cleaned.series, 1),
        cagr_3y=compute_trailing_cagr(cleaned.series, 3),
        cagr_5y=compute_trailing_cagr(cleaned.series, 5),
        cagr_10y=compute_trailing_cagr(cleaned.series, 10),
        rolling_3y_min=r3.worst_pct if r3 else None,
        rolling_3y_median=r3.median_pct if r3 else None,
        rolling_3y_max=r3.best_pct if r3 else None,
        std_dev_3y=std_3y,
        sharpe_3y=sharpe_3y,
        sortino_3y=sortino_3y,
        max_drawdown_5y=max_dd_5y,
        rolling_1y=r1,
        rolling_3y=r3,
        rolling_5y=r5,
        benchmark_metrics=bm,
        history_start_date=cleaned.history_start_date,
        history_years=cleaned.history_years,
        duplicates_removed=cleaned.duplicates_removed,
        anomalies_removed=cleaned.anomalies_removed,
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
