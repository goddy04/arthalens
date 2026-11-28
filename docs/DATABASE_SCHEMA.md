# Database Architecture & Schema Design

> **Beginner Note:** A **relational database** (PostgreSQL) works like a collection of strictly structured spreadsheets (called **tables**) linked together by unique IDs (called **primary keys** and **foreign keys**). Unlike a loose spreadsheet, PostgreSQL guarantees that you can never accidentally attach a transaction to a nonexistent portfolio, never lose pennies to decimal rounding errors, and never let one user see another user's financial data.

---

## 1. Core Database Design Principles

1. **Physical Isolation of Truth vs. Hypotheticals (Non-Negotiable Rule)**  
   Actual investments (`portfolio_transactions`, `portfolio_holdings`), watched ideas (`watchlist_items`), and AI/planner proposals (`portfolio_recommendations`, `recommendation_items`) live in **completely separate tables**. A hypothetical recommendation can *never* accidentally inflate your actual net worth or XIRR.
2. **Exact Decimal Precision for Money & Units**  
   - Monetary amounts (INR): `NUMERIC(18, 4)` (supports up to ₹99 lakh crore with 4 decimal places).
   - Mutual fund units & NAVs: `NUMERIC(18, 6)` (Indian mutual fund units are allotted up to 3–4 decimal places; 6 prevents intermediate rounding drift).
   - Percentages / ratios: `NUMERIC(10, 4)`.
   - **Never use `FLOAT` or `DOUBLE PRECISION` for financial balances.**
3. **Transaction Ledger as Source of Truth**  
   `portfolio_holdings` is always derived/reconciled from immutable `portfolio_transactions` + `tax_lots` (FIFO). Every transaction explicitly records its `entry_source` (`manual`, `cas_pdf_import`, `broker_csv_import`) so manual entries and future imports stay auditable.
4. **Universal Provenance on Market Data**  
   Every market table links to `data_sources` and records `as_of_date` + `fetched_at` so the app always knows whether data is current, delayed, or stale.
5. **UUID Primary Keys + Strict `user_id` Isolation**  
   All user-owned entities use `UUID` primary keys (preventing predictable sequential ID guessing like `/portfolios/1`, `/portfolios/2`) and enforce `user_id` indexing + row-ownership checks.
6. **Free-Tier Storage Discipline (< 400 MB Target)**  
   - Store latest NAV for all ~14,000 AMFI schemes in `mutual_fund_schemes` (~2 MB).
   - Store deep daily `mf_nav_history` only for curated active Direct Growth schemes (~500 schemes) + user-held/watched/compared schemes (~100 MB).
   - Store `stock_price_history` for Nifty 500 + user-held/watched stocks (~110 MB).

---

## 2. Entity-Relationship Diagram (High-Level)

```mermaid
erDiagram
    users ||--|| user_profiles : "has financial profile"
    users ||--o{ user_sessions : "has active sessions"
    users ||--o{ income_expense_items : "tracks cashflow"
    users ||--o{ liabilities : "tracks debts"
    users ||--o{ risk_assessments : "completes"
    users ||--o{ investment_preferences : "configures"
    users ||--o{ financial_goals : "plans"
    users ||--o{ portfolios : "owns actual portfolios"
    users ||--o{ watchlists : "tracks candidates"
    users ||--o{ portfolio_recommendations : "receives hypothetical plans"
    users ||--o{ portfolio_alerts : "receives alerts"
    users ||--o{ notifications : "views in-app"
    users ||--o{ ai_conversations : "chats with AI"
    users ||--o{ ai_user_memories : "consents to remember"
    users ||--o{ audit_logs : "generates"

    portfolios ||--o{ portfolio_transactions : "records real ledger"
    portfolios ||--o{ portfolio_holdings : "derives current holdings"
    portfolios ||--o{ sip_investments : "tracks active SIPs"
    portfolio_transactions ||--o{ tax_lots : "creates FIFO lots"
    financial_goals ||--o{ goal_holding_allocations : "maps real holdings"
    portfolio_holdings ||--o{ goal_holding_allocations : "funds goal"

    portfolio_recommendations ||--o{ recommendation_items : "contains suggested split"
    portfolio_recommendations ||--o{ recommendation_history : "versions changes"

    data_sources ||--o{ ingestion_runs : "logs fetches"
    data_sources ||--o{ mutual_fund_schemes : "sources"
    mutual_fund_schemes ||--o{ mf_nav_history : "has daily NAVs"
    mutual_fund_schemes ||--o{ mf_metrics_cache : "has computed ratios"
    mutual_fund_schemes ||--o{ mf_portfolio_holdings : "discloses monthly stocks"

    data_sources ||--o{ stocks : "sources"
    stocks ||--o{ stock_price_history : "has EOD prices"
    stocks ||--o{ stock_fundamentals : "has financial statements"
    stocks ||--o{ corporate_announcements : "files NSE/BSE updates"

    benchmark_indices ||--o{ benchmark_history : "has TRI values"
    ai_research_reports ||--o{ research_report_sources : "cites verified URLs"
```

