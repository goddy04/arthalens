"""Pure deterministic financial readiness and risk tolerance engines.

Zero database or HTTP imports — 100% unit-testable with exact Decimal math.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

TWO_DP = Decimal("0.01")
HIGH_INTEREST_DEBT_THRESHOLD_PCT = Decimal("12.00")
RECOMMENDED_EMERGENCY_MONTHS = Decimal("6.00")


@dataclass(frozen=True)
class RiskQuestion:
    id: str
    dimension: str  # "capacity" | "attitude"
    prompt: str
    options: list[dict[str, str | int]]


RISK_QUESTIONNAIRE: list[RiskQuestion] = [
    RiskQuestion(
        id="cap_income_stability",
        dimension="capacity",
        prompt="How stable and predictable is your primary monthly income?",
        options=[
            {"value": 1, "label": "Irregular / freelance with big swings"},
            {"value": 2, "label": "Commission-heavy or somewhat variable"},
            {"value": 3, "label": "Salaried in a cyclical private industry"},
            {"value": 4, "label": "Stable salaried or diversified steady income"},
        ],
    ),
    RiskQuestion(
        id="cap_emergency_buffer",
        dimension="capacity",
        prompt="If your income paused today, how many months of essential expenses can your liquid savings cover?",
        options=[
            {"value": 1, "label": "Less than 2 months"},
            {"value": 2, "label": "2 to 4 months"},
            {"value": 3, "label": "4 to 6 months"},
            {"value": 4, "label": "More than 6 months"},
        ],
    ),
    RiskQuestion(
        id="cap_debt_burden",
        dimension="capacity",
        prompt="What share of your monthly take-home income goes toward loan EMIs?",
        options=[
            {"value": 1, "label": "More than 40% (or carrying credit card debt)"},
            {"value": 2, "label": "25% to 40%"},
            {"value": 3, "label": "10% to 25%"},
            {"value": 4, "label": "Zero EMIs or under 10%"},
        ],
    ),
    RiskQuestion(
        id="cap_primary_horizon",
        dimension="capacity",
        prompt="When will you need the majority of the money you plan to invest?",
        options=[
            {"value": 1, "label": "Within 3 years"},
            {"value": 2, "label": "3 to 5 years"},
            {"value": 3, "label": "5 to 10 years"},
            {"value": 4, "label": "More than 10 years"},
        ],
    ),
    RiskQuestion(
        id="att_market_drop",
        dimension="attitude",
        prompt="Suppose your equity investments drop 20% during a market downturn. What would you most likely do?",
        options=[
            {"value": 1, "label": "Sell immediately to prevent further loss"},
            {"value": 2, "label": "Pause my SIPs until markets feel safe again"},
            {"value": 3, "label": "Stay calm and continue my regular SIPs"},
            {"value": 4, "label": "Continue SIPs and view lower prices as an opportunity"},
        ],
    ),
    RiskQuestion(
        id="att_growth_vs_safety",
        dimension="attitude",
        prompt="Which statement best matches your priority for long-term wealth building?",
        options=[
            {"value": 1, "label": "Protect every rupee of principal, even if returns barely beat inflation"},
            {"value": 2, "label": "Small steady gains with minimal ups and downs"},
            {"value": 3, "label": "Balanced growth — comfortable with moderate swings"},
            {"value": 4, "label": "Maximize long-term inflation-beating growth despite short-term volatility"},
        ],
    ),
    RiskQuestion(
        id="att_experience",
        dimension="attitude",
        prompt="How familiar are you with how mutual funds and equity markets behave over full cycles?",
        options=[
            {"value": 1, "label": "Complete beginner — never invested in markets before"},
            {"value": 2, "label": "Basic understanding of SIPs and mutual funds"},
            {"value": 3, "label": "Invested through at least one market correction"},
            {"value": 4, "label": "Experienced across equity, debt, and asset allocation"},
        ],
    ),
    RiskQuestion(
        id="att_monitoring_stress",
        dimension="attitude",
        prompt="If your portfolio stayed flat or slightly negative for 18 months, how would you feel?",
        options=[
            {"value": 1, "label": "Very anxious — I would want to exit"},
            {"value": 2, "label": "Uncomfortable and likely to switch funds frequently"},
            {"value": 3, "label": "Patient as long as my goals are still years away"},
            {"value": 4, "label": "Completely fine — equity returns are rarely linear"},
        ],
    ),
]


@dataclass(frozen=True)
class RiskScoreResult:
    capacity_score: int
    attitude_score: int
    final_risk_score: int
    risk_category: str
    explanation: str


def score_risk_assessment(answers: dict[str, int]) -> RiskScoreResult:
    """Deterministically score Risk Capacity and Risk Attitude (0-100).

    Safety Guardrail: `final_risk_score` is capped by `min(capacity_score, attitude_score)`
    so a beginner with high enthusiasm but low financial buffer is never pushed into excessive risk.
    """
    cap_values: list[int] = []
    att_values: list[int] = []

    for q in RISK_QUESTIONNAIRE:
        if q.id not in answers:
            raise ValueError(f"Missing answer for question '{q.id}'.")
        val = int(answers[q.id])
        if val < 1 or val > 4:
            raise ValueError(f"Answer for '{q.id}' must be between 1 and 4.")
        if q.dimension == "capacity":
            cap_values.append(val)
        else:
            att_values.append(val)

    # Map average 1..4 onto 0..100 cleanly
    cap_score = round(((sum(cap_values) / len(cap_values)) - 1) / 3 * 100)
    att_score = round(((sum(att_values) / len(att_values)) - 1) / 3 * 100)
    final_score = min(cap_score, att_score)

    if final_score <= 25:
        category = "conservative"
    elif final_score <= 45:
        category = "moderately_conservative"
    elif final_score <= 65:
        category = "moderate"
    elif final_score <= 82:
        category = "moderately_aggressive"
    else:
        category = "aggressive"

    if cap_score < att_score:
        explanation = (
            "Your final profile is guided by your financial capacity score "
            f"({cap_score}/100) rather than attitude ({att_score}/100) to protect your cash flow."
        )
    elif att_score < cap_score:
        explanation = (
            "Your final profile respects your emotional comfort with volatility "
            f"({att_score}/100) so you can stay invested during market downturns."
        )
    else:
        explanation = f"Your financial capacity and risk comfort are closely aligned ({final_score}/100)."

    return RiskScoreResult(
        capacity_score=cap_score,
        attitude_score=att_score,
        final_risk_score=final_score,
        risk_category=category,
        explanation=explanation,
    )


@dataclass(frozen=True)
class ReadinessSummary:
    monthly_surplus_inr: Decimal
    total_monthly_emi_inr: Decimal
    savings_rate_pct: Decimal | None
    emergency_fund_months: Decimal | None
    debt_to_income_pct: Decimal | None
    has_high_interest_debt: bool
    readiness_status: str  # ready | needs_emergency_fund | high_debt_warning | negative_surplus
    guidance: list[str]


def evaluate_financial_readiness(
    *,
    monthly_income_inr: Decimal,
    monthly_expenses_inr: Decimal,
    emergency_fund_inr: Decimal,
    total_monthly_emi_inr: Decimal,
    high_interest_debt_principal_inr: Decimal,
) -> ReadinessSummary:
    """Compute exact Decimal financial readiness metrics before recommending market risk."""
    surplus = (monthly_income_inr - monthly_expenses_inr - total_monthly_emi_inr).quantize(
        TWO_DP, rounding=ROUND_HALF_UP
    )
    savings_rate: Decimal | None = None
    dti: Decimal | None = None
    if monthly_income_inr > Decimal("0"):
        savings_rate = ((surplus / monthly_income_inr) * Decimal("100")).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        dti = ((total_monthly_emi_inr / monthly_income_inr) * Decimal("100")).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )

    ef_months: Decimal | None = None
    monthly_obligations = monthly_expenses_inr + total_monthly_emi_inr
    if monthly_obligations > Decimal("0"):
        ef_months = (emergency_fund_inr / monthly_obligations).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )

    has_high_debt = high_interest_debt_principal_inr > Decimal("0")
    guidance: list[str] = []

    if surplus <= Decimal("0"):
        status = "negative_surplus"
        guidance.append(
            "Your monthly expenses and EMIs currently equal or exceed your monthly income. "
            "Focus on freeing up monthly cash flow before committing to market SIPs."
        )
    elif has_high_debt:
        status = "high_debt_warning"
        guidance.append(
            "You have debt above 12% annual interest. Paying off high-interest debt gives a "
            "guaranteed risk-free return that is hard for market investments to beat reliably."
        )
    elif ef_months is None or ef_months < RECOMMENDED_EMERGENCY_MONTHS:
        status = "needs_emergency_fund"
        target_ef = (monthly_obligations * RECOMMENDED_EMERGENCY_MONTHS).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        guidance.append(
            f"Build at least 6 months of essential expenses + EMIs (approx. ₹{target_ef:,.0f}) "
            "in liquid savings or a liquid fund before taking significant equity risk."
        )
    else:
        status = "ready"
        guidance.append(
            "Your cash flow, emergency buffer, and debt profile are healthy enough to begin "
            "structured, goal-based investing."
        )

    return ReadinessSummary(
        monthly_surplus_inr=surplus,
        total_monthly_emi_inr=total_monthly_emi_inr.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        savings_rate_pct=savings_rate,
        emergency_fund_months=ef_months,
        debt_to_income_pct=dti,
        has_high_interest_debt=has_high_debt,
        readiness_status=status,
        guidance=guidance,
    )
