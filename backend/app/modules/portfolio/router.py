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


async def _rebuild_scheme_holding(
    session: DbSession,
    *,
    user_id: UUID,
    portfolio_id: UUID,
    scheme: MutualFundScheme,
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

    current_value: Decimal | None = None
    unrealized_gain: Decimal | None = None
    xirr_pct: Decimal | None = None

    if rec.total_units > Decimal("0") and scheme.latest_nav is not None:
        current_value = (rec.total_units * scheme.latest_nav).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        unrealized_gain = (current_value - rec.invested_amount_inr).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        valuation_date = scheme.latest_nav_date or date.today()
        xirr_flows = list(rec.cashflows) + [(valuation_date, current_value)]
        xirr_pct = compute_xirr(xirr_flows)
    elif rec.total_units == Decimal("0"):
        current_value = Decimal("0.00")
        unrealized_gain = Decimal("0.00")
        xirr_pct = compute_xirr(rec.cashflows)

    holding = PortfolioHolding(
        user_id=user_id,
        portfolio_id=portfolio_id,
        asset_type="mutual_fund",
        scheme_id=scheme.id,
        total_units=rec.total_units,
        avg_cost_price=rec.avg_cost_price,
        invested_amount_inr=rec.invested_amount_inr,
        current_value_inr=current_value,
        unrealized_gain_inr=unrealized_gain,
        realized_gain_inr=rec.realized_gain_inr,
        xirr_pct=xirr_pct,
        valued_as_of=scheme.latest_nav_date,
    )
    session.add(holding)
    await session.flush()
    return holding


class PortfolioCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=300)


class TransactionCreateRequest(BaseModel):
    scheme_code: str = Field(min_length=1, max_length=24)
    txn_type: Literal["buy", "sell", "sip", "switch_in", "switch_out", "dividend_reinvest"] = "sip"
    txn_date: date
    units: Decimal = Field(gt=Decimal("0"))
    price_per_unit: Decimal = Field(gt=Decimal("0"))
    charges_inr: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    notes: str | None = Field(default=None, max_length=300)
    idempotency_key: str | None = Field(default=None, max_length=64)


class SipCreateRequest(BaseModel):
    scheme_code: str = Field(min_length=1, max_length=24)
    goal_id: UUID | None = None
    amount_inr: Decimal = Field(gt=Decimal("0"))
    day_of_month: int = Field(default=5, ge=1, le=28)
    frequency: Literal["monthly", "weekly", "quarterly"] = "monthly"
    start_date: date


class SipStatusUpdateRequest(BaseModel):
    status: Literal["active", "paused", "cancelled"]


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
        # Refresh valuation dynamically against the latest AMFI NAV on read
        curr_val: Decimal | None = None
        unreal: Decimal | None = None
        if holding.total_units > Decimal("0") and scheme.latest_nav is not None:
            curr_val = (holding.total_units * scheme.latest_nav).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            unreal = (curr_val - holding.invested_amount_inr).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
        elif holding.total_units == Decimal("0"):
            curr_val = Decimal("0.00")
            unreal = Decimal("0.00")

        total_invested += holding.invested_amount_inr
        total_realized += holding.realized_gain_inr
        if curr_val is not None:
            total_current += curr_val
            allocation_by_tax[scheme.tax_category] = (
                allocation_by_tax.get(scheme.tax_category, Decimal("0")) + curr_val
            )

        abs_ret_pct: Decimal | None = None
        if holding.invested_amount_inr > Decimal("0") and unreal is not None:
            abs_ret_pct = ((unreal / holding.invested_amount_inr) * Decimal("100")).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )

        if holding.total_units > Decimal("0"):
            holdings_out.append(
                {
                    "holding_id": str(holding.id),
                    "scheme_code": scheme.amfi_scheme_code,
                    "scheme_name": scheme.scheme_name,
                    "amc_name": scheme.amc_name,
                    "sebi_sub_category": scheme.sebi_sub_category,
                    "plan_type": scheme.plan_type,
                    "tax_category": scheme.tax_category,
                    "total_units": f"{holding.total_units:.4f}",
                    "avg_cost_price": f"{holding.avg_cost_price:.4f}",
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
            select(PortfolioTransaction, MutualFundScheme)
            .join(MutualFundScheme, PortfolioTransaction.scheme_id == MutualFundScheme.id)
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
                "txn_type": t.txn_type,
                "txn_date": t.txn_date.isoformat(),
                "units": f"{t.units:.4f}",
                "price_per_unit": f"{t.price_per_unit:.4f}",
                "gross_amount_inr": f"{t.gross_amount_inr:.2f}",
                "charges_inr": f"{t.charges_inr:.2f}",
                "entry_source": t.entry_source,
                "notes": t.notes,
            }
            for t, s in rows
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

    gross_amount = (payload.units * payload.price_per_unit).quantize(TWO_DP, rounding=ROUND_HALF_UP)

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
        asset_type="mutual_fund",
        scheme_id=scheme.id,
        txn_type=payload.txn_type,
        txn_date=payload.txn_date,
        units=payload.units,
        price_per_unit=payload.price_per_unit,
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
            session, user_id=user.id, portfolio_id=portfolio.id, scheme=scheme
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
        metadata={"scheme_code": scheme.amfi_scheme_code, "txn_type": txn.txn_type},
        ip_address=request.client.host if request.client else None,
    )
    await session.commit()
    return _envelope(
        {
            "id": str(txn.id),
            "scheme_code": scheme.amfi_scheme_code,
            "gross_amount_inr": f"{gross_amount:.2f}",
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


@router.get("/{portfolio_id}/sips")
async def list_sips(portfolio_id: UUID, user: CurrentUser, session: DbSession) -> dict[str, Any]:
    portfolio = await _get_owned_portfolio(session, user.id, portfolio_id)
    rows = (
        await session.execute(
            select(SipInvestment, MutualFundScheme)
            .join(MutualFundScheme, SipInvestment.scheme_id == MutualFundScheme.id)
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
                "amount_inr": f"{sip.amount_inr:.2f}",
                "day_of_month": sip.day_of_month,
                "frequency": sip.frequency,
                "start_date": sip.start_date.isoformat(),
                "status": sip.status,
            }
            for sip, s in rows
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
        goal_id=payload.goal_id,
        amount_inr=payload.amount_inr,
        day_of_month=payload.day_of_month,
        frequency=payload.frequency,
        start_date=payload.start_date,
        status="active",
    )
    session.add(sip)
    await session.commit()
    await session.refresh(sip)
    return _envelope({"id": str(sip.id), "status": sip.status})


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
    sip.status = payload.status
    await session.commit()
    return _envelope({"id": str(sip.id), "status": sip.status})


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
