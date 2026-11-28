"""SQLAlchemy model for user financial goals."""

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
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class FinancialGoal(Base):
    __tablename__ = "financial_goals"
    __table_args__ = (
        CheckConstraint("target_amount_today_inr > 0", name="ck_goal_target_positive"),
        CheckConstraint("current_saved_inr >= 0", name="ck_goal_saved_non_negative"),
        CheckConstraint("monthly_contribution_capacity_inr >= 0", name="ck_goal_sip_non_neg"),
        Index("ix_financial_goals_user_status", "user_id", "status"),
        Index("ix_financial_goals_user_target_date", "user_id", "target_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    goal_category: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # emergency | vehicle | marriage | house | education | retirement | wealth | custom
    target_amount_today_inr: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    inflation_rate_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), nullable=False, default=Decimal("6.00")
    )
    target_date: Mapped[date] = mapped_column(Date, nullable=False)
    horizon_bucket: Mapped[str] = mapped_column(
        String(16), nullable=False
    )  # short | medium | long
    horizon_overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    current_saved_inr: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    monthly_contribution_capacity_inr: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0")
    )
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="important"
    )  # essential | important | aspirational
    risk_override: Mapped[str | None] = mapped_column(String(32), nullable=True)
    expected_return_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="active"
    )  # active | achieved | paused
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
