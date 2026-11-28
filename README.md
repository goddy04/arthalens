# ArthaLens — AI-Powered Personal Wealth Management Platform (India)

> **Status:** Architecture & Blueprint Phase Complete — Awaiting Approval Before Implementation  
> **Operating Cost Target:** ₹0 / month (Local-First on Windows, Free-Tier Cloud Ready)

ArthaLens is a transparent, deterministic-first personal wealth planning, research, and portfolio tracking platform designed specifically for Indian retail investors.

---

## Architecture & Design Documentation

Before writing any application code, the complete engineering blueprint has been documented across 11 core guides:

| # | Document | What It Covers |
| :---: | :--- | :--- |
| 1 | [Product Requirements](docs/PRODUCT_REQUIREMENTS.md) | Vision, 9 core user questions, all 16 screens, functional & non-functional rules |
| 2 | [System Architecture](docs/SYSTEM_ARCHITECTURE.md) | System diagram, tech stack choices, frontend/backend/worker/cloud architecture & self-review hardening log |
| 3 | [Database Schema](docs/DATABASE_SCHEMA.md) | ERD diagram, 30+ normalized PostgreSQL tables, exact `NUMERIC` precision, strict isolation of real holdings vs hypotheticals |
| 4 | [API Specification](docs/API_SPECIFICATION.md) | REST `/api/v1` endpoints, HttpOnly cookie auth, decimal-string serialization, freshness envelopes |
| 5 | [Financial Data Sources](docs/FINANCIAL_DATA_SOURCES.md) | All 7+ ingestion pipelines, verified licenses & ToS limits, freshness rules, honest free-tier gaps |
| 6 | [AI Architecture](docs/AI_ARCHITECTURE.md) | Deterministic math vs AI boundary, Gemini/Groq/Ollama/Offline abstraction, PII Scrubber, grounded tool calling, Web Research |
| 7 | [Security Design](docs/SECURITY_DESIGN.md) | Argon2id auth, token rotation, CSRF, OWASP defenses, zero-credential guarantee, encryption & backups |
| 8 | [Cost Analysis](docs/COST_ANALYSIS.md) | Verified ₹0 local & cloud breakdown, free-tier traps avoided, future commercial upgrade path |
| 9 | [Development Roadmap](docs/DEVELOPMENT_ROADMAP.md) | 8 vertical, independently testable build phases (Phase 0 -> Phase 8) |
| 10 | [Testing Strategy](docs/TESTING_STRATEGY.md) | Testing pyramid & mandatory financial edge-case test matrix (XIRR, FIFO, splits, stale data) |
| 11 | [Beginner's Guide](docs/BEGINNER_GUIDE.md) | Plain-English mental model, software & Indian FinTech glossary, workspace guide |
| — | [Development Progress](DEVELOPMENT_PROGRESS.md) | Living phase tracker, decision log, and next steps |

---

> **Educational & Regulatory Notice:** ArthaLens is built initially for personal financial education, research, and portfolio tracking. It is **not** a SEBI-Registered Investment Adviser (RIA), does not execute transactions or handle funds, and never guarantees investment returns.
