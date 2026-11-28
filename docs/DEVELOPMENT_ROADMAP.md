# Development Roadmap

> **Beginner Note:** We will NEVER try to build the whole 16-screen platform in one giant leap—that is how projects get stuck in bugs! Instead, we build in **8 focused, testable vertical slices (Phases)**. At the end of EVERY phase, you will have a real, working, verified feature running in your browser, and I will explain everything we built before moving to the next phase.

---

## Visual Build Timeline

```mermaid
flowchart LR
    P0["Phase 0: Environment & Skeleton"]
    P1["Phase 1: Auth, Onboarding & Goals"]
    P2["Phase 2: MF Data Engine & Explorer"]
    P3["Phase 3: Personalized Portfolio Builder"]
    P4["Phase 4: Actual Portfolio Tracker & XIRR"]
    P5["Phase 5: Stock Intelligence & Filings"]
    P6["Phase 6: Monitoring, Alerts & Optimizer"]
    P7["Phase 7: AI Wealth Manager & Web Research"]
    P8["Phase 8: Reports, Hardening & Cloud Readiness"]

    P0 --> P1 --> P2 --> P3 --> P4 --> P5 --> P6 --> P7 --> P8
```

*(Notice how this matches your exact preference: **Financial Profile + Goals + Mutual Funds & Portfolio Planner/Tracker first**, then **Stocks + Monitoring/Alerts + AI Manager & Web Research**!)*

---

## Detailed Phase-by-Phase Execution Plan

### Phase 0: Workspace Setup, Database & App Skeleton
- **Goal:** Get PostgreSQL, FastAPI, Next.js, and automated tests running smoothly on your Windows PC.
- **Deliverables:**
  - Guided step-by-step installation check (Python 3.12+, Node.js 20+, PostgreSQL / Docker Desktop, Git).
  - Monorepo folder structure (`backend/`, `frontend/`, `scripts/`, `docs/`).
  - `.env.example`, `.gitignore`, Docker Compose for local PostgreSQL, Alembic migration setup.
  - FastAPI `/api/v1/health` + Next.js Landing Page skeleton connected and verified.
- **Verification Gate:** Frontend displays live Backend & PostgreSQL health badge; `pytest` and frontend build both pass.

### Phase 1: Secure Auth, Financial Onboarding & Goal Planner
- **Goal:** Answer *"How financially ready am I, and how much do I need to save for my goals?"*
- **Screens Built:** Landing Page, Registration & Login, Financial Onboarding Wizard, Financial Goal Planner, Settings (basic profile).
- **Deliverables:**
  - Argon2id authentication, HttpOnly JWT + rotating refresh tokens, CSRF guard, RBAC, `audit_logs`.
  - Financial profile (income, expenses, savings, liabilities, emergency fund) + Risk Tolerance Questionnaire (Capacity vs. Attitude).
  - Financial Goal CRUD, inflation-adjusted target corpus, automatic Short/Medium/Long horizon classification, deterministic SIP calculator & scenario simulator.
- **Verification Gate:** Auth security tests (IDOR, token rotation, bad passwords) + deterministic SIP/inflation math unit tests pass.

### Phase 2: Mutual Fund Data Engine, Explorer & Comparison
- **Goal:** Browse real Indian mutual funds with verified NAVs, risk ratios, and honest data freshness.
- **Screens Built:** Mutual Fund Explorer, Mutual Fund Detail Page, Mutual Fund Comparison (2–4 funds).
- **Deliverables:**
  - Procrastinate job queue configured on PostgreSQL.
  - Official AMFI `NAVAll.txt` daily sync + lazy-cached MFapi.in historical NAV backfill + Nifty TRI benchmark CSV loader.
  - Deterministic MF Analytics Engine: 1Y/3Y/5Y/10Y CAGR, rolling returns, std dev, Sharpe, Sortino, max drawdown, alpha/beta, Indian tax category mapping (`tax_rules_config`).
  - Pluggable AMC monthly holdings Excel parser (starting with major AMCs + UI upload) + Pairwise Portfolio Overlap Engine.
  - TradingView Lightweight NAV history charts + Recharts rolling/comparison visuals + Freshness Badges.
- **Verification Gate:** Verified real AMFI NAV ingestion into PostgreSQL; financial ratio test suite matches reference calculations to 4 decimal places.

### Phase 3: Personalized Portfolio Builder *(Planning-First Core!)*
- **Goal:** Answer *"Where should I invest, how much per goal, and why?"* — tailored specifically for starting your investing journey!
- **Screens Built:** Investment Recommendation Page + Main Dashboard (planning mode).
- **Deliverables:**
  - Deterministic **Readiness Gate** (checks 6-month emergency fund & high-interest debt before suggesting equity).
  - Goal-Horizon Asset Allocation Engine (strictly blocking pure equity for ≤ 3-year short-term goals).
  - Shortlisted Direct-Growth candidate fund selector with plain-English deterministic rationale, risks, alternatives, and Conservative/Moderate/Aggressive projection bands.
  - Versioned `portfolio_recommendations` & `recommendation_history` (strictly isolated from actual holdings).
