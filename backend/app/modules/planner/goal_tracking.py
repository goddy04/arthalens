"""Accurate Corpus-Based Goal Progress, Recurring SIP & Projection Engine.

Strictly separates five independent financial metrics per goal:
1. Current Corpus        — Latest market value of all goal-linked investments (Suggested + Other).
                           Never silently substitutes historical invested cost when market data is missing.
2. Monthly Contribution  — Ongoing monthly equivalent strictly from active recurring SIP schedules
                           (`sip_investments`), never inferred from old lump-sum transactions.
3. Required Monthly SIP  — Exact financial formula compounding Current Corpus + future SIPs to Target.
4. Monthly Gap           — Signed `Required Monthly SIP - Monthly Contribution` (+ shortfall, 0 on target, - surplus).
5. Projected Corpus      — `FV(Current Corpus) + FV(Active Monthly Contribution)` at target date.
6. Goal Progress (%)     — `(Current Corpus / Inflation-Adjusted Target) * 100`.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.goals.domain import (
    future_value_lumpsum,
    future_value_monthly_sip,
    inflation_adjusted_target,
    months_between,
    required_monthly_sip,
)
from app.modules.market_data.amfi import classify_nav_freshness
from app.modules.market_data.models import MutualFundScheme
from app.modules.portfolio.models import PortfolioHolding, PortfolioTransaction, SipInvestment

TWO_DP = Decimal("0.01")
INFLOW_TYPES = frozenset({"buy", "sip", "switch_in", "dividend_reinvest"})
OUTFLOW_TYPES = frozenset({"sell", "switch_out"})
MANUAL_VALUATION_STALE_DAYS = 30
GAP_TOLERANCE_INR = Decimal("50.00")


def sip_monthly_equivalent(amount_inr: Decimal, frequency: str) -> Decimal:
    """Convert a recurring SIP amount to its exact monthly equivalent."""
    if frequency == "weekly":
        return (amount_inr * Decimal("52") / Decimal("12")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if frequency == "quarterly":
        return (amount_inr / Decimal("3")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return amount_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)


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
    valuation_status: str  # current | outdated | unavailable
    valuation_as_of: date | None
    active_sip_monthly_inr: Decimal
    transaction_count: int


@dataclass(frozen=True)
class GoalActualInvestments:
    goal_id: UUID
    total_invested_inr: Decimal
    current_corpus_inr: Decimal
    valuation_status: str  # current | outdated | unavailable | partial_unavailable
    valuation_warning: str | None
    unvalued_count: int
    outdated_count: int
    monthly_contribution_inr: Decimal
    active_sips_count: int
    entries: list[GoalInvestmentEntry]


def _resolve_scheme_market_value(
    *,
    holding: PortfolioHolding | None,
    scheme: MutualFundScheme | None,
    goal_net_invested: Decimal,
    goal_net_units: Decimal | None,
    today: date,
) -> tuple[Decimal | None, str, date | None]:
    """Return `(market_value_inr, valuation_status, as_of_date)` without faking missing values."""
    if holding is None:
        return None, "unavailable", None

    if holding.valuation_mode == "manual":
        if holding.manual_current_value_inr is None:
            return None, "unavailable", None
        ratio = (
            min(Decimal("1"), goal_net_invested / holding.invested_amount_inr)
            if holding.invested_amount_inr > Decimal("0")
            else Decimal("1")
        )
        val = (holding.manual_current_value_inr * ratio).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        as_of = holding.valued_as_of
        if as_of is not None and (today - as_of).days > MANUAL_VALUATION_STALE_DAYS:
            return val, "outdated", as_of
        return val, "current", as_of

    # Auto AMFI NAV mode
    if scheme is None or scheme.latest_nav is None:
        return None, "unavailable", scheme.latest_nav_date if scheme else None

    freshness = classify_nav_freshness(scheme.latest_nav_date, today=today)
    v_status = "outdated" if freshness == "stale" else "current"

    if goal_net_units is not None and goal_net_units > Decimal("0"):
        val = (goal_net_units * scheme.latest_nav).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        return val, v_status, scheme.latest_nav_date

    if holding.total_units is not None and holding.invested_amount_inr > Decimal("0"):
        ratio = min(Decimal("1"), goal_net_invested / holding.invested_amount_inr)
        val = (holding.total_units * scheme.latest_nav * ratio).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        return val, v_status, scheme.latest_nav_date

    return None, "unavailable", scheme.latest_nav_date


async def aggregate_goal_transactions(
    session: AsyncSession,
    *,
    user_id: UUID,
    today: date | None = None,
) -> dict[UUID, GoalActualInvestments]:
    """Aggregate goal-linked historical investments, live market corpus, and active recurring SIPs.

    - Excludes transactions/SIPs with `goal_id IS NULL`.
    - Consolidates multiple transactions for the same `(goal_id, scheme/stock)` into one entry.
    - Derives Current Corpus strictly from latest market value (NAV or manual valuation) and flags
      outdated or unavailable market data transparently.
    - Derives Monthly Contribution strictly from active `SipInvestment` schedules.
    """
    ref_today = today or date.today()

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

    sip_rows = (
        await session.execute(
            select(SipInvestment, MutualFundScheme)
            .join(MutualFundScheme, SipInvestment.scheme_id == MutualFundScheme.id)
            .where(
                SipInvestment.user_id == user_id,
                SipInvestment.goal_id.is_not(None),
                SipInvestment.status == "active",
            )
        )
    ).all()

    if not txn_rows and not sip_rows:
        return {}

    holding_rows = (
        await session.execute(
            select(PortfolioHolding, MutualFundScheme)
            .outerjoin(MutualFundScheme, PortfolioHolding.scheme_id == MutualFundScheme.id)
            .where(PortfolioHolding.user_id == user_id)
        )
    ).all()

    holding_by_scheme: dict[UUID, tuple[PortfolioHolding, MutualFundScheme | None]] = {}
    for h, s in holding_rows:
        if h.scheme_id is not None:
            holding_by_scheme[h.scheme_id] = (h, s)

    # 1. Group active recurring SIPs by (goal_id, scheme_id)
    sip_monthly_by_goal: dict[UUID, Decimal] = {}
    sip_count_by_goal: dict[UUID, int] = {}
    sip_monthly_by_goal_scheme: dict[tuple[UUID, UUID], Decimal] = {}
    sip_scheme_meta: dict[UUID, MutualFundScheme] = {}

    for sip, scheme in sip_rows:
        if sip.goal_id is None:
            continue
        if sip.end_date is not None and sip.end_date < ref_today:
            continue
        monthly_eq = sip_monthly_equivalent(sip.amount_inr, sip.frequency)
        sip_monthly_by_goal[sip.goal_id] = sip_monthly_by_goal.get(
            sip.goal_id, Decimal("0.00")
        ) + monthly_eq
        sip_count_by_goal[sip.goal_id] = sip_count_by_goal.get(sip.goal_id, 0) + 1
        key = (sip.goal_id, sip.scheme_id)
        sip_monthly_by_goal_scheme[key] = sip_monthly_by_goal_scheme.get(
            key, Decimal("0.00")
        ) + monthly_eq
        sip_scheme_meta[sip.scheme_id] = scheme

    # 2. Group historical transactions by (goal_id, asset_type, identifier)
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
                "scheme": scheme,
                "scheme_code": scheme_code,
                "stock_symbol": txn.stock_symbol.upper() if txn.stock_symbol else None,
                "name": name,
                "category": category,
                "net_invested": Decimal("0"),
                "net_units": Decimal("0"),
                "all_have_units": True,
                "txn_count": 0,
            }

        bucket = buckets[bkey]
        if txn.units is None:
            bucket["all_have_units"] = False
        if txn.txn_type in INFLOW_TYPES:
            bucket["net_invested"] += txn.gross_amount_inr
            if txn.units is not None:
                bucket["net_units"] += txn.units
            bucket["txn_count"] += 1
        elif txn.txn_type in OUTFLOW_TYPES:
            bucket["net_invested"] -= txn.gross_amount_inr
            if txn.units is not None:
                bucket["net_units"] -= txn.units
            bucket["txn_count"] += 1

    # Ensure active SIPs for schemes without transactions yet still surface cleanly
    for gid, sid in sip_monthly_by_goal_scheme:
        bkey = (gid, "mutual_fund", str(sid))
        if bkey not in buckets:
            scheme = sip_scheme_meta.get(sid)
            buckets[bkey] = {
                "goal_id": gid,
                "asset_type": "mutual_fund",
                "scheme_id": sid,
                "scheme": scheme,
                "scheme_code": scheme.amfi_scheme_code if scheme else None,
                "stock_symbol": None,
                "name": scheme.scheme_name if scheme else f"Scheme {sid}",
                "category": (scheme.sebi_sub_category or "Mutual Fund") if scheme else "Mutual Fund",
                "net_invested": Decimal("0"),
                "net_units": Decimal("0"),
                "all_have_units": False,
                "txn_count": 0,
            }

    by_goal_entries: dict[UUID, list[GoalInvestmentEntry]] = {}
    for bucket in buckets.values():
        gid: UUID = bucket["goal_id"]
        sid: UUID | None = bucket["scheme_id"]
        net_inv = max(Decimal("0.00"), bucket["net_invested"]).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        active_sip_amt = (
            sip_monthly_by_goal_scheme.get((gid, sid), Decimal("0.00")).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            if sid is not None
            else Decimal("0.00")
        )
        if net_inv <= Decimal("0.00") and active_sip_amt <= Decimal("0.00"):
            continue

        curr_val: Decimal | None = None
        v_status = "current"
        as_of: date | None = None

        if net_inv > Decimal("0.00"):
            if sid is not None and sid in holding_by_scheme:
                h_obj, s_obj = holding_by_scheme[sid]
                goal_units = (
                    max(Decimal("0"), bucket["net_units"])
                    if bucket["all_have_units"]
                    else None
                )
                curr_val, v_status, as_of = _resolve_scheme_market_value(
                    holding=h_obj,
                    scheme=s_obj or bucket["scheme"],
                    goal_net_invested=net_inv,
                    goal_net_units=goal_units,
                    today=ref_today,
                )
            else:
                curr_val, v_status, as_of = None, "unavailable", None
        else:
            # Active SIP scheduled but ₹0 invested yet -> corpus contribution is ₹0.00 (current)
            curr_val, v_status, as_of = Decimal("0.00"), "current", ref_today

        entry = GoalInvestmentEntry(
            asset_type=bucket["asset_type"],
            scheme_id=sid,
            scheme_code=bucket["scheme_code"],
            stock_symbol=bucket["stock_symbol"],
            name=bucket["name"],
            category=bucket["category"],
            invested_amount_inr=net_inv,
            current_value_inr=curr_val,
            valuation_status=v_status,
            valuation_as_of=as_of,
            active_sip_monthly_inr=active_sip_amt,
            transaction_count=bucket["txn_count"],
        )
        by_goal_entries.setdefault(gid, []).append(entry)

    all_goal_ids = set(by_goal_entries.keys()) | set(sip_monthly_by_goal.keys())
    result: dict[UUID, GoalActualInvestments] = {}

    for gid in all_goal_ids:
        entries = by_goal_entries.get(gid, [])
        entries.sort(
            key=lambda e: (e.current_value_inr or Decimal("0"), e.invested_amount_inr, e.active_sip_monthly_inr),
            reverse=True,
        )
        total_inv = sum((e.invested_amount_inr for e in entries), Decimal("0.00")).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        invested_entries = [e for e in entries if e.invested_amount_inr > Decimal("0.00")]
        unvalued = [e for e in invested_entries if e.current_value_inr is None]
        outdated = [e for e in invested_entries if e.valuation_status == "outdated"]

        corpus = sum(
            (e.current_value_inr for e in entries if e.current_value_inr is not None),
            Decimal("0.00"),
        ).quantize(TWO_DP, rounding=ROUND_HALF_UP)

        warning: str | None = None
        if unvalued and len(unvalued) == len(invested_entries):
            overall_v_status = "unavailable"
            warning = (
                f"Latest market valuation is unavailable for {len(unvalued)} linked investment(s). "
                "Current Corpus does not substitute historical cost — sync AMFI NAV or update manual value."
            )
        elif unvalued:
            overall_v_status = "partial_unavailable"
            warning = (
                f"Market value is unavailable for {len(unvalued)} of {len(invested_entries)} linked "
                "investments; Current Corpus includes only valued holdings."
            )
        elif outdated:
            overall_v_status = "outdated"
            oldest = min((e.valuation_as_of for e in outdated if e.valuation_as_of), default=None)
            date_note = f" (oldest NAV: {oldest.isoformat()})" if oldest else ""
            warning = (
                f"Market data is outdated for {len(outdated)} linked investment(s){date_note}. "
                "Sync AMFI NAVs or update manual current value for up-to-date projections."
            )
        else:
            overall_v_status = "current"

        result[gid] = GoalActualInvestments(
            goal_id=gid,
            total_invested_inr=total_inv,
            current_corpus_inr=corpus,
            valuation_status=overall_v_status,
            valuation_warning=warning,
            unvalued_count=len(unvalued),
            outdated_count=len(outdated),
            monthly_contribution_inr=sip_monthly_by_goal.get(gid, Decimal("0.00")).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            ),
            active_sips_count=sip_count_by_goal.get(gid, 0),
            entries=entries,
        )
    return result


def split_suggested_and_other_investments(
    actual: GoalActualInvestments | None,
    suggested_scheme_codes: set[str],
) -> tuple[dict[str, GoalInvestmentEntry], list[dict[str, Any]]]:
    """Partition a goal's linked investments into mutually exclusive Suggested vs Other lists."""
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
                    "valuation_status": entry.valuation_status,
                    "valuation_as_of": (
                        entry.valuation_as_of.isoformat() if entry.valuation_as_of else None
                    ),
                    "active_sip_monthly_inr": f"{entry.active_sip_monthly_inr:.2f}",
                    "transaction_count": entry.transaction_count,
                }
            )
    return matched_suggested, other_investments


