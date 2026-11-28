"""AI Wealth Manager, Consented Memory, Compliant Web Research, and Financial Reports routes."""

import csv
import io
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal
from urllib.parse import urlparse
from uuid import UUID

import httpx
from fastapi import APIRouter, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.config import get_settings
from app.modules.ai_manager.knowledge import match_financial_knowledge
from app.modules.ai_manager.models import (
    AIConversation,
    AIMessage,
    AIResearchReport,
    AIUserMemory,
    ResearchReportSource,
)
from app.modules.ai_manager.privacy import (
    apply_privacy_mode_to_context,
    is_safe_public_url,
    scrub_pii_text,
)
from app.modules.ai_manager.providers import generate_grounded_reply
from app.modules.ai_manager.tools import gather_verified_user_context
from app.modules.auth.dependencies import CsrfProtected, CurrentUser, DbSession
from app.modules.market_data.models import MFMetricsCache, MutualFundScheme
from app.modules.portfolio.models import Portfolio, PortfolioHolding, TaxLot
from app.modules.profile.models import UserProfile
from app.modules.stock_intelligence.models import CorporateAnnouncement, Stock

router = APIRouter(tags=["ai-and-reports"])


def _envelope(data: Any) -> dict[str, Any]:
    return {"data": data, "meta": {"timestamp": datetime.now(UTC).isoformat()}}


class ConversationCreate(BaseModel):
    title: str = Field(default="Wealth Assistant Chat", min_length=1, max_length=160)