- **Verification Gate:** Automated tests verifying short-term goals never get pure equity, inadequate emergency fund triggers readiness warning, and hypothetical plans never appear in real holdings.

### Phase 4: Actual Portfolio Tracker, Manual Entry & XIRR Ledger
- **Goal:** Track real investments cleanly once you start investing, with exact Indian FIFO tax lots and XIRR.
- **Screens Built:** Main Dashboard (full portfolio mode), Portfolio Overview (Holdings + Ledger + SIP Manager + Watchlist).
- **Deliverables:**
  - Multi-portfolio support, immutable `portfolio_transactions` ledger (buy, sell, SIP, switch, split, bonus, dividend reinvest), duplicate-entry protection.
  - Deterministic FIFO `tax_lots` engine (STCG/LTCG holding clock per SIP tranche), exact `Decimal` Newton-Raphson **XIRR** calculator, unrealized/realized gains, goal-to-holding mapping.
  - Clean Watchlist module (strictly isolated from actual net worth).
  - Pluggable `PortfolioImporter` interface prepared for future CAS PDF / Broker CSV uploads.
- **Verification Gate:** Exhaustive edge-case math tests (partial redemptions, negative XIRR, cancelled SIPs, duplicate transactions, missing NAV holidays).

### Phase 5: Stock Intelligence & Corporate Announcements Engine
- **Goal:** Research Indian stocks with fundamental trend checks and official NSE filings—without falling for short-term price noise.
- **Screens Built:** Stock Explorer, Stock Analysis Detail Page.
- **Deliverables:**
  - `yfinance` cached EOD price & baseline fundamentals adapter + Official **NSE Corporate Announcements RSS** poller + **RBI DBIE** macro indicator loader.
  - TradingView price charts, multi-year financial statement trends, deterministic **Fundamental Red-Flag Detector** (CFO vs PAT divergence, rising leverage, margin squeeze).
  - Transparent `"Unavailable"` badges for missing free-tier fields (never fabricated).
- **Verification Gate:** Corporate-action split guard test (verifying splits don't trigger false crash alerts) + missing-field handling tests.

### Phase 6: Portfolio Optimizer, Continuous Monitoring & In-App Alerts
- **Goal:** Continuously watch tracked holdings and surface only meaningful, actionable 6-part alerts.
- **Screens Built:** Portfolio Monitoring & Rebalancer, Alerts & Notifications Center.
- **Deliverables:**
  - Portfolio Optimizer: overlap detection, sector/stock concentration checks, Regular-plan fee drag detector, allocation drift & rebalancing rupee simulator (with FIFO tax & exit-load estimates).
  - Scheduled monitoring sweeps (rolling underperformance, TER hikes, manager changes, stock deterioration, goal shortfalls).
  - Deduplicated 6-part Alert Engine (`Info`, `Warning`, `Critical`) with cooldown windows, snooze/dismiss, and In-App Notification Bell (plus pluggable `NotificationChannel` interface for future Email/Telegram).
- **Verification Gate:** Deduplication & cooldown tests, drift calculation tests, zero-spam verification.

### Phase 7: Hybrid AI Wealth Manager & Compliant Web Research Engine
- **Goal:** Natural-language wealth assistant grounded in verified backend tools + multi-source fact-checked research reports.
- **Screens Built:** AI Wealth Manager Chat Workspace, Research Reports view, AI Provider & Privacy Settings.
- **Deliverables:**
  - `LLMProvider` abstraction supporting **Google Gemini Free Tier**, **Groq Free Tier**, **Local Ollama**, and **Deterministic Offline Fallback**.
  - Mandatory `PIIScrubber` + 4 user-selectable Privacy Modes (`anonymized_cloud`, `ratio_only_cloud`, `local_only`, `disabled`).
  - Verified Tool-Calling Registry (AI invokes Profile, Goal Simulator, Portfolio Summary, MF Compare, and Readiness calculators — never guesses math).
  - Consented AI preference memory (`ai_user_memories`) + Compliant Web Research pipeline (Official RSS/filings + Tavily/SearXNG -> Facts / Opinions / Contradictions / AI Synthesis with clickable URLs).
- **Verification Gate:** PII scrubbing unit tests (proving zero email/name/PAN leaks to cloud payloads), offline fallback tests, citation schema validation tests.

### Phase 8: Financial Reports, Security Hardening, E2E Tests & Cloud Blueprint
- **Goal:** Polish the full 16-screen experience, verify end-to-end reliability, and prepare one-command cloud deployment.
- **Screens Built:** Financial Reports & Export Page, final UX polish across all 16 screens (responsive mobile check, Privacy Mask toggle, accessibility audit).
- **Deliverables:**
  - Exportable Portfolio Summary PDF/CSV, FIFO Capital Gains Estimate report, and local encrypted `pg_dump` backup script.
  - Playwright End-to-End tests covering full beginner journeys.
  - Production Dockerfiles + Render/Neon/Vercel/GitHub Actions cron configuration guide (ready whenever you choose to go live on the cloud).
- **Verification Gate:** Full CI suite green (unit + financial math + security + integration + E2E), security headers verified, backup/restore drill tested.
