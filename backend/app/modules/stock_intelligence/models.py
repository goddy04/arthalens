"""SQLAlchemy models for stocks, EOD prices, fundamentals, NSE announcements, and macro indicators."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Stock(Base):
    __tablename__ = "stocks"
    __table_args__ = (Index("ix_stocks_sector", "sector"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    isin: Mapped[str | None] = mapped_column(String(24), unique=True, nullable=True)
    nse_symbol: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    bse_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    company_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    sector: Mapped[str | None] = mapped_column(String(120), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(120), nullable=True)
    market_cap_crores: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    market_cap_bucket: Mapped[str | None] = mapped_column(String(16), nullable=True)  # large|mid|small
    latest_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    latest_price_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StockPriceHistory(Base):
    __tablename__ = "stock_price_history"
    __table_args__ = (Index("ix_stock_price_stock_date", "stock_id", "trade_date"),)

    stock_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stocks.id", ondelete="CASCADE"), primary_key=True
    )
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    open_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    high_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    low_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    close_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )


class StockFundamental(Base):
    __tablename__ = "stock_fundamentals"
    __table_args__ = (
        UniqueConstraint("stock_id", "period_type", "period_end_date", name="uq_stock_fund_period"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    stock_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stocks.id", ondelete="CASCADE"), nullable=False
    )
    period_type: Mapped[str] = mapped_column(String(16), nullable=False)  # annual | quarterly | ttm
    period_end_date: Mapped[date] = mapped_column(Date, nullable=False)
    revenue_cr: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    net_profit_cr: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    operating_cash_flow_cr: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    free_cash_flow_cr: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    total_debt_cr: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    eps: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    pe_ratio: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    pb_ratio: Mapped[Decimal | None] = mapped_column(Numeric(12, 4), nullable=True)
    roe_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    roce_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    debt_to_equity: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    dividend_yield_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    promoter_holding_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    institutional_holding_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CorporateAnnouncement(Base):
    __tablename__ = "corporate_announcements"
    __table_args__ = (Index("ix_corp_ann_symbol_pub", "nse_symbol", "published_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    stock_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("stocks.id", ondelete="SET NULL"), nullable=True
    )
    nse_symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    exchange: Mapped[str] = mapped_column(String(16), nullable=False, default="NSE")
    headline: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attachment_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_corporate_action: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    external_guid: Mapped[str] = mapped_column(String(256), unique=True, nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )


class EconomicIndicator(Base):
    __tablename__ = "economic_indicators"
    __table_args__ = (
        UniqueConstraint("indicator_code", "period_date", name="uq_econ_indicator_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    indicator_code: Mapped[str] = mapped_column(String(48), nullable=False)
    indicator_name: Mapped[str] = mapped_column(String(160), nullable=False)
    period_date: Mapped[date] = mapped_column(Date, nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
