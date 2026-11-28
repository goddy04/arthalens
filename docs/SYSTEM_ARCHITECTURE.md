# System Architecture

> **Beginner Note:** Think of this application like a well-organized restaurant:
> - The **Frontend (Next.js)** is the dining room and menu you see and interact with in your browser.
> - The **Backend (FastAPI)** is the kitchen where all the real financial math, security checks, and rules happen.
> - The **Database (PostgreSQL)** is the organized pantry and ledger book storing every figure safely.
> - The **Background Worker (Procrastinate)** is the prep chef working quietly behind the scenes to fetch daily NAVs and check for alerts without slowing down your screen.
> - The **AI Layer** is a knowledgeable waiter/analyst who reads verified numbers from the kitchen and explains them to you in plain English—never making up ingredients on its own!

---

## 1. High-Level System Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["User Browser (Laptop / Mobile)"]
        UI["Next.js Web App (TypeScript + Tailwind + shadcn/ui)"]
        Charts["Charts: Recharts + TradingView Lightweight"]
        State["State: TanStack Query + Zustand"]
    end

    subgraph Backend["FastAPI Modular Monolith (Python 3.12+)"]
        API["REST API Layer (Pydantic v2 + Auth Middleware + Rate Limiter)"]

        subgraph CoreModules["Deterministic Core Modules (Zero AI Guesswork)"]
            AuthMod["Auth & RBAC"]
            ProfileMod["Profile & Risk Engine"]
            GoalMod["Goal & Horizon Engine"]
            MathMod["FinTech Math Engine (Decimal XIRR, FIFO, Ratios)"]
            PlannerMod["Portfolio Builder & Optimizer"]
            PortfolioMod["Real Portfolio Ledger"]
            MonitorMod["Monitoring & Alert Engine"]
        end

        subgraph DataAndAI["Intelligence & Ingestion Modules"]
            IngestMod["Data Ingestion Hub (Pluggable Providers)"]
            ResearchMod["Web Research & Fact-Check Engine"]
            AIMgr["AI Wealth Manager + PII Scrubber + Tool Bridge"]
        end
    end

    subgraph Storage["Data & Job Layer (Zero Redis Needed)"]
        PG[("PostgreSQL 16+ (Primary DB + Procrastinate Job Queue)")]
        Files["Local / Object Storage (Uploaded CSVs, AMC Sheets, Reports)"]
    end

    subgraph External["External Providers (Pluggable & Replaceable)"]
        FinData["Official & Free Indian Data (AMFI, MFapi, NSE RSS, RBI DBIE, Nifty TRI, yfinance)"]
        CloudAI["Free Cloud AI (Gemini Flash / Groq) - PII Scrubbed"]
        LocalAI["Local AI (Ollama on Your PC) - 100% Private"]
        WebSearch["Web Discovery (Official RSS + Tavily Free / SearXNG)"]
    end

    UI <-->|"HTTPS / JSON + HttpOnly Cookies"| API
    API --> CoreModules
    API --> DataAndAI
    CoreModules <--> PG
    IngestMod <--> PG
    IngestMod <--> Files
    ResearchMod <--> PG
    AIMgr <-->|"Calls Verified Calculators"| CoreModules
    AIMgr <--> PG

    IngestMod -->|"Polite Scheduled Sync"| FinData
    ResearchMod -->|"Compliant Fetch"| WebSearch
    AIMgr -->|"Anonymized Context"| CloudAI
    AIMgr -->|"Full Local Context"| LocalAI
