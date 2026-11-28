"""SQLAlchemy models for ACTUAL user investments and watchlists.

Physically separated from `portfolio_recommendations` so hypothetical plans
can NEVER contaminate real net worth, invested capital, or XIRR.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Portfolio(Base):
    __tablename__ = "portfolios"
    __table_args__ = (Index("ix_portfolios_user", "user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class PortfolioTransaction(Base):
    __tablename__ = "portfolio_transactions"
    __table_args__ = (
        CheckConstraint("units IS NULL OR units > 0", name="ck_txn_units_positive"),
        CheckConstraint("price_per_unit IS NULL OR price_per_unit >= 0", name="ck_txn_price_non_neg"),
        CheckConstraint("gross_amount_inr > 0", name="ck_txn_amount_non_neg"),
        Index("ix_portfolio_txns_portfolio_date", "portfolio_id", "txn_date"),
        Index("ix_portfolio_txns_user_goal", "user_id", "goal_id"),
        UniqueConstraint("portfolio_id", "external_ref_hash", name="uq_portfolio_txn_idempotency"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    )
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("financial_goals.id", ondelete="SET NULL"), nullable=True
    )
    asset_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="mutual_fund"
    )  # mutual_fund | stock
    scheme_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mutual_fund_schemes.id", ondelete="RESTRICT"), nullable=True
    )
    stock_symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    txn_type: Mapped[str] = mapped_column(
        String(24), nullable=False
    )  # buy | sell | sip | switch_in | switch_out | dividend_reinvest
    txn_date: Mapped[date] = mapped_column(Date, nullable=False)
    units: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    price_per_unit: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    gross_amount_inr: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    charges_inr: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    entry_source: Mapped[str] = mapped_column(
        String(24), nullable=False, default="manual"
    )  # manual | cas_pdf_import | broker_csv_import
    external_ref_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TaxLot(Base):
    __tablename__ = "tax_lots"
    __table_args__ = (
        CheckConstraint("remaining_units >= 0", name="ck_tax_lot_remaining_non_neg"),
        Index("ix_tax_lots_portfolio_scheme_date", "portfolio_id", "scheme_id", "acquired_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    )
    buy_txn_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("portfolio_transactions.id", ondelete="CASCADE"),
        nullable=False,
    )
    asset_type: Mapped[str] = mapped_column(String(20), nullable=False, default="mutual_fund")
    scheme_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mutual_fund_schemes.id", ondelete="RESTRICT"), nullable=True
    )
    stock_symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    acquired_date: Mapped[date] = mapped_column(Date, nullable=False)
    original_units: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    remaining_units: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    cost_per_unit: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)


class PortfolioHolding(Base):
    __tablename__ = "portfolio_holdings"
    __table_args__ = (Index("ix_portfolio_holdings_portfolio", "portfolio_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    )
    asset_type: Mapped[str] = mapped_column(String(20), nullable=False, default="mutual_fund")
    scheme_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mutual_fund_schemes.id", ondelete="RESTRICT"), nullable=True
    )
    stock_symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    total_units: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    avg_cost_price: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    invested_amount_inr: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    manual_current_value_inr: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    valuation_mode: Mapped[str] = mapped_column(
        String(16), nullable=False, default="nav"
    )  # manual | nav
    current_value_inr: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    unrealized_gain_inr: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    realized_gain_inr: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    xirr_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    valued_as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class SipInvestment(Base):
    __tablename__ = "sip_investments"
    __table_args__ = (Index("ix_sips_user_status", "user_id", "status"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    )
    scheme_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mutual_fund_schemes.id", ondelete="RESTRICT"), nullable=False
    )
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("financial_goals.id", ondelete="SET NULL"), nullable=True
    )
    amount_inr: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    day_of_month: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    frequency: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")  # active|paused|cancelled
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class GoalHoldingAllocation(Base):
    __tablename__ = "goal_holding_allocations"
    __table_args__ = (
        UniqueConstraint("goal_id", "holding_id", name="uq_goal_holding_allocation"),
        CheckConstraint("allocation_pct > 0 AND allocation_pct <= 100", name="ck_goal_alloc_pct"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("financial_goals.id", ondelete="CASCADE"), nullable=False
    )
    holding_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("portfolio_holdings.id", ondelete="CASCADE"), nullable=False
    )
    allocation_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    __table_args__ = (Index("ix_watchlist_user", "user_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    asset_type: Mapped[str] = mapped_column(String(20), nullable=False, default="mutual_fund")
    scheme_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mutual_fund_schemes.id", ondelete="CASCADE"), nullable=True
    )
    stock_symbol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    thesis_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
