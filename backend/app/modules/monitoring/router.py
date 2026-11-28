"""Portfolio Monitoring, Optimizer, Deduplicated 6-Part Alerts, and In-App Notifications routes."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select, update

from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession
from app.modules.market_data.amfi import classify_nav_freshness
from app.modules.market_data.models import MFPortfolioHolding, MutualFundScheme
from app.modules.mf_intelligence.analytics import HoldingWeight, compute_portfolio_overlap
from app.modules.monitoring.domain import (
    TrackedHoldingInput,
    evaluate_portfolio_health,
    map_tax_category_to_asset_bucket,
)
from app.modules.monitoring.models import Notification, PortfolioAlert, RiskAnalysisSnapshot
from app.modules.planner.models import PortfolioRecommendation
from app.modules.portfolio.models import Portfolio, PortfolioHolding
from app.modules.profile.models import InvestmentPreference

router = APIRouter(tags=["monitoring"])
ALERT_COOLDOWN_DAYS = 14


def _envelope(data: Any) -> dict[str, Any]:
    return {"data": data, "meta": {"timestamp": datetime.now(UTC).isoformat()}}


class AlertStatusUpdate(BaseModel):
    status: Literal["open", "acknowledged", "snoozed", "resolved"]
    snooze_days: int | None = None


@router.post("/monitoring/{portfolio_id}/run-check", dependencies=[CsrfProtected])
async def run_portfolio_monitoring_check(
    portfolio_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    portfolio = (
        await session.execute(
            select(Portfolio).where(Portfolio.id == portfolio_id, Portfolio.user_id == user.id)
        )
    ).scalar_one_or_none()
    if portfolio is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Portfolio not found.")

    rows = (
        await session.execute(
            select(PortfolioHolding, MutualFundScheme)
            .join(MutualFundScheme, PortfolioHolding.scheme_id == MutualFundScheme.id)
            .where(
                PortfolioHolding.portfolio_id == portfolio.id,
                PortfolioHolding.invested_amount_inr > Decimal("0"),
            )
        )
    ).all()

    tracked: list[TrackedHoldingInput] = []
    scheme_ids: list[tuple[str, UUID]] = []
    for h, s in rows:
        if h.valuation_mode == "manual" and h.manual_current_value_inr is not None:
            curr_val = h.manual_current_value_inr.quantize(Decimal("0.01"))
        elif h.total_units is not None and s.latest_nav is not None:
            curr_val = (h.total_units * s.latest_nav).quantize(Decimal("0.01"))
        else:
            curr_val = h.invested_amount_inr
        tracked.append(
            TrackedHoldingInput(
                scheme_code=s.amfi_scheme_code,
                scheme_name=s.scheme_name,
                plan_type=s.plan_type,
                asset_bucket=map_tax_category_to_asset_bucket(s.tax_category),
                current_value_inr=curr_val,
                freshness=classify_nav_freshness(s.latest_nav_date),
            )
        )
        scheme_ids.append((s.amfi_scheme_code, s.id))

    # Compute pairwise overlaps for holdings that have imported monthly disclosures
    holdings_by_code: dict[str, list[HoldingWeight]] = {}
    for code, sid in scheme_ids:
        latest_m = (
            await session.execute(
                select(func.max(MFPortfolioHolding.disclosure_month)).where(
                    MFPortfolioHolding.scheme_id == sid
                )
            )
        ).scalar_one()
        if latest_m:
            h_rows = (
                await session.execute(
                    select(MFPortfolioHolding).where(
                        MFPortfolioHolding.scheme_id == sid,
                        MFPortfolioHolding.disclosure_month == latest_m,
                    )
                )
            ).scalars().all()
            holdings_by_code[code] = [
                HoldingWeight(h.instrument_isin or h.instrument_name.lower(), h.instrument_name, h.weight_pct)
                for h in h_rows
            ]

    overlap_pairs: list[tuple[str, str, Decimal]] = []
    codes_with_h = list(holdings_by_code.keys())
    for i in range(len(codes_with_h)):
        for j in range(i + 1, len(codes_with_h)):
            ca, cb = codes_with_h[i], codes_with_h[j]
            ov = compute_portfolio_overlap(holdings_by_code[ca], holdings_by_code[cb])
            if ov.overlap_pct is not None:
                overlap_pairs.append((ca, cb, ov.overlap_pct))

    # Active Model Plan target allocation (if generated)
    active_plan = (
        await session.execute(
            select(PortfolioRecommendation)
            .where(
                PortfolioRecommendation.user_id == user.id,
                PortfolioRecommendation.is_active_plan.is_(True),
            )
            .order_by(PortfolioRecommendation.version_number.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    target_alloc = (
        {k: Decimal(v) for k, v in active_plan.target_asset_allocation.items()}
        if active_plan
        else None
    )

    prefs = (
        await session.execute(
            select(InvestmentPreference).where(InvestmentPreference.user_id == user.id)
        )
    ).scalar_one_or_none()
    drift_thresh = prefs.rebalance_drift_threshold_pct if prefs else Decimal("5.00")
    max_funds = prefs.max_mf_count if prefs else 6

    now = datetime.now(UTC)
    evaluation = evaluate_portfolio_health(
        holdings=tracked,
        target_allocation_pct=target_alloc,
        drift_threshold_pct=drift_thresh,
        max_recommended_funds=max_funds,
        overlap_pairs=overlap_pairs,
        now=now,
    )

    snap = RiskAnalysisSnapshot(
        user_id=user.id,
        portfolio_id=portfolio.id,
        as_of_date=date.today(),
        health_score=evaluation.health_score,
        findings_json=evaluation.findings,
        allocation_drift_json=evaluation.allocation_drift,
        rebalance_actions_json=[
            {
                "asset_bucket": a.asset_bucket,
                "actual_pct": f"{a.actual_pct:.2f}",
                "target_pct": f"{a.target_pct:.2f}",
                "drift_pct": f"{a.drift_pct:.2f}",
                "suggested_delta_inr": f"{a.suggested_delta_inr:.2f}",
                "action_label": a.action_label,
            }
            for a in evaluation.rebalance_actions
        ],
    )
    session.add(snap)

    # Deduplicated 6-part alert persistence with 14-day cooldown window (anti-spam!)
    cooldown_cutoff = now - timedelta(days=ALERT_COOLDOWN_DAYS)
    alerts_created = 0
    for cand in evaluation.alerts:
        recent = (
            await session.execute(
                select(PortfolioAlert)
                .where(
                    PortfolioAlert.user_id == user.id,
                    PortfolioAlert.dedupe_key == cand.dedupe_key,
                    PortfolioAlert.created_at >= cooldown_cutoff,
                    PortfolioAlert.status.in_(["open", "acknowledged", "snoozed"]),
                )
                .order_by(PortfolioAlert.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        # Skip duplicate alert inside cooldown window unless severity escalated to critical
        if recent is not None and not (cand.severity == "critical" and recent.severity != "critical"):
            continue

        alert = PortfolioAlert(
            user_id=user.id,
            portfolio_id=portfolio.id,
            alert_type=cand.alert_type,
            severity=cand.severity,
            dedupe_key=cand.dedupe_key,
            title=cand.title,
            what_happened=cand.what_happened,
            occurred_at=cand.occurred_at,
            why_it_matters=cand.why_it_matters,
            potential_impact=cand.potential_impact,
            recommended_investigation=cand.recommended_investigation,
            data_reliability=cand.data_reliability,
            evidence_json=cand.evidence,
            status="open",
        )
        session.add(alert)
        await session.flush()

        # Deliver via InAppChannel (extensible to Email/Telegram later)
        session.add(
            Notification(
                user_id=user.id,
                alert_id=alert.id,
                channel="in_app",
                title=alert.title,
                body=f"{alert.what_happened} {alert.recommended_investigation}",
            )
        )
        alerts_created += 1

    await session.commit()
    return _envelope(
        {
            "health_score": evaluation.health_score,
            "findings": evaluation.findings,
            "allocation_drift": evaluation.allocation_drift,
            "rebalance_actions": snap.rebalance_actions_json,
            "new_alerts_created": alerts_created,
            "disclaimer": (
                "Rebalance previews are analytical simulations only — ArthaLens never executes "
                "buy or sell orders automatically. Review exit loads and STCG/LTCG tax before acting."
            ),
        }
    )


@router.get("/monitoring/{portfolio_id}/health")
async def get_latest_monitoring_health(
    portfolio_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    snap = (
        await session.execute(
            select(RiskAnalysisSnapshot)
            .where(
                RiskAnalysisSnapshot.portfolio_id == portfolio_id,
                RiskAnalysisSnapshot.user_id == user.id,
            )
            .order_by(RiskAnalysisSnapshot.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if snap is None:
        return _envelope(None)
    return _envelope(
        {
            "as_of_date": snap.as_of_date.isoformat(),
            "health_score": snap.health_score,
            "findings": snap.findings_json,
            "allocation_drift": snap.allocation_drift_json,
            "rebalance_actions": snap.rebalance_actions_json,
            "created_at": snap.created_at.isoformat(),
        }
    )


@router.get("/alerts")
async def list_alerts(
    user: CurrentUser,
    session: DbSession,
    status_filter: str | None = Query(default=None, alias="status"),
    severity: str | None = Query(default=None),
) -> dict[str, Any]:
    stmt = select(PortfolioAlert).where(PortfolioAlert.user_id == user.id)
    if status_filter and status_filter != "all":
        stmt = stmt.where(PortfolioAlert.status == status_filter)
    if severity and severity != "all":
        stmt = stmt.where(PortfolioAlert.severity == severity)
    rows = (
        await session.execute(stmt.order_by(PortfolioAlert.created_at.desc()).limit(50))
    ).scalars().all()
    return _envelope(
        [
            {
                "id": str(a.id),
                "alert_type": a.alert_type,
                "severity": a.severity,
                "title": a.title,
                "what_happened": a.what_happened,
                "occurred_at": a.occurred_at.isoformat(),
                "why_it_matters": a.why_it_matters,
                "potential_impact": a.potential_impact,
                "recommended_investigation": a.recommended_investigation,
                "data_reliability": a.data_reliability,
                "status": a.status,
                "snoozed_until": a.snoozed_until.isoformat() if a.snoozed_until else None,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ]
    )


@router.patch("/alerts/{alert_id}", dependencies=[CsrfProtected])
async def update_alert_status(
    alert_id: UUID,
    payload: AlertStatusUpdate,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    alert = (
        await session.execute(
            select(PortfolioAlert).where(
                PortfolioAlert.id == alert_id, PortfolioAlert.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    alert.status = payload.status
    if payload.status == "snoozed":
        alert.snoozed_until = datetime.now(UTC) + timedelta(days=payload.snooze_days or 14)
    await session.commit()
    return _envelope({"id": str(alert.id), "status": alert.status})


@router.get("/notifications")
async def list_notifications(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    rows = (
        await session.execute(
            select(Notification)
            .where(Notification.user_id == user.id)
            .order_by(Notification.created_at.desc())
            .limit(30)
        )
    ).scalars().all()
    unread = sum(1 for n in rows if not n.is_read)
    return _envelope(
        {
            "unread_count": unread,
            "items": [
                {
                    "id": str(n.id),
                    "alert_id": str(n.alert_id) if n.alert_id else None,
                    "title": n.title,
                    "body": n.body,
                    "is_read": n.is_read,
                    "created_at": n.created_at.isoformat(),
                }
                for n in rows
            ],
        }
    )


@router.post("/notifications/mark-all-read", dependencies=[CsrfProtected])
async def mark_all_notifications_read(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    await session.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=datetime.now(UTC))
    )
    await session.commit()
    return _envelope({"marked_read": True})