```

---

## 2. Technology Stack & Decision Rationale

We evaluated multiple real-world alternatives and selected each technology specifically for **financial accuracy, beginner clarity, ₹0 operating cost, and zero vendor lock-in**.

### 2.1 Frontend Stack

| Layer | Chosen Technology | Alternatives Evaluated | Why We Chose It |
| :--- | :--- | :--- | :--- |
| **Framework** | **Next.js (App Router) + React 19** | Vite + React SPA, Remix, SvelteKit | Built-in file-based routing cleanly maps to our 16 screens; strong security middleware; effortless deployment to Vercel or Cloudflare Pages later; massive documentation for beginners. |
| **Language** | **TypeScript (Strict Mode)** | Plain JavaScript | Catches mismatches (like passing a string `"₹5000"` where a number is expected) *before* code runs — critical in financial interfaces. |
| **Styling & UI** | **Tailwind CSS + shadcn/ui** | Material UI (MUI), Ant Design, Chakra UI | `shadcn/ui` copies accessible, unstyled Radix components into our project so we can design a calm, bespoke premium FinTech aesthetic instead of looking like a generic admin panel. |
| **Server State** | **TanStack Query (React Query)** | Redux Toolkit, SWR | Automatically handles API loading spinners, error retries, background refetching, and client caching cleanly with minimal boilerplate. |
| **UI State** | **Zustand** | Redux, React Context | Tiny, beginner-friendly store used *only* for lightweight UI preferences (sidebar state, fund comparison basket, privacy amount-masking toggle). |
| **Forms & Validation** | **React Hook Form + Zod** | Formik, manual React state | Fast, zero unnecessary re-renders, and Zod validates onboarding/transaction forms before they even hit the server. |
| **Charting** | **Recharts (MIT) + TradingView Lightweight Charts (Apache 2.0)** | Apache ECharts, Chart.js | **Recharts** makes dashboard donuts, goal projection curves, and allocation bars effortless in React JSX with zero license strings. **TradingView Lightweight Charts** (~35 KB) smoothly zooms across 10 years of daily NAV & stock price candles *(we will include the required TradingView attribution footer)*. |

### 2.2 Backend Stack

| Layer | Chosen Technology | Alternatives Evaluated | Why We Chose It |
| :--- | :--- | :--- | :--- |
| **Framework & Language** | **Python 3.12+ with FastAPI** | Node.js (Express/NestJS), Django, Go | Python is the gold standard for **quantitative finance** (`Decimal`, `numpy`, `pandas`, `scipy`), **Excel/PDF parsing** (AMC monthly portfolios & CAS PDFs), and **AI SDKs**. FastAPI adds high async performance, strict **Pydantic v2** data validation, and interactive `/docs` API testing out of the box. |
| **Architecture Style** | **Modular Monolith** | Microservices, Serverless-only | Microservices add network latency, deployment complexity, and debugging pain for a solo builder. A **Modular Monolith** puts all 12 cleanly separated business modules in one easy-to-run backend, with strict internal interfaces so any module *could* be split later if needed. |
| **ORM & Migrations** | **SQLAlchemy 2.0 (Async) + Alembic** | Prisma, Django ORM, Raw SQL | Industry-standard async PostgreSQL support, safe parameterized queries (blocks SQL injection), and version-controlled database migrations via Alembic. |
| **Background Queue & Scheduler** | **Procrastinate (PostgreSQL-backed)** | Celery + Redis, Dramatiq + Redis, APScheduler | **Avoids Redis completely!** Procrastinate uses PostgreSQL `LISTEN/NOTIFY` and `SKIP LOCKED` for reliable async background jobs, retries, and periodic schedules—saving RAM locally and eliminating paid Redis bills in the cloud. |
| **HTTP Client** | **httpx (Async)** | `requests`, `aiohttp` | Modern async client with strict timeouts, retry backoff, and clean streaming for market feeds and AI APIs. |

### 2.3 Database & Storage Stack

| Layer | Chosen Technology | Alternatives Evaluated | Why We Chose It |
| :--- | :--- | :--- | :--- |
| **Primary Database** | **PostgreSQL 16+** | SQLite, MySQL, MongoDB | Strict ACID compliance, exact `NUMERIC` types for money/NAVs, full-text search across 14,000+ schemes, JSONB for structured audit/research metadata, and native support for Procrastinate jobs. |
| **Local Dev Setup** | **Docker Compose (1 Postgres container)** or Native Windows PostgreSQL | Cloud-only DB during dev | Zero internet dependency while developing, zero cloud storage caps, instant resets and local encrypted backups. |
| **Future Free Cloud DB** | **Neon PostgreSQL (Free Tier)** | Supabase Free Tier, Render Free Postgres | Neon offers **1 GB storage**, 100 CU-hours/month, auto-wakes on query in milliseconds, and **does not expire after 30 days** (unlike Render Free Postgres) or require manual unpausing after 7 idle days (unlike Supabase). Still 100% standard PostgreSQL—zero vendor lock-in! |

---

## 3. Frontend Architecture Details

### 3.1 Directory & Component Organization
```text
frontend/src/
├── app/
│   ├── (public)/              # Landing, Login, Register (No sidebar)
│   ├── (app)/                 # Authenticated shell (Sidebar + Topbar + Privacy toggle)
│   │   ├── dashboard/
│   │   ├── onboarding/
│   │   ├── ai-manager/
│   │   ├── portfolio/
│   │   ├── mutual-funds/      # Explorer, [schemeCode], compare/
│   │   ├── stocks/            # Explorer, [symbol]
│   │   ├── goals/
│   │   ├── recommendations/
│   │   ├── monitoring/
│   │   ├── alerts/
│   │   ├── reports/
│   │   └── settings/
│   └── layout.tsx
├── components/
│   ├── ui/                    # Reusable shadcn/ui primitives (Button, Card, Dialog, Table)
│   ├── charts/                # Dynamic client-only chart wrappers (ssr: false)
│   ├── finance/               # CurrencyDisplay (INR ₹ formatting + Privacy Mask), FreshnessBadge, RiskometerPill
│   └── layout/                # Navigation, MobileDrawer, DisclaimerBanner
├── features/                  # Feature-scoped hooks, schemas, API functions
├── lib/                       # api-client.ts, formatters.ts (Indian lakh/crore formatting), constants.ts
└── stores/                    # Zustand UI stores (comparison basket, privacy mask)
```

### 3.2 Key Frontend Engineering Patterns
- **Indian Number Formatting (`en-IN`):** Dedicated formatter rendering `₹1,25,000` (lakhs/crores, never Western millions/billions), signed gains (`+₹12,450 (+14.2%)`), and exact decimal strings received from the backend.
- **Privacy Shield Toggle:** A single eye icon in the top navigation bar blurs/masks all personal rupee amounts (`₹ •••••`) while keeping percentages visible.
- **Data Freshness Badges:** Every price/NAV widget displays a color-coded pill (`Current`, `EOD Delayed`, `Stale > 3 days`) plus a hover tooltip showing exact source and timestamp.
- **Resilient Loading & Error Handling:** Every widget uses skeleton loaders (no jarring layout shifts), per-section React Error Boundaries (so a chart failing never crashes the whole dashboard), and clear human-readable empty states (critical since you are starting before making your first investment!).
- **Caching Strategy (TanStack Query):**
  - User profile & goals: `staleTime: 5 min` (invalidated immediately on mutation).
  - Mutual fund master list & scheme details: `staleTime: 60 min`.
  - Portfolio valuation & alerts: `staleTime: 2 min`, manual "Refresh Data" button available.

---

## 4. Backend Architecture Details

### 4.1 Layered Architecture Inside Every Module
Every domain module in `backend/app/modules/<module_name>/` follows four strict layers so business logic is never duplicated or tangled with web code:

```text
Router (HTTP endpoints, auth guards, Pydantic schemas)
  ↓
