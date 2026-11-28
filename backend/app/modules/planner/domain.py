"""Deterministic Personalized Portfolio Builder Engine (Zero AI Guesswork).

Combines:
1. Financial Readiness Gate (surplus, emergency fund, high-interest debt)
2. User Risk Category (conservative -> aggressive)
3. Goal Horizon Classification (short <=3y, medium 3-7y, long >7y)
4. Exact Decimal monthly rupee split & Conservative/Moderate/Aggressive projections

Hard FinTech Guardrails:
- Short-term goals (<= 3 years) NEVER receive pure equity allocations.
- Inadequate emergency fund or high-interest debt (>12% APR) automatically shifts priority
  toward financial stabilization before equity market risk.
- All outputs are strictly hypothetical educational models, never guaranteed returns.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from app.modules.goals.domain import future_value_monthly_sip
from app.modules.profile.domain import ReadinessSummary

TWO_DP = Decimal("0.01")

PRIORITY_WEIGHTS: dict[str, Decimal] = {
    "essential": Decimal("3"),
    "important": Decimal("2"),
    "aspirational": Decimal("1"),
}

# Category slot blueprints: (asset_class, sebi_category, weight_pct, rationale, risks)
SlotSpec = tuple[str, str, Decimal, list[str], list[str]]

CATEGORY_RATIONALE: dict[str, tuple[list[str], list[str]]] = {
    "Liquid Fund": (
        [
            "Invests in ultra-short maturity (<=91 days) money market instruments for high liquidity.",
            "Designed for capital preservation and emergency / short-term goal parking.",
        ],
        [
            "Returns fluctuate with RBI repo rate cycles and are taxed at your income tax slab (Section 50AA).",
            "Not guaranteed like a bank deposit, though credit/duration risk is very low.",
        ],
    ),
    "Arbitrage Fund": (
        [
            "Captures low-risk cash-futures price spreads with equity taxation (>=65% hedged equity).",
            "Tax-efficient short-term parking option for investors in higher tax slabs.",
        ],
        [
            "Short-term returns can dip when equity market arbitrage spreads narrow.",
            "Exit load often applies if redeemed within 15–30 days.",
        ],
    ),
    "Short Duration Fund": (
        [
            "Invests in 1–3 year high-grade bonds, balancing stability with modestly better yields than liquid funds.",
            "Acts as a portfolio shock absorber during equity market corrections.",
        ],
        [
            "Moderate interest-rate sensitivity; bond prices dip temporarily if interest rates rise sharply.",
            "Gains taxed at slab rate under Section 50AA.",
        ],
    ),
    "Balanced Advantage Fund": (
        [
            "Dynamically adjusts equity and debt exposure based on market valuations.",
            "Reduces sharp drawdowns compared to pure equity funds for medium-term 3–7 year goals.",
        ],
        [
            "Can lag pure equity funds during strong one-way bull rallies.",
            "Asset allocation model quality varies by AMC.",
        ],
    ),
    "Index Fund - Nifty 50": (
        [
            "Low-cost, transparent exposure to India's 50 largest listed companies.",
            "Eliminates active fund-manager selection risk for your core equity anchor.",
        ],
        [
            "100% equity exposure — expect 15–30% temporary drawdowns during market corrections.",
            "Requires a 7+ year holding horizon to ride out equity cycles.",
        ],
    ),
    "Flexi Cap Fund": (
        [
            "Gives the fund manager flexibility to allocate across Large, Mid, and Small Cap stocks.",
            "Serves as a diversified core long-term wealth compounder.",
        ],
        [
            "Active management risk — can underperform its benchmark for multi-year stretches.",
            "Equity volatility makes it unsuitable for short-term (<3y) goals.",
        ],
    ),
    "Mid Cap Fund": (
        [
            "Invests >=65% in India's 101st–250th largest companies with higher long-term growth runway.",
            "Enhances long-term compounding when paired with a stable Large-Cap core.",
        ],
        [
            "Significantly higher volatility and steeper drawdowns (30–45%) than Large-Cap funds.",
            "Strictly for 7–10+ year horizons and moderate-to-aggressive risk tolerance.",
        ],
    ),
    "Small Cap Fund": (
        [
            "High-growth satellite allocation for aggressive long-term investors (10+ years).",
            "Capped at a modest percentage so single-segment drawdowns cannot derail goals.",
        ],
        [
            "Extreme volatility, liquidity risk during panics, and possible 40–55% drawdowns.",
            "Requires strong patience and zero need for the capital in the near term.",
        ],
    ),
    "Gold Fund": (
        [
            "Historically acts as a hedge against inflation, INR depreciation, and equity stress.",
            "Low correlation with domestic equities improves overall portfolio stability.",
        ],
        [
            "Produces no cash flows or dividends; can stay flat for multi-year periods.",
            "Unlisted Gold FoFs require >24 months holding for 12.5% LTCG.",
        ],
    ),
}


def get_horizon_allocation_blueprint(
    *,
    horizon_bucket: str,
    risk_category: str,
    tax_slab_pct: Decimal,
) -> list[SlotSpec]:
    """Return exact asset-class & SEBI category percentages summing strictly to 100.00%."""

    def _slot(asset: str, cat: str, pct: str) -> SlotSpec:
        rat, risks = CATEGORY_RATIONALE[cat]
        return (asset, cat, Decimal(pct), rat, risks)

    # HARD GUARDRAIL: Short-term (<= 3 years) NEVER gets pure equity!
    if horizon_bucket == "short":
        second_cat = "Arbitrage Fund" if tax_slab_pct >= Decimal("20") else "Short Duration Fund"
        return [
            _slot("debt", "Liquid Fund", "65.00"),
            _slot("hybrid" if second_cat == "Arbitrage Fund" else "debt", second_cat, "35.00"),
        ]

    if horizon_bucket == "medium":
        if risk_category in ("conservative", "moderately_conservative"):
            return [
                _slot("debt", "Short Duration Fund", "70.00"),
                _slot("hybrid", "Balanced Advantage Fund", "20.00"),
                _slot("gold", "Gold Fund", "10.00"),
            ]
        if risk_category == "moderate":
            return [
                _slot("debt", "Short Duration Fund", "40.00"),
                _slot("hybrid", "Balanced Advantage Fund", "35.00"),
                _slot("equity", "Index Fund - Nifty 50", "15.00"),
                _slot("gold", "Gold Fund", "10.00"),
            ]
        return [
            _slot("debt", "Short Duration Fund", "25.00"),
            _slot("hybrid", "Balanced Advantage Fund", "35.00"),
            _slot("equity", "Index Fund - Nifty 50", "30.00"),
            _slot("gold", "Gold Fund", "10.00"),
        ]

    # Long-term (> 7 years)
    if risk_category == "conservative":
        return [
            _slot("equity", "Index Fund - Nifty 50", "30.00"),
            _slot("debt", "Short Duration Fund", "55.00"),
            _slot("gold", "Gold Fund", "15.00"),
        ]
    if risk_category == "moderately_conservative":
        return [
            _slot("equity", "Index Fund - Nifty 50", "45.00"),
            _slot("equity", "Flexi Cap Fund", "15.00"),
            _slot("debt", "Short Duration Fund", "30.00"),
            _slot("gold", "Gold Fund", "10.00"),
        ]
    if risk_category == "moderate":
        return [
            _slot("equity", "Index Fund - Nifty 50", "40.00"),
            _slot("equity", "Flexi Cap Fund", "25.00"),
            _slot("equity", "Mid Cap Fund", "10.00"),
            _slot("debt", "Short Duration Fund", "15.00"),
            _slot("gold", "Gold Fund", "10.00"),
        ]
    if risk_category == "moderately_aggressive":
        return [
            _slot("equity", "Index Fund - Nifty 50", "35.00"),
            _slot("equity", "Flexi Cap Fund", "30.00"),
            _slot("equity", "Mid Cap Fund", "20.00"),
            _slot("debt", "Short Duration Fund", "10.00"),
            _slot("gold", "Gold Fund", "5.00"),
        ]
    # aggressive
    return [
        _slot("equity", "Index Fund - Nifty 50", "30.00"),
        _slot("equity", "Flexi Cap Fund", "30.00"),
        _slot("equity", "Mid Cap Fund", "25.00"),
        _slot("equity", "Small Cap Fund", "10.00"),
        _slot("gold", "Gold Fund", "5.00"),
    ]


@dataclass(frozen=True)
class GoalInput:
    id: UUID | None
    name: str
    horizon_bucket: str
    priority: str
    monthly_capacity_inr: Decimal


@dataclass(frozen=True)
class PlannedLineItem:
    goal_id: UUID | None
    goal_name: str
    horizon_bucket: str
    asset_class: str
    sebi_category: str
    allocation_pct: Decimal
    monthly_amount_inr: Decimal
    rationale: list[str]
    risks: list[str]


@dataclass(frozen=True)
class PortfolioPlanDraft:
    readiness_status: str
    risk_category_used: str
    monthly_investable_inr: Decimal
    target_asset_allocation: dict[str, Decimal]
    items: list[PlannedLineItem]
    projections: dict[str, dict[str, str]]
    guidance_notes: list[str]


def build_personalized_portfolio_plan(
    *,
    readiness: ReadinessSummary,
    risk_category: str,
    tax_slab_pct: Decimal,
    goals: list[GoalInput],
) -> PortfolioPlanDraft:
    """Deterministically generate a hypothetical goal-aligned portfolio blueprint."""
    guidance: list[str] = list(readiness.guidance)
    surplus = max(Decimal("0.00"), readiness.monthly_surplus_inr)

    # Gate 1: Negative or zero surplus -> no market SIP proposed!
    if readiness.readiness_status == "negative_surplus" or surplus <= Decimal("0"):
        return PortfolioPlanDraft(
            readiness_status=readiness.readiness_status,
            risk_category_used=risk_category,
            monthly_investable_inr=Decimal("0.00"),
            target_asset_allocation={
                "equity": Decimal("0.00"),
                "debt": Decimal("0.00"),
                "hybrid": Decimal("0.00"),
                "gold": Decimal("0.00"),
            },
            items=[],
            projections={},
            guidance_notes=guidance
            + ["Investing is paused until your monthly income exceeds expenses and EMIs."],
        )

    effective_goals = list(goals)
    if not effective_goals:
        effective_goals = [
            GoalInput(
                id=None,
                name="Long-Term Wealth Creation (Default)",
                horizon_bucket="long",
                priority="important",
                monthly_capacity_inr=surplus,
            )
        ]
        guidance.append(
            "No custom goals were found yet, so this blueprint models a default long-term wealth goal. "
            "Add your specific goals in Goal Planner to refine this split."
        )

    planned_items: list[PlannedLineItem] = []

    # Gate 2: High-interest debt (>12%) or low emergency fund (<6m) reserves part of surplus first!
    investable_for_goals = surplus
    if readiness.readiness_status == "high_debt_warning":
        debt_paydown = (surplus * Decimal("0.70")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        investable_for_goals = (surplus - debt_paydown).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        guidance.append(
            f"Recommended Split: Direct ₹{debt_paydown:,.0f}/month (70% of surplus) to pay off "
            f"high-interest debt first, and park ₹{investable_for_goals:,.0f}/month in a Liquid Fund."
        )
        rat, risks = CATEGORY_RATIONALE["Liquid Fund"]
        planned_items.append(
            PlannedLineItem(
                goal_id=None,
                goal_name="Liquidity Buffer (While Clearing High-Interest Debt)",
                horizon_bucket="short",
                asset_class="debt",
                sebi_category="Liquid Fund",
                allocation_pct=Decimal("100.00"),
                monthly_amount_inr=investable_for_goals,
                rationale=rat,
                risks=risks,
            )
        )
        return _finalize_plan(
            readiness_status=readiness.readiness_status,
            risk_category=risk_category,
            monthly_investable=investable_for_goals,
            items=planned_items,
            guidance=guidance,
        )

    if readiness.readiness_status == "needs_emergency_fund":
        ef_share = Decimal("0.60")
        ef_monthly = (surplus * ef_share).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        investable_for_goals = (surplus - ef_monthly).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        guidance.append(
            f"Priority Buffer: Allocate ₹{ef_monthly:,.0f}/month (60% of surplus) toward your "
            "6-month Emergency Fund in a Liquid Fund, and start goal SIPs with the remaining "
            f"₹{investable_for_goals:,.0f}/month."
        )
        rat, risks = CATEGORY_RATIONALE["Liquid Fund"]
        planned_items.append(
            PlannedLineItem(
                goal_id=None,
                goal_name="Emergency Fund Build-Up (6 Months Target)",
                horizon_bucket="short",
                asset_class="debt",
                sebi_category="Liquid Fund",
                allocation_pct=(ef_share * Decimal("100")).quantize(TWO_DP),
                monthly_amount_inr=ef_monthly,
                rationale=rat,
                risks=risks,
            )
        )

    # Allocate remaining investable surplus across active goals weighted by priority & capacity
    goal_weights: list[tuple[GoalInput, Decimal]] = []
    for g in effective_goals:
        base_w = g.monthly_capacity_inr if g.monthly_capacity_inr > Decimal("0") else Decimal("1000")
        weighted = base_w * PRIORITY_WEIGHTS.get(g.priority, Decimal("2"))
        goal_weights.append((g, weighted))
    total_weight = sum((w for _, w in goal_weights), Decimal("0"))

    for g, w in goal_weights:
        goal_monthly = (investable_for_goals * (w / total_weight)).quantize(
            TWO_DP, rounding=ROUND_HALF_UP
        )
        if goal_monthly <= Decimal("0"):
            continue
        slots = get_horizon_allocation_blueprint(
            horizon_bucket=g.horizon_bucket,
            risk_category=risk_category,
            tax_slab_pct=tax_slab_pct,
        )
        for asset_class, sebi_cat, slot_pct, rat, risks in slots:
            item_monthly = (goal_monthly * (slot_pct / Decimal("100"))).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            if item_monthly < Decimal("100"):
                continue
            planned_items.append(
                PlannedLineItem(
                    goal_id=g.id,
                    goal_name=g.name,
                    horizon_bucket=g.horizon_bucket,
                    asset_class=asset_class,
                    sebi_category=sebi_cat,
                    allocation_pct=Decimal("0.00"),  # normalized in _finalize_plan
                    monthly_amount_inr=item_monthly,
                    rationale=rat,
                    risks=risks,
                )
            )

    return _finalize_plan(
        readiness_status=readiness.readiness_status,
        risk_category=risk_category,
        monthly_investable=surplus,
        items=planned_items,
        guidance=guidance,
    )


def _finalize_plan(
    *,
    readiness_status: str,
    risk_category: str,
    monthly_investable: Decimal,
    items: list[PlannedLineItem],
    guidance: list[str],
) -> PortfolioPlanDraft:
    total_allocated = sum((i.monthly_amount_inr for i in items), Decimal("0"))
    normalized_items: list[PlannedLineItem] = []
    asset_totals: dict[str, Decimal] = {
        "equity": Decimal("0"),
        "debt": Decimal("0"),
        "hybrid": Decimal("0"),
        "gold": Decimal("0"),
    }

    for item in items:
        pct = (
            ((item.monthly_amount_inr / total_allocated) * Decimal("100")).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            if total_allocated > Decimal("0")
            else Decimal("0.00")
        )
        asset_totals[item.asset_class] = asset_totals.get(item.asset_class, Decimal("0")) + item.monthly_amount_inr
        normalized_items.append(
            PlannedLineItem(
                goal_id=item.goal_id,
                goal_name=item.goal_name,
                horizon_bucket=item.horizon_bucket,
                asset_class=item.asset_class,
                sebi_category=item.sebi_category,
                allocation_pct=pct,
                monthly_amount_inr=item.monthly_amount_inr,
                rationale=item.rationale,
                risks=item.risks,
            )
        )

    asset_pcts: dict[str, Decimal] = {
        k: (
            ((v / total_allocated) * Decimal("100")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            if total_allocated > Decimal("0")
            else Decimal("0.00")
        )
        for k, v in asset_totals.items()
    }

    # Blended illustrative projections for 5Y and 10Y (Conservative / Moderate / Aggressive)
    eq_ratio = asset_pcts["equity"] / Decimal("100")
    hyb_ratio = asset_pcts["hybrid"] / Decimal("100")
    debt_gold_ratio = (asset_pcts["debt"] + asset_pcts["gold"]) / Decimal("100")

    scenarios_rates = {
        "conservative": (
            eq_ratio * Decimal("9.0") + hyb_ratio * Decimal("7.5") + debt_gold_ratio * Decimal("6.0")
        ).quantize(TWO_DP),
        "moderate": (
            eq_ratio * Decimal("11.5") + hyb_ratio * Decimal("9.5") + debt_gold_ratio * Decimal("7.0")
        ).quantize(TWO_DP),
        "aggressive": (
            eq_ratio * Decimal("13.5") + hyb_ratio * Decimal("11.0") + debt_gold_ratio * Decimal("8.0")
        ).quantize(TWO_DP),
    }

    projections: dict[str, dict[str, str]] = {}
    for label, rate in scenarios_rates.items():
        fv_5y = future_value_monthly_sip(
            monthly_sip_inr=total_allocated, annual_return_pct=rate, months=60
        )
        fv_10y = future_value_monthly_sip(
            monthly_sip_inr=total_allocated, annual_return_pct=rate, months=120
        )
        projections[label] = {
            "assumed_cagr_pct": f"{rate:.2f}",
            "total_invested_5y_inr": f"{(total_allocated * Decimal('60')):.2f}",
            "projected_value_5y_inr": f"{fv_5y:.2f}",
            "total_invested_10y_inr": f"{(total_allocated * Decimal('120')):.2f}",
            "projected_value_10y_inr": f"{fv_10y:.2f}",
        }

    return PortfolioPlanDraft(
        readiness_status=readiness_status,
        risk_category_used=risk_category,
        monthly_investable_inr=total_allocated.quantize(TWO_DP, rounding=ROUND_HALF_UP),
        target_asset_allocation=asset_pcts,
        items=normalized_items,
        projections=projections,
        guidance_notes=guidance,
    )
