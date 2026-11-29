"""SQLAlchemy models for hypothetical portfolio recommendations (isolated from actual holdings)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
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


class PortfolioRecommendation(Base):
    __tablename__ = "portfolio_recommendations"
    __table_args__ = (Index("ix_portfolio_recs_user_active", "user_id", "is_active_plan"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    readiness_status: Mapped[str] = mapped_column(String(32), nullable=False)
    risk_category_used: Mapped[str] = mapped_column(String(32), nullable=False)
    monthly_investable_inr: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    target_asset_allocation: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)
    projections_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    guidance_notes: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    diversification_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    ai_explanation_md: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active_plan: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RecommendationItem(Base):
    __tablename__ = "recommendation_items"
    __table_args__ = (Index("ix_rec_items_rec_id", "recommendation_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("portfolio_recommendations.id", ondelete="CASCADE"),
        nullable=False,
    )
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("financial_goals.id", ondelete="SET NULL"), nullable=True
    )
    goal_name: Mapped[str] = mapped_column(String(120), nullable=False)
    horizon_bucket: Mapped[str] = mapped_column(String(16), nullable=False)
    asset_class: Mapped[str] = mapped_column(String(32), nullable=False)  # equity | debt | hybrid | gold
    sebi_category: Mapped[str] = mapped_column(String(80), nullable=False)
    candidate_scheme_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("mutual_fund_schemes.id", ondelete="SET NULL"), nullable=True
    )
    candidate_scheme_code: Mapped[str | None] = mapped_column(String(24), nullable=True)
    candidate_scheme_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    allocation_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    monthly_amount_inr: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    rationale_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    risks_json: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    alternatives_json: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    evaluation_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)


class RecommendationHistory(Base):
    __tablename__ = "recommendation_history"
    __table_args__ = (Index("ix_rec_history_user_changed", "user_id", "changed_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    previous_rec_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("portfolio_recommendations.id", ondelete="SET NULL"), nullable=True
    )
    new_rec_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("portfolio_recommendations.id", ondelete="CASCADE"), nullable=False
    )
    change_reason: Mapped[str] = mapped_column(String(200), nullable=False)
    diff_summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
