"""Actual Portfolio Tracker, Manual Transaction Ledger, SIPs, and Watchlists routes."""

import hashlib
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession, write_audit_log
from app.modules.goals.models import FinancialGoal
from app.modules.market_data.amfi import classify_nav_freshness
from app.modules.market_data.models import MutualFundScheme
from app.modules.portfolio.domain import (
    InsufficientUnitsError,
    LedgerTxn,
    compute_xirr,
    reconcile_fifo_lots,
)
from app.modules.portfolio.models import (
    Portfolio,
    PortfolioHolding,
    PortfolioTransaction,
    SipInvestment,
    TaxLot,
    WatchlistItem,
)

router = APIRouter(prefix="/portfolios", tags=["portfolios"])
TWO_DP = Decimal("0.01")


def _envelope(data: Any) -> dict[str, Any]:
    return {"data": data, "meta": {"timestamp": datetime.now(UTC).isoformat()}}


def _fmt(val: Decimal | None, places: int = 2) -> str | None:
    return f"{val:.{places}f}" if val is not None else None


async def _get_or_create_default_portfolio(session: DbSession, user_id: UUID) -> Portfolio:
    res = await session.execute(
        select(Portfolio)
        .where(Portfolio.user_id == user_id)
        .order_by(Portfolio.is_default.desc(), Portfolio.created_at.asc())
        .limit(1)
    )
    portfolio = res.scalar_one_or_none()
    if portfolio is None:
        portfolio = Portfolio(
            user_id=user_id,
            name="Personal Portfolio",
            description="Primary actual investment holdings",
            is_default=True,
        )
        session.add(portfolio)
        await session.flush()
    return portfolio


async def _get_owned_portfolio(session: DbSession, user_id: UUID, portfolio_id: UUID) -> Portfolio:
    res = await session.execute(
        select(Portfolio).where(Portfolio.id == portfolio_id, Portfolio.user_id == user_id)
    )
    portfolio = res.scalar_one_or_none()
    if portfolio is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Portfolio not found.")
    return portfolio


def _is_holding_active(holding: PortfolioHolding) -> bool:
    if holding.total_units is not None:
        return holding.total_units > Decimal("0")
    return holding.invested_amount_inr > Decimal("0")


def _resolve_holding_valuation(
    holding: PortfolioHolding, scheme: MutualFundScheme
) -> tuple[Decimal | None, Decimal | None]:
    """Return (current_value_inr, unrealized_gain_inr) honoring manual vs AMFI NAV valuation mode."""
    if not _is_holding_active(holding):
        return Decimal("0.00"), Decimal("0.00")

    if holding.valuation_mode == "manual":
        if holding.manual_current_value_inr is None:
            return None, None
        curr_val = holding.manual_current_value_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        unreal = (curr_val - holding.invested_amount_inr).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        return curr_val, unreal

    if holding.total_units is not None and scheme.latest_nav is not None:
        curr_val = (holding.total_units * scheme.latest_nav).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        unreal = (curr_val - holding.invested_amount_inr).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        return curr_val, unreal
    return None, None


