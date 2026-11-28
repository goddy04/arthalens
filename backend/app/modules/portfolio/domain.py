"""Deterministic Portfolio Valuation, Indian FIFO Lot Accounting, and XIRR Engine.

Zero database or HTTP imports — 100% pure unit-testable FinTech math.
"""

import math
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

TWO_DP = Decimal("0.01")
SIX_DP = Decimal("0.000001")

BUY_TYPES = frozenset({"buy", "sip", "switch_in", "dividend_reinvest"})
SELL_TYPES = frozenset({"sell", "switch_out"})


class InsufficientUnitsError(ValueError):
    """Raised when a sell/redemption attempts to sell more units than currently held."""


@dataclass(frozen=True)
class LedgerTxn:
    id: UUID
    txn_type: str
    txn_date: date
    units: Decimal | None
    price_per_unit: Decimal | None
    gross_amount_inr: Decimal
    charges_inr: Decimal = Decimal("0")


@dataclass
class OpenFifoLot:
    buy_txn_id: UUID
    acquired_date: date
    original_units: Decimal
    remaining_units: Decimal
    cost_per_unit: Decimal


@dataclass(frozen=True)
class FifoReconciliation:
    has_units: bool
    total_units: Decimal | None
    avg_cost_price: Decimal | None
    invested_amount_inr: Decimal
    realized_gain_inr: Decimal
    open_lots: list[OpenFifoLot]
    cashflows: list[tuple[date, Decimal]]


