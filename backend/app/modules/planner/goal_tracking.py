"""Live aggregation of actual goal-linked portfolio transactions.

Single source of truth: derives every goal's 'Paying Right Now' total,
per-suggested-fund actual invested amounts, and consolidated 'Other Investments'
strictly from `portfolio_transactions` rows where `goal_id` matches the goal.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.goals.domain import future_value_lumpsum, future_value_monthly_sip
from app.modules.market_data.models import MutualFundScheme
from app.modules.portfolio.models import PortfolioHolding, PortfolioTransaction

TWO_DP = Decimal("0.01")
INFLOW_TYPES = frozenset({"buy", "sip", "switch_in", "dividend_reinvest"})
OUTFLOW_TYPES = frozenset({"sell", "switch_out"})


@dataclass(frozen=True)
class GoalInvestmentEntry:
    asset_type: str  # mutual_fund | stock
    scheme_id: UUID | None
    scheme_code: str | None
    stock_symbol: str | None
    name: str
    category: str | None
    invested_amount_inr: Decimal
    current_value_inr: Decimal | None
    transaction_count: int


@dataclass(frozen=True)
class GoalActualInvestments:
    goal_id: UUID
    total_invested_inr: Decimal
    total_current_value_inr: Decimal | None
    entries: list[GoalInvestmentEntry]


def _resolve_holding_current_value(
    holding: PortfolioHolding,
    scheme: MutualFundScheme | None,
) -> Decimal | None:
    if holding.valuation_mode == "manual":
        if holding.manual_current_value_inr is None:
            return None
        return holding.manual_current_value_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if holding.total_units is not None and scheme is not None and scheme.latest_nav is not None:
        return (holding.total_units * scheme.latest_nav).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if holding.current_value_inr is not None:
        return holding.current_value_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return None


async def aggregate_goal_transactions(
    session: AsyncSession,
    *,
    user_id: UUID,
) -> dict[UUID, GoalActualInvestments]:
    """Aggregate actual transactions per goal with zero double counting.

    - Excludes transactions with `goal_id IS NULL`.
    - Consolidates multiple transactions for the same `(goal_id, scheme/stock)` into one entry.
    - Computes net invested amount (`inflows - outflows`, floored at ₹0).
    - Resolves proportional current value from `PortfolioHolding` if available.
    """
    txn_rows = (
        await session.execute(
            select(PortfolioTransaction, MutualFundScheme)
            .outerjoin(MutualFundScheme, PortfolioTransaction.scheme_id == MutualFundScheme.id)
            .where(
                PortfolioTransaction.user_id == user_id,
                PortfolioTransaction.goal_id.is_not(None),
            )
            .order_by(PortfolioTransaction.txn_date.asc(), PortfolioTransaction.created_at.asc())
        )
    ).all()

    if not txn_rows:
        return {}

    # Load user's holdings to resolve current values for mutual fund schemes
    holding_rows = (
        await session.execute(
            select(PortfolioHolding, MutualFundScheme)
            .outerjoin(MutualFundScheme, PortfolioHolding.scheme_id == MutualFundScheme.id)
            .where(PortfolioHolding.user_id == user_id)
        )
    ).all()

    # Map scheme_id -> (total_holding_invested, total_holding_current_value)
    holding_val_by_scheme: dict[UUID, tuple[Decimal, Decimal | None]] = {}
    for h, s in holding_rows:
        if h.scheme_id is None:
            continue
        curr = _resolve_holding_current_value(h, s)
        prev_inv, prev_curr = holding_val_by_scheme.get(h.scheme_id, (Decimal("0"), None))
        new_inv = prev_inv + h.invested_amount_inr
        if curr is not None:
            new_curr = (prev_curr or Decimal("0")) + curr
        else:
            new_curr = prev_curr
        holding_val_by_scheme[h.scheme_id] = (new_inv, new_curr)

    # Group strictly by (goal_id, asset_type, identifier)
    # Using a dict keyed by (goal_id, asset_type, key) guarantees each txn is processed once.
    buckets: dict[tuple[UUID, str, str], dict[str, Any]] = {}
    for txn, scheme in txn_rows:
        if txn.goal_id is None:
            continue
        if txn.asset_type == "stock" and txn.stock_symbol:
            ident = txn.stock_symbol.upper()
            name = ident
            scheme_code = None
            category = "Stock"
        elif txn.scheme_id is not None:
            ident = str(txn.scheme_id)
            name = scheme.scheme_name if scheme else f"Scheme {txn.scheme_id}"
            scheme_code = scheme.amfi_scheme_code if scheme else None
            category = (scheme.sebi_sub_category or "Mutual Fund") if scheme else "Mutual Fund"
        else:
            continue

        bkey = (txn.goal_id, txn.asset_type, ident)
        if bkey not in buckets:
            buckets[bkey] = {
                "goal_id": txn.goal_id,
                "asset_type": txn.asset_type,
                "scheme_id": txn.scheme_id,
                "scheme_code": scheme_code,
                "stock_symbol": txn.stock_symbol.upper() if txn.stock_symbol else None,
                "name": name,
                "category": category,
                "net_invested": Decimal("0"),
                "txn_count": 0,
            }

        bucket = buckets[bkey]
        if txn.txn_type in INFLOW_TYPES:
            bucket["net_invested"] += txn.gross_amount_inr
            bucket["txn_count"] += 1
        elif txn.txn_type in OUTFLOW_TYPES:
            bucket["net_invested"] -= txn.gross_amount_inr
            bucket["txn_count"] += 1

    by_goal: dict[UUID, list[GoalInvestmentEntry]] = {}
    for bucket in buckets.values():
        net_inv = max(Decimal("0.00"), bucket["net_invested"]).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        if net_inv <= Decimal("0.00"):
            continue

        curr_val: Decimal | None = None
        sid: UUID | None = bucket["scheme_id"]
        if sid is not None and sid in holding_val_by_scheme:
            h_inv, h_curr = holding_val_by_scheme[sid]
            if h_curr is not None and h_inv > Decimal("0"):
                ratio = min(Decimal("1"), net_inv / h_inv)
                curr_val = (h_curr * ratio).quantize(TWO_DP, rounding=ROUND_HALF_UP)

        entry = GoalInvestmentEntry(
            asset_type=bucket["asset_type"],
            scheme_id=sid,
            scheme_code=bucket["scheme_code"],
            stock_symbol=bucket["stock_symbol"],
            name=bucket["name"],
            category=bucket["category"],
            invested_amount_inr=net_inv,
            current_value_inr=curr_val,
            transaction_count=bucket["txn_count"],
        )
        by_goal.setdefault(bucket["goal_id"], []).append(entry)

    result: dict[UUID, GoalActualInvestments] = {}
    for gid, entries in by_goal.items():
        entries.sort(key=lambda e: e.invested_amount_inr, reverse=True)
        total_inv = sum((e.invested_amount_inr for e in entries), Decimal("0.00")).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        curr_vals = [e.current_value_inr for e in entries if e.current_value_inr is not None]
        total_curr = (
            sum(curr_vals, Decimal("0.00")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            if curr_vals and len(curr_vals) == len(entries)
            else None
        )
        result[gid] = GoalActualInvestments(
            goal_id=gid,
            total_invested_inr=total_inv,
            total_current_value_inr=total_curr,
            entries=entries,
        )
    return result


def split_suggested_and_other_investments(
    actual: GoalActualInvestments | None,
    suggested_scheme_codes: set[str],
) -> tuple[dict[str, GoalInvestmentEntry], list[dict[str, Any]]]:
    """Partition a goal's actual investments into mutually exclusive Suggested vs Other lists.

    Because every entry is placed in EITHER `matched_suggested` OR `other_investments`,
    no transaction can ever be double-counted.
    """
    if actual is None:
        return {}, []

    matched_suggested: dict[str, GoalInvestmentEntry] = {}
    other_investments: list[dict[str, Any]] = []

    for entry in actual.entries:
        if entry.scheme_code and entry.scheme_code in suggested_scheme_codes:
            matched_suggested[entry.scheme_code] = entry
        else:
            other_investments.append(
                {
                    "asset_type": entry.asset_type,
                    "scheme_code": entry.scheme_code,
                    "stock_symbol": entry.stock_symbol,
                    "name": entry.name,
                    "category": entry.category,
                    "invested_amount_inr": f"{entry.invested_amount_inr:.2f}",
                    "current_value_inr": (
                        f"{entry.current_value_inr:.2f}"
                        if entry.current_value_inr is not None
                        else None
                    ),
                    "transaction_count": entry.transaction_count,
                }
            )
    return matched_suggested, other_investments


def overlay_live_actuals_on_feasibility(
    *,
    feasibility: dict[str, Any],
    actual: GoalActualInvestments | None,
    other_investments: list[dict[str, Any]],
    current_saved_inr: Decimal = Decimal("0.00"),
) -> dict[str, Any]:
    """Recompute a goal card's 'Paying Right Now', gap, and progress live from actual transactions."""
    out = dict(feasibility)
    paying_now = actual.total_invested_inr if actual is not None else Decimal("0.00")
    req_sip = Decimal(str(out.get("required_monthly_sip_inr", "0.00")))
    future_target = Decimal(str(out.get("inflation_adjusted_target_inr", "0.00")))
    assumed_rate = Decimal(str(out.get("assumed_return_pct", "8.00")))
    months = max(1, int(out.get("months_remaining", 1)))

    fv_existing = future_value_lumpsum(
        principal_inr=current_saved_inr,
        annual_return_pct=assumed_rate,
        months=months,
    )
    fv_sip = future_value_monthly_sip(
        monthly_sip_inr=paying_now,
        annual_return_pct=assumed_rate,
        months=months,
    )
    projected_corpus = (fv_existing + fv_sip).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    shortfall = max(
        Decimal("0.00"), (future_target - projected_corpus).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    )
    extra_sip = max(
        Decimal("0.00"), (req_sip - paying_now).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    )
    achievement_pct = (
        min(
            Decimal("100.00"),
            ((projected_corpus / future_target) * Decimal("100")).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            ),
        )
        if future_target > Decimal("0")
        else Decimal("100.00")
    )
    is_enough = achievement_pct >= Decimal("95.00")
    status = "on_track" if is_enough else ("partial_shortfall" if achievement_pct >= Decimal("50.00") else "needs_action")

    target_date_str = str(out.get("target_date", ""))
    try:
        target_label = date.fromisoformat(target_date_str).strftime("%b %Y")
    except ValueError:
        target_label = target_date_str

    other_total = sum(
        (Decimal(str(o["invested_amount_inr"])) for o in other_investments), Decimal("0.00")
    )
    other_note = (
        f" (including ₹{other_total:,.0f} from Other Investments outside suggested funds)"
        if other_total > Decimal("0")
        else ""
    )

    if is_enough:
        action = (
            f"Yes, this is enough! Based on your actual goal-linked transactions of "
            f"₹{paying_now:,.0f}{other_note}, continuing at this monthly pace (~{assumed_rate}% p.a.) "
            f"is projected to reach ₹{projected_corpus:,.0f} by {target_label}, meeting your "
            f"₹{future_target:,.0f} target."
        )
    elif paying_now == Decimal("0.00"):
        action = (
            f"No transactions linked to this goal yet (Paying Right Now: ₹0). "
            f"To achieve ₹{future_target:,.0f} by {target_label} ({months} months), invest "
            f"₹{req_sip:,.0f}/month and link your portfolio transactions to '{out.get('goal_name')}'."
        )
    else:
        action = (
            f"Not enough yet: Your actual transactions linked to this goal total "
            f"₹{paying_now:,.0f}{other_note}, versus ₹{req_sip:,.0f}/month needed to reach "
            f"₹{future_target:,.0f} by {target_label} ({months} months). "
            f"Monthly gap: +₹{extra_sip:,.0f}/mo (projected shortfall: ₹{shortfall:,.0f})."
        )

    out.update(
        {
            "paying_now_monthly_inr": f"{paying_now:.2f}",
            "actual_invested_total_inr": f"{paying_now:.2f}",
            "actual_current_value_inr": (
                f"{actual.total_current_value_inr:.2f}"
                if actual is not None and actual.total_current_value_inr is not None
                else None
            ),
            "projected_corpus_inr": f"{projected_corpus:.2f}",
            "shortfall_inr": f"{shortfall:.2f}",
            "extra_monthly_sip_needed_inr": f"{extra_sip:.2f}",
            "achievement_pct": f"{achievement_pct:.2f}",
            "is_enough": is_enough,
            "status": status,
            "action_plan": action,
            "other_investments": other_investments,
        }
    )
    return out
