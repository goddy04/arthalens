# Development Progress Tracker

**Project:** ArthaLens — AI-Powered Personal Wealth Management Platform (India)  
**Current Phase:** Phase 1 Complete — Ready for Phase 2 (Mutual Fund Data Engine, Explorer & Comparison)  
**Last Updated:** 2026-11-28

---

## Phase Checklist

- [x] **Architecture Step 1:** Product analysis, risk assessment, and essential clarifying decisions completed
- [x] **Architecture Step 2:** Verified research on Indian financial data sources, licensing/ToS, free-tier AI privacy & limits, free cloud hosting limits, and Indian tax/SEBI rules
- [x] **Architecture Step 3 & 4:** Complete system architecture designed, stress-tested via independent critique, and hardened
- [x] **Architecture Documentation Suite:** All 11 required design documents written in `docs/`
- [x] **Architecture Approval Gate:** Approved by user on 2026-11-28
- [x] **Phase 0:** Environment setup, PostgreSQL 17, FastAPI + Alembic, Next.js 15 skeleton, GitHub repo (`goddy04/arthalens`), all tests passing
- [x] **Phase 1:** Secure Auth (Argon2id + HttpOnly JWT + Rotating Refresh + CSRF + Audit), Financial Onboarding & Readiness Gate, Risk Tolerance Engine, Goal Planner & SIP Simulator (11 backend tests + frontend build green)
- [ ] **Phase 2:** Mutual Fund Data Engine, Explorer & Comparison
- [ ] **Phase 3:** Personalized Portfolio Builder (Readiness Gate + Hypothetical Plans)
- [ ] **Phase 4:** Actual Portfolio Tracker, Manual Ledger, FIFO Lots & XIRR
- [ ] **Phase 5:** Stock Intelligence, Fundamental Red Flags & NSE Announcements
- [ ] **Phase 6:** Portfolio Optimizer, Continuous Monitoring & In-App Alerts
- [ ] **Phase 7:** Hybrid AI Wealth Manager (PII-Scrubbed Cloud + Local Ollama + Offline Fallback) & Web Research Engine
- [ ] **Phase 8:** Financial Reports, Security Hardening, E2E Tests & Free Cloud Deployment Guide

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

## Next Steps

1. Start **Phase 2: Mutual Fund Data Engine, Explorer & Comparison**:
   - Create Alembic migration #2 for `data_sources`, `ingestion_runs`, `mutual_fund_schemes`, `mf_nav_history`, `mf_metrics_cache`, `mf_portfolio_holdings`, `benchmark_indices`, `benchmark_history`, and `tax_rules_config`.
   - Implement official **AMFI `NAVAll.txt`** daily sync + lazy-cached **MFapi.in** historical NAV backfill + Nifty TRI benchmark loader + pluggable AMC monthly portfolio Excel parser.
   - Build deterministic Mutual Fund Analytics (1Y/3Y/5Y/10Y CAGR, rolling returns, std dev, Sharpe, Sortino, max drawdown, pairwise portfolio overlap).
   - Build Mutual Fund Explorer, Fund Detail (with TradingView NAV chart & Freshness Badge), and 2–4 Fund Comparison screens.
