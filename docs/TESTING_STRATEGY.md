# Testing & Reliability Strategy

> **Beginner Note:** In normal websites, a tiny bug might align a button wrong. In a **financial app**, a tiny bug can report a +40% return when you actually lost money, or double-count a SIP! Automated tests are small safety programs we write alongside our code that automatically verify every formula, security guard, and edge case every single time we make a change.

---

## 1. Testing Pyramid & Tools (100% Free & Open-Source)

| Test Layer | Tooling | What It Verifies | When It Runs |
| :--- | :--- | :--- | :--- |
| **1. Financial Math Unit Tests** *(Highest Priority)* | `pytest` + `hypothesis` (property-based testing) | Exact `Decimal` precision for XIRR, CAGR, SIP compounding, inflation, FIFO tax lots, rolling returns, Sharpe, Sortino, Max Drawdown, Overlap %. | After every math edit |
| **2. Domain & Security Unit Tests** | `pytest` | Readiness Gate rules, Short-term no-equity guard, PII Scrubber (zero leakage), Argon2id hashing, CSRF/JWT token rotation, Alert cooldown deduplication. | Every commit / phase |
| **3. API & Database Integration Tests** | `pytest` + `httpx.AsyncClient` + dedicated test PostgreSQL DB | Full request -> FastAPI -> SQLAlchemy -> Postgres -> response flow, schema constraints, atomic transactions, IDOR isolation (User A blocked from User B). | Every phase |
| **4. Data Pipeline & Background Job Tests** | `pytest` + mocked HTTP fixtures (`respx`) | AMFI `NAVAll.txt` parser, malformed row rejection, corporate-action split guard, Procrastinate retry & idempotency, staleness tagging. | Every data pipeline change |
| **5. Frontend Component & Logic Tests** | `Vitest` + React Testing Library | INR currency formatting (`₹1,25,000`), Privacy Mask toggle, Freshness Badge rendering, onboarding form Zod validation, empty/error states. | Every UI phase |
| **6. End-to-End (E2E) Browser Tests** | `Playwright` | Full real-browser flows: Register -> Onboarding -> Create Goal -> Generate Proposal -> Add Manual SIP -> View XIRR -> Ask AI Assistant. | Before completing major milestones |

---

## 2. Mandatory Financial Edge-Case Test Matrix

We explicitly test every realistic failure and messy real-world financial scenario before calling any feature "done":

| Edge Case | Expected System Behavior (Verified by Automated Test) |
| :--- | :--- |
| **Missing NAV on Weekends / Market Holidays** | Valuation carries forward the last official trading-day NAV, sets `valued_as_of` accurately, and never marks a Sunday as "missing error". |
| **Stale NAV (> 5 business days old)** | Valuation still computes cleanly using last known NAV AND surfaces `freshness: "stale"` warning badge in API & UI. |
| **Incorrect / Corrupted Market Feed (NAV ≤ 0 or `NaN`)** | Ingestion validator rejects the bad row, logs an `ingestion_runs` error, and retains the previous verified NAV — never overwrites good data with `0`. |
| **Stock Split / Bonus (e.g., 50% overnight drop)** | Monitoring engine cross-checks `corporate_announcements`; recognizes corporate action instead of firing a false "Critical Stock Crash" alert. |
| **Duplicate Transaction Submission** | Rejected via idempotency key / duplicate detector (`409 Conflict`) so double-clicking "Save SIP" never doubles invested capital. |
| **Selling More Units Than Owned** | Blocked at validation (`422`) with exact available unit count shown. |
| **Partial Redemption Across Multiple SIP Tranches** | FIFO engine consumes oldest `tax_lots` first, correctly splitting gains into STCG (≤ 12m) vs LTCG (> 12m) for equity funds. |
| **SIP Cancellation / Pause Mid-Year** | Stops future expected SIP contributions in goal projections while preserving all historical completed transactions in XIRR. |
| **Negative Returns / Market Drawdowns** | XIRR solver handles negative IRRs smoothly without crashing or dividing by zero; Max Drawdown computes exact peak-to-trough % loss. |
| **Very Short Holding Period (< 30 days) XIRR** | Displays `"Absolute Return (Annualized XIRR misleading for < 30 days)"` instead of absurd annualized numbers like `+8,400%`. |
| **Missing Stock Fundamental Metric (e.g., ROCE = None)** | Stored as `NULL`, serialized as `null`, rendered as `"Unavailable"` — never replaced with `0.0` (which would distort averages!). |
| **Hypothetical vs. Actual Isolation Test** | Generating 5 hypothetical portfolio plans leaves `portfolio_holdings` and actual net worth strictly unchanged (`₹0.00`). |
| **External AI & Internet Down** | Dashboard, Goal Planner, MF Analytics, Portfolio Valuation, and AI Chat (via Deterministic Fallback) all continue operating without HTTP `500` errors. |
| **Database Interruption** | API returns clean `503 Service Unavailable` with human-readable error envelope (no stack trace leakage), and transactions roll back atomically leaving zero half-written lots. |

---

## 3. Verification Discipline

- **Golden Reference Datasets:** Financial math tests cross-check our XIRR, CAGR, Sharpe, and FIFO outputs against independently calculated Excel (`XIRR()`) and standard quantitative finance reference vectors.
- **No Silent Greenwashing:** A phase is marked `Completed` in `DEVELOPMENT_PROGRESS.md` only after running and observing passing tests for every new feature and edge case in that phase.