class MessageSend(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class MemoryCreate(BaseModel):
    memory_key: str = Field(min_length=2, max_length=80)
    memory_value: str = Field(min_length=2, max_length=400)


class ResearchGenerateRequest(BaseModel):
    entity_type: Literal["mutual_fund", "stock", "topic"] = "topic"
    entity_ref: str | None = Field(default=None, max_length=64)
    query_topic: str = Field(min_length=3, max_length=240)


@router.get("/ai/providers/status")
async def ai_providers_status(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    settings = get_settings()
    profile = (
        await session.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one_or_none()
    privacy_mode = profile.privacy_ai_mode if profile else "anonymized_cloud"

    return _envelope(
        {
            "configured_mode": settings.ai_provider,
            "user_privacy_mode": privacy_mode,
            "providers": {
                "ollama_local": {"configured": True, "model": settings.ollama_model, "privacy": "100% local/private"},
                "gemini_free": {
                    "configured": bool(settings.gemini_api_key.get_secret_value()),
                    "model": settings.gemini_model,
                    "privacy": "PII scrubbed (Google Free Tier may retain prompts)",
                },
                "groq_free": {
                    "configured": bool(settings.groq_api_key.get_secret_value()),
                    "model": settings.groq_model,
                    "privacy": "PII scrubbed",
                },
                "deterministic_offline": {"configured": True, "privacy": "100% local/offline"},
            },
        }
    )


@router.get("/ai/conversations")
async def list_conversations(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    rows = (
        await session.execute(
            select(AIConversation)
            .where(AIConversation.user_id == user.id)
            .order_by(AIConversation.updated_at.desc())
            .limit(20)
        )
    ).scalars().all()
    return _envelope(
        [{"id": str(c.id), "title": c.title, "updated_at": c.updated_at.isoformat()} for c in rows]
    )


@router.post("/ai/conversations", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected])
async def create_conversation(
    payload: ConversationCreate,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    conv = AIConversation(user_id=user.id, title=payload.title.strip())
    session.add(conv)
    await session.commit()
    await session.refresh(conv)
    return _envelope({"id": str(conv.id), "title": conv.title})


@router.get("/ai/conversations/{conv_id}/messages")
async def list_messages(conv_id: UUID, user: CurrentUser, session: DbSession) -> dict[str, Any]:
    conv = (
        await session.execute(
            select(AIConversation).where(
                AIConversation.id == conv_id, AIConversation.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    msgs = (
        await session.execute(
            select(AIMessage)
            .where(AIMessage.conversation_id == conv.id)
            .order_by(AIMessage.created_at.asc())
        )
    ).scalars().all()
    return _envelope(
        [
            {
                "id": str(m.id),
                "role": m.role,
                "content": m.content,
                "verified_tool_data": m.verified_tool_data,
                "citations": m.citations,
                "provider_used": m.provider_used,
                "privacy_mode_applied": m.privacy_mode_applied,
                "created_at": m.created_at.isoformat(),
            }
            for m in msgs
        ]
    )


@router.post(
    "/ai/conversations/{conv_id}/messages",
    status_code=status.HTTP_201_CREATED,
    dependencies=[CsrfProtected],
)
async def send_message(
    conv_id: UUID,
    payload: MessageSend,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    conv = (
        await session.execute(
            select(AIConversation).where(
                AIConversation.id == conv_id, AIConversation.user_id == user.id
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    profile = (
        await session.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one_or_none()
    privacy_mode = profile.privacy_ai_mode if profile else "anonymized_cloud"

    # Persist user message
    user_msg = AIMessage(conversation_id=conv.id, role="user", content=payload.content.strip())
    session.add(user_msg)
    await session.flush()

    # 1. Gather verified deterministic backend context & run calculators
    verified_ctx, citations = await gather_verified_user_context(
        session, user_id=user.id, question=payload.content
    )

    # Include user-consented preference memories
    mems = (
        await session.execute(
            select(AIUserMemory).where(
                AIUserMemory.user_id == user.id, AIUserMemory.is_active.is_(True)
            )
        )
    ).scalars().all()
    if mems:
        verified_ctx["consented_preferences"] = {m.memory_key: m.memory_value for m in mems}

    # 2. Apply mandatory PII Scrubber & Privacy Mode before routing to any provider
    scrubbed_q = scrub_pii_text(
        payload.content, user_name=user.full_name, user_email=user.email
    )
    outbound_ctx = apply_privacy_mode_to_context(verified_ctx, privacy_mode=privacy_mode)

    # 3. Generate grounded reply (Ollama -> Gemini -> Groq -> Deterministic Offline Fallback)
    reply = await generate_grounded_reply(
        scrubbed_question=scrubbed_q,
        verified_context=outbound_ctx,
        privacy_mode=privacy_mode,
    )

    assistant_msg = AIMessage(
        conversation_id=conv.id,
        role="assistant",
        content=reply.content,
        verified_tool_data=verified_ctx,
        citations=citations,
        provider_used=reply.provider_used,
        privacy_mode_applied=privacy_mode,
    )
    session.add(assistant_msg)
    conv.updated_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(assistant_msg)

    return _envelope(
        {
            "id": str(assistant_msg.id),
            "role": "assistant",
            "content": assistant_msg.content,
            "verified_tool_data": assistant_msg.verified_tool_data,
            "citations": assistant_msg.citations,
            "provider_used": assistant_msg.provider_used,
            "privacy_mode_applied": assistant_msg.privacy_mode_applied,
            "created_at": assistant_msg.created_at.isoformat(),
        }
    )


@router.get("/ai/memories")
async def list_memories(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    rows = (
        await session.execute(
            select(AIUserMemory).where(
                AIUserMemory.user_id == user.id, AIUserMemory.is_active.is_(True)
            )
        )
    ).scalars().all()
    return _envelope(
        [
            {
                "id": str(m.id),
                "memory_key": m.memory_key,
                "memory_value": m.memory_value,
                "consent_given_at": m.consent_given_at.isoformat(),
            }
            for m in rows
        ]
    )


@router.post("/ai/memories", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected])
async def create_memory(
    payload: MemoryCreate,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    mem = AIUserMemory(
        user_id=user.id,
        memory_key=payload.memory_key.strip(),
        memory_value=payload.memory_value.strip(),
    )
    session.add(mem)
    await session.commit()
    await session.refresh(mem)
    return _envelope({"id": str(mem.id), "memory_key": mem.memory_key, "memory_value": mem.memory_value})


@router.delete("/ai/memories/{mem_id}", dependencies=[CsrfProtected])
async def delete_memory(mem_id: UUID, user: CurrentUser, session: DbSession) -> dict[str, Any]:
    mem = (
        await session.execute(
            select(AIUserMemory).where(AIUserMemory.id == mem_id, AIUserMemory.user_id == user.id)
        )
    ).scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")
    await session.delete(mem)
    await session.commit()
    return _envelope({"deleted": True})


# ---------- Compliant Web Research Engine ----------
@router.post("/research/generate", status_code=status.HTTP_201_CREATED, dependencies=[CsrfProtected])
async def generate_research_report(
    payload: ResearchGenerateRequest,
    user: CurrentUser,
    session: DbSession,
) -> dict[str, Any]:
    verified_facts: list[dict[str, str]] = []
    opinions: list[dict[str, str]] = []
    conflicts: list[str] = []
    sources_to_save: list[dict[str, str]] = []

    # 1. Ground first in our own verified PostgreSQL official data (AMFI / NSE / Stocks)
    if payload.entity_type == "mutual_fund" and payload.entity_ref:
        ref = payload.entity_ref.strip()
        scheme = (
            await session.execute(
                select(MutualFundScheme).where(
                    (MutualFundScheme.amfi_scheme_code == ref)
                    | (
                        MutualFundScheme.scheme_name.ilike(f"%{ref}%")
                        & (MutualFundScheme.plan_type == "direct")
                        & (MutualFundScheme.option_type == "growth")
                    )
                ).limit(1)
            )
        ).scalar_one_or_none()
        if scheme:
            metrics = (
                await session.execute(
                    select(MFMetricsCache).where(MFMetricsCache.scheme_id == scheme.id)
                )
            ).scalar_one_or_none()
            perf_txt = ""
            if metrics:
                bits = [
                    f"{lbl} {val:.2f}%"
                    for lbl, val in (
                        ("1Y CAGR", metrics.cagr_1y),
                        ("3Y CAGR", metrics.cagr_3y),
                        ("5Y CAGR", metrics.cagr_5y),
                        ("5Y Max Drawdown", metrics.max_drawdown_5y),
                    )
                    if val is not None
                ]
                if bits:
                    perf_txt = f" Historical metrics: {', '.join(bits)}."
            verified_facts.append(
                {
                    "fact": (
                        f"{scheme.scheme_name} ({scheme.plan_type.title()} {scheme.option_type}, "
                        f"Category: {scheme.sebi_sub_category or 'Mutual Fund'}, Tax: {scheme.tax_category}) "
                        f"— latest official AMFI NAV is ₹{scheme.latest_nav} as of {scheme.latest_nav_date}.{perf_txt}"
                    ),
                    "source": "AMFI India Official Daily NAV",
                    "url": "https://portal.amfiindia.com/spages/NAVAll.txt",
                }
            )
            sources_to_save.append(
                {
                    "source_url": "https://portal.amfiindia.com/spages/NAVAll.txt",
                    "source_domain": "portal.amfiindia.com",
                    "source_tier": "official_filing",
                    "excerpt_summary": f"Official AMFI NAV record for scheme {scheme.amfi_scheme_code}.",
                }
            )

    # Ground topic & fund queries in verified Indian regulatory / SEBI / Income Tax knowledge
    kb_matches = match_financial_knowledge(f"{payload.query_topic} {payload.entity_ref or ''}", limit=2)
    for topic_item in kb_matches:
        for pt in topic_item.key_points[:3]:
            verified_facts.append(
                {
                    "fact": pt.replace("**", ""),
                    "source": topic_item.source_name,
                    "url": topic_item.source_url,
                }
            )
        sources_to_save.append(
            {
                "source_url": topic_item.source_url,
                "source_domain": urlparse(topic_item.source_url).hostname or "sebi.gov.in",
                "source_tier": "official_filing",
                "excerpt_summary": topic_item.title,
            }
        )

    if payload.entity_type == "stock" and payload.entity_ref:
        sym = payload.entity_ref.strip().upper()
        st = (await session.execute(select(Stock).where(Stock.nse_symbol == sym))).scalar_one_or_none()
        if st and st.latest_price:
            verified_facts.append(
                {
                    "fact": f"{st.company_name} (NSE: {st.nse_symbol}) last cached EOD price is ₹{st.latest_price} ({st.latest_price_date}).",
                    "source": "Cached EOD Quote",
                    "url": "https://www.nseindia.com",
                }
            )
        anns = (
            await session.execute(
                select(CorporateAnnouncement)
                .where(CorporateAnnouncement.nse_symbol == sym)
                .order_by(CorporateAnnouncement.published_at.desc())
                .limit(5)
            )
        ).scalars().all()
        for a in anns:
            verified_facts.append(
                {
                    "fact": f"NSE Filing ({a.published_at.date().isoformat()}): {a.headline}",
                    "source": "NSE Official Corporate Announcements RSS",
                    "url": a.attachment_url or "https://www.nseindia.com",
                }
            )
            if a.attachment_url and is_safe_public_url(a.attachment_url):
                sources_to_save.append(
                    {
                        "source_url": a.attachment_url,
                        "source_domain": urlparse(a.attachment_url).hostname or "nseindia.com",
                        "source_tier": "official_filing",
                        "excerpt_summary": a.headline[:240],
                    }
                )

    # 2. Optional Free Tavily Search (strictly SSRF-checked, separated into Facts vs Opinions)
    settings = get_settings()
    tavily_key = settings.tavily_api_key.get_secret_value()
    if tavily_key:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                t_resp = await client.post(
                    "https://api.tavily.com/search",
                    json={
                        "api_key": tavily_key,
                        "query": f"{payload.query_topic} India SEBI AMFI NSE",
                        "max_results": 4,
                    },
                )
                t_resp.raise_for_status()
                for item in t_resp.json().get("results", []):
                    url = str(item.get("url", ""))
                    if not is_safe_public_url(url):
                        continue
                    domain = urlparse(url).hostname or "unknown"
                    snippet = str(item.get("content", ""))[:260]
                    is_official = any(
                        d in domain for d in ("sebi.gov.in", "amfiindia.com", "nseindia.com", "rbi.org.in")
                    )
                    if is_official:
                        verified_facts.append({"fact": snippet, "source": domain, "url": url})
                    else:
                        opinions.append({"opinion": snippet, "source": domain, "url": url})
                    sources_to_save.append(
                        {
                            "source_url": url,
                            "source_domain": domain,
                            "source_tier": "official_filing" if is_official else "reputable_news",
                            "excerpt_summary": snippet,
                        }
                    )
        except Exception:
            conflicts.append("External web search provider was unreachable; report grounded in local official data only.")
    else:
        conflicts.append(
            "Optional Tavily Free API key is not configured in backend/.env; report uses locally synced official AMFI/NSE records."
        )

    interpretation = (
        f"Research synthesis for **{payload.query_topic}**: Found **{len(verified_facts)}** verified "
        f"official fact(s) and **{len(opinions)}** third-party commentary item(s). "
        "Always distinguish verified regulatory/exchange filings from media opinions before making investment decisions."
    )

    report = AIResearchReport(
        user_id=user.id,
        entity_type=payload.entity_type,
        entity_ref=payload.entity_ref,
        query_topic=payload.query_topic.strip(),
        verified_facts=verified_facts,
        third_party_opinions=opinions,
        conflicting_or_stale_findings=conflicts,
        ai_interpretation_md=interpretation,
        confidence_level="high" if verified_facts else "low",
        provider_used="deterministic_research",
    )
    session.add(report)
    await session.flush()

    for src in sources_to_save:
        session.add(ResearchReportSource(report_id=report.id, **src))
    await session.commit()
    await session.refresh(report)

    return _envelope(
        {
            "id": str(report.id),
            "query_topic": report.query_topic,
            "verified_facts": report.verified_facts,
            "third_party_opinions": report.third_party_opinions,
            "conflicting_or_stale_findings": report.conflicting_or_stale_findings,
            "ai_interpretation_md": report.ai_interpretation_md,
            "confidence_level": report.confidence_level,
            "generated_at": report.generated_at.isoformat(),
        }
    )


@router.get("/research/reports")
async def list_research_reports(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    rows = (
        await session.execute(
            select(AIResearchReport)
            .where(AIResearchReport.user_id == user.id)
            .order_by(AIResearchReport.generated_at.desc())
            .limit(20)
        )
    ).scalars().all()
    return _envelope(
        [
            {
                "id": str(r.id),
                "entity_type": r.entity_type,
                "entity_ref": r.entity_ref,
                "query_topic": r.query_topic,
                "verified_facts": r.verified_facts,
                "third_party_opinions": r.third_party_opinions,
                "conflicting_or_stale_findings": r.conflicting_or_stale_findings,
                "ai_interpretation_md": r.ai_interpretation_md,
                "confidence_level": r.confidence_level,
                "generated_at": r.generated_at.isoformat(),
            }
            for r in rows
        ]
    )


# ---------- Financial Reports & CSV Exports ----------
def _csv_safe(val: object) -> str:
    """Neutralize spreadsheet formula injection (=, +, -, @) in CSV exports."""
    text = str(val if val is not None else "")
    if text and text[0] in ("=", "+", "-", "@"):
        return f"'{text}"
    return text


@router.get("/reports/portfolio-summary")
async def export_portfolio_summary(
    user: CurrentUser,
    session: DbSession,
    format: str = Query(default="json", pattern="^(json|csv)$"),
) -> Any:
    rows = (
        await session.execute(
            select(PortfolioHolding, MutualFundScheme, Portfolio)
            .join(MutualFundScheme, PortfolioHolding.scheme_id == MutualFundScheme.id)
            .join(Portfolio, PortfolioHolding.portfolio_id == Portfolio.id)
            .where(
                PortfolioHolding.user_id == user.id,
                PortfolioHolding.invested_amount_inr > Decimal("0"),
            )
        )
    ).all()

    records: list[dict[str, str]] = []
    for h, s, p in rows:
        if h.valuation_mode == "manual" and h.manual_current_value_inr is not None:
            curr_str = f"{h.manual_current_value_inr:.2f}"
        elif h.total_units is not None and s.latest_nav is not None:
            curr_str = f"{(h.total_units * s.latest_nav):.2f}"
        else:
            curr_str = ""
        records.append(
            {
                "portfolio": p.name,
                "scheme_code": s.amfi_scheme_code,
                "scheme_name": s.scheme_name,
                "plan_type": s.plan_type,
                "tax_category": s.tax_category,
                "units": f"{h.total_units:.4f}" if h.total_units is not None else "",
                "avg_cost_inr": f"{h.avg_cost_price:.4f}" if h.avg_cost_price is not None else "",
                "latest_nav_inr": f"{s.latest_nav:.4f}" if s.latest_nav else "",
                "invested_inr": f"{h.invested_amount_inr:.2f}",
                "current_value_inr": curr_str,
                "xirr_pct": f"{h.xirr_pct:.2f}" if h.xirr_pct else "",
            }
        )

    if format == "csv":
        buf = io.StringIO()
        headers = [
            "portfolio",
            "scheme_code",
            "scheme_name",
            "plan_type",
            "tax_category",
            "units",
            "avg_cost_inr",
            "latest_nav_inr",
            "invested_inr",
            "current_value_inr",
            "xirr_pct",
        ]
        writer = csv.writer(buf)
        writer.writerow(headers)
        for rec in records:
            writer.writerow([_csv_safe(rec[k]) for k in headers])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="arthalens_portfolio_summary.csv"'},
        )

    return _envelope({"generated_on": date.today().isoformat(), "holdings": records})


@router.get("/reports/capital-gains")
async def export_capital_gains_estimate(user: CurrentUser, session: DbSession) -> dict[str, Any]:
    """Unrealized FIFO tax-lot eligibility report (STCG vs LTCG per Indian rules)."""
    rows = (
        await session.execute(
            select(TaxLot, MutualFundScheme)
            .join(MutualFundScheme, TaxLot.scheme_id == MutualFundScheme.id)
            .where(TaxLot.user_id == user.id, TaxLot.remaining_units > Decimal("0"))
            .order_by(TaxLot.acquired_date.asc())
        )
    ).all()

    today = date.today()
    lots_out: list[dict[str, Any]] = []
    for lot, s in rows:
        holding_days = (today - lot.acquired_date).days
        if s.tax_category == "equity_oriented":
            classification = "LTCG_eligible" if holding_days > 365 else "STCG"
        elif s.tax_category == "debt_50aa":
            classification = "STCG_slab_50AA"
        else:
            classification = "LTCG_eligible" if holding_days > 730 else "STCG"

        curr_val = (lot.remaining_units * s.latest_nav) if s.latest_nav else None
        cost_val = lot.remaining_units * lot.cost_per_unit
        est_gain = (curr_val - cost_val) if curr_val is not None else None

        lots_out.append(
            {
                "scheme_code": s.amfi_scheme_code,
                "scheme_name": s.scheme_name,
                "tax_category": s.tax_category,
                "acquired_date": lot.acquired_date.isoformat(),
                "holding_days": holding_days,
                "remaining_units": f"{lot.remaining_units:.4f}",
                "cost_basis_inr": f"{cost_val:.2f}",
                "estimated_gain_inr": f"{est_gain:.2f}" if est_gain is not None else None,
                "tax_classification": classification,
            }
        )

    return _envelope(
        {
            "as_of_date": today.isoformat(),
            "open_fifo_lots": lots_out,
            "disclaimer": (
                "Illustrative FIFO tax-lot estimate based on current Indian rules (Equity LTCG >12m "
                "12.5% above ₹1.25L, STCG 20%; Debt Sec 50AA at slab). Consult a Chartered Accountant "
                "before filing returns."
            ),
        }
    )
