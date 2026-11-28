# Product Requirements Document (PRD)

**Project Working Name:** ArthaLens *(placeholder — easily rebranded anytime)*  
**Target Market:** Indian Retail Investors (INR `₹`, SEBI categories, Indian taxation, NSE/BSE & AMFI ecosystems)  
**Initial Operating Mode:** Personal financial planning, research, education, and portfolio tracking (Local-first on Windows, architected to deploy to free cloud tiers later)

---

## 1. Product Vision & Identity

ArthaLens is an AI-powered personal wealth management assistant built specifically for Indian investors. It combines four strengths into one cohesive, calm, transparent workspace:

- **Financial Planning & Readiness** *(inspired by financial education platforms)* — Helping beginners check emergency savings, manage debt, understand risk, and map money to real life goals before picking funds.
- **Discovery & Portfolio Visibility** *(inspired by modern Indian investment trackers)* — Clean exploration of Indian mutual funds and stocks, clear XIRR/CAGR tracking, and effortless goal progress monitoring.
- **Institutional Portfolio Analytics** *(inspired by professional wealth platforms)* — Objective asset allocation, portfolio overlap detection, risk-adjusted ratios (Sharpe, Sortino, drawdown, rolling returns), and drift-based rebalancing.
- **Grounded AI Financial Research** *(inspired by AI research assistants)* — Plain-English explanations, verified cross-source web research, and natural-language Q&A strictly grounded in deterministic backend calculations.

> **Core Product Promise:** No fake numbers, no simulated "live" tickers pretending to be real, no hidden assumptions, and no black-box AI guesses. Every number is traceable to a real formula or a verified data source with an explicit freshness timestamp.

---

## 2. Core User Questions the Platform Must Answer

Every screen, API, and AI prompt is designed to answer these nine core questions clearly:

| # | User Question | Primary Engine Responsible |
| :--- | :--- | :--- |
| 1 | *Where should I invest my money?* | Readiness Gate + Deterministic Portfolio Builder |
| 2 | *How much should I invest?* | Cash Flow & Surplus Calculator + Goal SIP Engine |
| 3 | *Which mutual funds or stocks suit my goals?* | Mutual Fund & Stock Intelligence Engines |
| 4 | *How should I split short-, medium-, and long-term goals?* | Horizon Classifier + Asset Allocation Matrix |
| 5 | *Is my existing portfolio performing well?* | Portfolio Ledger + XIRR / Benchmark Comparison |
| 6 | *Are there any warning signs in my investments?* | Continuous Monitoring + Fundamental Red-Flag Detector |
| 7 | *Should I continue, reduce, hold, or investigate an investment?* | Periodic Review Engine + AI Plain-English Explainer |
| 8 | *Am I on track to achieve my financial goals?* | Goal Progress & Shortfall Projection Engine |
| 9 | *What changes should I consider to improve my portfolio?* | Portfolio Optimizer + Rebalancing Calculator |

---

## 3. Target User & Initial Decisions Confirmed

Based on our Phase 1 discovery, Version 1 is specifically tailored for a user who:
- **Has not started investing yet** — so **Financial Onboarding, Readiness Assessment, Goal Creation, and Personalized Portfolio Generation** come first alongside **Mutual Fund Research** and **Manual Portfolio Entry** (for when investments begin).
- **Runs locally on Windows first**, with clean architecture ready to deploy to free-tier cloud hosting later.
- **Uses Hybrid ₹0 AI** — free cloud AI APIs (with strict personal-data stripping) plus optional 100% local AI (Ollama) and a full offline deterministic fallback so core features never depend on an external AI service.
- **Receives alerts in-app initially**, while keeping notification delivery extensible to Email/Telegram later.
- **Prefers zero mandatory recurring costs** (`₹0/month` target).

---

## 4. Functional Requirements by Module

### 4.1 Financial Onboarding & Profile
- Capture monthly income, fixed/variable monthly expenses, current liquid savings, existing investments, outstanding liabilities (with interest rates & EMIs), emergency fund balance, dependants, investment experience, expected annual income growth, tax slab bracket, and investment preferences (e.g., Direct plans only, index vs active preference, exclude certain sectors).
- Interactive **Risk Tolerance Questionnaire** combining *Risk Capacity* (objective financial ability to absorb losses) and *Risk Attitude* (psychological comfort with volatility), taking the more conservative of the two as the guardrail.
- Full ability to update profile details over time, storing versioned snapshots so historical recommendations remain explainable.