---

## 3. Complete Table Reference (Organized by Domain)

### Domain A: Identity, Security & Audit

| Table | Purpose (Why It Is Required) | Key Columns & Constraints | Indexes |
| :--- | :--- | :--- | :--- |
| **`users`** | Stores core user credentials and role for multi-user-ready isolation. | `id (UUID PK)`, `email (TEXT UNIQUE NOT NULL)`, `password_hash (TEXT NOT NULL, Argon2id)`, `full_name (TEXT)`, `role (ENUM: 'user','admin')`, `is_active (BOOL)`, `is_verified (BOOL)`, `created_at`, `updated_at` | Unique on `LOWER(email)` |
| **`user_sessions`** | Tracks active refresh tokens so sessions can be rotated, revoked on logout, or invalidated if token theft is detected. | `id (UUID PK)`, `user_id (FK -> users)`, `refresh_token_hash (TEXT UNIQUE)`, `token_family_id (UUID)`, `user_agent`, `ip_address`, `expires_at`, `revoked_at`, `created_at` | `(user_id, revoked_at)`, `(token_family_id)` |
| **`audit_logs`** | Immutable security & compliance log for logins, password resets, transaction writes, exports, and admin actions. | `id (BIGSERIAL PK)`, `user_id (FK nullable)`, `action (TEXT)`, `entity_type (TEXT)`, `entity_id (TEXT)`, `metadata (JSONB — zero secrets/PII)`, `ip_address`, `created_at` | `(user_id, created_at DESC)`, `(action, created_at DESC)` |

---

### Domain B: Financial Profile, Risk & Goals

