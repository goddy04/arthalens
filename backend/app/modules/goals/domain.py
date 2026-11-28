"""Pure deterministic Indian financial goal, horizon, inflation, and SIP engine.

All monetary math uses exact `Decimal` (zero floating-point drift).
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

TWO_DP = Decimal("0.01")

# Realistic assumed annual return scenarios by horizon bucket (% p.a., NOT guaranteed).
# Short-term goals NEVER assume pure equity returns (capital preservation first).
HORIZON_SCENARIO_RETURNS: dict[str, dict[str, Decimal]] = {
    "short": {
        "conservative": Decimal("5.50"),
        "moderate": Decimal("6.50"),
        "aggressive": Decimal("7.50"),
    },
    "medium": {
        "conservative": Decimal("7.50"),
        "moderate": Decimal("9.50"),
        "aggressive": Decimal("11.00"),
    },
    "long": {
        "conservative": Decimal("9.00"),
        "moderate": Decimal("11.50"),
        "aggressive": Decimal("13.50"),
    },
}

HORIZON_ASSET_GUIDANCE: dict[str, str] = {
    "short": (
        "Short-term (≤ 3 years): Prioritize capital preservation & liquidity "
        "(Liquid Funds, Ultra-Short Debt, Arbitrage, or Bank FDs). Avoid pure equity."
    ),
    "medium": (
        "Medium-term (3–7 years): Balance stability with moderate growth "
        "(Short-duration Debt, Conservative/Balanced Advantage Hybrids, and limited Large-Cap equity)."
    ),
    "long": (
        "Long-term (> 7 years): Suitable for inflation-beating equity compounding "
        "(Nifty 50/500 Index, Flexi-Cap, selective Mid-Cap) paired with Debt/Gold stabilizers."
    ),
}


def months_between(start: date, end: date) -> int:
    """Whole calendar months from `start` to `end` (floored at 0)."""
    if end <= start:
        return 0
    months = (end.year - start.year) * 12 + (end.month - start.month)
    if end.day < start.day:
        months -= 1
    return max(0, months)


def classify_horizon(months: int) -> str:
    """Classify investment horizon: short (<=36m), medium (37-84m), long (>84m)."""
    if months <= 36:
        return "short"
    if months <= 84:
        return "medium"
    return "long"


def _dec_pow(base: Decimal, exponent: Decimal) -> Decimal:
    """High-precision Decimal exponentiation: base ** exponent = exp(exponent * ln(base))."""
    with localcontext() as ctx:
        ctx.prec = 28
        if base <= Decimal("0"):
            return Decimal("0")
        if exponent == Decimal("0"):
            return Decimal("1")
        return (exponent * base.ln()).exp()


def inflation_adjusted_target(
    *,
    target_today_inr: Decimal,
    inflation_rate_pct: Decimal,
    months: int,
) -> Decimal:
    """Future corpus required after compounding for inflation."""
    if months <= 0 or inflation_rate_pct == Decimal("0"):
        return target_today_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    years = Decimal(months) / Decimal("12")
    growth = _dec_pow(Decimal("1") + (inflation_rate_pct / Decimal("100")), years)
    return (target_today_inr * growth).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def future_value_lumpsum(*, principal_inr: Decimal, annual_return_pct: Decimal, months: int) -> Decimal:
    if principal_inr <= Decimal("0") or months <= 0:
        return principal_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    years = Decimal(months) / Decimal("12")
    growth = _dec_pow(Decimal("1") + (annual_return_pct / Decimal("100")), years)
    return (principal_inr * growth).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def future_value_monthly_sip(
    *,
    monthly_sip_inr: Decimal,
    annual_return_pct: Decimal,
    months: int,
) -> Decimal:
    """Future value of a beginning-of-month SIP (Indian mutual fund convention)."""
    if monthly_sip_inr <= Decimal("0") or months <= 0:
        return Decimal("0.00")
    if annual_return_pct == Decimal("0"):
        return (monthly_sip_inr * Decimal(months)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    with localcontext() as ctx:
        ctx.prec = 28
        monthly_rate = (
            _dec_pow(Decimal("1") + (annual_return_pct / Decimal("100")), Decimal("1") / Decimal("12"))
            - Decimal("1")
        )
        compound = _dec_pow(Decimal("1") + monthly_rate, Decimal(months))
        factor = ((compound - Decimal("1")) / monthly_rate) * (Decimal("1") + monthly_rate)
        return (monthly_sip_inr * factor).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def required_monthly_sip(
    *,
    future_target_inr: Decimal,
    current_saved_inr: Decimal,
    annual_return_pct: Decimal,
    months: int,
) -> Decimal:
    """Exact monthly SIP needed (beginning-of-month) to bridge the gap to `future_target_inr`."""
    fv_existing = future_value_lumpsum(
        principal_inr=current_saved_inr,
        annual_return_pct=annual_return_pct,
        months=months,
    )
    net_gap = future_target_inr - fv_existing
    if net_gap <= Decimal("0"):
        return Decimal("0.00")
    if months <= 0:
        return net_gap.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if annual_return_pct == Decimal("0"):
        return (net_gap / Decimal(months)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    with localcontext() as ctx:
        ctx.prec = 28
        monthly_rate = (
            _dec_pow(Decimal("1") + (annual_return_pct / Decimal("100")), Decimal("1") / Decimal("12"))
            - Decimal("1")
        )
        compound = _dec_pow(Decimal("1") + monthly_rate, Decimal(months))
        factor = ((compound - Decimal("1")) / monthly_rate) * (Decimal("1") + monthly_rate)
        return (net_gap / factor).quantize(TWO_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class GoalScenario:
    label: str
    assumed_annual_return_pct: Decimal
    required_monthly_sip_inr: Decimal
    projected_corpus_at_capacity_inr: Decimal
    funding_gap_inr: Decimal


@dataclass(frozen=True)
class GoalProjection:
    months_remaining: int
    horizon_bucket: str
    horizon_guidance: str
    inflation_adjusted_target_inr: Decimal
    scenarios: list[GoalScenario]
    disclaimer: str


def compute_goal_projection(
    *,
    target_amount_today_inr: Decimal,
    inflation_rate_pct: Decimal,
    current_saved_inr: Decimal,
    monthly_contribution_capacity_inr: Decimal,
    target_date: date,
    as_of_date: date | None = None,
    horizon_override: str | None = None,
) -> GoalProjection:
    today = as_of_date or date.today()
    months = months_between(today, target_date)
    horizon = horizon_override or classify_horizon(months)
    future_target = inflation_adjusted_target(
        target_today_inr=target_amount_today_inr,
        inflation_rate_pct=inflation_rate_pct,
        months=months,
    )

    rates = HORIZON_SCENARIO_RETURNS[horizon]
    scenarios: list[GoalScenario] = []
    for label in ("conservative", "moderate", "aggressive"):
        rate = rates[label]
        req_sip = required_monthly_sip(
            future_target_inr=future_target,
            current_saved_inr=current_saved_inr,
            annual_return_pct=rate,
            months=months,
        )
        proj_corpus = (
            future_value_lumpsum(
                principal_inr=current_saved_inr, annual_return_pct=rate, months=months
            )
            + future_value_monthly_sip(
                monthly_sip_inr=monthly_contribution_capacity_inr,
                annual_return_pct=rate,
                months=months,
            )
        ).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        gap = max(Decimal("0.00"), (future_target - proj_corpus).quantize(TWO_DP, rounding=ROUND_HALF_UP))
        scenarios.append(
            GoalScenario(
                label=label,
                assumed_annual_return_pct=rate,
                required_monthly_sip_inr=req_sip,
                projected_corpus_at_capacity_inr=proj_corpus,
                funding_gap_inr=gap,
            )
        )

    return GoalProjection(
        months_remaining=months,
        horizon_bucket=horizon,
        horizon_guidance=HORIZON_ASSET_GUIDANCE[horizon],
        inflation_adjusted_target_inr=future_target,
        scenarios=scenarios,
        disclaimer=(
            "Projections are mathematical illustrations based on assumed compounding rates "
            "and inflation. Market returns are volatile and never guaranteed."
        ),
    )
