"""Pydantic schemas for financial goals and the SIP simulator."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

GoalCategory = Literal[
    "emergency", "vehicle", "marriage", "house", "education", "retirement", "wealth", "custom"
]
GoalPriority = Literal["essential", "important", "aspirational"]
GoalHorizon = Literal["short", "medium", "long"]
GoalStatus = Literal["active", "achieved", "paused"]


class GoalCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    goal_category: GoalCategory = "wealth"
    target_amount_today_inr: Decimal = Field(gt=Decimal("0"))
    inflation_rate_pct: Decimal = Field(default=Decimal("6.00"), ge=Decimal("0"), le=Decimal("20"))
    target_date: date
    current_saved_inr: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    monthly_contribution_capacity_inr: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    priority: GoalPriority = "important"
    horizon_override: GoalHorizon | None = None
    risk_override: str | None = Field(default=None, max_length=32)
    expected_return_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("30"))


class GoalUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    goal_category: GoalCategory | None = None
    target_amount_today_inr: Decimal | None = Field(default=None, gt=Decimal("0"))
    inflation_rate_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("20"))
    target_date: date | None = None
    current_saved_inr: Decimal | None = Field(default=None, ge=Decimal("0"))
    monthly_contribution_capacity_inr: Decimal | None = Field(default=None, ge=Decimal("0"))
    priority: GoalPriority | None = None
    horizon_override: GoalHorizon | None = None
    expected_return_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("30"))
    clear_expected_return: bool = False
    status: GoalStatus | None = None


class GoalSimulateRequest(BaseModel):
    target_amount_today_inr: Decimal = Field(gt=Decimal("0"))
    inflation_rate_pct: Decimal = Field(default=Decimal("6.00"), ge=Decimal("0"), le=Decimal("20"))
    target_date: date
    current_saved_inr: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    monthly_contribution_capacity_inr: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    horizon_override: GoalHorizon | None = None
