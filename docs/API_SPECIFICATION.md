# API Specification

> **Beginner Note:** An **API (Application Programming Interface)** is the structured menu of requests the Frontend sends to the Backend. Every URL below starts with `/api/v1` (versioned so future updates won't break existing screens). FastAPI also automatically generates an interactive testing playground at `http://localhost:8000/docs` so you can inspect and test every endpoint visually!

---

## 1. API Design Conventions

### 1.1 Standard Response Envelope
Every successful JSON response returns structured data plus optional `meta` (including data provenance & freshness wherever market data is involved):

```json
{
  "data": { "...": "..." },
  "meta": {
    "request_id": "req_9f2a8c1d",
    "timestamp": "2026-11-28T07:30:00Z",
    "data_provenance": {
      "source": "AMFI Official Daily NAV",
      "as_of_date": "2026-11-27",
      "freshness": "current",
      "reliability": "official_primary"
    }
  }
}
```

### 1.2 Standard Error Envelope
Every error returns an appropriate HTTP status code (`400`, `401`, `403`, `404`, `409`, `422`, `429`, `500`, `503`) with a beginner-friendly message and machine-readable code — **never leaking raw stack traces or database errors**:

```json
{
  "error": {
    "code": "INSUFFICIENT_HOLDING_UNITS",
    "message": "You cannot record a sale of 150 units because you currently hold 100 units in this portfolio.",
    "details": { "available_units": "100.000000", "requested_units": "150.000000" },
    "request_id": "req_4b12e8aa"
  }
}
```

### 1.3 Money & Decimal Serialization Rule
- All monetary values, NAVs, and unit quantities are serialized as **decimal strings** (e.g., `"125430.50"`, `"42.1834"`) alongside explicit currency (`"INR"`) so JavaScript never introduces floating-point rounding drift.
- Missing financial metrics are returned as `null` with an accompanying `missing_fields` explanation — **never fabricated or silently turned into `"0"`**.

### 1.4 Authentication & CSRF Contract
- Auth tokens live strictly in `HttpOnly`, `SameSite=Lax`, `Secure` (in HTTPS) cookies (`access_token`, `refresh_token`).
- All state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) require header `X-CSRF-Token` matching the non-HttpOnly `csrf_token` cookie.
- Pagination standard: `?page=1&page_size=20&sort_by=...&sort_order=desc`.

---

## 2. Endpoint Catalog by Module

### 2.1 System & Health
| Method | Path | Purpose | Auth |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Basic liveness check (API up) | Public |
| `GET` | `/api/v1/health/detailed` | Checks PostgreSQL, Procrastinate worker heartbeat, AI provider availability, and last AMFI sync age | Admin / Local |

### 2.2 Authentication & Sessions (`/api/v1/auth`)
| Method | Path | Purpose | Rate Limit |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/register` | Register account (Argon2id hash, password strength check) | 5 / min |
| `POST` | `/api/v1/auth/login` | Authenticate & set HttpOnly access + refresh cookies | 5 / min |
| `POST` | `/api/v1/auth/refresh` | Rotate refresh token (with token-family reuse detection) | 20 / min |
| `POST` | `/api/v1/auth/logout` | Revoke current session & clear cookies | Authenticated |
| `POST` | `/api/v1/auth/logout-all` | Revoke all active sessions for user | Authenticated |
| `GET` | `/api/v1/auth/me` | Return current user profile metadata & role | Authenticated |
| `POST` | `/api/v1/auth/change-password` | Verify old password, update hash, revoke other sessions | 3 / min |

### 2.3 Financial Profile, Cash Flow & Risk (`/api/v1/profile`)
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/profile` | Fetch complete financial profile, readiness metrics (emergency fund months, savings rate, debt-to-income), and current risk category |
| `PUT` | `/api/v1/profile` | Create or update headline financial profile |
| `GET` / `POST` | `/api/v1/profile/cashflow` | List or add income/expense line items |
| `PATCH` / `DELETE` | `/api/v1/profile/cashflow/{item_id}` | Edit or remove an income/expense item |
| `GET` / `POST` | `/api/v1/profile/liabilities` | List or add loans/credit card debt |
| `PATCH` / `DELETE` | `/api/v1/profile/liabilities/{liability_id}` | Update or remove a liability |
| `GET` | `/api/v1/profile/risk-questionnaire` | Fetch structured risk capacity & attitude questions |
| `POST` | `/api/v1/profile/risk-assessment` | Submit answers -> deterministically compute & store risk score + category |
| `GET` / `PUT` | `/api/v1/profile/preferences` | Read or update investment preferences (Direct-only, max funds, AI privacy mode) |