Service (Orchestration, transaction boundaries, audit logging)
  ↓
Domain / Engine (Pure deterministic math & rules — zero DB/HTTP imports, 100% unit-testable!)
  ↓
Repository (SQLAlchemy async queries, strict user_id row filtering)
```

### 4.2 Service Boundaries (12 Modules)
1. **`auth`**: User registration, Argon2id hashing, HttpOnly JWT + rotating refresh tokens, logout/revocation, RBAC.
2. **`profile`**: Financial profile, income/expenses, liabilities, emergency fund adequacy, risk tolerance scoring.
3. **`goals`**: Goal CRUD, Indian inflation compounding, short/medium/long horizon rules, required SIP & funding gap math.
4. **`market_data`**: Pluggable provider adapters (AMFI, MFapi, AMC portfolios, Nifty TRI, yfinance, NSE RSS, RBI DBIE), validation, staleness tracking.
5. **`mf_intelligence`**: Trailing & rolling returns, volatility, Sharpe/Sortino, max drawdown, alpha/beta, overlap calculation, multi-fund suitability comparison.
6. **`stock_intelligence`**: Valuation & quality metrics, multi-year financial trend checks, fundamental red-flag detector, corporate action filtering.
7. **`planner`**: Readiness gate, asset allocation engine, candidate fund shortlisting, Conservative/Moderate/Aggressive projection engine, portfolio optimizer & rebalance calculator.
8. **`portfolio`**: Actual investment ledger (strictly isolated from watchlists & recommendations), manual transactions, SIP tracking, FIFO capital-gains tax lots, XIRR/CAGR engine, future CAS/CSV importer interface.
9. **`monitoring`**: Scheduled portfolio health evaluators, drift detection, deduplicated 6-part alert generator, in-app notification center + extensible `NotificationChannel` interface.
10. **`research`**: Compliant web & official-filing research pipeline, contradiction detector, structured Fact/Opinion/AI Interpretation report builder.
11. **`ai_manager`**: Provider-agnostic LLM router (Gemini/Groq/Ollama/Offline Fallback), PII Scrubber, deterministic tool-calling registry, conversation & consented memory store.
12. **`audit`**: Immutable audit trail, structured JSON logging (`structlog`), health & readiness endpoints.

### 4.3 Background Processing & Notification Architecture
- **Local Mode:** A single lightweight `procrastinate` worker process runs alongside FastAPI, executing periodic jobs:
  - Daily (11:30 PM IST, Mon–Fri): AMFI `NAVAll.txt` sync + Portfolio Valuation snapshot.
  - Daily (6:00 PM IST, Mon–Fri): Tracked Stock EOD sync + NSE Corporate Announcements RSS poll.
  - Weekly (Sunday 2:00 AM IST): Rolling return & risk-ratio recalculation + Portfolio Monitoring Alert sweep.
  - Monthly (12th of month): Check for newly published AMC monthly portfolio disclosures & RBI macro updates.
- **Cloud Free-Tier Mode (Zero Always-On Worker Needed):** Because free web services sleep after 15 minutes, scheduled jobs can be triggered via **GitHub Actions Cron** calling HMAC-signed internal job endpoints (`POST /internal/jobs/{job_name}`) with idempotency keys so duplicate triggers never corrupt data.
- **Notification Pipeline:** Every triggered `portfolio_alert` passes through a deduplication check (`dedupe_key` + cooldown period) and writes to the `notifications` table (displayed in the in-app bell drawer). Behind the scenes, `NotificationDispatcher` uses a clean `NotificationChannel` interface—shipping `InAppChannel` in V1, with `EmailChannel` (Brevo/Resend free tier) and `TelegramChannel` pluggable later without touching monitoring logic.

---

## 5. Deployment Architecture (Local-First → Free Cloud Ready)

```mermaid
flowchart LR
    subgraph Local["Phase A: Local Windows PC (₹0, Unlimited, Private)"]
        LNext["Next.js Dev / Prod (:3000)"]
        LAPI["FastAPI Uvicorn (:8000)"]
        LWork["Procrastinate Worker"]
        LPG[("Local PostgreSQL (:5432)")]
        LOllama["Optional Local Ollama (:11434)"]
        LNext --> LAPI
        LAPI --> LPG
        LWork --> LPG
        LAPI --> LOllama
    end

    subgraph Cloud["Phase B: Future Free Cloud Deployment (₹0/month)"]
        CFront["Vercel Hobby / Cloudflare Pages (Next.js)"]
        CBack["Render Free Web Service (FastAPI Docker)"]
        CDB[("Neon PostgreSQL Free Tier (1 GB)")]
        CGHA["GitHub Actions Cron (Daily Sync Triggers)"]
        CFront -->|"HTTPS"| CBack
        CBack -->|"SSL Pool"| CDB
        CGHA -->|"Signed Webhook"| CBack
    end

    Local -.->|"Same Dockerfiles & Env Vars"| Cloud