async def _rebuild_scheme_holding(
    session: DbSession,
    *,
    user_id: UUID,
    portfolio_id: UUID,
    scheme: MutualFundScheme,
    manual_current_value_override: Decimal | None = None,
    valuation_mode_override: str | None = None,
) -> PortfolioHolding | None:
    """Deterministically rebuild FIFO tax lots and PortfolioHolding for one mutual fund scheme."""
    txns = (
        await session.execute(
            select(PortfolioTransaction)
            .where(
                PortfolioTransaction.portfolio_id == portfolio_id,
                PortfolioTransaction.scheme_id == scheme.id,
            )
            .order_by(PortfolioTransaction.txn_date.asc(), PortfolioTransaction.created_at.asc())
        )
    ).scalars().all()

    prev_holding = (
        await session.execute(
            select(PortfolioHolding).where(
                PortfolioHolding.portfolio_id == portfolio_id,
                PortfolioHolding.scheme_id == scheme.id,
            )
        )
    ).scalar_one_or_none()
    prev_manual_val = prev_holding.manual_current_value_inr if prev_holding else None
    prev_val_mode = prev_holding.valuation_mode if prev_holding else None

    # Clear old lots & holding row for this scheme before deterministic replay
    await session.execute(
        delete(TaxLot).where(
            TaxLot.portfolio_id == portfolio_id, TaxLot.scheme_id == scheme.id
        )
    )
    await session.execute(
        delete(PortfolioHolding).where(
            PortfolioHolding.portfolio_id == portfolio_id, PortfolioHolding.scheme_id == scheme.id
        )
    )

    if not txns:
        return None

    ledger = [
        LedgerTxn(
            id=t.id,
            txn_type=t.txn_type,
            txn_date=t.txn_date,
            units=t.units,
            price_per_unit=t.price_per_unit,
            gross_amount_inr=t.gross_amount_inr,
            charges_inr=t.charges_inr,
        )
        for t in txns
    ]
    rec = reconcile_fifo_lots(ledger)

    for lot in rec.open_lots:
        session.add(
            TaxLot(
                user_id=user_id,
                portfolio_id=portfolio_id,
                buy_txn_id=lot.buy_txn_id,
                asset_type="mutual_fund",
                scheme_id=scheme.id,
                acquired_date=lot.acquired_date,
                original_units=lot.original_units,
                remaining_units=lot.remaining_units,
                cost_per_unit=lot.cost_per_unit,
            )
        )

    # Determine valuation mode & manual current value
    if valuation_mode_override is not None:
        valuation_mode = valuation_mode_override if rec.has_units else "manual"
    elif manual_current_value_override is not None:
        valuation_mode = "manual"
    elif not rec.has_units:
        valuation_mode = "manual"
    elif prev_val_mode is not None:
        valuation_mode = prev_val_mode
    else:
        valuation_mode = "nav"

    if manual_current_value_override is not None:
        manual_val: Decimal | None = manual_current_value_override
    elif valuation_mode_override == "nav":
        manual_val = None
    else:
        manual_val = prev_manual_val

    current_value: Decimal | None = None
    unrealized_gain: Decimal | None = None
    xirr_pct: Decimal | None = None
    valued_as_of: date | None = None

    is_active = (
        rec.total_units > Decimal("0")
        if rec.has_units and rec.total_units is not None
        else rec.invested_amount_inr > Decimal("0")
    )

    if not is_active:
        current_value = Decimal("0.00")
        unrealized_gain = Decimal("0.00")
        xirr_pct = compute_xirr(rec.cashflows)
        valued_as_of = date.today()
    elif valuation_mode == "manual":
        if manual_val is not None:
            current_value = manual_val.quantize(TWO_DP, rounding=ROUND_HALF_UP)
            unrealized_gain = (current_value - rec.invested_amount_inr).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            xirr_flows = list(rec.cashflows) + [(date.today(), current_value)]
            xirr_pct = compute_xirr(xirr_flows)
            valued_as_of = date.today()
    elif rec.total_units is not None and scheme.latest_nav is not None:
        current_value = (rec.total_units * scheme.latest_nav).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        unrealized_gain = (current_value - rec.invested_amount_inr).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        valuation_date = scheme.latest_nav_date or date.today()
        xirr_flows = list(rec.cashflows) + [(valuation_date, current_value)]
        xirr_pct = compute_xirr(xirr_flows)
        valued_as_of = scheme.latest_nav_date

    holding = PortfolioHolding(
        user_id=user_id,
        portfolio_id=portfolio_id,
        asset_type="mutual_fund",
        scheme_id=scheme.id,
        total_units=rec.total_units,
        avg_cost_price=rec.avg_cost_price,
        invested_amount_inr=rec.invested_amount_inr,
        manual_current_value_inr=manual_val,
        valuation_mode=valuation_mode,
        current_value_inr=current_value,
        unrealized_gain_inr=unrealized_gain,
        realized_gain_inr=rec.realized_gain_inr,
        xirr_pct=xirr_pct,
        valued_as_of=valued_as_of,
    )
    session.add(holding)
    await session.flush()
    return holding


class PortfolioCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=300)


class TransactionCreateRequest(BaseModel):
    scheme_code: str = Field(min_length=1, max_length=24)
    goal_id: UUID | None = None
    txn_type: Literal["buy", "sell", "sip", "switch_in", "switch_out", "dividend_reinvest"] = "sip"
    txn_date: date
    gross_amount_inr: Decimal | None = Field(default=None, gt=Decimal("0"))
    units: Decimal | None = Field(default=None, gt=Decimal("0"))
    price_per_unit: Decimal | None = Field(default=None, gt=Decimal("0"))
    manual_current_value_inr: Decimal | None = Field(default=None, ge=Decimal("0"))
    charges_inr: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    notes: str | None = Field(default=None, max_length=300)
    idempotency_key: str | None = Field(default=None, max_length=64)


