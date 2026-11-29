"""SQLAlchemy models for data provenance, mutual funds, NAV history, benchmarks, and tax rules."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DataSource(Base):
    __tablename__ = "data_sources"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # official_primary | verified_community | third_party_delayed | user_upload
    license_scope: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # personal_non_commercial | open_public | commercial_licensed
    expected_refresh_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=24)
    base_url: Mapped[str | None] = mapped_column(String(256), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    __table_args__ = (Index("ix_ingestion_runs_source_started", "source_id", "started_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="CASCADE"), nullable=False
    )
    pipeline_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # running|success|partial|failed
    records_processed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BenchmarkIndex(Base):
    __tablename__ = "benchmark_indices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_tri: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class BenchmarkHistory(Base):
    __tablename__ = "benchmark_history"

    benchmark_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("benchmark_indices.id", ondelete="CASCADE"), primary_key=True
    )
    index_date: Mapped[date] = mapped_column(Date, primary_key=True)
    index_value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )


class MutualFundScheme(Base):
    __tablename__ = "mutual_fund_schemes"
    __table_args__ = (
        Index("ix_mf_schemes_cat_plan_opt", "sebi_sub_category", "plan_type", "option_type"),
        Index("ix_mf_schemes_amc", "amc_name"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    amfi_scheme_code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)
    isin_growth: Mapped[str | None] = mapped_column(String(24), nullable=True, index=True)
    isin_idcw: Mapped[str | None] = mapped_column(String(24), nullable=True)
    scheme_name: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    amc_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    sebi_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sebi_sub_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    plan_type: Mapped[str] = mapped_column(String(16), nullable=False, default="direct")  # direct|regular
    option_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="growth"
    )  # growth | idcw_payout | idcw_reinvest
    latest_nav: Mapped[Decimal | None] = mapped_column(Numeric(18, 6), nullable=True)
    latest_nav_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    expense_ratio_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    aum_crores: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    fund_managers: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    launch_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    riskometer: Mapped[str | None] = mapped_column(String(32), nullable=True)
    exit_load_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    debt_metrics_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    tax_category: Mapped[str] = mapped_column(
        String(32), nullable=False, default="equity_oriented"
    )  # equity_oriented | debt_50aa | hybrid_other | gold_etf | gold_fof | international
    benchmark_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("benchmark_indices.id", ondelete="SET NULL"), nullable=True
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )
    is_curated_history: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MFNavHistory(Base):
    __tablename__ = "mf_nav_history"
    __table_args__ = (
        CheckConstraint("nav_value > 0", name="ck_mf_nav_positive"),
        Index("ix_mf_nav_history_scheme_date_desc", "scheme_id", "nav_date"),
    )

    scheme_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mutual_fund_schemes.id", ondelete="CASCADE"), primary_key=True
    )
    nav_date: Mapped[date] = mapped_column(Date, primary_key=True)
    nav_value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MFMetricsCache(Base):
    __tablename__ = "mf_metrics_cache"

    scheme_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mutual_fund_schemes.id", ondelete="CASCADE"), primary_key=True
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    cagr_1y: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    cagr_3y: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    cagr_5y: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    cagr_10y: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    rolling_3y_median: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    rolling_3y_min: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    rolling_3y_max: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    std_dev_3y: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    sharpe_3y: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    sortino_3y: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    max_drawdown_5y: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    top10_concentration_pct: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    rolling_metrics_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MFPortfolioHolding(Base):
    __tablename__ = "mf_portfolio_holdings"
    __table_args__ = (
        Index("ix_mf_holdings_scheme_month", "scheme_id", "disclosure_month"),
        Index("ix_mf_holdings_isin_month", "instrument_isin", "disclosure_month"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scheme_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mutual_fund_schemes.id", ondelete="CASCADE"), nullable=False
    )
    disclosure_month: Mapped[date] = mapped_column(Date, nullable=False)
    instrument_isin: Mapped[str | None] = mapped_column(String(24), nullable=True)
    instrument_name: Mapped[str] = mapped_column(String(220), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(24), nullable=False, default="equity")
    sector: Mapped[str | None] = mapped_column(String(120), nullable=True)
    market_cap_bucket: Mapped[str | None] = mapped_column(
        String(20), nullable=True
    )  # large | mid | small | unclassified
    credit_rating: Mapped[str | None] = mapped_column(String(40), nullable=True)
    weight_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True
    )
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TaxRuleConfig(Base):
    __tablename__ = "tax_rules_config"
    __table_args__ = (Index("ix_tax_rules_category_effective", "tax_category", "effective_from"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tax_category: Mapped[str] = mapped_column(String(32), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    ltcg_holding_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    stcg_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    ltcg_rate_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    ltcg_annual_exemption_inr: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    taxed_at_slab: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
