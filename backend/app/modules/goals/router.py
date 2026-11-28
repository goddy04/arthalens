"""Financial Goals CRUD and deterministic SIP/horizon simulator routes."""

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession
from app.modules.goals.domain import (
    HORIZON_SCENARIO_RETURNS,
    classify_horizon,
    compute_goal_projection,
    months_between,
)
from app.modules.goals.models import FinancialGoal
from app.modules.goals.schemas import GoalCreateRequest, GoalSimulateRequest, GoalUpdateRequest
from app.modules.planner.goal_tracking import (
    GoalActualInvestments,
    aggregate_goal_transactions,
    compute_goal_corpus_metrics,
)

router = APIRouter(prefix="/goals", tags=["goals"])


def _envelope(data: Any) -> dict[str, Any]:
    return {"data": data, "meta": {"timestamp": datetime.now(UTC).isoformat()}}


def _serialize_goal(
    goal: FinancialGoal,
    actual: GoalActualInvestments | None = None,
) -> dict[str, Any]:
    proj = compute_goal_projection(
        target_amount_today_inr=goal.target_amount_today_inr,
        inflation_rate_pct=goal.inflation_rate_pct,
        current_saved_inr=goal.current_saved_inr,
        monthly_contribution_capacity_inr=goal.monthly_contribution_capacity_inr,
        target_date=goal.target_date,
        horizon_override=goal.horizon_bucket if goal.horizon_overridden else None,
    )
    default_return = HORIZON_SCENARIO_RETURNS[proj.horizon_bucket]["moderate"]
    corpus_metrics = compute_goal_corpus_metrics(
        goal_id=goal.id,
        goal_name=goal.name,
        horizon_bucket=proj.horizon_bucket,
        target_date=goal.target_date,
        target_amount_today_inr=goal.target_amount_today_inr,
        inflation_rate_pct=goal.inflation_rate_pct,
        current_saved_inr=goal.current_saved_inr,
        default_return_pct=default_return,
        expected_return_override_pct=goal.expected_return_pct,
        actual=actual,
    )
    return {
        "id": str(goal.id),
        "name": goal.name,
        "goal_category": goal.goal_category,
        "target_amount_today_inr": f"{goal.target_amount_today_inr:.2f}",
        "inflation_rate_pct": f"{goal.inflation_rate_pct:.2f}",
        "target_date": goal.target_date.isoformat(),
        "horizon_bucket": proj.horizon_bucket,
        "horizon_overridden": goal.horizon_overridden,
        "horizon_guidance": proj.horizon_guidance,
        "months_remaining": proj.months_remaining,
        "current_saved_inr": f"{goal.current_saved_inr:.2f}",
        "monthly_contribution_capacity_inr": f"{goal.monthly_contribution_capacity_inr:.2f}",
        "expected_return_pct": (
            f"{goal.expected_return_pct:.2f}" if goal.expected_return_pct is not None else None
        ),
        # 5 Independent Corpus-Based Metrics + Goal Progress
        "current_corpus_inr": corpus_metrics["current_corpus_inr"],
        "total_invested_inr": corpus_metrics["total_invested_inr"],
        "valuation_status": corpus_metrics["valuation_status"],
        "valuation_warning": corpus_metrics["valuation_warning"],
        "monthly_contribution_inr": corpus_metrics["monthly_contribution_inr"],
        "active_sips_count": corpus_metrics["active_sips_count"],
        "assumed_return_pct": corpus_metrics["assumed_return_pct"],
        "expected_return_source": corpus_metrics["expected_return_source"],
        "required_monthly_sip_inr": corpus_metrics["required_monthly_sip_inr"],
        "monthly_gap_inr": corpus_metrics["monthly_gap_inr"],
        "monthly_gap_status": corpus_metrics["monthly_gap_status"],
        "projected_corpus_inr": corpus_metrics["projected_corpus_inr"],
        "projected_vs_target_delta_inr": corpus_metrics["projected_vs_target_delta_inr"],
        "goal_progress_pct": corpus_metrics["goal_progress_pct"],
        "is_goal_achieved": corpus_metrics["is_goal_achieved"],
        "progress_status": corpus_metrics["status"],
        "action_plan": corpus_metrics["action_plan"],
        # Legacy aliases kept for backwards compatibility
        "paying_right_now_inr": corpus_metrics["monthly_contribution_inr"],
        "actual_current_value_inr": corpus_metrics["linked_investments_market_value_inr"],
        "linked_investments_count": len(actual.entries) if actual is not None else 0,
        "priority": goal.priority,
        "status": goal.status,
        "inflation_adjusted_target_inr": f"{proj.inflation_adjusted_target_inr:.2f}",
        "scenarios": [
            {
                "label": s.label,
                "assumed_annual_return_pct": f"{s.assumed_annual_return_pct:.2f}",
                "required_monthly_sip_inr": f"{s.required_monthly_sip_inr:.2f}",
                "projected_corpus_at_capacity_inr": f"{s.projected_corpus_at_capacity_inr:.2f}",
                "funding_gap_inr": f"{s.funding_gap_inr:.2f}",
            }
            for s in proj.scenarios
        ],
        "disclaimer": proj.disclaimer,
    }


