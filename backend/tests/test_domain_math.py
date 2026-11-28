"""Unit tests for deterministic Risk, Readiness, Inflation, Horizon, and SIP math."""

from datetime import date
from decimal import Decimal

import pytest

from app.modules.goals.domain import (
    classify_horizon,
    compute_goal_projection,
    future_value_monthly_sip,
    inflation_adjusted_target,
    required_monthly_sip,
)
from app.modules.profile.domain import (
    RISK_QUESTIONNAIRE,
    evaluate_financial_readiness,
    score_risk_assessment,
)


def _all_answers(cap_val: int, att_val: int) -> dict[str, int]:
    return {
        q.id: (cap_val if q.dimension == "capacity" else att_val) for q in RISK_QUESTIONNAIRE
    }


def test_risk_scoring_caps_by_lower_of_capacity_and_attitude() -> None:
    # Beginner with very high enthusiasm (4) but weak financial capacity (1) -> conservative!
    res = score_risk_assessment(_all_answers(cap_val=1, att_val=4))
    assert res.capacity_score == 0
    assert res.attitude_score == 100
    assert res.final_risk_score == 0
    assert res.risk_category == "conservative"

    # High capacity (4) and moderate-high attitude (3) -> moderate/moderately_aggressive
    res2 = score_risk_assessment(_all_answers(cap_val=4, att_val=3))
    assert res2.capacity_score == 100
    assert res2.attitude_score == 67
    assert res2.final_risk_score == 67
    assert res2.risk_category == "moderately_aggressive"


def test_risk_scoring_rejects_missing_or_out_of_range_answers() -> None:
    with pytest.raises(ValueError, match="Missing answer"):
        score_risk_assessment({})

    bad = _all_answers(2, 2)
    bad[RISK_QUESTIONNAIRE[0].id] = 5
    with pytest.raises(ValueError, match="between 1 and 4"):
        score_risk_assessment(bad)


def test_readiness_gate_detects_surplus_debt_and_emergency_fund() -> None:
    neg = evaluate_financial_readiness(
        monthly_income_inr=Decimal("40000"),
        monthly_expenses_inr=Decimal("35000"),
        emergency_fund_inr=Decimal("300000"),
        total_monthly_emi_inr=Decimal("10000"),
        high_interest_debt_principal_inr=Decimal("0"),
    )
    assert neg.readiness_status == "negative_surplus"
    assert neg.monthly_surplus_inr == Decimal("-5000.00")

    debt = evaluate_financial_readiness(
        monthly_income_inr=Decimal("80000"),
        monthly_expenses_inr=Decimal("30000"),
        emergency_fund_inr=Decimal("300000"),
        total_monthly_emi_inr=Decimal("10000"),
        high_interest_debt_principal_inr=Decimal("50000"),
    )
    assert debt.readiness_status == "high_debt_warning"

    low_ef = evaluate_financial_readiness(
        monthly_income_inr=Decimal("80000"),
        monthly_expenses_inr=Decimal("30000"),
        emergency_fund_inr=Decimal("60000"),
        total_monthly_emi_inr=Decimal("0"),
        high_interest_debt_principal_inr=Decimal("0"),
    )
    assert low_ef.readiness_status == "needs_emergency_fund"
    assert low_ef.emergency_fund_months == Decimal("2.00")

    ready = evaluate_financial_readiness(
        monthly_income_inr=Decimal("80000"),
        monthly_expenses_inr=Decimal("30000"),
        emergency_fund_inr=Decimal("200000"),
        total_monthly_emi_inr=Decimal("0"),
        high_interest_debt_principal_inr=Decimal("0"),
    )
    assert ready.readiness_status == "ready"
    assert ready.monthly_surplus_inr == Decimal("50000.00")


def test_horizon_classification_boundaries() -> None:
    assert classify_horizon(12) == "short"
    assert classify_horizon(36) == "short"
    assert classify_horizon(37) == "medium"
    assert classify_horizon(84) == "medium"
    assert classify_horizon(85) == "long"


def test_inflation_and_sip_roundtrip_exact_decimal() -> None:
    # ₹5,00,000 compounded at 6% for 10 years = ₹8,95,423.85
    fv = inflation_adjusted_target(
        target_today_inr=Decimal("500000"),
        inflation_rate_pct=Decimal("6.00"),
        months=120,
    )
    assert fv == Decimal("895423.85")

    req_sip = required_monthly_sip(
        future_target_inr=fv,
        current_saved_inr=Decimal("0"),
        annual_return_pct=Decimal("11.50"),
        months=120,
    )
    rebuilt = future_value_monthly_sip(
        monthly_sip_inr=req_sip,
        annual_return_pct=Decimal("11.50"),
        months=120,
    )
    # Round-trip matches within ₹2 due to 2-decimal paise rounding of monthly SIP
    assert abs(rebuilt - fv) <= Decimal("2.00")


def test_short_term_goal_never_assumes_pure_equity_returns() -> None:
    proj = compute_goal_projection(
        target_amount_today_inr=Decimal("500000"),
        inflation_rate_pct=Decimal("6.00"),
        current_saved_inr=Decimal("50000"),
        monthly_contribution_capacity_inr=Decimal("12000"),
        target_date=date(2029, 1, 1),
        as_of_date=date(2026, 11, 28),
    )
    assert proj.horizon_bucket == "short"
    assert all(s.assumed_annual_return_pct <= Decimal("8.00") for s in proj.scenarios)
    assert "Avoid pure equity" in proj.horizon_guidance