class TransactionUpdateRequest(BaseModel):
    goal_id: UUID | None = None
    clear_goal: bool = False
    txn_type: Literal["buy", "sell", "sip", "switch_in", "switch_out", "dividend_reinvest"] | None = None
    txn_date: date | None = None
    gross_amount_inr: Decimal | None = Field(default=None, gt=Decimal("0"))
    units: Decimal | None = Field(default=None, gt=Decimal("0"))
    price_per_unit: Decimal | None = Field(default=None, gt=Decimal("0"))
    clear_units: bool = False
    charges_inr: Decimal | None = Field(default=None, ge=Decimal("0"))
    notes: str | None = Field(default=None, max_length=300)


async def _validate_owned_goal(
    session: DbSession, user_id: UUID, goal_id: UUID | None
) -> FinancialGoal | None:
    if goal_id is None:
        return None
    goal = (
        await session.execute(
            select(FinancialGoal).where(
                FinancialGoal.id == goal_id, FinancialGoal.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    if goal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected financial goal not found.",
        )
    return goal


class HoldingValuationUpdateRequest(BaseModel):
    valuation_mode: Literal["manual", "nav"]
    manual_current_value_inr: Decimal | None = Field(default=None, ge=Decimal("0"))


class SipCreateRequest(BaseModel):
    scheme_code: str = Field(min_length=1, max_length=24)
    goal_id: UUID | None = None
    amount_inr: Decimal = Field(gt=Decimal("0"))
    day_of_month: int = Field(default=5, ge=1, le=28)
    frequency: Literal["monthly", "weekly", "quarterly"] = "monthly"
    start_date: date
    end_date: date | None = None


class SipStatusUpdateRequest(BaseModel):
    status: Literal["active", "paused", "cancelled"] | None = None
    amount_inr: Decimal | None = Field(default=None, gt=Decimal("0"))
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    frequency: Literal["monthly", "weekly", "quarterly"] | None = None
    end_date: date | None = None
    clear_end_date: bool = False
    goal_id: UUID | None = None
    clear_goal: bool = False


class WatchlistCreateRequest(BaseModel):
    scheme_code: str = Field(min_length=1, max_length=24)
    thesis_notes: str | None = Field(default=None, max_length=400)


@router.get("")
async def list_portfolios(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    await _get_or_create_default_portfolio(session, user.id)
    await session.commit()
    rows = (
        await session.execute(
            select(Portfolio)
            .where(Portfolio.user_id == user.id)
            .order_by(Portfolio.is_default.desc(), Portfolio.created_at.asc())
        )
    ).scalars().all()
    return _envelope(
        [
            {
                "id": str(p.id),
                "name": p.name,
                "description": p.description,
                "is_default": p.is_default,
                "created_at": p.created_at.isoformat(),
            }
            for p in rows
        ]
    )


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected])
async def create_portfolio(
    payload: PortfolioCreateRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    p = Portfolio(
        user_id=user.id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
        is_default=False,
    )
    session.add(p)
    await session.commit()
    await session.refresh(p)
    return _envelope({"id": str(p.id), "name": p.name, "is_default": p.is_default})


@router.get("/{portfolio_id}/summary")
async def get_portfolio_summary(
    portfolio_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)

    rows = (
        await session.execute(
            select(PortfolioHolding, MutualFundScheme)
            .join(MutualFundScheme, PortfolioHolding.scheme_id == MutualFundScheme.id)
            .where(PortfolioHolding.portfolio_id == portfolio.id)
            .order_by(PortfolioHolding.invested_amount_inr.desc())
        )
    ).all()

    total_invested = Decimal("0")
    total_current = Decimal("0")
    total_realized = Decimal("0")
    all_txns = (
        await session.execute(
            select(PortfolioTransaction)
            .where(PortfolioTransaction.portfolio_id == portfolio.id)
            .order_by(PortfolioTransaction.txn_date.asc())
        )
    ).scalars().all()

    holdings_out: list[dict[str, Any]] = []
    allocation_by_tax: dict[str, Decimal] = {}

    for holding, scheme in rows:
        curr_val, unreal = _resolve_holding_valuation(holding, scheme)
        active = _is_holding_active(holding)

        total_invested += holding.invested_amount_inr
        total_realized += holding.realized_gain_inr
        # For portfolio totals, use curr_val when available; if an amount-only holding has no
        # manual current value set yet, count it at invested cost so totals don't show a fake -100% loss.
        effective_val = curr_val if curr_val is not None else (holding.invested_amount_inr if active else Decimal("0"))
        if effective_val > Decimal("0"):
            total_current += effective_val
            allocation_by_tax[scheme.tax_category] = (
                allocation_by_tax.get(scheme.tax_category, Decimal("0")) + effective_val
            )

        abs_ret_pct: Decimal | None = None
        if holding.invested_amount_inr > Decimal("0") and unreal is not None:
            abs_ret_pct = ((unreal / holding.invested_amount_inr) * Decimal("100")).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )

        if active:
            holdings_out.append(
                {
                    "holding_id": str(holding.id),
                    "scheme_code": scheme.amfi_scheme_code,
                    "scheme_name": scheme.scheme_name,
                    "amc_name": scheme.amc_name,
                    "sebi_sub_category": scheme.sebi_sub_category,
                    "plan_type": scheme.plan_type,
                    "tax_category": scheme.tax_category,
                    "total_units": f"{holding.total_units:.4f}" if holding.total_units is not None else None,
                    "avg_cost_price": f"{holding.avg_cost_price:.4f}" if holding.avg_cost_price is not None else None,
                    "valuation_mode": holding.valuation_mode,
                    "manual_current_value_inr": _fmt(holding.manual_current_value_inr),
                    "latest_nav": _fmt(scheme.latest_nav, 4),
                    "latest_nav_date": (
                        scheme.latest_nav_date.isoformat() if scheme.latest_nav_date else None
                    ),
                    "freshness": classify_nav_freshness(scheme.latest_nav_date),
                    "invested_amount_inr": f"{holding.invested_amount_inr:.2f}",
                    "current_value_inr": _fmt(curr_val),
                    "unrealized_gain_inr": _fmt(unreal),
                    "absolute_return_pct": _fmt(abs_ret_pct),
                    "xirr_pct": _fmt(holding.xirr_pct),
                }
            )

    # Portfolio-wide XIRR
    portfolio_flows: list[tuple[date, Decimal]] = []
    for t in all_txns:
        if t.txn_type in ("buy", "sip", "switch_in"):
            portfolio_flows.append((t.txn_date, -(t.gross_amount_inr + t.charges_inr)))
        elif t.txn_type in ("sell", "switch_out"):
            portfolio_flows.append((t.txn_date, t.gross_amount_inr - t.charges_inr))
    if total_current > Decimal("0"):
        portfolio_flows.append((date.today(), total_current))
    portfolio_xirr = compute_xirr(portfolio_flows)

    total_unrealized = (total_current - total_invested).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    abs_pct = (
        ((total_unrealized / total_invested) * Decimal("100")).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        if total_invested > Decimal("0")
        else None
    )

    alloc_pcts = (
        {
            k: f"{((v / total_current) * Decimal('100')).quantize(TWO_DP):.2f}"
            for k, v in allocation_by_tax.items()
        }
        if total_current > Decimal("0")
        else {}
    )

    active_sips = (
        await session.execute(
            select(SipInvestment).where(
                SipInvestment.portfolio_id == portfolio.id, SipInvestment.status == "active"
            )
        )
    ).scalars().all()
    monthly_sip_total = sum((s.amount_inr for s in active_sips), Decimal("0"))

    return _envelope(
        {
            "portfolio": {"id": str(portfolio.id), "name": portfolio.name},
            "is_actual_holdings": True,
            "summary": {
                "total_invested_inr": f"{total_invested:.2f}",
                "current_value_inr": f"{total_current:.2f}",
                "unrealized_gain_inr": f"{total_unrealized:.2f}",
                "realized_gain_inr": f"{total_realized:.2f}",
                "absolute_return_pct": _fmt(abs_pct),
                "xirr_pct": _fmt(portfolio_xirr),
                "active_monthly_sip_inr": f"{monthly_sip_total:.2f}",
                "holdings_count": len(holdings_out),
                "allocation_by_tax_category": alloc_pcts,
            },
            "holdings": holdings_out,
        }
    )


@router.get("/{portfolio_id}/transactions")
async def list_transactions(
    portfolio_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)
    rows = (
        await session.execute(
            select(PortfolioTransaction, MutualFundScheme, FinancialGoal)
            .join(MutualFundScheme, PortfolioTransaction.scheme_id == MutualFundScheme.id)
            .outerjoin(FinancialGoal, PortfolioTransaction.goal_id == FinancialGoal.id)
            .where(PortfolioTransaction.portfolio_id == portfolio.id)
            .order_by(PortfolioTransaction.txn_date.desc(), PortfolioTransaction.created_at.desc())
        )
    ).all()
    return _envelope(
        [
            {
                "id": str(t.id),
                "scheme_code": s.amfi_scheme_code,
                "scheme_name": s.scheme_name,
                "goal_id": str(t.goal_id) if t.goal_id else None,
                "goal_name": g.name if g else None,
                "txn_type": t.txn_type,
                "txn_date": t.txn_date.isoformat(),
                "units": f"{t.units:.4f}" if t.units is not None else None,
                "price_per_unit": f"{t.price_per_unit:.4f}" if t.price_per_unit is not None else None,
                "gross_amount_inr": f"{t.gross_amount_inr:.2f}",
                "charges_inr": f"{t.charges_inr:.2f}",
                "entry_source": t.entry_source,
                "notes": t.notes,
            }
            for t, s, g in rows
        ]
    )


@router.post(
    "/{portfolio_id}/transactions",
    status_code=status.HTTP_201_CREATED,
    dependencies=[CsrfProtected],
)
async def add_transaction(
    portfolio_id: UUID,
    payload: TransactionCreateRequest,
    request: Request,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)
    linked_goal = await _validate_owned_goal(session, user.id, payload.goal_id)

    scheme_res = await session.execute(
        select(MutualFundScheme).where(
            MutualFundScheme.amfi_scheme_code == payload.scheme_code.strip()
        )
    )
    scheme = scheme_res.scalar_one_or_none()
    if scheme is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Mutual fund scheme '{payload.scheme_code}' not found. Sync AMFI first.",
        )

    # Support Amount-Only mode (no units required) OR Units + Purchase NAV mode
    if payload.units is not None and payload.price_per_unit is not None:
        gross_amount = (
            payload.gross_amount_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)
            if payload.gross_amount_inr is not None
            else (payload.units * payload.price_per_unit).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        )
        units_val: Decimal | None = payload.units
        price_val: Decimal | None = payload.price_per_unit
    elif payload.gross_amount_inr is not None:
        gross_amount = payload.gross_amount_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        units_val = None
        price_val = None
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "AMOUNT_OR_UNITS_REQUIRED",
                "message": "Enter either Amount Invested (₹) or both Units and Purchase NAV.",
            },
        )

    ref_hash: str | None = None
    if payload.idempotency_key:
        ref_hash = hashlib.sha256(payload.idempotency_key.encode("utf-8")).hexdigest()
        dup = await session.execute(
            select(PortfolioTransaction).where(
                PortfolioTransaction.portfolio_id == portfolio.id,
                PortfolioTransaction.external_ref_hash == ref_hash,
            )
        )
        if dup.scalar_one_or_none() is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"code": "DUPLICATE_TRANSACTION", "message": "This transaction was already recorded."},
            )

    txn = PortfolioTransaction(
        user_id=user.id,
        portfolio_id=portfolio.id,
        goal_id=linked_goal.id if linked_goal else None,
        asset_type="mutual_fund",
        scheme_id=scheme.id,
        txn_type=payload.txn_type,
        txn_date=payload.txn_date,
        units=units_val,
        price_per_unit=price_val,
        gross_amount_inr=gross_amount,
        charges_inr=payload.charges_inr,
        entry_source="manual",
        external_ref_hash=ref_hash,
        notes=payload.notes.strip() if payload.notes else None,
    )
    session.add(txn)
    await session.flush()

    try:
        await _rebuild_scheme_holding(
            session,
            user_id=user.id,
            portfolio_id=portfolio.id,
            scheme=scheme,
            manual_current_value_override=payload.manual_current_value_inr,
        )
    except InsufficientUnitsError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INSUFFICIENT_HOLDING_UNITS", "message": str(exc)},
        ) from exc

    await write_audit_log(
        session,
        action="TRANSACTION_CREATED",
        entity_type="portfolio_transaction",
        entity_id=str(txn.id),
        user_id=user.id,
        metadata={
            "scheme_code": scheme.amfi_scheme_code,
            "txn_type": txn.txn_type,
            "goal_id": str(txn.goal_id) if txn.goal_id else None,
        },
        ip_address=request.client.host if request.client else None,
    )
    await session.commit()
    return _envelope(
        {
            "id": str(txn.id),
            "scheme_code": scheme.amfi_scheme_code,
            "goal_id": str(txn.goal_id) if txn.goal_id else None,
            "gross_amount_inr": f"{gross_amount:.2f}",
        }
    )


