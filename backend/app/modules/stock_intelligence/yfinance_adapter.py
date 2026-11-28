"""Personal-use cached yfinance adapter for NSE/BSE EOD prices & baseline fundamentals.

Strictly tagged as personal/non-commercial & third-party delayed.
Missing ratios are returned as `None` — NEVER fabricated or defaulted to 0.
"""

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import yfinance as yf
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.market_data.models import DataSource
from app.modules.stock_intelligence.models import Stock, StockFundamental, StockPriceHistory

STARTER_NSE_STOCKS: list[tuple[str, str, str]] = [
    ("RELIANCE", "Reliance Industries Ltd", "Energy"),
    ("TCS", "Tata Consultancy Services Ltd", "Information Technology"),
    ("HDFCBANK", "HDFC Bank Ltd", "Financial Services"),
    ("INFY", "Infosys Ltd", "Information Technology"),
    ("ICICIBANK", "ICICI Bank Ltd", "Financial Services"),
    ("ITC", "ITC Ltd", "Consumer Defensive"),
    ("SBIN", "State Bank of India", "Financial Services"),
    ("BHARTIARTL", "Bharti Airtel Ltd", "Communication Services"),
    ("LT", "Larsen & Toubro Ltd", "Industrials"),
    ("HINDUNILVR", "Hindustan Unilever Ltd", "Consumer Defensive"),
    ("BAJFINANCE", "Bajaj Finance Ltd", "Financial Services"),
    ("SUNPHARMA", "Sun Pharmaceutical Industries Ltd", "Healthcare"),
]


def _to_dec(val: Any, *, scale: Decimal = Decimal("1")) -> Decimal | None:
    if val is None:
        return None
    try:
        d = Decimal(str(val))
        if not d.is_finite():
            return None
        return (d * scale).quantize(Decimal("0.0001"))
    except (InvalidOperation, ValueError):
        return None


def _fetch_yfinance_sync(nse_symbol: str) -> dict[str, Any]:
    ticker = yf.Ticker(f"{nse_symbol}.NS")
    info = ticker.info or {}
    hist = ticker.history(period="2y", interval="1d", auto_adjust=False)

    prices: list[dict[str, Any]] = []
    if hist is not None and not hist.empty:
        for idx, row in hist.iterrows():
            d = idx.date() if hasattr(idx, "date") else date.fromisoformat(str(idx)[:10])
            close_v = _to_dec(row.get("Close"))
            if close_v is None or close_v <= Decimal("0"):
                continue
            prices.append(
                {
                    "trade_date": d,
                    "open_price": _to_dec(row.get("Open")),
                    "high_price": _to_dec(row.get("High")),
                    "low_price": _to_dec(row.get("Low")),
                    "close_price": close_v,
                    "volume": int(row.get("Volume") or 0),
                }
            )

    return {"info": info, "prices": prices}


async def ensure_starter_stocks(session: AsyncSession) -> None:
    existing = {
        r[0] for r in (await session.execute(select(Stock.nse_symbol))).all()
    }
    for sym, name, sector in STARTER_NSE_STOCKS:
        if sym not in existing:
            session.add(Stock(nse_symbol=sym, company_name=name, sector=sector))
    await session.flush()