| Table | Purpose (Why It Is Required) | Key Columns & Constraints | Indexes |
| :--- | :--- | :--- | :--- |
| **`user_profiles`** | Snapshot of user's headline financial health, dependants, emergency fund, tax bracket, and experience level. | `id (UUID PK)`, `user_id (UUID UNIQUE FK)`, `date_of_birth`, `dependants_count (INT)`, `monthly_income_inr (NUMERIC(18,4))`, `monthly_expenses_inr (NUMERIC(18,4))`, `current_savings_inr`, `emergency_fund_inr`, `expected_income_growth_pct`, `tax_slab_pct`, `investment_experience (ENUM: beginner/intermediate/advanced)`, `privacy_ai_mode (ENUM: anonymized_cloud/ratio_only_cloud/local_only/disabled)`, `updated_at` | Unique on `user_id` |
| **`income_expense_items`** | Detailed line-item breakdown of income sources and fixed vs. discretionary expenses for accurate surplus calculation. | `id (UUID PK)`, `user_id (FK)`, `item_type (ENUM: income/expense)`, `category (TEXT)`, `label (TEXT)`, `amount_inr (NUMERIC(18,4) CHECK >= 0)`, `frequency (ENUM: monthly/quarterly/annual)`, `is_essential (BOOL)`, `created_at` | `(user_id, item_type)` |
| **`liabilities`** | Tracks loans (home, education, personal, credit card) so the Readiness Gate catches high-interest debt before equity investing. | `id (UUID PK)`, `user_id (FK)`, `liability_type (TEXT)`, `lender_name`, `outstanding_principal_inr (NUMERIC(18,4))`, `interest_rate_pct (NUMERIC(6,3))`, `monthly_emi_inr`, `remaining_months (INT)`, `updated_at` | `(user_id)` |
| **`risk_assessments`** | Stores every risk questionnaire submission and deterministic score (Risk Capacity vs. Risk Attitude) to track changes over time. | `id (UUID PK)`, `user_id (FK)`, `answers_json (JSONB)`, `capacity_score (INT 0-100)`, `attitude_score (INT 0-100)`, `final_risk_score (INT 0-100)`, `risk_category (ENUM: conservative/moderately_conservative/moderate/moderately_aggressive/aggressive)`, `is_current (BOOL)`, `assessed_at` | `(user_id, is_current)` |
| **`investment_preferences`** | Captures user preferences (Direct plans only, index preference, max funds, tax regime, excluded sectors). | `id (UUID PK)`, `user_id (UUID UNIQUE FK)`, `direct_plans_only (BOOL DEFAULT TRUE)`, `prefer_index_funds (BOOL)`, `max_mf_count (INT DEFAULT 5)`, `excluded_sectors (JSONB)`, `rebalance_drift_threshold_pct (NUMERIC(5,2) DEFAULT 5.0)`, `updated_at` | Unique on `user_id` |
| **`financial_goals`** | Stores every user goal with inflation math, automatic horizon classification, priority, and funding progress. | `id (UUID PK)`, `user_id (FK)`, `name (TEXT)`, `goal_category (ENUM: emergency/vehicle/marriage/house/education/retirement/wealth/custom)`, `target_amount_today_inr (NUMERIC(18,4))`, `inflation_rate_pct (NUMERIC(5,2))`, `target_date (DATE)`, `horizon_bucket (ENUM: short/medium/long)`, `horizon_overridden (BOOL)`, `current_saved_inr`, `monthly_contribution_capacity_inr`, `priority (ENUM: essential/important/aspirational)`, `risk_override (ENUM nullable)`, `status (ENUM: active/achieved/paused)`, `created_at`, `updated_at` | `(user_id, status)`, `(user_id, target_date)` |

---

### Domain C: Market Data, Provenance & Configuration