### 2.4 Financial Goals (`/api/v1/goals`)
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/goals` | List all user goals with inflation-adjusted target, horizon bucket, required monthly SIP, and actual funding % |
| `POST` | `/api/v1/goals` | Create a new financial goal (auto-classifies Short / Medium / Long) |
| `GET` / `PATCH` / `DELETE` | `/api/v1/goals/{goal_id}` | View, update, or archive a goal |
| `POST` | `/api/v1/goals/simulate` | Stateless deterministic calculator: simulate changing monthly SIP, target date, or expected CAGR (Conservative / Moderate / Aggressive) |

### 2.5 Personalized Portfolio Planner & Optimizer (`/api/v1/planner`)
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/planner/readiness` | Deterministic readiness audit (emergency fund check, high-interest debt check, monthly investable surplus) |
| `POST` | `/api/v1/planner/generate` | Generate a new **hypothetical** personalized portfolio proposal (versioned in `portfolio_recommendations`) with optional AI plain-English explanation |
| `GET` | `/api/v1/planner/recommendations` | List active & historical hypothetical proposals (strictly separate from real holdings) |
| `GET` | `/api/v1/planner/recommendations/{rec_id}` | Full breakdown: asset weights, goal splits, shortlisted funds, risks, alternatives, scenario curves |
| `POST` | `/api/v1/planner/optimize/{portfolio_id}` | Analyze an **actual** portfolio for overlap, concentration, high TER, Regular-plan drag, allocation drift, and goal mismatches |
| `POST` | `/api/v1/planner/rebalance-preview/{portfolio_id}` | Compute exact rupee buy/hold/reduce adjustments to return to target allocation (estimates exit load & FIFO STCG/LTCG tax impact — never executes trades!) |

### 2.6 Mutual Fund Intelligence (`/api/v1/mutual-funds`)
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/mutual-funds` | Search & filter schemes (`q`, `category`, `amc`, `plan=direct`, `option=growth`, `riskometer`, `max_ter`) |
| `GET` | `/api/v1/mutual-funds/{scheme_code}` | Full fund profile: metadata, latest NAV, CAGR, rolling returns, Sharpe/Sortino, max drawdown, tax rules, freshness provenance |
| `GET` | `/api/v1/mutual-funds/{scheme_code}/nav-history` | Historical NAV time series (`period=1y|3y|5y|10y|max`) + aligned benchmark TRI series (triggers lazy backfill if uncached) |
| `GET` | `/api/v1/mutual-funds/{scheme_code}/holdings` | Latest monthly underlying portfolio holdings, sector breakdown, market-cap mix, and top-10 concentration (or explicit unavailable status) |
| `POST` | `/api/v1/mutual-funds/compare` | Compare 2–4 scheme codes: performance, risk-adjusted ratios, TER, rolling consistency, pairwise portfolio overlap %, and goal suitability summary |
| `POST` | `/api/v1/mutual-funds/{scheme_code}/upload-holdings` | User-assisted upload of an official AMC monthly Excel/CSV disclosure to parse and store holdings |

### 2.7 Stock Intelligence (`/api/v1/stocks`)
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/stocks` | Search/filter tracked NSE/BSE stocks (`q`, `sector`, `market_cap_bucket`) |
| `GET` | `/api/v1/stocks/{symbol}` | Stock overview: EOD price, valuation ratios, profitability, debt, cash flows, shareholding, data provenance |
| `GET` | `/api/v1/stocks/{symbol}/price-history` | Historical EOD OHLCV candles (`period=6m|1y|3y|5y|max`) |
| `GET` | `/api/v1/stocks/{symbol}/fundamentals` | Multi-year annual & quarterly financial statements + deterministic red-flag assessment |
| `GET` | `/api/v1/stocks/{symbol}/announcements` | Official NSE/BSE corporate announcements & corporate actions |