```

Because both environments use **identical environment variables, PostgreSQL SQL, and Dockerfiles**, migrating from your Windows PC to the cloud later requires **configuration changes only — zero code rewrites**.

---

## 6. Step 4: Independent Architecture Critique & Hardening Log

Before finalizing this blueprint, we performed an adversarial architectural review to expose flaws, bottlenecks, free-tier traps, security holes, and regulatory risks—and fixed every single one directly in this design:

| # | Risk Category | Weakness Identified in Initial Draft | Hardened Architectural Fix |
| :--- | :--- | :--- | :--- |
| 1 | **Free-Tier DB Storage Cap** | Storing 10 years of daily NAV for all ~14,000 AMFI schemes (~35M rows) requires 3–4 GB, breaking Neon's 1 GB and Supabase's 500 MB free tiers. | Store **latest NAV** for all schemes (~2 MB) and store **full multi-year history** only for a curated ~500 active Direct Growth universe + any scheme the user views/tracks/holds (keeping total DB < 400 MB). Prune old job logs automatically. |
| 2 | **Cloud Cold-Start Breaking Cron Jobs** | Render Free Web Services sleep after 15 minutes of inactivity, causing in-process schedulers to miss nightly AMFI NAV syncs. | Use Procrastinate locally and support **GitHub Actions Cron** hitting HMAC-signed, idempotent FastAPI job endpoints when deployed on free cloud tiers. |
| 3 | **Render Free Postgres 30-Day Expiry** | Render's free PostgreSQL database deletes data after 30 days—catastrophic for a personal financial ledger! | Explicitly standardize on **Local PostgreSQL** (Phase A) and **Neon PostgreSQL Free Tier** (Phase B — no 30-day expiry, no 7-day manual pause). Include automated local `pg_dump` backups. |
| 4 | **Cloud AI Privacy Leakage** | Verified in Step 2: **Google Gemini Free Tier** retains prompts and may use them to train models. Sending raw personal wealth data is unsafe. | Mandatory **PII Scrubber** before any cloud LLM call, explicit Privacy Mode warning in UI, optional **Ratio/Bucket Mode** (sends anonymized % and bands instead of exact personal rupees), and first-class **Local Ollama** support. |
| 5 | **Floating-Point Money Bugs** | Standard Python `float` and JavaScript `number` cause rounding errors (e.g., `0.1 + 0.2 = 0.30000000000000004`), breaking unit/FIFO reconciliation. | Enforce PostgreSQL `NUMERIC(18, 4)` (money) and `NUMERIC(18, 6)` (NAV/units), Python `decimal.Decimal` in all math engines, and decimal-string serialization over JSON APIs. |
| 6 | **False Stock Crash Alerts on Splits/Bonuses** | A 1:2 stock split cuts the market price by 50% overnight—naive monitoring would fire a terrifying "Critical Crash Alert". | Cross-check single-day >20% stock moves against **NSE Corporate Announcements RSS** (splits, bonuses, demergers) before firing price-anomaly alerts, and tag unverified spikes clearly. |
| 7 | **AMC Portfolio Parser Fragility** | 44 Indian AMCs publish monthly holdings Excel files with inconsistent headers; trying to automate all 44 upfront would stall development. | Build a **pluggable AMC parser registry** starting with top 10–12 AMCs + clean manual Excel upload + honest `"Holdings disclosure unavailable"` UI state when unparsed. |
| 8 | **Alert Fatigue** | Daily monitoring checks would spam identical warnings every day a fund lags its benchmark. | Enforce deterministic `dedupe_key`, configurable **cooldown windows** (e.g., 14–30 days unless severity escalates), and explicit `Acknowledge` / `Snooze` actions. |
| 9 | **SEBI Regulatory Boundary** | Phrasing outputs as personalized "Buy/Sell Advice" risks SEBI Investment Adviser violations if ever opened to external users. | Enforce "Educational Analysis & Hypothetical Model Allocation" framing across schema, UI copy, and AI system prompts; zero automatic trade execution; explicit non-SEBI-IA disclosure. |
| 10 | **Beginner Setup Friction** | Requiring Redis, Nginx, Celery, and multiple brokers overwhelms a first-time developer on Windows. | Eliminated Redis and microservices completely. Local setup needs only **PostgreSQL + Python + Node.js** (and optional Ollama). |

---

## 7. Why This Architecture Is the Best Fit

1. **Right Tool for FinTech**: Python + PostgreSQL handles exact decimal finance math, Excel/PDF parsing, and AI orchestration far more cleanly than an all-JavaScript stack, while Next.js + TypeScript delivers a responsive, modern web experience.
2. **True ₹0 Cost Without Traps**: Eliminating Redis, avoiding 30-day-expiry databases, capping historical DB footprint under 400 MB, and supporting Hybrid Cloud/Local AI means zero hidden bills.
3. **Beginner-Friendly, Production-Grade**: One modular backend, one database, clear folder boundaries, and auto-generated API docs make the system easy to learn without sacrificing security or scalability.
4. **Trustworthy by Construction**: Physical separation of real holdings vs hypothetical plans, deterministic math decoupled from AI prose, and provenance timestamps on every data point make it safe for real financial decisions.
