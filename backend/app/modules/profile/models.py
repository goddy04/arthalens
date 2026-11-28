"""SQLAlchemy models for user financial profile, cashflow, liabilities, risk, and preferences."""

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
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class UserProfile(Base):
    __tablename__ = "user_profiles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    dependants_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    monthly_income_inr: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    monthly_expenses_inr: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    current_savings_inr: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    emergency_fund_inr: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    expected_income_growth_pct: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=Decimal("8.00")
    )
    tax_slab_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("0.00")
    )
    investment_experience: Mapped[str] = mapped_column(
        String(24), nullable=False, default="beginner"
    )
    privacy_ai_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="anonymized_cloud"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class IncomeExpenseItem(Base):
    __tablename__ = "income_expense_items"
    __table_args__ = (
        CheckConstraint("amount_inr >= 0", name="ck_income_expense_non_negative"),
        Index("ix_income_expense_user_type", "user_id", "item_type"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    item_type: Mapped[str] = mapped_column(String(16), nullable=False)  # income | expense
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    amount_inr: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    frequency: Mapped[str] = mapped_column(
        String(16), nullable=False, default="monthly"
    )  # monthly | quarterly | annual
    is_essential: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Liability(Base):
    __tablename__ = "liabilities"
    __table_args__ = (
        CheckConstraint("outstanding_principal_inr >= 0", name="ck_liability_principal_non_neg"),
        CheckConstraint("monthly_emi_inr >= 0", name="ck_liability_emi_non_neg"),
        Index("ix_liabilities_user", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    liability_type: Mapped[str] = mapped_column(
        String(40), nullable=False
    )  # credit_card | personal_loan | education_loan | vehicle_loan | home_loan | other
    lender_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    outstanding_principal_inr: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    interest_rate_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    monthly_emi_inr: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    remaining_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class RiskAssessment(Base):
    __tablename__ = "risk_assessments"
    __table_args__ = (Index("ix_risk_assessments_user_current", "user_id", "is_current"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    answers_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    capacity_score: Mapped[int] = mapped_column(Integer, nullable=False)
    attitude_score: Mapped[int] = mapped_column(Integer, nullable=False)
    final_risk_score: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_category: Mapped[str] = mapped_column(String(32), nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    assessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class InvestmentPreference(Base):
    __tablename__ = "investment_preferences"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    direct_plans_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prefer_index_funds: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    max_mf_count: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    excluded_sectors: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    rebalance_drift_threshold_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("5.00")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
