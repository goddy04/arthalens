"""Deterministic Fundamental Red-Flag Detector & Corporate Action Guard.

Explicitly evaluates business fundamentals (cash flow, leverage, profitability, valuation)
rather than treating routine short-term price noise as evidence of fundamental weakness.
"""

from dataclasses import dataclass
from decimal import Decimal

FINANCIAL_SECTORS = frozenset({"financial services", "banks", "banking", "nbfc", "insurance"})


@dataclass(frozen=True)
class FundamentalSnapshot:
    sector: str | None
    pe_ratio: Decimal | None
    pb_ratio: Decimal | None
    roe_pct: Decimal | None
    debt_to_equity: Decimal | None
    revenue_cr: Decimal | None
    net_profit_cr: Decimal | None
    operating_cash_flow_cr: Decimal | None
    prev_revenue_cr: Decimal | None = None
    prev_net_profit_cr: Decimal | None = None


@dataclass(frozen=True)
class StockRedFlag:
    code: str
    severity: str  # info | warning | critical
    title: str
    reasoning: str
    what_to_check: str


def evaluate_fundamental_red_flags(snap: FundamentalSnapshot) -> list[StockRedFlag]:
    """Identify structural business warning signs with clear, beginner-friendly reasoning."""
    flags: list[StockRedFlag] = []
    is_financial = (snap.sector or "").strip().lower() in FINANCIAL_SECTORS

    # 1. Earnings Quality: Profitable on paper, negative Operating Cash Flow
    if (
        snap.net_profit_cr is not None
        and snap.operating_cash_flow_cr is not None
        and snap.net_profit_cr > Decimal("0")
        and snap.operating_cash_flow_cr < Decimal("0")
    ):
        flags.append(
            StockRedFlag(
                code="NEGATIVE_CFO_POSITIVE_PAT",
                severity="critical",
                title="Profit Not Backed by Operating Cash Flow",
                reasoning=(
                    f"Reported net profit is ₹{snap.net_profit_cr:,.0f} Cr, while operating cash "
                    f"flow is negative (₹{snap.operating_cash_flow_cr:,.0f} Cr). Persistent gaps "
                    "between accounting profit and actual cash collection are a classic warning sign."
                ),
                what_to_check=(
                    "Review trade receivables, inventory build-up, and working capital notes in "
                    "the company's latest annual report."
                ),
            )
        )

    # 2. Leverage Check (exclude Banks/NBFCs where deposits/borrowings are raw inventory)
    if not is_financial and snap.debt_to_equity is not None:
        if snap.debt_to_equity > Decimal("2.0"):
            flags.append(
                StockRedFlag(
                    code="HIGH_LEVERAGE",
                    severity="critical",
                    title=f"High Debt-to-Equity Ratio ({snap.debt_to_equity:.2f}x)",
                    reasoning=(
                        "Debt exceeds 2x shareholder equity. High leverage magnifies interest "
                        "burden during economic slowdowns or rising interest-rate cycles."
                    ),
                    what_to_check=(
                        "Check interest coverage ratio and upcoming debt maturities in recent filings."
                    ),
                )
            )
        elif snap.debt_to_equity > Decimal("1.0"):
            flags.append(
                StockRedFlag(
                    code="ELEVATED_LEVERAGE",
                    severity="warning",
                    title=f"Elevated Debt-to-Equity Ratio ({snap.debt_to_equity:.2f}x)",
                    reasoning=(
                        "Debt is higher than equity. Worth monitoring whether borrowings are "
                        "funding productive capex or covering cash shortfalls."
                    ),
                    what_to_check="Compare Debt/Equity trend over the last 3 years.",
                )
            )

    # 3. Profitability / Capital Efficiency
    if snap.roe_pct is not None and snap.roe_pct < Decimal("10.0"):
        flags.append(
            StockRedFlag(
                code="LOW_ROE",
                severity="warning",
                title=f"Below-Par Return on Equity ({snap.roe_pct:.1f}%)",
                reasoning=(
                    "ROE below 10% barely clears India's long-term risk-free + inflation hurdle, "
                    "suggesting weak pricing power or capital-heavy operations."
                ),
                what_to_check="Compare ROE against sector peers and check if margins are recovering.",
            )
        )

    # 4. YoY Revenue / Profit Contraction
    if (
        snap.revenue_cr is not None
        and snap.prev_revenue_cr is not None
        and snap.prev_revenue_cr > Decimal("0")
    ):
        rev_growth = ((snap.revenue_cr - snap.prev_revenue_cr) / snap.prev_revenue_cr) * Decimal("100")
        if rev_growth <= Decimal("-15"):
            flags.append(
                StockRedFlag(
                    code="REVENUE_CONTRACTION",
                    severity="warning",
                    title=f"Significant Revenue Decline ({rev_growth:.1f}% YoY)",
                    reasoning="Top-line revenue contracted by more than 15% compared to the prior period.",
                    what_to_check="Determine whether this is temporary sector cyclicality or market-share loss.",
                )
            )

    # 5. Stretched Valuation Caution (Informational — not a fundamental flaw by itself)
    if snap.pe_ratio is not None and snap.pe_ratio > Decimal("60.0"):
        flags.append(
            StockRedFlag(
                code="STRETCHED_VALUATION",
                severity="info",
                title=f"High Valuation Multiple (P/E {snap.pe_ratio:.1f}x)",
                reasoning=(
                    "A P/E above 60x prices in aggressive future earnings growth. Even a great "
                    "company can deliver poor stock returns if bought at an extreme valuation."
                ),
                what_to_check="Check PEG ratio and whether earnings growth justifies the premium.",
            )
        )

    return flags


def is_unexplained_price_shock(
    *,
    daily_change_pct: Decimal,
    has_recent_corporate_action: bool,
    threshold_pct: Decimal = Decimal("20.0"),
) -> bool:
    """Guard against false 'crash alerts' caused by stock splits, bonuses, or demergers."""
    if abs(daily_change_pct) < threshold_pct:
        return False
    return not has_recent_corporate_action