@router.patch("/{portfolio_id}/transactions/{txn_id}", dependencies=[CsrfProtected])
async def update_transaction(
    portfolio_id: UUID,
    txn_id: UUID,
    payload: TransactionUpdateRequest,
    request: Request,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    """Edit an existing ledger transaction and atomically rebuild FIFO lots & holding totals."""
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)
    res = await session.execute(
        select(PortfolioTransaction).where(
            PortfolioTransaction.id == txn_id,
            PortfolioTransaction.portfolio_id == portfolio.id,
            PortfolioTransaction.user_id == user.id,
        )
    )
    txn = res.scalar_one_or_none()
    if txn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")

    if payload.clear_goal:
        txn.goal_id = None
    elif payload.goal_id is not None:
        linked_goal = await _validate_owned_goal(session, user.id, payload.goal_id)
        txn.goal_id = linked_goal.id if linked_goal else None

    if payload.txn_type is not None:
        txn.txn_type = payload.txn_type
    if payload.txn_date is not None:
        txn.txn_date = payload.txn_date
    if payload.charges_inr is not None:
        txn.charges_inr = payload.charges_inr
    if payload.notes is not None:
        txn.notes = payload.notes.strip() or None

    if payload.clear_units:
        txn.units = None
        txn.price_per_unit = None
        if payload.gross_amount_inr is not None:
            txn.gross_amount_inr = payload.gross_amount_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    else:
        if payload.units is not None:
            txn.units = payload.units
        if payload.price_per_unit is not None:
            txn.price_per_unit = payload.price_per_unit
        if payload.gross_amount_inr is not None:
            txn.gross_amount_inr = payload.gross_amount_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)
        elif (
            (payload.units is not None or payload.price_per_unit is not None)
            and txn.units is not None
            and txn.price_per_unit is not None
        ):
            txn.gross_amount_inr = (txn.units * txn.price_per_unit).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )

    await session.flush()
    scheme = (
        await session.execute(select(MutualFundScheme).where(MutualFundScheme.id == txn.scheme_id))
    ).scalar_one()

    try:
        await _rebuild_scheme_holding(
            session, user_id=user.id, portfolio_id=portfolio.id, scheme=scheme
        )
    except InsufficientUnitsError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "EDIT_BREAKS_SELL_LEDGER",
                "message": f"This edit would leave a later sell invalid: {exc}",
            },
        ) from exc

    await write_audit_log(
        session,
        action="TRANSACTION_UPDATED",
        entity_type="portfolio_transaction",
        entity_id=str(txn.id),
        user_id=user.id,
        metadata={
            "scheme_code": scheme.amfi_scheme_code,
            "txn_type": txn.txn_type,
            "goal_id": str(txn.goal_id) if txn.goal_id else None,
        },
        ip_address=request.client.host if request.client else None,
    )
    await session.commit()
    goal_obj = await _validate_owned_goal(session, user.id, txn.goal_id) if txn.goal_id else None
    return _envelope(
        {
            "id": str(txn.id),
            "scheme_code": scheme.amfi_scheme_code,
            "goal_id": str(txn.goal_id) if txn.goal_id else None,
            "goal_name": goal_obj.name if goal_obj else None,
            "txn_type": txn.txn_type,
            "txn_date": txn.txn_date.isoformat(),
            "units": f"{txn.units:.4f}" if txn.units is not None else None,
            "price_per_unit": f"{txn.price_per_unit:.4f}" if txn.price_per_unit is not None else None,
            "gross_amount_inr": f"{txn.gross_amount_inr:.2f}",
            "notes": txn.notes,
        }
    )


