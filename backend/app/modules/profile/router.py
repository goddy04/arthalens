"""Profile, cashflow, liabilities, risk assessment, and investment preferences routes."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select, update

from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession, write_audit_log
from app.modules.profile.domain import (
    HIGH_INTEREST_DEBT_THRESHOLD_PCT,
    RISK_QUESTIONNAIRE,
    evaluate_financial_readiness,
    score_risk_assessment,
)
from app.modules.profile.models import (
    IncomeExpenseItem,
    InvestmentPreference,
    Liability,
    RiskAssessment,
    UserProfile,
)
from app.modules.profile.schemas import (
    CashflowItemCreate,
    CashflowItemPublic,
    LiabilityCreate,
    LiabilityPublic,
    PreferencesUpdateRequest,
    ProfileUpdateRequest,
    RiskAssessmentSubmit,
)

router = APIRouter(prefix="/profile", tags=["profile"])


def _envelope(data: Any) -> dict[str, Any]:
    return {"data": data, "meta": {"timestamp": datetime.now(UTC).isoformat()}}


def _str_dec(val: Decimal | None) -> str | None:
    return f"{val:.2f}" if val is not None else None


async def _get_or_create_profile(session: DbSession, user_id: UUID) -> UserProfile:
    res = await session.execute(select(UserProfile).where(UserProfile.user_id == user_id))
    profile = res.scalar_one_or_none()
    if profile is None:
        profile = UserProfile(user_id=user_id)
        session.add(profile)
        await session.flush()
    return profile


@router.get("")
async def get_profile(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    profile = await _get_or_create_profile(session, user.id)

    liab_res = await session.execute(select(Liability).where(Liability.user_id == user.id))
    liabilities = list(liab_res.scalars().all())
    total_emi = sum((item.monthly_emi_inr for item in liabilities), Decimal("0"))
    high_debt = sum(
        (
            item.outstanding_principal_inr
            for item in liabilities
            if item.interest_rate_pct > HIGH_INTEREST_DEBT_THRESHOLD_PCT
        ),
        Decimal("0"),
    )

    readiness = evaluate_financial_readiness(
        monthly_income_inr=profile.monthly_income_inr,
        monthly_expenses_inr=profile.monthly_expenses_inr,
        emergency_fund_inr=profile.emergency_fund_inr,
        total_monthly_emi_inr=total_emi,
        high_interest_debt_principal_inr=high_debt,
    )

    risk_res = await session.execute(
        select(RiskAssessment)
        .where(RiskAssessment.user_id == user.id, RiskAssessment.is_current.is_(True))
        .order_by(RiskAssessment.assessed_at.desc())
        .limit(1)
    )
    current_risk = risk_res.scalar_one_or_none()

    await session.commit()
    return _envelope(
        {
            "profile": {
                "date_of_birth": profile.date_of_birth.isoformat() if profile.date_of_birth else None,
                "dependants_count": profile.dependants_count,
                "monthly_income_inr": _str_dec(profile.monthly_income_inr),
                "monthly_expenses_inr": _str_dec(profile.monthly_expenses_inr),
                "current_savings_inr": _str_dec(profile.current_savings_inr),
                "emergency_fund_inr": _str_dec(profile.emergency_fund_inr),
                "expected_income_growth_pct": _str_dec(profile.expected_income_growth_pct),
                "tax_slab_pct": _str_dec(profile.tax_slab_pct),
                "investment_experience": profile.investment_experience,
                "privacy_ai_mode": profile.privacy_ai_mode,
            },
            "readiness": {
                "monthly_surplus_inr": _str_dec(readiness.monthly_surplus_inr),
                "total_monthly_emi_inr": _str_dec(readiness.total_monthly_emi_inr),
                "savings_rate_pct": _str_dec(readiness.savings_rate_pct),
                "emergency_fund_months": _str_dec(readiness.emergency_fund_months),
                "debt_to_income_pct": _str_dec(readiness.debt_to_income_pct),
                "has_high_interest_debt": readiness.has_high_interest_debt,
                "readiness_status": readiness.readiness_status,
                "guidance": readiness.guidance,
            },
            "risk_assessment": (
                {
                    "id": str(current_risk.id),
                    "capacity_score": current_risk.capacity_score,
                    "attitude_score": current_risk.attitude_score,
                    "final_risk_score": current_risk.final_risk_score,
                    "risk_category": current_risk.risk_category,
                    "assessed_at": current_risk.assessed_at.isoformat(),
                }
                if current_risk
                else None
            ),
        }
    )


@router.put("", dependencies=[CsrfProtected])
async def update_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    profile = await _get_or_create_profile(session, user.id)
    for field_name, value in payload.model_dump().items():
        setattr(profile, field_name, value)

    await write_audit_log(
        session,
        action="PROFILE_UPDATED",
        entity_type="user_profile",
        entity_id=str(profile.id),
        user_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    await session.commit()
    return await get_profile(user=user, session=session)


@router.get("/cashflow")
async def list_cashflow(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    res = await session.execute(
        select(IncomeExpenseItem)
        .where(IncomeExpenseItem.user_id == user.id)
        .order_by(IncomeExpenseItem.created_at.desc())
    )
    items = [CashflowItemPublic.model_validate(r).model_dump(mode="json") for r in res.scalars().all()]
    return _envelope(items)


@router.post("/cashflow", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected])
async def create_cashflow(
    payload: CashflowItemCreate,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    item = IncomeExpenseItem(user_id=user.id, **payload.model_dump())
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return _envelope(CashflowItemPublic.model_validate(item).model_dump(mode="json"))


@router.delete("/cashflow/{item_id}", dependencies=[CsrfProtected])
async def delete_cashflow(item_id: UUID, user: CurrentUser, session: DbSession) -> dict[str, Any]:
    res = await session.execute(
        select(IncomeExpenseItem).where(
            IncomeExpenseItem.id == item_id, IncomeExpenseItem.user_id == user.id
        )
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    await session.delete(item)
    await session.commit()
    return _envelope({"deleted": True})


@router.get("/liabilities")
async def list_liabilities(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    res = await session.execute(
        select(Liability).where(Liability.user_id == user.id).order_by(Liability.created_at.desc())
    )
    items = [LiabilityPublic.model_validate(r).model_dump(mode="json") for r in res.scalars().all()]
    return _envelope(items)


@router.post("/liabilities", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected])
async def create_liability(
    payload: LiabilityCreate,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    item = Liability(user_id=user.id, **payload.model_dump())
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return _envelope(LiabilityPublic.model_validate(item).model_dump(mode="json"))


@router.delete("/liabilities/{liability_id}", dependencies=[CsrfProtected])
async def delete_liability(
    liability_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    res = await session.execute(
        select(Liability).where(Liability.id == liability_id, Liability.user_id == user.id)
    )
    item = res.scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Liability not found.")
    await session.delete(item)
    await session.commit()
    return _envelope({"deleted": True})


@router.get("/risk-questionnaire")
async def get_risk_questionnaire(_user: CurrentUser) -> dict[str, Any]:
    return _envelope(
        [
            {
                "id": q.id,
                "dimension": q.dimension,
                "prompt": q.prompt,
                "options": q.options,
            }
            for q in RISK_QUESTIONNAIRE
        ]
    )


@router.post(
    "/risk-assessment",
    status_code=status.HTTP_201_CREATED,
    dependencies=[CsrfProtected],
)
async def submit_risk_assessment(
    payload: RiskAssessmentSubmit,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    try:
        scored = score_risk_assessment(payload.answers)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "INVALID_RISK_ANSWERS", "message": str(exc)},
        ) from exc

    await session.execute(
        update(RiskAssessment)
        .where(RiskAssessment.user_id == user.id, RiskAssessment.is_current.is_(True))
        .values(is_current=False)
    )
    record = RiskAssessment(
        user_id=user.id,
        answers_json=payload.answers,
        capacity_score=scored.capacity_score,
        attitude_score=scored.attitude_score,
        final_risk_score=scored.final_risk_score,
        risk_category=scored.risk_category,
        is_current=True,
    )
    session.add(record)
    await session.commit()
    await session.refresh(record)
    return _envelope(
        {
            "id": str(record.id),
            "capacity_score": record.capacity_score,
            "attitude_score": record.attitude_score,
            "final_risk_score": record.final_risk_score,
            "risk_category": record.risk_category,
            "explanation": scored.explanation,
            "assessed_at": record.assessed_at.isoformat(),
        }
    )


@router.get("/preferences")
async def get_preferences(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    res = await session.execute(
        select(InvestmentPreference).where(InvestmentPreference.user_id == user.id)
    )
    prefs = res.scalar_one_or_none()
    if prefs is None:
        prefs = InvestmentPreference(user_id=user.id)
        session.add(prefs)
        await session.commit()
        await session.refresh(prefs)
    return _envelope(
        {
            "direct_plans_only": prefs.direct_plans_only,
            "prefer_index_funds": prefs.prefer_index_funds,
            "max_mf_count": prefs.max_mf_count,
            "excluded_sectors": prefs.excluded_sectors,
            "rebalance_drift_threshold_pct": _str_dec(prefs.rebalance_drift_threshold_pct),
        }
    )


@router.put("/preferences", dependencies=[CsrfProtected])
async def update_preferences(
    payload: PreferencesUpdateRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    res = await session.execute(
        select(InvestmentPreference).where(InvestmentPreference.user_id == user.id)
    )
    prefs = res.scalar_one_or_none()
    if prefs is None:
        prefs = InvestmentPreference(user_id=user.id)
        session.add(prefs)
    for field_name, value in payload.model_dump().items():
        setattr(prefs, field_name, value)
    await session.commit()
    return await get_preferences(user=user, session=session)