### 4.2 Financial Goal Planner & Horizon Classification
- Users can create unlimited goals (Emergency Fund, Vehicle, Marriage, House Down Payment, Higher Education, Retirement, General Wealth Creation, Custom).
- Each goal stores: name, target amount (in today's ₹), inflation assumption (e.g., 6% general, 8–10% education/medical), target date, inflation-adjusted future corpus, current saved amount, monthly contribution capacity, priority (Essential / Important / Aspirational), and goal-specific risk override.
- **Automatic Horizon Classification:**
  - **Short-Term (≤ 3 years):** Capital preservation & liquidity first. **Never** automatically allocates to pure equity funds; prioritizes Liquid Funds, Ultra-Short/Money Market Funds, Arbitrage (for higher tax slabs), or Bank FDs/RDs.
  - **Medium-Term (3–7 years):** Balanced growth and downside control (e.g., Conservative/Balanced Advantage/Equity Savings hybrids + Short-duration Debt + moderate Large-Cap equity depending on risk profile).
  - **Long-Term (> 7 years):** Inflation-beating compounding via diversified Equity (Nifty 50/500 Index, Flexi-Cap, Mid-Cap within risk limits) paired with Debt/Gold stabilizers.

### 4.3 Personalized Portfolio Builder & Optimizer
- **Financial Readiness Gate (Before Recommending Market Investments):**
  - Checks if an **Emergency Fund** (typically 6 months of essential expenses) exists.
  - Checks for **high-interest debt** (e.g., credit cards, personal loans > 12% APR) that mathematically beats expected equity returns.
  - Checks if **monthly investable surplus** is positive and realistic.
  - If readiness fails, the app transparently explains why stabilizing cash flow/emergency reserves comes before equity investing (while still allowing educational exploration).
- **Proposed Portfolio Generation:**
  - Outputs monthly investment budget, goal-wise rupee split, asset class weights, shortlisted candidate funds (Direct Growth plans prioritized), explicit *why* for each candidate, key risks, alternative candidates, and expected horizon.
  - Displays **Conservative, Moderate, and Aggressive** scenario projections with explicit assumed CAGR ranges, inflation assumptions, and clear non-guarantee disclosures.
- **Portfolio Optimizer:**
  - Detects high stock overlap between mutual funds, single-sector or single-stock over-concentration, over-diversification (e.g., holding 8+ similar equity funds), high expense ratios (or Regular plans instead of Direct), asset allocation drift, and goal-horizon mismatches.
  - Applies a **minimum significance threshold** so it never suggests churning/selling over tiny 1–2% deviations.

### 4.4 Mutual Fund Intelligence & Comparison Engine
- Track scheme name, AMC, SEBI category/sub-category, Plan (Direct/Regular), Option (Growth/IDCW), ISIN, latest & historical NAV, 1Y/3Y/5Y/10Y CAGR, benchmark TRI performance, expense ratio, AUM, fund manager & tenure, launch date/age, riskometer, exit load, applicable Indian tax classification.
- Deterministic risk & consistency metrics computed from historical NAVs:
  - Rolling returns (1Y, 3Y, 5Y rolling distributions — min, median, max, % beating benchmark).
  - Annualized standard deviation (volatility), Sharpe ratio, Sortino ratio, Maximum Drawdown (and recovery time), Beta & Alpha vs benchmark TRI.
- Monthly portfolio holdings analysis (where AMC disclosures are ingested): top holdings, sector weights, market-cap mix, portfolio concentration (top 10 weight), and **pairwise portfolio overlap %** between any two funds.
- **Side-by-Side Comparison (2 to 4 funds):** Holistic suitability scorecard combining consistency, downside protection, cost (TER), overlap, and goal fit — never ranking solely on highest trailing returns.

### 4.5 Stock Intelligence Engine
- Tracks current/EOD price, multi-year historical prices, market capitalization, P/E, P/B, EPS, revenue & net profit growth (3Y/5Y), Debt-to-Equity, ROE, ROCE, dividend yield, operating cash flow vs net profit, quarterly trends, shareholding/promoter trends, corporate announcements, and sector context.
- **Fundamental Red-Flag Engine:** Flags structural concerns (e.g., profit rising while operating cash flow is negative across multiple years, sharp leverage spikes, promoter pledging/governance filings) with plain-English reasoning. Explicitly ignores routine short-term price noise.
- Never fabricates missing metrics: unavailable fields display `"Not available from current data source"` with provenance metadata.

### 4.6 Compliant Web Research Engine
- Searches official and credible Indian financial sources (SEBI circulars, NSE corporate announcements, RBI releases, AMC factsheets, reputable financial news RSS, and optional free search APIs).
- Fetches underlying documents/pages where permitted (respecting `robots.txt` and copyright — never republishing copyrighted full text).
- Cross-checks claims across sources, flags conflicting or outdated figures, and generates a structured, persisted research report separating:
  1. **Verified Facts** (with source URLs and dates)
  2. **Third-Party Opinions / Analyst Views**
  3. **Conflicting or Outdated Claims**
  4. **AI Synthesis & Interpretation**

### 4.7 Portfolio Tracking, Monitoring & Alerts
- **Strict Data Separation:**
  - *Actual Holdings* (real transactions entered manually, or later imported via CAS PDF / broker CSV).
  - *Watchlists* (funds/stocks being researched).
  - *Hypothetical Recommendations* (AI/Planner proposals).
- Tracks invested amount, current value, absolute gain/loss, **XIRR** (Newton-Raphson exact cash-flow IRR), CAGR, unrealized/realized gains using **Indian FIFO lot accounting**, asset allocation, SIP tracking, and goal-wise progress.
- **Monitoring Engine:** Evaluates mutual funds (rolling underperformance vs benchmark, TER increases, manager changes, riskometer shifts) and stocks (earnings deterioration, leverage jumps, corporate announcements, abnormal moves cross-checked against corporate actions like splits/bonuses).
- **6-Part Alert Standard:** Every alert explains (1) What happened, (2) When, (3) Why it matters, (4) Potential impact, (5) What to investigate/consider, and (6) Data reliability. Severity levels: `Info`, `Warning`, `Critical`, with cooldown deduplication to prevent alert fatigue.

### 4.8 AI Wealth Manager
- Natural-language chat aware of the user's profile, goals, and actual portfolio (fetched via verified backend services).
- Uses **Tool Calling** to execute exact backend calculators (e.g., *"What happens if I increase my SIP by ₹2,000?"* runs the real SIP projection engine).
- Transparent about uncertainty, cites exact data timestamps and sources, stores optional user preferences only with explicit consent, and gracefully degrades if cloud/local AI is unavailable.

---

## 5. Non-Functional Requirements

| Category | Requirement |
| :--- | :--- |
| **Financial Precision** | Exact decimal math (`NUMERIC` in DB, `Decimal` in Python). Zero floating-point rounding drift. |
| **Data Provenance** | Every market data record stores source, `as_of_date`, `fetched_at`, frequency, and freshness status (`current`, `delayed`, `stale`). |
| **Security & Privacy** | Argon2id password hashing, HttpOnly cookie sessions, strict per-user data isolation, PII scrubbing before cloud AI calls, zero brokerage credentials/PINs/OTPs ever requested. |
| **Regulatory Safety** | Clear educational/personal-use framing, explicit non-SEBI-IA disclosure, zero automatic trade execution, zero guaranteed return claims. |
| **Resilience** | 100% of core tracking, math, charts, and planning work even if external AI APIs or market APIs are temporarily unreachable. |
| **Cost Ceiling** | `₹0/month` mandatory operating cost locally and on free-tier cloud deployment. |
| **Maintainability** | Clean modular architecture, typed codebases (TypeScript + Python type hints), provider abstractions, automated tests, and beginner-friendly documentation. |

---

## 6. UI Screens Inventory (16 Screens)

1. **Landing Page** — Clean value proposition, SEBI educational disclaimer, sign-in/register CTA.
2. **Registration & Login** — Email/password auth with strong password guidance and session handling.
3. **Financial Onboarding Wizard** — Step-by-step income, expenses, emergency fund, debt, and risk profile setup.
4. **Main Dashboard** — Net worth / portfolio value, invested vs current value, P/L, XIRR, allocation donut, goal progress bars, monthly SIP commitment, priority alerts, and AI portfolio brief.
5. **AI Wealth Manager** — Split conversational workspace with quick-prompt chips, verified calculation cards, and expandable data citations.
6. **Portfolio Overview** — Actual holdings table (MF + Stocks), transaction ledger, SIP manager, add-transaction modal, future CAS/CSV import tab.
7. **Mutual Fund Explorer** — Search/filter Indian schemes by SEBI category, Direct/Growth toggle, rolling returns, expense ratio, riskometer, freshness badge.
8. **Mutual Fund Comparison** — Side-by-side 2–4 fund matrix (returns, rolling consistency, risk ratios, TER, overlap heatmap, suitability verdict).
9. **Stock Explorer** — Browse/search NSE/BSE tracked equities by sector, market cap, valuation, and quality flags.
10. **Stock Analysis** — Interactive price chart, multi-year financial trend charts, key ratios, NSE corporate announcements feed, and red-flag analyzer.
11. **Financial Goal Planner** — Create/edit goals, short/medium/long classification, inflation calculator, required SIP vs actual funding gap.
12. **Investment Recommendation Page** — Readiness check + hypothetical model portfolio proposal (Conservative / Moderate / Aggressive), rationale, alternatives, and "Save Plan Snapshot".
13. **Portfolio Monitoring** — Health scorecard across all tracked funds and stocks, benchmark tracking, allocation drift gauge, rebalance simulator.
14. **Alerts & Notifications** — Filterable 6-part alert cards (`Critical`, `Warning`, `Info`), mark read, snooze, and alert preference thresholds.
15. **Financial Reports** — Exportable (PDF/CSV) Portfolio Summary, Goal Readiness Report, Capital Gains (FIFO) Estimate, and AI Research Reports archive.
16. **Settings & Profile** — Edit financial profile, risk reassessment, AI provider selector (Gemini / Groq / Local Ollama / Offline), Strict Privacy Mode toggle, Privacy/Hide-Amounts toggle, and backup export.