@router.get("")
async def list_goals(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    res = await session.execute(
        select(FinancialGoal)
        .where(FinancialGoal.user_id == user.id)
        .order_by(FinancialGoal.target_date.asc())
    )
    actual_by_goal = await aggregate_goal_transactions(session, user_id=user.id)
    return _envelope([_serialize_goal(g, actual_by_goal.get(g.id)) for g in res.scalars().all()])


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected])
async def create_goal(
    payload: GoalCreateRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    auto_horizon = classify_horizon(months_between(date.today(), payload.target_date))
    horizon = payload.horizon_override or auto_horizon
    goal = FinancialGoal(
        user_id=user.id,
        name=payload.name.strip(),
        goal_category=payload.goal_category,
        target_amount_today_inr=payload.target_amount_today_inr,
        inflation_rate_pct=payload.inflation_rate_pct,
        target_date=payload.target_date,
        horizon_bucket=horizon,
        horizon_overridden=payload.horizon_override is not None,
        current_saved_inr=payload.current_saved_inr,
        monthly_contribution_capacity_inr=payload.monthly_contribution_capacity_inr,
        priority=payload.priority,
        risk_override=payload.risk_override,
        expected_return_pct=payload.expected_return_pct,
    )
    session.add(goal)
    await session.commit()
    await session.refresh(goal)
    return _envelope(_serialize_goal(goal))


@router.get("/{goal_id}")
async def get_goal(goal_id: UUID, user: CurrentUser, session: DbSession) -> dict[str, Any]:
    res = await session.execute(
        select(FinancialGoal).where(FinancialGoal.id == goal_id, FinancialGoal.user_id == user.id)
    )
    goal = res.scalar_one_or_none()
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")
    actual_by_goal = await aggregate_goal_transactions(session, user_id=user.id)
    return _envelope(_serialize_goal(goal, actual_by_goal.get(goal.id)))


@router.patch("/{goal_id}", dependencies=[CsrfProtected])
async def update_goal(
    goal_id: UUID,
    payload: GoalUpdateRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    res = await session.execute(
        select(FinancialGoal).where(FinancialGoal.id == goal_id, FinancialGoal.user_id == user.id)
    )
    goal = res.scalar_one_or_none()
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")

    updates = payload.model_dump(exclude_unset=True)
    horizon_override = updates.pop("horizon_override", None)
    clear_expected_return = updates.pop("clear_expected_return", False)
    for field_name, value in updates.items():
        setattr(goal, field_name, value.strip() if isinstance(value, str) and field_name == "name" else value)

    if clear_expected_return:
        goal.expected_return_pct = None

    if horizon_override is not None:
        goal.horizon_bucket = horizon_override
        goal.horizon_overridden = True
    elif "target_date" in updates and not goal.horizon_overridden:
        goal.horizon_bucket = classify_horizon(months_between(date.today(), goal.target_date))

    await session.commit()
    await session.refresh(goal)
    actual_by_goal = await aggregate_goal_transactions(session, user_id=user.id)
    return _envelope(_serialize_goal(goal, actual_by_goal.get(goal.id)))


@router.delete("/{goal_id}", dependencies=[CsrfProtected])
async def delete_goal(goal_id: UUID, user: CurrentUser, session: DbSession) -> dict[str, Any]:
    res = await session.execute(
        select(FinancialGoal).where(FinancialGoal.id == goal_id, FinancialGoal.user_id == user.id)
    )
    goal = res.scalar_one_or_none()
    if goal is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found.")
    await session.delete(goal)
    await session.commit()
    return _envelope({"deleted": True})


@router.post("/simulate", dependencies=[CsrfProtected])
async def simulate_goal(payload: GoalSimulateRequest, _user: CurrentUser) -> dict[str, Any]:
    proj = compute_goal_projection(
        target_amount_today_inr=payload.target_amount_today_inr,
        inflation_rate_pct=payload.inflation_rate_pct,
        current_saved_inr=payload.current_saved_inr,
        monthly_contribution_capacity_inr=payload.monthly_contribution_capacity_inr,
        target_date=payload.target_date,
        horizon_override=payload.horizon_override,
    )
    return _envelope(
        {
            "months_remaining": proj.months_remaining,
            "horizon_bucket": proj.horizon_bucket,
            "horizon_guidance": proj.horizon_guidance,
            "inflation_adjusted_target_inr": f"{proj.inflation_adjusted_target_inr:.2f}",
            "scenarios": [
                {
                    "label": s.label,
                    "assumed_annual_return_pct": f"{s.assumed_annual_return_pct:.2f}",
                    "required_monthly_sip_inr": f"{s.required_monthly_sip_inr:.2f}",
                    "projected_corpus_at_capacity_inr": f"{s.projected_corpus_at_capacity_inr:.2f}",
                    "funding_gap_inr": f"{s.funding_gap_inr:.2f}",
                }
                for s in proj.scenarios
            ],
            "disclaimer": proj.disclaimer,
        }
    )