@router.patch("/{portfolio_id}/holdings/{holding_id}/valuation", dependencies=[CsrfProtected])
async def update_holding_valuation(
    portfolio_id: UUID,
    holding_id: UUID,
    payload: HoldingValuationUpdateRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    """Set a manual Current Value (₹) override on a holding, or switch back to Auto AMFI NAV."""
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)
    holding = (
        await session.execute(
            select(PortfolioHolding).where(
                PortfolioHolding.id == holding_id,
                PortfolioHolding.portfolio_id == portfolio.id,
                PortfolioHolding.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if holding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Holding not found.")

    if payload.valuation_mode == "manual" and payload.manual_current_value_inr is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide manual_current_value_inr when valuation_mode is 'manual'.",
        )
    if payload.valuation_mode == "nav" and holding.total_units is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Cannot switch to Auto AMFI NAV because this holding is tracked by Amount (₹) "
                "without units. Enter a manual Current Value (₹) instead."
            ),
        )

    scheme = (
        await session.execute(select(MutualFundScheme).where(MutualFundScheme.id == holding.scheme_id))
    ).scalar_one()

    rebuilt = await _rebuild_scheme_holding(
        session,
        user_id=user.id,
        portfolio_id=portfolio.id,
        scheme=scheme,
        valuation_mode_override=payload.valuation_mode,
        manual_current_value_override=(
            payload.manual_current_value_inr if payload.valuation_mode == "manual" else None
        ),
    )
    await session.commit()
    return _envelope(
        {
            "holding_id": str(rebuilt.id) if rebuilt else str(holding_id),
            "valuation_mode": rebuilt.valuation_mode if rebuilt else payload.valuation_mode,
            "current_value_inr": _fmt(rebuilt.current_value_inr) if rebuilt else None,
            "unrealized_gain_inr": _fmt(rebuilt.unrealized_gain_inr) if rebuilt else None,
            "xirr_pct": _fmt(rebuilt.xirr_pct) if rebuilt else None,
        }
    )


