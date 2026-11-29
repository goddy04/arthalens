# Development Progress Tracker

**Project:** ArthaLens — AI-Powered Personal Wealth Management Platform (India)  
**Current Phase:** All Roadmap Phases (0–8) Complete — Full Production-Quality V1 Ready!  
**Last Updated:** 2026-11-28

---

## Phase Checklist

- [x] **Architecture Step 1:** Product analysis, risk assessment, and essential clarifying decisions completed
- [x] **Architecture Step 2:** Verified research on Indian financial data sources, licensing/ToS, free-tier AI privacy & limits, free cloud hosting limits, and Indian tax/SEBI rules
- [x] **Architecture Step 3 & 4:** Complete system architecture designed, stress-tested via independent critique, and hardened
- [x] **Architecture Documentation Suite:** All 11 required design documents written in `docs/`
- [x] **Architecture Approval Gate:** Approved by user on 2026-11-28
- [x] **Phase 0:** Environment setup, PostgreSQL 17, FastAPI + Alembic, Next.js 15 skeleton, GitHub repo (`goddy04/arthalens`), all tests passing
- [x] **Phase 1:** Secure Auth (Argon2id + HttpOnly JWT + Rotating Refresh + CSRF + Audit), Financial Onboarding & Readiness Gate, Risk Tolerance Engine, Goal Planner & SIP Simulator
- [x] **Phase 2:** Mutual Fund Data Engine (Official AMFI `NAVAll.txt` sync — 14,245 live schemes + lazy-cached MFapi.in history + AMC Excel/CSV holdings parser + Indian tax rules), Deterministic Quant Engine (CAGR, 3Y rolling, Sharpe, Sortino, Max Drawdown, Overlap %), MF Explorer, Fund Detail & Comparison UI
- [x] **Phase 3:** Personalized Portfolio Builder (physically isolated hypothetical plans, Readiness Gate + Horizon × Risk matrix, live AMFI Direct Growth shortlisting, version history, Main Dashboard & Recommendations UI)
- [x] **Phase 4:** Actual Portfolio Tracker, Manual Transaction Ledger, Indian FIFO Tax Lots, Exact XIRR Solver, SIP Manager & Watchlist
- [x] **Phase 5:** Stock Intelligence (cached personal `yfinance` EOD & TTM fundamentals, Official NSE Corporate Announcements RSS with XXE-safe `defusedxml`, Fundamental Red-Flag Detector & Corporate Action Split Guard, Stock Explorer & Analysis UI)
- [x] **Phase 6:** Portfolio Optimizer, Continuous Monitoring, Rebalance Preview & Deduplicated 6-Part Alerts + In-App Notifications
- [x] **Phase 7:** Hybrid AI Wealth Manager (Local Ollama + Free Gemini/Groq + Deterministic Offline Fallback, PII Scrubber & 4 Privacy Modes, Verified Backend Tool Bridge, Consented Memory) & Compliant Structured Web Research Engine
- [x] **Phase 8:** Financial Reports (CSV Portfolio Export with formula-injection protection + Indian FIFO STCG/LTCG Tax-Lot Report), Settings & Privacy UI, OWASP Security Headers, and Production Dockerfiles (33 backend tests + 4 frontend unit tests + full Next.js build green)
- [x] **Phase 9–11:** Goal-linked portfolio transactions + "Other Investments" tracking, 5-metric Corpus-Based Goal Projections & active recurring SIP schedules, 1Y/3Y/5Y Rolling Returns engine, and Category-Specific Mutual Fund Evaluation (`scoring.py` — separate models for Index, Active Equity, Debt, Gold, Hybrid)
- [x] **Phase 12:** Portfolio Overlap Analyzer (`overlap_analyzer.py`), Objective AMC-Agnostic Eligibility Filter & Portfolio-Level Combination Selector (`portfolio_selector.py`), `mf_portfolio_holdings.market_cap_bucket` + `portfolio_recommendations.diversification_json` (Migration #12), and **Portfolio Diversification Analysis** UI on `/recommendations` (53 backend tests + 4 frontend unit tests + full Next.js build green)

---

## Key Architectural Decisions Logged

| Date | Decision | Rationale |
| :--- | :--- | :--- |
| 2026-11-28 | **Local-first (Windows), Cloud-ready** | Zero cloud limits & max privacy during development; identical env vars & Postgres SQL allow seamless future migration to Vercel + Render + Neon at ₹0/mo. |
| 2026-11-28 | **Next.js (TypeScript) + Python FastAPI Modular Monolith** | Python dominates exact-decimal FinTech math, Excel/PDF parsing, and AI SDKs; Next.js + Tailwind + shadcn/ui delivers a clean, accessible 16-screen UI; avoids microservice bloat. |
| 2026-11-28 | **PostgreSQL 16+ with Procrastinate (Zero Redis)** | Exact `NUMERIC` precision for money/NAVs, strict relational isolation of actual holdings vs hypothetical plans, and native Postgres job queue eliminates Redis completely. |
| 2026-11-28 | **Neon Free Tier over Render Free Postgres / Supabase** | Render Free Postgres expires after 30 days; Supabase pauses after 7 idle days. Neon gives 1 GB with seamless auto-wake and no 30-day deletion. Curated history keeps DB < 400 MB. |
| 2026-11-28 | **Hybrid AI + Mandatory PII Scrubber + Offline Fallback** | Verified Google Gemini Free Tier retains prompts for training; PII Scrubber + Ratio Mode + Local Ollama protects user privacy, while Deterministic Fallback guarantees 100% uptime without AI. |
| 2026-11-28 | **Planning-First + Manual Entry Build Order** | User has not started investing yet; Onboarding, Readiness Gate, Goal Planning, MF Explorer, and Portfolio Builder come first, followed by manual portfolio tracking, stocks, monitoring, and AI. |

---

## Known Risks & Constraints Being Tracked

1. **Personal/Non-Commercial Data Licenses:** AMFI portal feeds, MFapi.in, Nifty TRI CSVs, and `yfinance` are strictly for personal, non-commercial use. Commercial launch later requires swapping provider adapters to licensed feeds + SEBI RIA legal review.
2. **AMC Monthly Portfolio Excel Diversity:** Top 10–12 AMCs automated first via pluggable parsers + UI Excel upload fallback; unparsed schemes transparently show `"Unavailable"`.
3. **Free Indian Stock Fundamentals Gaps:** Missing ratios from `yfinance` stored as `NULL` and clearly labeled `"Unavailable"` rather than fabricated.

---

## Next Steps (Optional Future Enhancements)

1. Configure an optional free AI provider in `backend/.env` (Local Ollama, Gemini Free Tier, or Groq Free Tier) — the app already works 100% via the Deterministic Offline Engine with zero keys!
2. Once you begin investing via Groww/Zerodha/MFCentral, add the optional CAS PDF / Broker CSV importer on top of the Phase 4 ledger.
3. When ready to access from your phone anywhere, deploy at ₹0/month using Vercel Hobby + Render Free + Neon PostgreSQL Free + GitHub Actions Cron (per `docs/COST_ANALYSIS.md`).