def compute_xirr(
    cashflows: list[tuple[date, Decimal]],
    *,
    min_days_for_annualization: int = 30,
) -> Decimal | None:
    """Compute exact Extended Internal Rate of Return (% p.a.) across irregular cash flows.

    Conventions:
    - Outflows (buys / SIPs) are NEGATIVE.
    - Inflows (redemptions + terminal current value) are POSITIVE.
    - Returns `None` if holding span < 30 days (to avoid misleading annualized spikes)
      or if cash flows do not have both positive and negative values.
    """
    filtered = [(d, float(amt)) for d, amt in cashflows if amt != Decimal("0")]
    if len(filtered) < 2:
        return None

    has_neg = any(a < 0 for _, a in filtered)
    has_pos = any(a > 0 for _, a in filtered)
    if not (has_neg and has_pos):
        return None

    filtered.sort(key=lambda x: x[0])
    d0 = filtered[0][0]
    span_days = (filtered[-1][0] - d0).days
    if span_days < min_days_for_annualization:
        return None

    years = [(d - d0).days / 365.0 for d, _ in filtered]
    amounts = [a for _, a in filtered]

    def _npv(rate: float) -> float:
        base = 1.0 + rate
        if base <= 0.0:
            return float("inf")
        return sum(a / (base ** t) for a, t in zip(amounts, years, strict=True))

    def _d_npv(rate: float) -> float:
        base = 1.0 + rate
        return sum(-t * a / (base ** (t + 1.0)) for a, t in zip(amounts, years, strict=True))

    # 1. Try damped Newton-Raphson from a realistic 10% starting guess
    guess = 0.10
    for _ in range(100):
        f_val = _npv(guess)
        if abs(f_val) < 1e-7:
            return Decimal(str(guess * 100.0)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        df_val = _d_npv(guess)
        if abs(df_val) < 1e-12:
            break
        step = f_val / df_val
        next_guess = guess - step
        if next_guess <= -0.9999 or next_guess > 100.0 or not math.isfinite(next_guess):
            break
        if abs(next_guess - guess) < 1e-9:
            return Decimal(str(next_guess * 100.0)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        guess = next_guess

    # 2. Guaranteed-convergence Bisection fallback over [-0.999, 50.0]
    lo, hi = -0.999, 50.0
    f_lo, f_hi = _npv(lo), _npv(hi)
    if math.isnan(f_lo) or math.isnan(f_hi) or f_lo * f_hi > 0:
        return None

    for _ in range(200):
        mid = (lo + hi) / 2.0
        f_mid = _npv(mid)
        if abs(f_mid) < 1e-7 or (hi - lo) < 1e-9:
            return Decimal(str(mid * 100.0)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if f_lo * f_mid <= 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid

    return Decimal(str(((lo + hi) / 2.0) * 100.0)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def reconcile_fifo_lots(transactions: list[LedgerTxn]) -> FifoReconciliation:
    """Replay chronological transactions supporting both Unit-Based FIFO and Amount-Only (₹) tracking."""
    ordered = sorted(transactions, key=lambda t: (t.txn_date, str(t.id)))
    all_have_units = bool(ordered) and all(t.units is not None and t.units > Decimal("0") for t in ordered)

    if not all_have_units:
        # Amount-Only (₹) tracking mode: track exact net invested capital and cash flows without requiring units
        invested = Decimal("0")
        realized = Decimal("0")
        cashflows: list[tuple[date, Decimal]] = []
        for txn in ordered:
            if txn.txn_type in BUY_TYPES:
                cost = txn.gross_amount_inr + txn.charges_inr
                invested += cost
                if txn.txn_type != "dividend_reinvest":
                    cashflows.append((txn.txn_date, -cost))
            elif txn.txn_type in SELL_TYPES:
                proceeds = txn.gross_amount_inr - txn.charges_inr
                if proceeds > invested:
                    realized += proceeds - invested
                    invested = Decimal("0")
                else:
                    invested -= proceeds
                cashflows.append((txn.txn_date, proceeds))
        return FifoReconciliation(
            has_units=False,
            total_units=None,
            avg_cost_price=None,
            invested_amount_inr=invested.quantize(TWO_DP, rounding=ROUND_HALF_UP),
            realized_gain_inr=realized.quantize(TWO_DP, rounding=ROUND_HALF_UP),
            open_lots=[],
            cashflows=cashflows,
        )

    open_lots: list[OpenFifoLot] = []
    realized_gain = Decimal("0")
    cashflows = []

    for txn in ordered:
        assert txn.units is not None  # noqa: S101
        if txn.txn_type in BUY_TYPES:
            effective_cost_per_unit = (
                (txn.gross_amount_inr + txn.charges_inr) / txn.units
            ).quantize(SIX_DP, rounding=ROUND_HALF_UP)
            open_lots.append(
                OpenFifoLot(
                    buy_txn_id=txn.id,
                    acquired_date=txn.txn_date,
                    original_units=txn.units.quantize(SIX_DP),
                    remaining_units=txn.units.quantize(SIX_DP),
                    cost_per_unit=effective_cost_per_unit,
                )
            )
            if txn.txn_type != "dividend_reinvest":
                cashflows.append((txn.txn_date, -(txn.gross_amount_inr + txn.charges_inr)))

        elif txn.txn_type in SELL_TYPES:
            available = sum((lot.remaining_units for lot in open_lots), Decimal("0"))
            if txn.units > available + Decimal("0.000001"):
                raise InsufficientUnitsError(
                    f"Cannot sell {txn.units:.4f} units because only {available:.4f} units are held."
                )

            units_to_sell = txn.units
            net_sell_price = (
                (txn.gross_amount_inr - txn.charges_inr) / txn.units
            ).quantize(SIX_DP, rounding=ROUND_HALF_UP)

            for lot in open_lots:
                if units_to_sell <= Decimal("0"):
                    break
                if lot.remaining_units <= Decimal("0"):
                    continue
                consumed = min(lot.remaining_units, units_to_sell)
                lot.remaining_units = (lot.remaining_units - consumed).quantize(SIX_DP)
                units_to_sell = (units_to_sell - consumed).quantize(SIX_DP)
                realized_gain += (net_sell_price - lot.cost_per_unit) * consumed

            cashflows.append((txn.txn_date, txn.gross_amount_inr - txn.charges_inr))

    active_lots = [lot for lot in open_lots if lot.remaining_units > Decimal("0")]
    total_units = sum((lot.remaining_units for lot in active_lots), Decimal("0")).quantize(SIX_DP)
    invested = sum(
        (lot.remaining_units * lot.cost_per_unit for lot in active_lots), Decimal("0")
    ).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    avg_cost = (
        (invested / total_units).quantize(SIX_DP, rounding=ROUND_HALF_UP)
        if total_units > Decimal("0")
        else Decimal("0.000000")
    )

    return FifoReconciliation(
        has_units=True,
        total_units=total_units,
        avg_cost_price=avg_cost,
        invested_amount_inr=invested,
        realized_gain_inr=realized_gain.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        open_lots=active_lots,
        cashflows=cashflows,
    )
