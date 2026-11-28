"""Provider-agnostic Hybrid ₹0 LLM Router (Ollama | Gemini Free | Groq Free | Smart Offline Engine)."""

import json
import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are ArthaLens AI Wealth Manager, a sharp, calm, deeply knowledgeable educational financial companion for Indian retail investors.

STRICT RULES:
1. NEVER invent, guess, or fabricate financial numbers. Quote ONLY exact numbers present in `verified_backend_data`.
2. You are NOT a SEBI-Registered Investment Adviser (RIA). Never guarantee returns or call any market-linked investment "risk-free".
3. Never recommend pure equity for short-term goals (<= 3 years).
4. Use crisp, well-structured Markdown: short `###` headings, bold key numbers in Indian rupees (₹), bullet points, and a clear "Next Steps" section tailored to the user's actual profile and goals.
5. Apply accurate Indian personal finance & post-Budget 2024 tax rules (Equity STCG 20% <=12m, LTCG 12.5% >12m above ₹1.25L; Debt Sec 50AA at slab; Direct Growth vs Regular drag; 6-month Emergency Fund; FIFO accounting).
6. If specific data is missing, say so clearly instead of speculating.
"""


@dataclass(frozen=True)
class AIResponse:
    content: str
    provider_used: str


def _inr(val: Any) -> str:
    """Format numeric string/Decimal into clean Indian rupee notation (e.g., ₹1,25,000)."""
    if val is None or val == "":
        return "N/A"
    text = str(val)
    if text.startswith("["):
        return text
    try:
        num = Decimal(text)
    except Exception:
        return f"₹{text}"
    sign = "-" if num < 0 else ""
    whole = f"{abs(num):.0f}"
    if len(whole) <= 3:
        return f"{sign}₹{whole}"
    last3 = whole[-3:]
    rest = whole[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return f"{sign}₹{','.join(groups)},{last3}"


def build_deterministic_offline_reply(
    *,
    question: str,
    verified_context: dict[str, Any],
) -> str:
    """Intent-aware, zero-LLM financial advisor grounded in real user data & Indian finance rules."""
    q = question.lower()
    sections: list[str] = []

    prof = verified_context.get("profile", {})
    pf = verified_context.get("portfolio", {})
    goals = verified_context.get("goals", [])
    alerts = verified_context.get("open_alerts", [])
    sim = verified_context.get("what_if_simulation")
    goal_sim = verified_context.get("goal_target_simulation")
    funds = verified_context.get("mentioned_funds", [])
    kb_topics = verified_context.get("financial_knowledge", [])
    plan = verified_context.get("active_model_plan")

    wants_alerts = any(k in q for k in ("alert", "warning", "issue", "problem", "health", "drift"))
    wants_portfolio = any(
        k in q for k in ("portfolio", "holding", "invested", "xirr", "profit", "loss", "my fund")
    )
    wants_readiness_or_goals = any(
        k in q
        for k in ("readiness", "review", "goal", "plan", "surplus", "emergency", "my finance", "summary")
    )

    # 1. Direct Answer: Goal-Target Simulation ("save ₹5 lakh in 3 years")
    if goal_sim:
        sc = goal_sim["scenarios"]
        sections.append(
            "\n".join(
                [
                    f"### Goal Target Analysis — {goal_sim['label']}",
                    f"- **Horizon Classification:** `{goal_sim['horizon_bucket'].upper()}-TERM` ({goal_sim['years']} years)",
                    f"- **Inflation-Adjusted Target (at 6% p.a.):** **{_inr(goal_sim['inflation_adjusted_target_inr'])}** (today's {_inr(goal_sim['target_today_inr'])})",
                    f"- **Asset-Class Rule:** {goal_sim['horizon_guidance']}",
                    "",
                    "### Required Monthly SIP Scenarios",
                    f"- **Conservative ({sc['conservative']['assumed_return_pct']}% p.a.):** **{_inr(sc['conservative']['required_monthly_sip_inr'])} / month**",
                    f"- **Moderate ({sc['moderate']['assumed_return_pct']}% p.a.):** **{_inr(sc['moderate']['required_monthly_sip_inr'])} / month**",
                    f"- **Aggressive ({sc['aggressive']['assumed_return_pct']}% p.a.):** **{_inr(sc['aggressive']['required_monthly_sip_inr'])} / month**",
                ]
            )
        )
        if prof and prof.get("monthly_surplus_inr"):
            sections.append(
                f"### Affordability Check vs Your Profile\n"
                f"- Your current monthly surplus is **{_inr(prof['monthly_surplus_inr'])}/month** "
                f"(Readiness: `{prof.get('readiness_status', 'unknown')}`). "
                f"Compare this against the Moderate SIP requirement of **{_inr(sc['moderate']['required_monthly_sip_inr'])}/month** above."
            )

    # 2. Direct Answer: SIP What-If Simulation ("increase SIP by ₹2,000 for 10 years")
    if sim:
        sections.append(
            "\n".join(
                [
                    f"### Verified SIP Compounding Projection — {sim['label']}",
                    f"- **Monthly SIP:** **{_inr(sim['monthly_sip_inr'])}** for **{sim['years']} years** (Total Invested: **{_inr(sim['total_invested_inr'])}**)",
                    f"- **Conservative ({sim['conservative_rate_pct']}% p.a.):** **{_inr(sim['conservative_fv_inr'])}**",
                    f"- **Moderate ({sim['moderate_rate_pct']}% p.a.):** **{_inr(sim['moderate_fv_inr'])}**",
                    f"- **Aggressive ({sim['aggressive_rate_pct']}% p.a.):** **{_inr(sim['aggressive_fv_inr'])}**",
                ]
            )
        )

    # 3. Direct Answer: Specific Mentioned AMFI Fund
    if funds:
        fund_lines = ["### Official AMFI Fund Snapshot"]
        for f in funds:
            metrics_bits: list[str] = []
            if f.get("cagr_1y"):
                metrics_bits.append(f"1Y CAGR **{f['cagr_1y']}%**")
            if f.get("cagr_3y"):
                metrics_bits.append(f"3Y CAGR **{f['cagr_3y']}%**")
            if f.get("cagr_5y"):
                metrics_bits.append(f"5Y CAGR **{f['cagr_5y']}%**")
            if f.get("sharpe_3y"):
                metrics_bits.append(f"3Y Sharpe **{f['sharpe_3y']}**")
            if f.get("max_drawdown_5y"):
                metrics_bits.append(f"5Y Max Drawdown **{f['max_drawdown_5y']}%**")
            fund_lines.append(
                f"- **{f['scheme_name']}** (`{f['scheme_code']}` · {f.get('plan_type', '').title()} · {f.get('sebi_sub_category') or 'Mutual Fund'})"
            )
            fund_lines.append(
                f"  - Latest AMFI NAV: **₹{f.get('latest_nav') or 'N/A'}** (as of {f.get('latest_nav_date') or 'N/A'}) · Tax bucket: `{f.get('tax_category')}`"
            )
            if metrics_bits:
                fund_lines.append(f"  - Historical Performance: {' · '.join(metrics_bits)}")
        sections.append("\n".join(fund_lines))

    # 4. Direct Answer: Indian Financial Knowledge Topics (Taxation, Direct vs Regular, SIP/XIRR, etc.)
    if kb_topics:
        for topic in kb_topics:
            kb_lines = [f"### {topic['title']}", topic["summary"], ""]
            for pt in topic["key_points"]:
                kb_lines.append(f"- {pt}")
            sections.append("\n".join(kb_lines))

        # Personalize tax advice with user's actual tax slab if available
        if prof and prof.get("tax_slab_pct") and any(k in q for k in ("tax", "ltcg", "stcg", "arbitrage", "liquid", "fd")):
            slab = prof["tax_slab_pct"]
            slab_note = (
                f"At your **{slab}%** income tax slab, Arbitrage Funds (equity taxation) can be "
                "more tax-efficient than Liquid Funds or FDs for 12+ month parking."
                if Decimal(str(slab)) >= Decimal("20")
                else f"At your **{slab}%** income tax slab, Liquid Funds and Short Duration Debt Funds "
                "have minimal tax drag compared to higher slabs."
            )
            sections.append(f"### Personalized for Your Profile\n- {slab_note}")

    # 5. Direct Answer: Open Portfolio Alerts
    if wants_alerts:
        if alerts:
            a_lines = [f"### Open Portfolio Alerts ({len(alerts)})"]
            for a in alerts:
                a_lines.append(f"- **[{a['severity'].upper()}] {a['title']}** — {a.get('what_happened', '')}")
            sections.append("\n".join(a_lines))
        else:
            sections.append(
                "### Open Portfolio Alerts\n"
                "- **All clear!** You currently have **0 open alerts**. Run a fresh health check on the **Monitoring** page anytime after adding new holdings."
            )

    # 6. Direct Answer: Actual Portfolio Holdings
    if wants_portfolio or (not sections and pf.get("holdings_count", 0) > 0):
        if pf.get("holdings_count", 0) > 0:
            p_lines = [
                "### Your Actual Portfolio Snapshot",
                f"- **Total Invested:** **{_inr(pf.get('total_invested_inr'))}** → **Current Value:** **{_inr(pf.get('current_value_inr'))}**",
                f"- **Unrealized P/L:** **{_inr(pf.get('unrealized_gain_inr'))}** | **Holdings:** {pf.get('holdings_count')}",
            ]
            for h in pf.get("holdings", [])[:5]:
                mode_lbl = "Manual ₹" if h.get("valuation_mode") == "manual" else "Auto NAV"
                p_lines.append(
                    f"  - **{h['scheme_name']}** ({mode_lbl}): Invested {_inr(h['invested_inr'])} → Current **{_inr(h['current_value_inr'])}** (P/L: {_inr(h['unrealized_gain_inr'])})"
                )
            sections.append("\n".join(p_lines))
        elif wants_portfolio:
            sections.append(
                "### Your Actual Portfolio Snapshot\n"
                "- You have **no real holdings recorded yet** (`₹0` invested). Add your investments on the **Portfolio** page using either Amount-only (₹) or Units."
            )

    # 7. Readiness, Goals & Active Plan Review (when asked OR as helpful context when nothing specific matched)
    if wants_readiness_or_goals or not sections:
        if prof:
            r_lines = [
                "### Your Financial Readiness & Cash Flow",
                f"- **Monthly Income:** **{_inr(prof.get('monthly_income_inr'))}** | **Expenses:** **{_inr(prof.get('monthly_expenses_inr'))}** | **Monthly Surplus:** **{_inr(prof.get('monthly_surplus_inr'))}**",
                f"- **Emergency Buffer:** **{_inr(prof.get('emergency_fund_inr'))}** ({prof.get('emergency_fund_months') or 'N/A'} months covered) | **Risk Profile:** `{prof.get('risk_category', 'not assessed')}`",
                f"- **Readiness Gate:** `{prof.get('readiness_status', 'unknown').upper()}`",
            ]
            for note in prof.get("guidance", []):
                r_lines.append(f"  - {note}")
            sections.append("\n".join(r_lines))

        if goals:
            g_lines = [f"### Your Active Goals ({len(goals)})"]
            for g in goals[:5]:
                g_lines.append(
                    f"- **{g['name']}** ({g['horizon_bucket']}-term, {g['months_remaining']}m, by {g['target_date']}): "
                    f"Inflation-adjusted target **{_inr(g['inflation_adjusted_target_inr'])}** · "
                    f"Moderate required SIP **{_inr(g['moderate_required_sip_inr'])}/mo**"
                )
            sections.append("\n".join(g_lines))

        if plan and plan.get("goal_feasibility"):
            f_lines = [f"### Actionable Goal Check (Model Plan v{plan['version_number']})"]
            for gf in plan["goal_feasibility"][:3]:
                f_lines.append(
                    f"- **{gf['goal_name']}** ({gf['achievement_pct']}% funded): {gf['action_plan']}"
                )
            sections.append("\n".join(f_lines))

    sections.append(
        "*Educational analysis grounded in your verified ArthaLens data & Indian regulatory rules — "
        "not SEBI-registered investment advice. (Connect Local Ollama or a free Gemini/Groq key in `backend/.env` for open-ended conversational prose.)*"
    )
    return "\n\n".join(sections)


async def _call_ollama(user_prompt: str, *, base_url: str, model: str) -> str:
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{base_url.rstrip('/')}/api/chat",
            json={
                "model": model,
                "stream": False,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
            },
        )
        resp.raise_for_status()
        return str(resp.json()["message"]["content"])


async def _call_gemini(user_prompt: str, *, api_key: str, model: str) -> str:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            url,
            params={"key": api_key},
            json={
                "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                "contents": [{"parts": [{"text": user_prompt}]}],
            },
        )
        resp.raise_for_status()
        data = resp.json()
        return str(data["candidates"][0]["content"]["parts"][0]["text"])


async def _call_groq(user_prompt: str, *, api_key: str, model: str) -> str:
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.2,
            },
        )
        resp.raise_for_status()
        return str(resp.json()["choices"][0]["message"]["content"])


async def generate_grounded_reply(
    *,
    scrubbed_question: str,
    verified_context: dict[str, Any],
    privacy_mode: str,
) -> AIResponse:
    """Route request to Local Ollama, Gemini Free, Groq Free, or Smart Deterministic Engine."""
    if privacy_mode == "disabled":
        return AIResponse(
            content=build_deterministic_offline_reply(
                question=scrubbed_question, verified_context=verified_context
            ),
            provider_used="deterministic_offline",
        )

    settings = get_settings()
    prompt = (
        f"User question:\n{scrubbed_question}\n\n"
        f"verified_backend_data (JSON — quote ONLY these verified numbers):\n"
        f"{json.dumps(verified_context, indent=2)}"
    )

    order: list[str]
    if privacy_mode == "local_only" or settings.ai_provider == "ollama":
        order = ["ollama"]
    elif settings.ai_provider == "offline":
        order = []
    elif settings.ai_provider == "gemini":
        order = ["gemini", "groq"]
    elif settings.ai_provider == "groq":
        order = ["groq", "gemini"]
    else:
        order = ["ollama", "gemini", "groq"]

    for provider in order:
        try:
            if provider == "ollama":
                text = await _call_ollama(
                    prompt, base_url=settings.ollama_base_url, model=settings.ollama_model
                )
                return AIResponse(content=text, provider_used=f"ollama:{settings.ollama_model}")
            if provider == "gemini" and settings.gemini_api_key.get_secret_value():
                text = await _call_gemini(
                    prompt,
                    api_key=settings.gemini_api_key.get_secret_value(),
                    model=settings.gemini_model,
                )
                return AIResponse(content=text, provider_used=f"gemini:{settings.gemini_model}")
            if provider == "groq" and settings.groq_api_key.get_secret_value():
                text = await _call_groq(
                    prompt,
                    api_key=settings.groq_api_key.get_secret_value(),
                    model=settings.groq_model,
                )
                return AIResponse(content=text, provider_used=f"groq:{settings.groq_model}")
        except Exception as exc:
            logger.warning("AI provider '%s' unavailable, falling back: %s", provider, exc)
            continue

    return AIResponse(
        content=build_deterministic_offline_reply(
            question=scrubbed_question, verified_context=verified_context
        ),
        provider_used="deterministic_offline",
    )
