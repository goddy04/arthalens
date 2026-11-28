"""Deterministic Portfolio Optimizer, Rebalance Simulator & 6-Part Alert Engine.

Hard FinTech Guardrails:
- Never suggests churning over minor (<5%) allocation drift.
- Never executes trades automatically — outputs human-readable investigation & rebalance previews.
- Every alert strictly carries all 6 required fields (What, When, Why, Impact, Consider, Reliability).
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

TWO_DP = Decimal("0.01")


@dataclass(frozen=True)
class TrackedHoldingInput:
    scheme_code: str
    scheme_name: str
    plan_type: str  # direct | regular
    asset_bucket: str  # equity | debt | hybrid | gold
    current_value_inr: Decimal
    freshness: str  # current | delayed | stale


@dataclass(frozen=True)
class CandidateAlert:
    alert_type: str
    severity: str  # info | warning | critical
    dedupe_key: str
    title: str
    what_happened: str
    occurred_at: datetime
    why_it_matters: str
    potential_impact: str
    recommended_investigation: str
    data_reliability: str
    evidence: dict[str, Any]


@dataclass(frozen=True)
class RebalanceAction:
    asset_bucket: str
    actual_pct: Decimal
    target_pct: Decimal
    drift_pct: Decimal
    suggested_delta_inr: Decimal  # positive = add via future SIP/buy, negative = reduce/pause
    action_label: str


@dataclass(frozen=True)
class PortfolioHealthEvaluation:
    health_score: int
    findings: list[dict[str, Any]]
    allocation_drift: dict[str, dict[str, str]]
    rebalance_actions: list[RebalanceAction]
    alerts: list[CandidateAlert]


def map_tax_category_to_asset_bucket(tax_category: str) -> str:
    if tax_category in ("equity_oriented", "international"):
        return "equity"
    if tax_category == "debt_50aa":
        return "debt"
    if tax_category in ("gold_etf", "gold_fof"):
        return "gold"
    return "hybrid"


def evaluate_portfolio_health(
    *,
    holdings: list[TrackedHoldingInput],
    target_allocation_pct: dict[str, Decimal] | None,
    drift_threshold_pct: Decimal = Decimal("5.00"),
    max_recommended_funds: int = 6,
    overlap_pairs: list[tuple[str, str, Decimal]] | None = None,
    now: datetime | None = None,
) -> PortfolioHealthEvaluation:
    """Deterministically evaluate portfolio health, rebalance deltas, and 6-part alerts."""
    ts = now or datetime.now(UTC)
    score = 100
    findings: list[dict[str, Any]] = []
    alerts: list[CandidateAlert] = []
    rebalance_actions: list[RebalanceAction] = []
    drift_map: dict[str, dict[str, str]] = {}

    total_val = sum((h.current_value_inr for h in holdings), Decimal("0"))
    if not holdings or total_val <= Decimal("0"):
        return PortfolioHealthEvaluation(
            health_score=100,
            findings=[
                {
                    "type": "empty_portfolio",
                    "severity": "info",
                    "message": "No actual holdings recorded yet. Monitoring checks activate automatically once you add investments.",
                }
            ],
            allocation_drift={},
            rebalance_actions=[],
            alerts=[],
        )

    # 1. Regular Plan Fee Drag Detector
    regular_funds = [h for h in holdings if h.plan_type == "regular"]
    for rf in regular_funds:
        score -= 12
        findings.append(
            {
                "type": "regular_plan_drag",
                "severity": "warning",
                "message": f"{rf.scheme_name} is a Regular plan (carries ongoing distributor commissions).",
            }
        )
        alerts.append(
            CandidateAlert(
                alert_type="REGULAR_PLAN_FEE_DRAG",
                severity="warning",
                dedupe_key=f"regular_plan:{rf.scheme_code}",
                title=f"Regular Plan Commission Drag: {rf.scheme_name}",
                what_happened=f"You currently hold ₹{rf.current_value_inr:,.0f} in a Regular plan ({rf.scheme_code}).",
                occurred_at=ts,
                why_it_matters="Regular plans charge 0.5%–1.2% higher annual expense ratios to pay distributor commissions, compounding into significant long-term drag.",
                potential_impact="Over 10–15 years, a 1% annual fee difference can reduce your final corpus by 10–15%.",
                recommended_investigation="Check whether switching future SIPs to the Direct Growth variant makes sense; review exit load and STCG/LTCG tax before switching existing units.",
                data_reliability="Official AMFI Scheme Master classification (High reliability).",
                evidence={"scheme_code": rf.scheme_code, "current_value_inr": f"{rf.current_value_inr:.2f}"},
            )
        )

    # 2. Single-Fund Over-Concentration (> 35% of portfolio when holding >= 2 funds)
    if len(holdings) >= 2:
        for h in holdings:
            weight = ((h.current_value_inr / total_val) * Decimal("100")).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            if weight > Decimal("35.00"):
                score -= 10
                findings.append(
                    {
                        "type": "concentration_risk",
                        "severity": "warning",
                        "message": f"{h.scheme_name} makes up {weight}% of your total portfolio (>35% threshold).",
                    }
                )
                alerts.append(
                    CandidateAlert(
                        alert_type="CONCENTRATION_RISK",
                        severity="warning",
                        dedupe_key=f"concentration:{h.scheme_code}",
                        title=f"High Concentration in {h.scheme_name} ({weight}%)",
                        what_happened=f"A single mutual fund now accounts for {weight}% of your portfolio value.",
                        occurred_at=ts,
                        why_it_matters="Heavy reliance on one scheme amplifies fund-manager or strategy-specific underperformance risk.",
                        potential_impact="If this scheme lags its benchmark for 2–3 years, your entire portfolio return is disproportionately dragged down.",
                        recommended_investigation="Consider directing fresh monthly SIPs into complementary core categories rather than immediately selling (to avoid unnecessary tax).",
                        data_reliability="Computed from your verified ledger and latest AMFI NAVs (High reliability).",
                        evidence={"scheme_code": h.scheme_code, "weight_pct": f"{weight:.2f}"},
                    )
                )

    # 3. Over-Diversification (> max_recommended_funds)
    if len(holdings) > max_recommended_funds:
        score -= 8
        findings.append(
            {
                "type": "over_diversification",
                "severity": "info",
                "message": f"You hold {len(holdings)} schemes (recommended cap: {max_recommended_funds}). Too many funds often mimic an expensive index.",
            }
        )
        alerts.append(
            CandidateAlert(
                alert_type="OVER_DIVERSIFICATION",
                severity="info",
                dedupe_key="over_diversification:portfolio",
                title=f"Portfolio Complexity: {len(holdings)} Mutual Funds Held",
                what_happened=f"Your portfolio currently holds {len(holdings)} schemes, above your preference of {max_recommended_funds}.",
                occurred_at=ts,
                why_it_matters="Holding too many overlapping funds dilutes conviction and makes monitoring harder without lowering risk.",
                potential_impact="Higher tracking effort and potential closet-indexing while paying active expense ratios.",
                recommended_investigation="Review the Compare page for overlapping schemes in the same SEBI category before adding any new funds.",
                data_reliability="Computed directly from your actual holdings ledger (High reliability).",
                evidence={"holdings_count": len(holdings), "preferred_max": max_recommended_funds},
            )
        )

    # 4. Pairwise Stock Overlap Warnings (>= 40%)
    for code_a, code_b, ov_pct in overlap_pairs or []:
        if ov_pct >= Decimal("40.00"):
            score -= 10
            findings.append(
                {
                    "type": "high_overlap",
                    "severity": "warning",
                    "message": f"Schemes {code_a} and {code_b} share {ov_pct}% underlying stock overlap.",
                }
            )
            alerts.append(
                CandidateAlert(
                    alert_type="HIGH_PORTFOLIO_OVERLAP",
                    severity="warning",
                    dedupe_key=f"overlap:{min(code_a, code_b)}:{max(code_a, code_b)}",
                    title=f"High Stock Overlap ({ov_pct}%) Between {code_a} & {code_b}",
                    what_happened=f"Monthly portfolio disclosures show {ov_pct}% identical stock exposure across these two funds.",
                    occurred_at=ts,
                    why_it_matters="Holding two funds with very similar portfolios gives the illusion of diversification while doubling exposure to the same stocks.",
                    potential_impact="Both funds will likely fall together during sector or stock-specific downturns.",
                    recommended_investigation="Inspect shared top holdings in the Mutual Fund Comparison tool and consider consolidating future SIPs into one.",
                    data_reliability="Computed from imported SEBI-mandated AMC monthly disclosures.",
                    evidence={"scheme_a": code_a, "scheme_b": code_b, "overlap_pct": f"{ov_pct:.2f}"},
                )
            )

    # 5. Stale NAV Warning
    stale_funds = [h for h in holdings if h.freshness == "stale"]
    if stale_funds:
        alerts.append(
            CandidateAlert(
                alert_type="STALE_MARKET_DATA",
                severity="info",
                dedupe_key="stale_nav:portfolio",
                title=f"Stale NAVs Detected for {len(stale_funds)} Holding(s)",
                what_happened=f"{len(stale_funds)} tracked scheme(s) have NAVs older than 7 days.",
                occurred_at=ts,
                why_it_matters="Portfolio valuation and XIRR may not reflect recent market movements until AMFI NAVs are refreshed.",
                potential_impact="Temporary inaccuracy in displayed unrealized profit/loss.",
                recommended_investigation="Click 'Sync Official AMFI NAVs' in Mutual Fund Explorer to pull the latest official daily feed.",
                data_reliability="Automatic freshness monitor (High reliability).",
                evidence={"stale_schemes": [s.scheme_code for s in stale_funds]},
            )
        )

    # 6. Asset Allocation Drift & Rebalance Preview (only if drift >= threshold!)
    actual_buckets: dict[str, Decimal] = {
        "equity": Decimal("0"),
        "debt": Decimal("0"),
        "hybrid": Decimal("0"),
        "gold": Decimal("0"),
    }
    for h in holdings:
        actual_buckets[h.asset_bucket] = actual_buckets.get(h.asset_bucket, Decimal("0")) + h.current_value_inr

    if target_allocation_pct:
        for bucket in ("equity", "debt", "hybrid", "gold"):
            actual_val = actual_buckets[bucket]
            actual_pct = ((actual_val / total_val) * Decimal("100")).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            target_pct = target_allocation_pct.get(bucket, Decimal("0.00")).quantize(TWO_DP)
            drift = (actual_pct - target_pct).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            target_val = (total_val * (target_pct / Decimal("100"))).quantize(
                TWO_DP, rounding=ROUND_HALF_UP
            )
            delta_inr = (target_val - actual_val).quantize(TWO_DP, rounding=ROUND_HALF_UP)

            drift_map[bucket] = {
                "actual_pct": f"{actual_pct:.2f}",
                "target_pct": f"{target_pct:.2f}",
                "drift_pct": f"{drift:.2f}",
            }

            if abs(drift) >= drift_threshold_pct:
                score -= 8
                action_label = (
                    "Increase via future SIPs / buy" if delta_inr > 0 else "Trim or redirect new SIPs"
                )
                rebalance_actions.append(
                    RebalanceAction(
                        asset_bucket=bucket,
                        actual_pct=actual_pct,
                        target_pct=target_pct,
                        drift_pct=drift,
                        suggested_delta_inr=delta_inr,
                        action_label=action_label,
                    )
                )
                alerts.append(
                    CandidateAlert(
                        alert_type="ALLOCATION_DRIFT",
                        severity="warning" if abs(drift) < Decimal("15") else "critical",
                        dedupe_key=f"drift:{bucket}",
                        title=f"{bucket.title()} Allocation Drifted by {drift:+.1f}%",
                        what_happened=f"Your actual {bucket} exposure is {actual_pct}% vs your target model allocation of {target_pct}%.",
                        occurred_at=ts,
                        why_it_matters="Unchecked drift alters your portfolio's risk profile—either taking too much crash risk or leaving long-term returns on the table.",
                        potential_impact=f"Approximate rebalance adjustment needed: ₹{abs(delta_inr):,.0f}.",
                        recommended_investigation="Prefer rebalancing by directing new monthly SIPs into underweight asset classes first before selling (to minimize STCG/LTCG tax and exit loads).",
                        data_reliability="Computed from your actual holdings vs active Model Portfolio plan.",
                        evidence={
                            "bucket": bucket,
                            "actual_pct": f"{actual_pct:.2f}",
                            "target_pct": f"{target_pct:.2f}",
                            "delta_inr": f"{delta_inr:.2f}",
                        },
                    )
                )

    return PortfolioHealthEvaluation(
        health_score=max(0, min(100, score)),
        findings=findings,
        allocation_drift=drift_map,
        rebalance_actions=rebalance_actions,
        alerts=alerts,
    )