def compute_goal_corpus_metrics(
    *,
    goal_id: UUID | None,
    goal_name: str,
    horizon_bucket: str,
    target_date: date,
    target_amount_today_inr: Decimal,
    inflation_rate_pct: Decimal,
    current_saved_inr: Decimal,
    default_return_pct: Decimal,
    expected_return_override_pct: Decimal | None,
    actual: GoalActualInvestments | None,
    other_investments: list[dict[str, Any]] | None = None,
    allocated_monthly_sip_inr: Decimal = Decimal("0.00"),
    today: date | None = None,
) -> dict[str, Any]:
    """Compute all 5 independent corpus-based goal metrics + progress percentage."""
    ref_today = today or date.today()
    months = max(0, months_between(ref_today, target_date))
    future_target = inflation_adjusted_target(
        target_today_inr=target_amount_today_inr,
        inflation_rate_pct=inflation_rate_pct,
        months=months,
    )

    expected_return_pct = (
        expected_return_override_pct
        if expected_return_override_pct is not None
        else default_return_pct
    ).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return_source = "user_custom" if expected_return_override_pct is not None else "model_default"

    linked_corpus = actual.current_corpus_inr if actual is not None else Decimal("0.00")
    total_invested = actual.total_invested_inr if actual is not None else Decimal("0.00")
    current_corpus = (current_saved_inr + linked_corpus).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    monthly_contribution = (
        actual.monthly_contribution_inr if actual is not None else Decimal("0.00")
    )
    active_sips_count = actual.active_sips_count if actual is not None else 0
    valuation_status = actual.valuation_status if actual is not None else "current"
    valuation_warning = actual.valuation_warning if actual is not None else None

    # 6. Goal Progress (%) strictly from Current Corpus / Target Amount
    goal_progress_pct = (
        ((current_corpus / future_target) * Decimal("100")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        if future_target > Decimal("0")
        else Decimal("100.00")
    )
    is_goal_achieved = current_corpus >= future_target and future_target > Decimal("0")

    # 3. Required Monthly SIP (accounts for Current Corpus growth + future monthly compounding)
    if is_goal_achieved:
        req_sip = Decimal("0.00")
    else:
        req_sip = required_monthly_sip(
            future_target_inr=future_target,
            current_saved_inr=current_corpus,
            annual_return_pct=expected_return_pct,
            months=max(1, months),
        )

    # 4. Monthly Gap = Required Monthly SIP - Actual Monthly Contribution (signed!)
    monthly_gap = (req_sip - monthly_contribution).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if is_goal_achieved:
        monthly_gap_status = "achieved"
    elif monthly_gap > GAP_TOLERANCE_INR:
        monthly_gap_status = "shortfall"
    elif monthly_gap < -GAP_TOLERANCE_INR:
        monthly_gap_status = "surplus"
    else:
        monthly_gap_status = "on_target"

    # 5. Projected Corpus = FV(Current Corpus) + FV(Active Monthly Contribution)
    fv_existing = future_value_lumpsum(
        principal_inr=current_corpus,
        annual_return_pct=expected_return_pct,
        months=months,
    )
    fv_future_sips = future_value_monthly_sip(
        monthly_sip_inr=monthly_contribution,
        annual_return_pct=expected_return_pct,
        months=months,
    )
    projected_corpus = (fv_existing + fv_future_sips).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    projected_vs_target_delta = (projected_corpus - future_target).quantize(
        TWO_DP, rounding=ROUND_HALF_UP
    )
    shortfall_inr = max(Decimal("0.00"), (future_target - projected_corpus).quantize(TWO_DP))
    extra_sip_needed = max(Decimal("0.00"), monthly_gap)

    if is_goal_achieved:
        status = "achieved"
        is_enough = True
    elif projected_corpus >= future_target * Decimal("0.95"):
        status = "on_track"
        is_enough = True
    elif projected_corpus >= future_target * Decimal("0.50"):
        status = "partial_shortfall"
        is_enough = False
    else:
        status = "needs_action"
        is_enough = False

    target_label = target_date.strftime("%b %Y")
    other_list = other_investments if other_investments is not None else []

    if is_goal_achieved:
        action = (
            f"Goal achieved! Your Current Corpus of ₹{current_corpus:,.0f} already meets or "
            f"exceeds your ₹{future_target:,.0f} target ({goal_progress_pct:.1f}%). "
            "No further monthly SIP is required — consider shifting this corpus to low-volatility "
            "Liquid/Short-Duration funds to protect capital until you need it."
        )
    elif status == "on_track":
        if monthly_gap_status == "surplus":
            action = (
                f"Ahead of schedule! Your Current Corpus (₹{current_corpus:,.0f}) plus active "
                f"SIPs of ₹{monthly_contribution:,.0f}/mo (₹{abs(monthly_gap):,.0f}/mo above "
                f"required) is estimated to grow to ₹{projected_corpus:,.0f} by {target_label} "
                f"at {expected_return_pct}% p.a. — ₹{projected_vs_target_delta:,.0f} above target."
            )
        else:
            action = (
                f"On track! Your Current Corpus (₹{current_corpus:,.0f}) plus active SIPs of "
                f"₹{monthly_contribution:,.0f}/mo is estimated to grow to ₹{projected_corpus:,.0f} "
                f"by {target_label} at {expected_return_pct}% p.a., meeting your ₹{future_target:,.0f} target."
            )
    elif monthly_contribution == Decimal("0.00") and current_corpus > Decimal("0.00"):
        action = (
            f"Your Current Corpus of ₹{current_corpus:,.0f} is estimated to grow to "
            f"₹{projected_corpus:,.0f} by {target_label} at {expected_return_pct}% p.a. with "
            f"no active monthly SIPs (projected shortfall: ₹{shortfall_inr:,.0f}). "
            f"Start an active recurring SIP of ₹{req_sip:,.0f}/month linked to '{goal_name}' to close the gap."
        )
    else:
        action = (
            f"Projected shortfall of ₹{shortfall_inr:,.0f}: At {expected_return_pct}% p.a., your "
            f"Current Corpus (₹{current_corpus:,.0f}) + active SIPs (₹{monthly_contribution:,.0f}/mo) "
            f"is estimated to reach ₹{projected_corpus:,.0f} vs ₹{future_target:,.0f} needed by "
            f"{target_label}. Increase active monthly SIP by ₹{extra_sip_needed:,.0f}/mo to stay on track."
        )

    return {
        "goal_id": str(goal_id) if goal_id else None,
        "goal_name": goal_name,
        "horizon_bucket": horizon_bucket,
        "target_date": target_date.isoformat(),
        "months_remaining": months,
        "target_amount_today_inr": f"{target_amount_today_inr:.2f}",
        "inflation_adjusted_target_inr": f"{future_target:.2f}",
        # 5 Independent Metrics + Progress
        "current_corpus_inr": f"{current_corpus:.2f}",
        "linked_investments_market_value_inr": f"{linked_corpus:.2f}",
        "total_invested_inr": f"{total_invested:.2f}",
        "valuation_status": valuation_status,
        "valuation_warning": valuation_warning,
        "monthly_contribution_inr": f"{monthly_contribution:.2f}",
        "active_sips_count": active_sips_count,
        "assumed_return_pct": f"{expected_return_pct:.2f}",
        "expected_return_source": return_source,
        "required_monthly_sip_inr": f"{req_sip:.2f}",
        "monthly_gap_inr": f"{monthly_gap:.2f}",
        "monthly_gap_status": monthly_gap_status,
        "projected_corpus_inr": f"{projected_corpus:.2f}",
        "projected_corpus_from_existing_inr": f"{fv_existing:.2f}",
        "projected_corpus_from_sips_inr": f"{fv_future_sips:.2f}",
        "projected_vs_target_delta_inr": f"{projected_vs_target_delta:.2f}",
        "goal_progress_pct": f"{goal_progress_pct:.2f}",
        "is_goal_achieved": is_goal_achieved,
        # Backwards-compatible aliases
        "allocated_monthly_sip_inr": f"{allocated_monthly_sip_inr:.2f}",
        "paying_now_monthly_inr": f"{monthly_contribution:.2f}",
        "actual_invested_total_inr": f"{total_invested:.2f}",
        "actual_current_value_inr": f"{linked_corpus:.2f}",
        "shortfall_inr": f"{shortfall_inr:.2f}",
        "extra_monthly_sip_needed_inr": f"{extra_sip_needed:.2f}",
        "achievement_pct": f"{min(Decimal('100.00'), goal_progress_pct):.2f}",
        "is_enough": is_enough,
        "status": status,
        "action_plan": action,
        "other_investments": other_list,
    }


def overlay_live_actuals_on_feasibility(
    *,
    feasibility: dict[str, Any],
    actual: GoalActualInvestments | None,
    other_investments: list[dict[str, Any]],
    current_saved_inr: Decimal = Decimal("0.00"),
    expected_return_override_pct: Decimal | None = None,
    target_amount_today_inr: Decimal | None = None,
    inflation_rate_pct: Decimal = Decimal("6.00"),
    target_date_obj: date | None = None,
) -> dict[str, Any]:
    """Recompute all 5 corpus-based metrics live for a stored goal feasibility card."""
    t_date = target_date_obj
    if t_date is None:
        try:
            t_date = date.fromisoformat(str(feasibility.get("target_date", "")))
        except ValueError:
            t_date = date.today()

    return compute_goal_corpus_metrics(
        goal_id=UUID(str(feasibility["goal_id"])) if feasibility.get("goal_id") else None,
        goal_name=str(feasibility.get("goal_name", "")),
        horizon_bucket=str(feasibility.get("horizon_bucket", "medium")),
        target_date=t_date,
        target_amount_today_inr=(
            target_amount_today_inr
            if target_amount_today_inr is not None
            else Decimal(str(feasibility.get("target_amount_today_inr", "0")))
        ),
        inflation_rate_pct=inflation_rate_pct,
        current_saved_inr=current_saved_inr,
        default_return_pct=Decimal(str(feasibility.get("assumed_return_pct", "9.50"))),
        expected_return_override_pct=expected_return_override_pct,
        actual=actual,
        other_investments=other_investments,
        allocated_monthly_sip_inr=Decimal(str(feasibility.get("allocated_monthly_sip_inr", "0"))),
    )