@router.delete("/{portfolio_id}/transactions/{txn_id}", dependencies=[CsrfProtected])
async def delete_transaction(
    portfolio_id: UUID,
    txn_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)
    res = await session.execute(
        select(PortfolioTransaction).where(
            PortfolioTransaction.id == txn_id,
            PortfolioTransaction.portfolio_id == portfolio.id,
            PortfolioTransaction.user_id == user.id,
        )
    )
    txn = res.scalar_one_or_none()
    if txn is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found.")

    scheme = (
        await session.execute(select(MutualFundScheme).where(MutualFundScheme.id == txn.scheme_id))
    ).scalar_one()
    await session.delete(txn)
    await session.flush()

    try:
        await _rebuild_scheme_holding(
            session, user_id=user.id, portfolio_id=portfolio.id, scheme=scheme
        )
    except InsufficientUnitsError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "code": "DELETE_BREAKS_SELL_LEDGER",
                "message": f"Deleting this buy would leave a later sell invalid: {exc}",
            },
        ) from exc

    await session.commit()
    return _envelope({"deleted": True})


def _sip_monthly_equivalent(amount_inr: Decimal, frequency: str) -> Decimal:
    if frequency == "weekly":
        return (amount_inr * Decimal("52") / Decimal("12")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if frequency == "quarterly":
        return (amount_inr / Decimal("3")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return amount_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP)


@router.get("/{portfolio_id}/sips")
async def list_sips(portfolio_id: UUID, user: CurrentUser, session: DbSession) -> dict[str, Any]:
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)
    rows = (
        await session.execute(
            select(SipInvestment, MutualFundScheme, FinancialGoal)
            .join(MutualFundScheme, SipInvestment.scheme_id == MutualFundScheme.id)
            .outerjoin(FinancialGoal, SipInvestment.goal_id == FinancialGoal.id)
            .where(SipInvestment.portfolio_id == portfolio.id)
            .order_by(SipInvestment.created_at.desc())
        )
    ).all()
    return _envelope(
        [
            {
                "id": str(sip.id),
                "scheme_code": s.amfi_scheme_code,
                "scheme_name": s.scheme_name,
                "goal_id": str(sip.goal_id) if sip.goal_id else None,
                "goal_name": g.name if g else None,
                "amount_inr": f"{sip.amount_inr:.2f}",
                "monthly_equivalent_inr": f"{_sip_monthly_equivalent(sip.amount_inr, sip.frequency):.2f}",
                "day_of_month": sip.day_of_month,
                "frequency": sip.frequency,
                "start_date": sip.start_date.isoformat(),
                "end_date": sip.end_date.isoformat() if sip.end_date else None,
                "status": sip.status,
            }
            for sip, s, g in rows
        ]
    )