async def refresh_stock_from_yfinance(session: AsyncSession, nse_symbol: str) -> Stock:
    """Fetch & cache EOD price history and baseline fundamentals for an NSE symbol."""
    clean_sym = nse_symbol.strip().upper().replace(".NS", "")

    src_res = await session.execute(select(DataSource).where(DataSource.code == "yfinance_eod"))
    src = src_res.scalar_one_or_none()
    if src is None:
        src = DataSource(
            code="yfinance_eod",
            name="Yahoo Finance (yfinance — Personal Research Only)",
            source_type="third_party_delayed",
            license_scope="personal_non_commercial",
            expected_refresh_hours=24,
            base_url="https://finance.yahoo.com",
        )
        session.add(src)
        await session.flush()

    stock_res = await session.execute(select(Stock).where(Stock.nse_symbol == clean_sym))
    stock = stock_res.scalar_one_or_none()

    payload = await asyncio.to_thread(_fetch_yfinance_sync, clean_sym)
    info = payload["info"]
    prices = payload["prices"]

    company_name = info.get("longName") or info.get("shortName") or (stock.company_name if stock else clean_sym)
    if stock is None:
        stock = Stock(nse_symbol=clean_sym, company_name=company_name[:200])
        session.add(stock)
        await session.flush()

    mcap_raw = info.get("marketCap")
    mcap_cr = _to_dec(mcap_raw, scale=Decimal("0.0000001")) if mcap_raw else None  # 1 Cr = 1e7
    bucket: str | None = None
    if mcap_cr is not None:
        if mcap_cr >= Decimal("20000"):
            bucket = "large"
        elif mcap_cr >= Decimal("5000"):
            bucket = "mid"
        else:
            bucket = "small"

    stock.company_name = str(company_name)[:200]
    stock.sector = str(info.get("sector"))[:120] if info.get("sector") else stock.sector
    stock.industry = str(info.get("industry"))[:120] if info.get("industry") else stock.industry
    stock.market_cap_crores = mcap_cr.quantize(Decimal("0.01")) if mcap_cr else stock.market_cap_crores
    stock.market_cap_bucket = bucket or stock.market_cap_bucket
    if prices:
        stock.latest_price = prices[-1]["close_price"]
        stock.latest_price_date = prices[-1]["trade_date"]
    stock.source_id = src.id
    stock.fetched_at = datetime.now(UTC)

    # Batch upsert EOD prices
    if prices:
        rows = [{"stock_id": stock.id, "source_id": src.id, **p} for p in prices]
        stmt = pg_insert(StockPriceHistory).values(rows)
        stmt = stmt.on_conflict_do_nothing(
            index_elements=[StockPriceHistory.stock_id, StockPriceHistory.trade_date]
        )
        await session.execute(stmt)

    # Store baseline TTM fundamentals (strictly None if unavailable from Yahoo!)
    dte_raw = info.get("debtToEquity")
    dte = _to_dec(dte_raw, scale=Decimal("0.01")) if dte_raw is not None else None  # Yahoo reports %
    roe_raw = info.get("returnOnEquity")
    roe = _to_dec(roe_raw, scale=Decimal("100")) if roe_raw is not None else None
    div_raw = info.get("dividendYield")
    div_y = _to_dec(div_raw, scale=Decimal("100")) if div_raw is not None and float(div_raw) < 1 else _to_dec(div_raw)

    fund_stmt = pg_insert(StockFundamental).values(
        stock_id=stock.id,
        period_type="ttm",
        period_end_date=date.today(),
        revenue_cr=_to_dec(info.get("totalRevenue"), scale=Decimal("0.0000001")),
        net_profit_cr=_to_dec(info.get("netIncomeToCommon"), scale=Decimal("0.0000001")),
        operating_cash_flow_cr=_to_dec(info.get("operatingCashflow"), scale=Decimal("0.0000001")),
        free_cash_flow_cr=_to_dec(info.get("freeCashflow"), scale=Decimal("0.0000001")),
        total_debt_cr=_to_dec(info.get("totalDebt"), scale=Decimal("0.0000001")),
        eps=_to_dec(info.get("trailingEps")),
        pe_ratio=_to_dec(info.get("trailingPE")),
        pb_ratio=_to_dec(info.get("priceToBook")),
        roe_pct=roe,
        roce_pct=None,  # Not reliably exposed in Yahoo free info -> explicitly NULL!
        debt_to_equity=dte,
        dividend_yield_pct=div_y,
        promoter_holding_pct=_to_dec(info.get("heldPercentInsiders"), scale=Decimal("100")),
        institutional_holding_pct=_to_dec(info.get("heldPercentInstitutions"), scale=Decimal("100")),
        source_id=src.id,
        fetched_at=datetime.now(UTC),
    )
    fund_stmt = fund_stmt.on_conflict_do_update(
        constraint="uq_stock_fund_period",
        set_={
            "revenue_cr": fund_stmt.excluded.revenue_cr,
            "net_profit_cr": fund_stmt.excluded.net_profit_cr,
            "operating_cash_flow_cr": fund_stmt.excluded.operating_cash_flow_cr,
            "free_cash_flow_cr": fund_stmt.excluded.free_cash_flow_cr,
            "total_debt_cr": fund_stmt.excluded.total_debt_cr,
            "eps": fund_stmt.excluded.eps,
            "pe_ratio": fund_stmt.excluded.pe_ratio,
            "pb_ratio": fund_stmt.excluded.pb_ratio,
            "roe_pct": fund_stmt.excluded.roe_pct,
            "debt_to_equity": fund_stmt.excluded.debt_to_equity,
            "dividend_yield_pct": fund_stmt.excluded.dividend_yield_pct,
            "promoter_holding_pct": fund_stmt.excluded.promoter_holding_pct,
            "institutional_holding_pct": fund_stmt.excluded.institutional_holding_pct,
            "fetched_at": fund_stmt.excluded.fetched_at,
        },
    )
    await session.execute(fund_stmt)
    await session.commit()
    await session.refresh(stock)
    return stock
