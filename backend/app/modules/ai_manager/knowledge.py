"""Verified Indian Personal Finance, SEBI, AMFI & Income Tax Knowledge Base.

Provides structured, factual, educational Indian financial rules so both the
deterministic offline advisor and Research Studio deliver accurate financial
knowledge with official regulatory citations even at ₹0/month with no external APIs.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class KnowledgeTopic:
    id: str
    title: str
    keywords: tuple[str, ...]
    summary: str
    key_points: tuple[str, ...]
    source_name: str
    source_url: str


INDIAN_FINANCE_KB: tuple[KnowledgeTopic, ...] = (
    KnowledgeTopic(
        id="capital_gains_tax",
        title="Indian Mutual Fund & Equity Taxation (Post-Budget 2024 Rules)",
        keywords=(
            "tax",
            "ltcg",
            "stcg",
            "capital gain",
            "50aa",
            "slab",
            "exemption",
            "1.25",
            "taxation",
        ),
        summary=(
            "Indian mutual fund taxation depends on the scheme's equity exposure and holding period, "
            "computed strictly on a First-In-First-Out (FIFO) basis per folio."
        ),
        key_points=(
            "**Equity-Oriented Funds (≥65% domestic equity):** Holding ≤12 months = **STCG at 20%**. Holding >12 months = **LTCG at 12.5%** on gains above the **₹1.25 lakh** annual exemption.",
            "**Debt Funds (Section 50AA, ≤35% equity — Liquid, Overnight, Short Duration, Corporate Bond):** All capital gains are taxed at your **income tax slab rate**, regardless of holding period.",
            "**Gold Mutual Funds / FoFs / International FoFs:** Holding >24 months qualifies for **LTCG at 12.5%** (without indexation); ≤24 months is taxed at your slab rate.",
            "**Arbitrage Funds:** Treated as equity-oriented (≥65% hedged equity) — **20% STCG (≤12m)** and **12.5% LTCG (>12m above ₹1.25L)**, making them tax-efficient vs Liquid Funds/FDs for investors in the 20%–30% tax slab.",
            "**Tax-Loss Harvesting & Planning:** Consult a Chartered Accountant before filing; FIFO means older units are always redeemed first.",
        ),
        source_name="Income Tax India / Finance Act (No. 2) 2024",
        source_url="https://www.incometaxindia.gov.in/",
    ),
    KnowledgeTopic(
        id="horizon_asset_allocation",
        title="Goal Horizon & Asset Allocation Framework",
        keywords=(
            "horizon",
            "short term",
            "medium term",
            "long term",
            "asset allocation",
            "equity",
            "debt",
            "3 year",
            "5 year",
            "10 year",
            "where to invest",
            "how to invest",
        ),
        summary=(
            "Matching asset classes to your goal's time horizon is the single most effective way "
            "to prevent forced losses during market downturns."
        ),
        key_points=(
            "**Short-Term Goals (≤3 years):** Capital preservation comes first. Use **Liquid Funds, Arbitrage Funds, Ultra-Short Debt, or Bank FDs**. Never put money needed within 3 years into pure equity (a 25% crash right before your goal can derail it).",
            "**Medium-Term Goals (3–7 years):** Combine stability with moderate growth — **Short Duration Debt + Balanced Advantage / Conservative Hybrid Funds + limited Large-Cap Index / Gold**.",
            "**Long-Term Goals (>7 years):** Equity compounding beats inflation over full market cycles. Build a core of **Nifty 50 Index + Flexi Cap**, with optional **Mid/Small Cap** only if your risk profile supports 30%–45% temporary drawdowns.",
            "**De-risking Rule (Glide Path):** Start shifting equity corpus gradually into Liquid/Short-Duration debt **18–24 months before** a major goal date.",
        ),
        source_name="SEBI Investor Education (Mutual Fund Categorization)",
        source_url="https://investor.sebi.gov.in/",
    ),
    KnowledgeTopic(
        id="direct_vs_regular",
        title="Direct Plan vs Regular Plan Mutual Funds",
        keywords=("direct", "regular", "expense ratio", "ter", "commission", "brokerage", "plan"),
        summary=(
            "Every Indian mutual fund scheme has a Direct Plan (no distributor commission) and a "
            "Regular Plan (embeds an ongoing trail commission in the expense ratio)."
        ),
        key_points=(
            "**Same Portfolio, Lower Cost:** Direct and Regular plans invest in the exact same underlying stocks/bonds and have the same fund manager — only the Total Expense Ratio (TER) differs.",
            "**Compounding Drag:** Regular plans typically cost **0.50% to 1.00% more every year** in equity funds. Over 15–20 years, a 0.8% annual fee difference can silently reduce your final corpus by **12%–18%**.",
            "**Growth vs IDCW (Dividend):** Prefer **Direct Growth** for wealth building; IDCW payouts are taxed at your slab rate and break compounding.",
            "**Switching Caution:** Switching from Regular to Direct counts as a redemption + fresh purchase, so check **exit loads** and **STCG/LTCG tax** before switching existing units.",
        ),
        source_name="AMFI India (Direct vs Regular Plans)",
        source_url="https://www.amfiindia.com/investor-corner/knowledge-center/direct-plan.html",
    ),
    KnowledgeTopic(
        id="emergency_fund_readiness",
        title="Emergency Fund & Financial Readiness Gate",
        keywords=(
            "emergency",
            "readiness",
            "liquid",
            "buffer",
            "credit card",
            "high interest",
            "debt",
            "loan",
            "emi",
            "surplus",
        ),
        summary=(
            "Before taking equity market volatility, build a safety net and eliminate expensive debt "
            "so you are never forced to sell investments at a market bottom."
        ),
        key_points=(
            "**6-Month Rule:** Keep **6× essential monthly expenses** (living costs + EMIs) in an instant-access mix of savings account + **Liquid Mutual Fund**.",
            "**High-Interest Debt First (>12% APR):** Paying off a 36% credit card or 16% personal loan gives a **guaranteed, tax-free return** equal to that interest rate — far superior to chasing uncertain equity returns.",
            "**Order of Priority:** 1) Positive monthly surplus → 2) Adequate Health & Term Insurance → 3) Pay off >12% debt → 4) Build 6-month Emergency Fund → 5) Goal-aligned SIPs.",
        ),
        source_name="SEBI Financial Education Guidelines",
        source_url="https://investor.sebi.gov.in/",
    ),
    KnowledgeTopic(
        id="sip_xirr_compounding",
        title="SIP, Rupee Cost Averaging & XIRR vs CAGR",
        keywords=("sip", "xirr", "cagr", "lumpsum", "lump sum", "step up", "compounding", "return", "swp", "stp"),
        summary=(
            "Systematic Investment Plans (SIPs) automate discipline and average your purchase price "
            "across market ups and downs, while XIRR measures your true annualized return."
        ),
        key_points=(
            "**XIRR vs CAGR:** **CAGR** works only for a single lump-sum investment. When you invest via monthly SIPs or multiple dates, **XIRR** is the exact annualized return accounting for every cashflow's date.",
            "**Why XIRR is Hidden Under 30 Days:** Annualizing a 5-day gain or drop produces absurd numbers (like +400% or -90%), so ArthaLens only displays XIRR once a holding is ≥30 days old.",
            "**Power of SIP Step-Up:** Increasing your monthly SIP by just **10% every year** as your salary grows can boost a 10–15 year corpus by **40%–60%** without feeling pinched today.",
            "**STP & SWP:** Use an **STP (Systematic Transfer Plan)** to move a large lump sum gradually from a Liquid Fund into Equity over 6–12 months; use **SWP** for tax-efficient retirement withdrawals.",
        ),
        source_name="AMFI India (SIP & Return Metrics)",
        source_url="https://www.amfiindia.com/investor-corner/knowledge-center/systematic-investment-plan.html",
    ),
    KnowledgeTopic(
        id="liquid_arbitrage_fd",
        title="Liquid Funds vs Arbitrage Funds vs Bank FDs",
        keywords=("liquid", "arbitrage", "fd", "fixed deposit", "parking", "safe", "cash", "short duration"),
        summary=(
            "Choosing where to park short-term money depends on liquidity needs, credit safety, and your income tax slab."
        ),
        key_points=(
            "**Liquid Funds:** Invest in ≤91-day T-bills and high-grade commercial paper. Very low volatility, T+1 redemption (instant up to ₹50k in many AMCs), taxed at slab rate upon redemption (not accrued annually like FDs).",
            "**Arbitrage Funds:** Earn money-market-like yields via hedged cash-futures spreads, but enjoy **equity taxation** (20% STCG / 12.5% LTCG >12m). Often better post-tax than Liquid Funds or FDs if you are in the **20% or 30% tax slab** and can hold >12 months.",
            "**Bank FDs:** Guaranteed principal up to ₹5 lakh per bank (DICGC), but interest is taxed every year at your slab rate (even before maturity).",
        ),
        source_name="AMFI India (Debt & Hybrid Fund Categories)",
        source_url="https://www.amfiindia.com/",
    ),
    KnowledgeTopic(
        id="index_vs_active_overlap",
        title="Index Funds vs Active Funds, Overlap & Diversification",
        keywords=(
            "index",
            "nifty",
            "active",
            "flexi cap",
            "mid cap",
            "small cap",
            "overlap",
            "diversif",
            "how many funds",
            "best fund",
            "mutual fund",
        ),
        summary=(
            "A compact 3–5 fund portfolio with distinct roles outperforms a cluttered 12-fund "
            "portfolio that secretly owns the same top 30 stocks."
        ),
        key_points=(
            "**Core + Satellite Approach:** Anchor your equity allocation with a low-cost **Nifty 50 Index Fund** + a diversified **Flexi Cap Fund**. Add **Mid Cap / Small Cap** only as capped satellites (10%–25%) for 7–10+ year horizons.",
            "**Watch Portfolio Overlap:** Owning 3 different Large-Cap or Flexi-Cap funds often creates **40%–65% stock overlap** — you pay active fees for index-like returns.",
            "**What Actually Matters When Picking a Fund:** Look at **Direct Growth plan**, **rolling 3Y/5Y consistency**, **Sharpe Ratio** (return per unit of risk), **Max Drawdown** (worst historical fall), and **low expense ratio** — never chase just last 1-year returns!",
        ),
        source_name="SEBI Categorization & Rationalization of Mutual Fund Schemes",
        source_url="https://www.sebi.gov.in/",
    ),
    KnowledgeTopic(
        id="rebalancing_risk_gold",
        title="Portfolio Rebalancing, Drift & Gold Allocation",
        keywords=("rebalance", "drift", "gold", "hedge", "crash", "drawdown", "volatility", "risk", "sharpe"),
        summary=(
            "Rebalancing enforces 'buy low, sell high' automatically and keeps your portfolio risk aligned with your goals."
        ),
        key_points=(
            "**5% Drift Rule:** Review asset allocation once a year (or when Equity/Debt drifts by **>5%** from target).",
            "**Tax-Efficient Rebalancing:** Instead of selling winners and paying capital gains tax, direct your **next few months of fresh SIPs** into the underweight asset class first.",
            "**Role of Gold (5%–10%):** Gold tends to hold value during INR depreciation, inflation spikes, and equity panics, smoothing portfolio drawdowns — cap it at 5%–10% since it does not generate business cash flows.",
        ),
        source_name="SEBI Investor Education",
        source_url="https://investor.sebi.gov.in/",
    ),
)


def match_financial_knowledge(query: str, *, limit: int = 2) -> list[KnowledgeTopic]:
    """Match a user question or research topic against the verified Indian Finance KB."""
    q = query.lower()
    scored: list[tuple[int, KnowledgeTopic]] = []
    for topic in INDIAN_FINANCE_KB:
        hits = sum(2 if " " in kw else 1 for kw in topic.keywords if kw in q)
        if hits > 0:
            scored.append((hits, topic))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [t for _, t in scored[:limit]]