### 2.8 Actual Portfolio Tracking & Ledger (`/api/v1/portfolios`)
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` / `POST` | `/api/v1/portfolios` | List user's actual portfolios or create a new named portfolio |
| `GET` | `/api/v1/portfolios/{portfolio_id}/summary` | Dashboard KPIs: total invested, current value, absolute P/L, XIRR, CAGR, asset allocation, goal progress, staleness summary |
| `GET` | `/api/v1/portfolios/{portfolio_id}/holdings` | Reconciled current holdings (Mutual Funds & Stocks) with FIFO tax-lot breakdown |
| `GET` / `POST` | `/api/v1/portfolios/{portfolio_id}/transactions` | List ledger or add a manual transaction (`buy`, `sell`, `sip`, `dividend_reinvest`, `split`, `bonus`) — validates available units on `sell` and recomputes holdings/FIFO atomically |
| `DELETE` | `/api/v1/portfolios/{portfolio_id}/transactions/{txn_id}` | Reverse/delete an erroneous manual entry & deterministically rebuild holdings + FIFO lots |
| `GET` / `POST` / `PATCH` | `/api/v1/portfolios/{portfolio_id}/sips` | Manage active/paused/cancelled SIP plans |
| `POST` | `/api/v1/portfolios/{portfolio_id}/goal-allocations` | Map actual holdings to financial goals |
| `POST` | `/api/v1/portfolios/{portfolio_id}/import` | *(Phase 2 extension)* Upload CAS PDF (in-memory decryption, password never stored) or Broker CSV with dry-run preview before committing |
| `GET` / `POST` / `DELETE` | `/api/v1/watchlists` | Manage watchlists & watched funds/stocks (isolated from real holdings) |

### 2.9 Monitoring, Alerts & Notifications (`/api/v1/monitoring`, `/api/v1/alerts`, `/api/v1/notifications`)
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/monitoring/{portfolio_id}/health` | Latest deterministic health scorecard, drift gauge, fund-vs-benchmark table, stock red flags |
| `POST` | `/api/v1/monitoring/{portfolio_id}/run-check` | On-demand portfolio health evaluation |
| `GET` | `/api/v1/alerts` | List 6-part alerts filterable by `status` and `severity` |
| `PATCH` | `/api/v1/alerts/{alert_id}` | Acknowledge, snooze (`snoozed_until`), or resolve an alert |
| `GET` | `/api/v1/notifications` | In-app notification inbox with unread count |
| `PATCH` | `/api/v1/notifications/{notification_id}/read` | Mark single or all notifications as read |

### 2.10 AI Wealth Manager & Web Research (`/api/v1/ai`, `/api/v1/research`)
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` / `POST` | `/api/v1/ai/conversations` | List or start a conversation with the AI Wealth Manager |
| `GET` | `/api/v1/ai/conversations/{conv_id}/messages` | Fetch message history with structured citations & verified tool data |
| `POST` | `/api/v1/ai/conversations/{conv_id}/messages` | Send a natural-language question (supports Server-Sent Events streaming + deterministic tool calls + PII scrubbing + offline fallback) |
| `GET` / `DELETE` | `/api/v1/ai/memories` | View or delete consented AI preference memories |
| `GET` | `/api/v1/ai/providers/status` | Shows active AI provider (Gemini / Groq / Ollama / Offline Fallback), privacy mode, and health |
| `POST` | `/api/v1/research/generate` | Trigger a structured Web Research Report for a mutual fund, stock, or macro topic (runs asynchronously via Procrastinate) |
| `GET` | `/api/v1/research/reports` | List saved research reports |
| `GET` | `/api/v1/research/reports/{report_id}` | Retrieve structured report (Facts, Opinions, Contradictions, AI Interpretation, and clickable Source URLs) |

### 2.11 Reports, Export & Internal Sync Jobs
| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/v1/reports/portfolio-summary` | Generate downloadable JSON/CSV/PDF report of holdings, XIRR, goals, and allocation |
| `GET` | `/api/v1/reports/capital-gains` | Financial-year FIFO STCG/LTCG tax estimate report (with explicit CA/tax disclaimer) |
| `POST` | `/api/v1/internal/jobs/{job_name}` | HMAC-signed internal endpoint for scheduled cloud triggers (AMFI NAV sync, NSE RSS poll, Monitoring sweep) |