| Table | Purpose (Why It Is Required) | Key Columns & Constraints | Indexes |
| :--- | :--- | :--- | :--- |
| **`data_sources`** | Registry of every external/official financial feed with license type, frequency, and reliability tier. | `id (UUID PK)`, `code (TEXT UNIQUE — e.g. 'amfi_nav', 'mfapi', 'nse_rss', 'rbi_dbie', 'yfinance')`, `name`, `source_type (ENUM: official_primary/verified_community/third_party_delayed/user_upload)`, `license_scope (ENUM: personal_non_commercial/open_public/commercial_licensed)`, `expected_refresh_hours (INT)`, `base_url`, `is_active (BOOL)` | Unique on `code` |
| **`ingestion_runs`** | Tracks every background data fetch (status, row counts, errors, latency) so stale data is immediately visible and debuggable. | `id (UUID PK)`, `source_id (FK -> data_sources)`, `pipeline_name`, `status (ENUM: running/success/partial/failed)`, `records_processed`, `records_failed`, `error_summary`, `started_at`, `completed_at` | `(source_id, started_at DESC)` |
| **`mutual_fund_schemes`** | Master directory of Indian mutual fund schemes with metadata, latest NAV, TER, AUM, riskometer, and freshness tags. | `id (UUID PK)`, `amfi_scheme_code (TEXT UNIQUE NOT NULL)`, `isin_growth (TEXT)`, `isin_idcw (TEXT)`, `scheme_name (TEXT NOT NULL)`, `amc_name (TEXT)`, `sebi_category (TEXT)`, `sebi_sub_category (TEXT)`, `plan_type (ENUM: direct/regular)`, `option_type (ENUM: growth/idcw_payout/idcw_reinvest)`, `latest_nav (NUMERIC(18,6))`, `latest_nav_date (DATE)`, `expense_ratio_pct (NUMERIC(6,4))`, `aum_crores (NUMERIC(14,2))`, `fund_managers (JSONB)`, `launch_date (DATE)`, `riskometer (TEXT)`, `exit_load_text (TEXT)`, `tax_category (ENUM: equity_oriented/debt_50aa/hybrid_other/gold_etf/gold_fof/international)`, `benchmark_id (FK nullable)`, `source_id (FK)`, `is_curated_history (BOOL DEFAULT FALSE)`, `is_active (BOOL)`, `fetched_at` | Unique `(amfi_scheme_code)`, GIN full-text index on `scheme_name`, `(sebi_sub_category, plan_type, option_type)` |
| **`mf_nav_history`** | Historical daily NAV series for curated active funds + user-tracked/viewed funds (powering CAGR, rolling returns, Sharpe, drawdown). | `scheme_id (FK -> mutual_fund_schemes)`, `nav_date (DATE)`, `nav_value (NUMERIC(18,6) NOT NULL)`, `source_id (FK)`, `fetched_at`, `PRIMARY KEY (scheme_id, nav_date)` | Clustered PK `(scheme_id, nav_date DESC)` |
| **`mf_metrics_cache`** | Pre-computed deterministic risk/return metrics per scheme (refreshed weekly) so Explorer and Comparison screens load instantaneously. | `scheme_id (UUID PK FK)`, `as_of_date (DATE)`, `cagr_1y`, `cagr_3y`, `cagr_5y`, `cagr_10y`, `rolling_3y_median`, `rolling_3y_min`, `rolling_3y_beat_benchmark_pct`, `std_dev_3y`, `sharpe_3y`, `sortino_3y`, `max_drawdown_5y`, `alpha_3y`, `beta_3y`, `top10_concentration_pct`, `computed_at` | `(as_of_date)` |
| **`mf_portfolio_holdings`** | Monthly scheme-wise underlying holdings (stocks/bonds/cash) from SEBI-mandated AMC Excel disclosures—powers overlap & sector checks. | `id (UUID PK)`, `scheme_id (FK)`, `disclosure_month (DATE — 1st of month)`, `instrument_isin (TEXT)`, `instrument_name (TEXT)`, `asset_class (ENUM: equity/debt/cash/reit_invit/gold/other)`, `sector (TEXT)`, `market_cap_bucket (ENUM: large/mid/small/na)`, `credit_rating (TEXT nullable)`, `weight_pct (NUMERIC(8,4))`, `source_id (FK)`, `fetched_at` | `(scheme_id, disclosure_month DESC)`, `(instrument_isin, disclosure_month)` |
| **`stocks`** | Master table of tracked NSE/BSE equities with exchange symbols, ISIN, sector, and latest EOD quote. | `id (UUID PK)`, `isin (TEXT UNIQUE)`, `nse_symbol (TEXT UNIQUE)`, `bse_code (TEXT)`, `company_name (TEXT NOT NULL)`, `sector (TEXT)`, `industry (TEXT)`, `market_cap_crores (NUMERIC(16,2))`, `market_cap_bucket (ENUM: large/mid/small/micro)`, `latest_price (NUMERIC(18,4))`, `latest_price_date (DATE)`, `source_id (FK)`, `fetched_at` | Unique `(nse_symbol)`, GIN text search on `company_name` |
| **`stock_price_history`** | Historical EOD OHLCV prices (adjusted close + raw close) for tracked & Nifty 500 equities. | `stock_id (FK -> stocks)`, `trade_date (DATE)`, `open_price`, `high_price`, `low_price`, `close_price`, `adj_close_price`, `volume (BIGINT)`, `source_id (FK)`, `PRIMARY KEY (stock_id, trade_date)` | PK `(stock_id, trade_date DESC)` |
| **`stock_fundamentals`** | Periodic (quarterly/annual) company financial statements, ratios, cash flows, and shareholding patterns with nullable fields for missing source data. | `id (UUID PK)`, `stock_id (FK)`, `period_type (ENUM: quarterly/annual)`, `period_end_date (DATE)`, `revenue_cr`, `net_profit_cr`, `operating_cash_flow_cr`, `free_cash_flow_cr`, `total_debt_cr`, `equity_cr`, `eps`, `pe_ratio`, `pb_ratio`, `roe_pct`, `roce_pct`, `debt_to_equity`, `dividend_yield_pct`, `promoter_holding_pct`, `promoter_pledge_pct`, `fii_holding_pct`, `dii_holding_pct`, `source_id (FK)`, `fetched_at` | Unique `(stock_id, period_type, period_end_date)` |
| **`benchmark_indices`** & **`benchmark_history`** | Official TRI benchmarks (Nifty 50 TRI, Nifty 500 TRI, Nifty Midcap 150 TRI, Liquid Index) for fair mutual fund comparison. | `benchmark_indices`: `id`, `code (UNIQUE)`, `name`, `is_tri (BOOL)`. `benchmark_history`: `(benchmark_id, index_date) PK`, `index_value (NUMERIC(18,6))`, `source_id` | PK `(benchmark_id, index_date DESC)` |
| **`economic_indicators`** | Macroeconomic time series from RBI DBIE (Repo rate, CPI inflation, 10Y G-Sec yield) for inflation modeling & macro context. | `id (UUID PK)`, `indicator_code`, `indicator_name`, `period_date (DATE)`, `value (NUMERIC(12,4))`, `unit`, `source_id (FK)`, `fetched_at` | Unique `(indicator_code, period_date)` |
| **`corporate_announcements`** | Official NSE/BSE corporate filings, earnings notices, stock splits, dividends, and governance events. | `id (UUID PK)`, `stock_id (FK nullable)`, `exchange (ENUM: NSE/BSE/SEBI)`, `headline`, `category (TEXT)`, `published_at`, `attachment_url`, `is_corporate_action (BOOL)`, `source_id (FK)`, `external_guid (TEXT UNIQUE)` | `(stock_id, published_at DESC)` |
| **`tax_rules_config`** | Data-driven Indian capital gains tax rules (effective dates, holding periods, STCG/LTCG rates, exemption caps) so future Union Budgets require a DB row update, not code hacks! | `id (UUID PK)`, `tax_category`, `effective_from (DATE)`, `effective_to (DATE nullable)`, `ltcg_holding_months (INT nullable)`, `stcg_rate_pct`, `ltcg_rate_pct`, `ltcg_annual_exemption_inr`, `taxed_at_slab (BOOL)`, `notes` | `(tax_category, effective_from DESC)` |

