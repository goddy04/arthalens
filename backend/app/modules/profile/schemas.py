"""Pydantic schemas for profile, cashflow, liabilities, risk assessment, and preferences."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ProfileUpdateRequest(BaseModel):
    date_of_birth: date | None = None
    dependants_count: int = Field(default=0, ge=0, le=20)
    monthly_income_inr: Decimal = Field(ge=Decimal("0"))
    monthly_expenses_inr: Decimal = Field(ge=Decimal("0"))
    current_savings_inr: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    emergency_fund_inr: Decimal = Field(default=Decimal("0"), ge=Decimal("0"))
    expected_income_growth_pct: Decimal = Field(
        default=Decimal("8.00"), ge=Decimal("0"), le=Decimal("50")
    )
    tax_slab_pct: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"), le=Decimal("45"))
    investment_experience: Literal["beginner", "intermediate", "advanced"] = "beginner"
    privacy_ai_mode: Literal[
        "anonymized_cloud", "ratio_only_cloud", "local_only", "disabled"
    ] = "anonymized_cloud"


class CashflowItemCreate(BaseModel):
    item_type: Literal["income", "expense"]
    category: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=120)
    amount_inr: Decimal = Field(ge=Decimal("0"))
    frequency: Literal["monthly", "quarterly", "annual"] = "monthly"
    is_essential: bool = True


class CashflowItemPublic(BaseModel):
    id: UUID
    item_type: str
    category: str
    label: str
    amount_inr: Decimal
    frequency: str
    is_essential: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class LiabilityCreate(BaseModel):
    liability_type: Literal[
        "credit_card",
        "personal_loan",
        "education_loan",
        "vehicle_loan",
        "home_loan",
        "other",
    ]
    lender_name: str | None = Field(default=None, max_length=120)
    outstanding_principal_inr: Decimal = Field(ge=Decimal("0"))
    interest_rate_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("60"))
    monthly_emi_inr: Decimal = Field(ge=Decimal("0"))
    remaining_months: int | None = Field(default=None, ge=0, le=600)


class LiabilityPublic(BaseModel):
    id: UUID
    liability_type: str
    lender_name: str | None
    outstanding_principal_inr: Decimal
    interest_rate_pct: Decimal
    monthly_emi_inr: Decimal
    remaining_months: int | None
    updated_at: datetime

    model_config = {"from_attributes": True}


class RiskAssessmentSubmit(BaseModel):
    answers: dict[str, int]


class PreferencesUpdateRequest(BaseModel):
    direct_plans_only: bool = True
    prefer_index_funds: bool = True
    max_mf_count: int = Field(default=5, ge=1, le=15)
    excluded_sectors: list[str] = Field(default_factory=list)
    rebalance_drift_threshold_pct: Decimal = Field(
        default=Decimal("5.00"), ge=Decimal("1.00"), le=Decimal("25.00")
    )