@router.post(
    "/{portfolio_id}/sips", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected]
)
async def create_sip(
    portfolio_id: UUID,
    payload: SipCreateRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)
    linked_goal = await _validate_owned_goal(session, user.id, payload.goal_id)
    scheme = (
        await session.execute(
            select(MutualFundScheme).where(
                MutualFundScheme.amfi_scheme_code == payload.scheme_code.strip()
            )
        )
    ).scalar_one_or_none()
    if scheme is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheme not found.")

    sip = SipInvestment(
        user_id=user.id,
        portfolio_id=portfolio.id,
        scheme_id=scheme.id,
        goal_id=linked_goal.id if linked_goal else None,
        amount_inr=payload.amount_inr,
        day_of_month=payload.day_of_month,
        frequency=payload.frequency,
        start_date=payload.start_date,
        end_date=payload.end_date,
        status="active",
    )
    session.add(sip)
    await session.commit()
    await session.refresh(sip)
    return _envelope(
        {
            "id": str(sip.id),
            "goal_id": str(sip.goal_id) if sip.goal_id else None,
            "amount_inr": f"{sip.amount_inr:.2f}",
            "frequency": sip.frequency,
            "status": sip.status,
        }
    )


@router.patch("/{portfolio_id}/sips/{sip_id}", dependencies=[CsrfProtected])
async def update_sip_status(
    portfolio_id: UUID,
    sip_id: UUID,
    payload: SipStatusUpdateRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)
    sip = (
        await session.execute(
            select(SipInvestment).where(
                SipInvestment.id == sip_id,
                SipInvestment.portfolio_id == portfolio.id,
                SipInvestment.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if sip is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SIP plan not found.")

    if payload.status is not None:
        sip.status = payload.status
    if payload.amount_inr is not None:
        sip.amount_inr = payload.amount_inr
    if payload.day_of_month is not None:
        sip.day_of_month = payload.day_of_month
    if payload.frequency is not None:
        sip.frequency = payload.frequency
    if payload.clear_end_date:
        sip.end_date = None
    elif payload.end_date is not None:
        sip.end_date = payload.end_date
    if payload.clear_goal:
        sip.goal_id = None
    elif payload.goal_id is not None:
        linked_goal = await _validate_owned_goal(session, user.id, payload.goal_id)
        sip.goal_id = linked_goal.id if linked_goal else None

    await session.commit()
    await session.refresh(sip)
    return _envelope(
        {
            "id": str(sip.id),
            "goal_id": str(sip.goal_id) if sip.goal_id else None,
            "amount_inr": f"{sip.amount_inr:.2f}",
            "frequency": sip.frequency,
            "end_date": sip.end_date.isoformat() if sip.end_date else None,
            "status": sip.status,
        }
    )


# Watchlists (isolated from actual holdings!)
@router.get("/watchlists/items")
async def list_watchlist(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    rows = (
        await session.execute(
            select(WatchlistItem, MutualFundScheme)
            .join(MutualFundScheme, WatchlistItem.scheme_id == MutualFundScheme.id)
            .where(WatchlistItem.user_id == user.id)
            .order_by(WatchlistItem.added_at.desc())
        )
    ).all()
    return _envelope(
        [
            {
                "id": str(w.id),
                "scheme_code": s.amfi_scheme_code,
                "scheme_name": s.scheme_name,
                "sebi_sub_category": s.sebi_sub_category,
                "latest_nav": _fmt(s.latest_nav, 4),
                "latest_nav_date": s.latest_nav_date.isoformat() if s.latest_nav_date else None,
                "thesis_notes": w.thesis_notes,
            }
            for w, s in rows
        ]
    )


@router.post(
    "/watchlists/items", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected]
)
async def add_watchlist_item(
    payload: WatchlistCreateRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    scheme = (
        await session.execute(
            select(MutualFundScheme).where(
                MutualFundScheme.amfi_scheme_code == payload.scheme_code.strip()
            )
        )
    ).scalar_one_or_none()
    if scheme is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheme not found.")

    item = WatchlistItem(
        user_id=user.id,
        asset_type="mutual_fund",
        scheme_id=scheme.id,
        thesis_notes=payload.thesis_notes.strip() if payload.thesis_notes else None,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return _envelope({"id": str(item.id), "scheme_code": scheme.amfi_scheme_code})


@router.delete("/watchlists/items/{item_id}", dependencies=[CsrfProtected])
async def delete_watchlist_item(
    item_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    item = (
        await session.execute(
            select(WatchlistItem).where(
                WatchlistItem.id == item_id, WatchlistItem.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Watchlist item not found.")
    await session.delete(item)
    await session.commit()
    return _envelope({"deleted": True})