---

### Domain D: Actual User Investments (Strictly Isolated Real Ledger)

| Table | Purpose (Why It Is Required) | Key Columns & Constraints | Indexes |
| :--- | :--- | :--- | :--- |
| **`portfolios`** | Allows a user to organize actual holdings into named portfolios (e.g., "Personal Core", "Long-Term Retirement"). | `id (UUID PK)`, `user_id (FK)`, `name (TEXT)`, `description`, `is_default (BOOL)`, `created_at`, `updated_at` | `(user_id)` |
| **`import_batches`** | Audits bulk imports (future CAS PDF / Broker CSV uploads) so an entire faulty import can be inspected or rolled back cleanly. | `id (UUID PK)`, `user_id (FK)`, `portfolio_id (FK)`, `import_source (ENUM: cas_pdf/groww_csv/zerodha_csv/generic_csv)`, `file_sha256 (TEXT)`, `status`, `rows_imported`, `rows_skipped_duplicate`, `created_at` | `(user_id, created_at DESC)` |
| **`portfolio_transactions`** | **Source of truth for actual holdings.** Immutable ledger of buys, sells, SIPs, switches, splits, dividends. Includes idempotency key to stop duplicate transactions! | `id (UUID PK)`, `user_id (FK)`, `portfolio_id (FK)`, `asset_type (ENUM: mutual_fund/stock)`, `scheme_id (FK nullable)`, `stock_id (FK nullable)`, `txn_type (ENUM: buy/sell/sip/switch_in/switch_out/dividend_reinvest/split/bonus)`, `txn_date (DATE NOT NULL)`, `units (NUMERIC(18,6) NOT NULL)`, `price_per_unit (NUMERIC(18,6) NOT NULL)`, `gross_amount_inr (NUMERIC(18,4) NOT NULL)`, `charges_inr (NUMERIC(18,4) DEFAULT 0)`, `entry_source (ENUM: manual/cas_pdf_import/broker_csv_import)`, `import_batch_id (FK nullable)`, `external_ref_hash (TEXT)`, `notes`, `created_at` | `(portfolio_id, txn_date)`, Unique partial index `(portfolio_id, external_ref_hash)` where not null, CHECK exact-one of `scheme_id`/`stock_id` |
| **`tax_lots`** | Tracks open & closed FIFO lots derived from `portfolio_transactions` for accurate Indian STCG/LTCG & exit-load estimates. | `id (UUID PK)`, `user_id (FK)`, `portfolio_id (FK)`, `buy_txn_id (FK)`, `asset_type`, `scheme_id`, `stock_id`, `acquired_date (DATE)`, `original_units`, `remaining_units (NUMERIC(18,6) CHECK >= 0)`, `cost_per_unit (NUMERIC(18,6))` | `(portfolio_id, scheme_id, acquired_date ASC)` |
| **`portfolio_holdings`** | Reconciled current holding summary per asset per portfolio (recomputed deterministically from ledger + latest NAV/price). | `id (UUID PK)`, `user_id (FK)`, `portfolio_id (FK)`, `asset_type`, `scheme_id`, `stock_id`, `total_units`, `avg_cost_price`, `invested_amount_inr`, `current_value_inr`, `unrealized_gain_inr`, `xirr_pct`, `valued_as_of (DATE)`, `updated_at` | Unique `(portfolio_id, asset_type, COALESCE(scheme_id, stock_id))` |
| **`sip_investments`** | Tracks planned/active recurring SIPs (amount, day of month, start/end date, status) for goal tracking & cash-flow budgeting. | `id (UUID PK)`, `user_id (FK)`, `portfolio_id (FK)`, `scheme_id (FK)`, `goal_id (FK nullable)`, `amount_inr (NUMERIC(18,4))`, `day_of_month (INT 1-28)`, `frequency (ENUM: monthly/weekly/quarterly)`, `start_date`, `end_date (nullable)`, `status (ENUM: active/paused/cancelled)`, `created_at` | `(user_id, status)` |
| **`goal_holding_allocations`** | Maps what percentage (or units) of an actual holding is earmarked toward specific financial goals. | `id (UUID PK)`, `goal_id (FK)`, `holding_id (FK -> portfolio_holdings)`, `allocation_pct (NUMERIC(6,2) CHECK > 0 AND <= 100)` | Unique `(goal_id, holding_id)` |

