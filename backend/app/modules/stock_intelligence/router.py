"""Stock Intelligence Explorer, Fundamentals, Red-Flag, and NSE Announcements routes."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession
from app.modules.market_data.amfi import classify_nav_freshness
from app.modules.stock_intelligence.domain import (
    FundamentalSnapshot,
    evaluate_fundamental_red_flags,
)
from app.modules.stock_intelligence.models import (
    CorporateAnnouncement,
    Stock,
    StockFundamental,
    StockPriceHistory,
)
from app.modules.stock_intelligence.nse_rss import sync_nse_announcements
from app.modules.stock_intelligence.yfinance_adapter import (
    ensure_starter_stocks,
    refresh_stock_from_yfinance,
)

router = APIRouter(prefix="/stocks", tags=["stocks"])


def _envelope(data: Any, *, provenance: dict[str, Any] | None = None) -> dict[str, Any]:
    meta: dict[str, Any] = {"timestamp": datetime.now(UTC).isoformat()}
    if provenance:
        meta["data_provenance"] = provenance
    return {"data": data, "meta": meta}


def _fmt(val: Decimal | None, places: int = 2) -> str | None:
    return f"{val:.{places}f}" if val is not None else None


@router.get("")
async def list_stocks(
    _user: CurrentUser,
    session: DbSession,
    q: str | None = Query(default=None, max_length=80),
    sector: str | None = Query(default=None, max_length=120),
) -> dict[str, Any]:
    await ensure_starter_stocks(session)
    await session.commit()

    stmt = select(Stock)
    if q:
        pat = f"%{q.strip()}%"
        stmt = stmt.where(Stock.nse_symbol.ilike(pat) | Stock.company_name.ilike(pat))
    if sector:
        stmt = stmt.where(Stock.sector == sector)

    rows = (await session.execute(stmt.order_by(Stock.nse_symbol.asc()).limit(50))).scalars().all()
    return _envelope(
        [
            {
                "nse_symbol": s.nse_symbol,
                "company_name": s.company_name,
                "sector": s.sector,
                "industry": s.industry,
                "market_cap_crores": _fmt(s.market_cap_crores),
                "market_cap_bucket": s.market_cap_bucket,
                "latest_price": _fmt(s.latest_price),
                "latest_price_date": s.latest_price_date.isoformat() if s.latest_price_date else None,
                "freshness": classify_nav_freshness(s.latest_price_date),
            }
            for s in rows
        ],
        provenance={
            "source": "Cached EOD Quotes (Yahoo Finance — Personal Research Only)",
            "reliability": "third_party_delayed",
        },
    )


@router.post("/sync-nse-announcements", dependencies=[CsrfProtected])
async def sync_announcements(_user: CurrentUser, session: DbSession) -> dict[str, Any]:
    result = await sync_nse_announcements(session)
    return _envelope(
        result,
        provenance={
            "source": "NSE India Official Corporate Announcements RSS",
            "reliability": "official_primary",
        },
    )


@router.get("/announcements/recent")
async def recent_announcements(
    _user: CurrentUser,
    session: DbSession,
    symbol: str | None = Query(default=None, max_length=32),
) -> dict[str, Any]:
    stmt = select(CorporateAnnouncement)
    if symbol:
        stmt = stmt.where(CorporateAnnouncement.nse_symbol == symbol.strip().upper())
    rows = (
        await session.execute(stmt.order_by(CorporateAnnouncement.published_at.desc()).limit(30))
    ).scalars().all()
    return _envelope(
        [
            {
                "id": str(a.id),
                "nse_symbol": a.nse_symbol,
                "exchange": a.exchange,
                "headline": a.headline,
                "category": a.category,
                "is_corporate_action": a.is_corporate_action,
                "published_at": a.published_at.isoformat(),
                "attachment_url": a.attachment_url,
            }
            for a in rows
        ]
    )


@router.post("/{symbol}/refresh", dependencies=[CsrfProtected])
async def refresh_stock(symbol: str, _user: CurrentUser, session: DbSession) -> dict[str, Any]:
    try:
        stock = await refresh_stock_from_yfinance(session, symbol)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not refresh EOD data for {symbol.upper()} right now: {exc}",
        ) from exc
    return _envelope(
        {
            "nse_symbol": stock.nse_symbol,
            "company_name": stock.company_name,
            "latest_price": _fmt(stock.latest_price),
            "latest_price_date": stock.latest_price_date.isoformat() if stock.latest_price_date else None,
        }
    )


@router.get("/{symbol}")
async def get_stock_detail(symbol: str, _user: CurrentUser, session: DbSession) -> dict[str, Any]:
    clean = symbol.strip().upper().replace(".NS", "")
    stock = (
        await session.execute(select(Stock).where(Stock.nse_symbol == clean))
    ).scalar_one_or_none()

    if stock is None or stock.latest_price is None:
        try:
            stock = await refresh_stock_from_yfinance(session, clean)
        except Exception:
            if stock is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Stock '{clean}' could not be loaded.",
                ) from None

    fund = (
        await session.execute(
            select(StockFundamental)
            .where(StockFundamental.stock_id == stock.id)
            .order_by(StockFundamental.period_end_date.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    red_flags = (
        evaluate_fundamental_red_flags(
            FundamentalSnapshot(
                sector=stock.sector,
                pe_ratio=fund.pe_ratio,
                pb_ratio=fund.pb_ratio,
                roe_pct=fund.roe_pct,
                debt_to_equity=fund.debt_to_equity,
                revenue_cr=fund.revenue_cr,
                net_profit_cr=fund.net_profit_cr,
                operating_cash_flow_cr=fund.operating_cash_flow_cr,
            )
        )
        if fund
        else []
    )

    prices = (
        await session.execute(
            select(StockPriceHistory.trade_date, StockPriceHistory.close_price)
            .where(StockPriceHistory.stock_id == stock.id)
            .order_by(StockPriceHistory.trade_date.asc())
        )
    ).all()

    anns = (
        await session.execute(
            select(CorporateAnnouncement)
            .where(CorporateAnnouncement.nse_symbol == clean)
            .order_by(CorporateAnnouncement.published_at.desc())
            .limit(15)
        )
    ).scalars().all()

    return _envelope(
        {
            "stock": {
                "nse_symbol": stock.nse_symbol,
                "company_name": stock.company_name,
                "sector": stock.sector,
                "industry": stock.industry,
                "market_cap_crores": _fmt(stock.market_cap_crores),
                "market_cap_bucket": stock.market_cap_bucket,
                "latest_price": _fmt(stock.latest_price),
                "latest_price_date": stock.latest_price_date.isoformat() if stock.latest_price_date else None,
                "freshness": classify_nav_freshness(stock.latest_price_date),
            },
            "fundamentals": (
                {
                    "period_type": fund.period_type,
                    "period_end_date": fund.period_end_date.isoformat(),
                    "revenue_cr": _fmt(fund.revenue_cr),
                    "net_profit_cr": _fmt(fund.net_profit_cr),
                    "operating_cash_flow_cr": _fmt(fund.operating_cash_flow_cr),
                    "free_cash_flow_cr": _fmt(fund.free_cash_flow_cr),
                    "total_debt_cr": _fmt(fund.total_debt_cr),
                    "eps": _fmt(fund.eps),
                    "pe_ratio": _fmt(fund.pe_ratio),
                    "pb_ratio": _fmt(fund.pb_ratio),
                    "roe_pct": _fmt(fund.roe_pct),
                    "roce_pct": _fmt(fund.roce_pct),
                    "debt_to_equity": _fmt(fund.debt_to_equity),
                    "dividend_yield_pct": _fmt(fund.dividend_yield_pct),
                    "promoter_holding_pct": _fmt(fund.promoter_holding_pct),
                    "institutional_holding_pct": _fmt(fund.institutional_holding_pct),
                }
                if fund
                else None
            ),
            "red_flags": [
                {
                    "code": rf.code,
                    "severity": rf.severity,
                    "title": rf.title,
                    "reasoning": rf.reasoning,
                    "what_to_check": rf.what_to_check,
                }
                for rf in red_flags
            ],
            "price_history": [{"date": d.isoformat(), "nav": f"{p:.2f}"} for d, p in prices],
            "announcements": [
                {
                    "id": str(a.id),
                    "headline": a.headline,
                    "category": a.category,
                    "is_corporate_action": a.is_corporate_action,
                    "published_at": a.published_at.isoformat(),
                    "attachment_url": a.attachment_url,
                }
                for a in anns
            ],
        },
        provenance={
            "source": "Yahoo Finance EOD (Personal Research) + NSE Official RSS",
            "as_of_date": stock.latest_price_date.isoformat() if stock.latest_price_date else None,
            "freshness": classify_nav_freshness(stock.latest_price_date),
            "reliability": "third_party_delayed",
        },
    )