---

### Domain E: Watchlists & Hypothetical Recommendations (Strictly Non-Actual)

| Table | Purpose (Why It Is Required) | Key Columns & Constraints | Indexes |
| :--- | :--- | :--- | :--- |
| **`watchlists`** & **`watchlist_items`** | Lets users track candidate funds/stocks for monitoring and research without contaminating actual net worth. | `watchlists`: `id`, `user_id`, `name`. `watchlist_items`: `id`, `watchlist_id`, `asset_type`, `scheme_id`, `stock_id`, `thesis_notes`, `target_buy_notes`, `added_at` | Unique per watchlist + asset |
| **`portfolio_recommendations`** | Stores **hypothetical** model portfolio proposals generated by the Planner Engine (with snapshot of user profile & readiness status). | `id (UUID PK)`, `user_id (FK)`, `version_number (INT)`, `readiness_status (ENUM: ready/needs_emergency_fund/high_debt_warning/negative_surplus)`, `monthly_investable_inr`, `target_asset_allocation (JSONB)`, `projections_json (JSONB — conservative/moderate/aggressive + explicit assumptions)`, `ai_explanation_md (TEXT nullable)`, `is_active_plan (BOOL)`, `created_at` | `(user_id, is_active_plan)` |
| **`recommendation_items`** | Line-item hypothetical allocations (asset class, goal link, candidate scheme, target %, monthly ₹, rationale, risks, alternatives). | `id (UUID PK)`, `recommendation_id (FK)`, `goal_id (FK nullable)`, `asset_class`, `sebi_category`, `candidate_scheme_id (FK nullable)`, `allocation_pct`, `monthly_amount_inr`, `rationale_json (JSONB)`, `risks_json (JSONB)`, `alternatives_json (JSONB)` | `(recommendation_id)` |
| **`recommendation_history`** | Preserves why a previous hypothetical plan was superseded or modified by the user/system over time. | `id (UUID PK)`, `user_id (FK)`, `previous_rec_id (FK)`, `new_rec_id (FK)`, `change_reason`, `diff_summary (JSONB)`, `changed_at` | `(user_id, changed_at DESC)` |

---

### Domain F: Monitoring, Risk Analysis, Alerts & Notifications

| Table | Purpose (Why It Is Required) | Key Columns & Constraints | Indexes |
| :--- | :--- | :--- | :--- |
| **`risk_analysis_snapshots`** | Periodic deterministic analysis of portfolio health: overlap matrix, sector concentration, asset drift, weighted expense ratio, and goal-fit score. | `id (UUID PK)`, `user_id (FK)`, `portfolio_id (FK)`, `as_of_date`, `overlap_warnings (JSONB)`, `sector_exposure (JSONB)`, `allocation_drift (JSONB)`, `weighted_ter_pct`, `health_score (INT 0-100)`, `created_at` | `(portfolio_id, as_of_date DESC)` |
| **`portfolio_alerts`** | Stores structured 6-part alerts (What, When, Why, Impact, Action to Consider, Reliability) with cooldown deduplication. | `id (UUID PK)`, `user_id (FK)`, `portfolio_id (FK nullable)`, `alert_type (TEXT)`, `severity (ENUM: info/warning/critical)`, `dedupe_key (TEXT)`, `title`, `what_happened`, `occurred_at`, `why_it_matters`, `potential_impact`, `recommended_investigation`, `data_reliability`, `evidence_json (JSONB)`, `status (ENUM: open/acknowledged/snoozed/resolved)`, `snoozed_until`, `created_at` | `(user_id, status, severity)`, `(user_id, dedupe_key, created_at DESC)` |
| **`notifications`** | In-app notification inbox (and future delivery log for Email/Telegram channels). | `id (UUID PK)`, `user_id (FK)`, `alert_id (FK nullable)`, `channel (ENUM: in_app/email/telegram)`, `title`, `body`, `is_read (BOOL DEFAULT FALSE)`, `read_at`, `delivered_at`, `created_at` | `(user_id, is_read, created_at DESC)` |

---

### Domain G: AI Wealth Manager & Web Research Reports

| Table | Purpose (Why It Is Required) | Key Columns & Constraints | Indexes |
| :--- | :--- | :--- | :--- |
| **`ai_conversations`** & **`ai_messages`** | Stores multi-turn AI Wealth Manager threads, tool-call outputs, provider/model used, and citation references. | `ai_conversations`: `id`, `user_id`, `title`, `created_at`, `updated_at`. `ai_messages`: `id`, `conversation_id`, `role (user/assistant/tool)`, `content`, `verified_tool_data (JSONB)`, `citations (JSONB)`, `provider_used`, `privacy_mode_applied`, `created_at` | `(conversation_id, created_at ASC)` |
| **`ai_user_memories`** | Explicit, user-consented preference memory (viewable and deletable by the user anytime in Settings). | `id (UUID PK)`, `user_id (FK)`, `memory_key`, `memory_value`, `consent_given_at`, `is_active (BOOL)` | `(user_id, is_active)` |
| **`ai_research_reports`** | Structured web/filing research reports with strict separation of Facts, Opinions, Contradictions, and AI Interpretation. | `id (UUID PK)`, `user_id (FK nullable — shared or personal)`, `entity_type (ENUM: mutual_fund/stock/macro/topic)`, `entity_id (UUID nullable)`, `query_topic`, `verified_facts (JSONB)`, `third_party_opinions (JSONB)`, `conflicting_or_stale_findings (JSONB)`, `ai_interpretation_md (TEXT)`, `confidence_level (ENUM: high/medium/low)`, `generated_at`, `expires_at` | `(entity_type, entity_id, generated_at DESC)` |
| **`research_report_sources`** | Exact source URLs, titles, publish dates, source tier, and extracted factual snippets backing every research report. | `id (UUID PK)`, `report_id (FK -> ai_research_reports)`, `source_url`, `source_domain`, `source_tier (ENUM: official_filing/regulatory/reputable_news/third_party_blog)`, `published_at`, `fetched_at`, `excerpt_summary` | `(report_id)` |
