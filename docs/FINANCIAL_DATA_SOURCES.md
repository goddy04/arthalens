# Financial Data Sources & Ingestion Architecture

> **Beginner Note:** Good financial software lives or dies by **data honesty**. Just because a website displays stock prices doesn't mean an app is legally allowed to scrape it, and free data feeds always have limits or gaps. This document lists every financial data pipeline in ArthaLens, verifies its **real-world license and limits**, and defines how we handle stale or missing data transparently.

---

## 1. Data Ingestion Architecture

Every data provider sits behind a standard Python `DataProvider` interface. If any free provider changes its URL, imposes stricter limits, or you later upgrade to a paid commercial vendor, we only swap one adapter file—nothing in our database, math engine, or UI breaks.

```mermaid
flowchart LR
    subgraph Sources["External Financial Sources"]
        AMFI["AMFI NAVAll.txt (Official)"]
        MFAPI["MFapi.in (Community History)"]
        AMC["AMC Monthly Portfolio Excels (SEBI Mandated)"]
        NIFTY["Nifty Indices TRI CSV (Official)"]
        YF["yfinance / NSE-BSE EOD (Personal Use)"]
        NSERSS["NSE Corporate Announcements RSS (Official)"]
        RBI["RBI DBIE Macro Data (Official)"]
        NEWS["SEBI RSS + Financial News RSS"]
    end

    subgraph Hub["Ingestion Pipeline Hub (Procrastinate Jobs)"]
        Fetch["1. Polite Fetcher (Rate-Limited + Timeout + Retries)"]
        Parse["2. Schema Parser & Normalizer (Exact Decimals)"]
        Validate["3. Sanity Validator (Reject NaN, <=0 NAV, Corrupt Dates)"]
        Stamp["4. Provenance Stamper (source_id, as_of_date, fetched_at)"]
        Store["5. Upsert to PostgreSQL + Log ingestion_runs"]
    end

    Sources --> Fetch --> Parse --> Validate --> Stamp --> Store
```

---

## 2. Verified Source Matrix (Licensing, Limits & Honest Gaps)

| # | Pipeline | Primary Source (₹0 Personal Use) | Official vs. Third-Party | Verified License & Usage Terms | Refresh Schedule | Known Limitations & Fallback |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Mutual Fund Daily NAV & Master List** | **AMFI India** (`NAVAll.txt`) | **Official Primary** | AMFI Terms of Use restrict free portal feeds strictly to **personal, non-commercial use**. Commercial redistribution requires licensing via SEBI RTAs (CAMS/KFintech) or data vendors. | Once daily at **11:30 PM IST** (Mon–Fri, after AMCs publish NAVs). Never pretended to be real-time! | Does not include TER, AUM, or fund manager name; only Scheme Code, ISIN, Name, NAV, Date. |
| **1b** | **Mutual Fund Historical NAVs** | **MFapi.in** (cached locally in PostgreSQL) | **Verified Community** (aggregates AMFI) | Free, no API key, "as-is" for personal/informational use. Explicitly asks developers **not to hammer** the server (polite pacing + local caching required). | **Lazy-fetched once** per scheme (max 1 req/sec), then appended daily from AMFI `NAVAll.txt`. | Occasional missing holiday dates or scheme merger gaps; validated before storing. |
| **2** | **Mutual Fund Portfolio Holdings & Factsheets** | **SEBI-mandated AMC Monthly Portfolio Disclosures** (Excel/CSV published within 10 days of month-end) | **Official Primary** | Public mandatory SEBI regulatory disclosures hosted by each AMC and indexed via AMFI. | Monthly (12th of each month) + manual Excel upload button in UI. | **Honest Gap:** 44 AMCs use inconsistent Excel column layouts. V1 ships a pluggable parser starting with the top 10–12 AMCs + manual upload fallback. Unparsed schemes explicitly show *"Monthly holdings not yet imported"*. |
| **3** | **Benchmark Indices (TRI)** | **Nifty Indices** (`niftyindices.com` Total Return Index CSVs — Nifty 50 TRI, Nifty 500 TRI, Midcap 150 TRI) | **Official Primary** | Free portal downloads are for **personal research, tracking, and education** (requires attribution to NSE Indices Ltd.). Commercial use requires NSE Indices subscription. | Weekly / Monthly CSV sync or guided import. | No free official real-time REST API; periodic TRI updates are completely sufficient for long-term wealth analytics. |
| **4** | **Stock Market EOD Prices** | **`yfinance`** (`.NS` for NSE, `.BO` for BSE) | **Third-Party Delayed** (Apache 2.0 library wrapping Yahoo endpoints) | Code is Apache 2.0, but Yahoo data ToU is **strictly personal/educational use** — **prohibited for commercial apps**. | Once daily after market close (**6:00 PM IST**, Mon–Fri) for Nifty 500 + user-tracked stocks only. | Unofficial endpoint can occasionally throttle or change schema; cached strictly in PostgreSQL so UI never calls Yahoo directly. Future personal upgrade: authorized Indian broker API (e.g., Zerodha/Upstox/Angel One for your own account). |
| **5** | **Company Financial Fundamentals** | **`yfinance`** baseline statements + **Official NSE Corporate Filings** + User-assisted CSV import | **Mixed (Third-Party + Official)** | Same personal-use boundary as above. **NSE/BSE** do not offer free public fundamental REST APIs. | Quarterly / On-demand with 7-day local cache. | **Honest Gap:** Free Yahoo data for Indian stocks occasionally misses ROCE, detailed promoter pledging, or restated quarters. Missing ratios are stored as `NULL` and clearly labeled *"Unavailable"* — never invented! |
| **6** | **Corporate Announcements & Governance** | **Official NSE RSS Feed** (`nsearchives.nseindia.com/content/RSS/Online_announcements.xml`) | **Official Primary** | Official public XML feed from NSE India. Standard RSS parsing (`feedparser`). | Every 4–6 hours on trading days (and once nightly). | Covers NSE-listed equities cleanly. BSE lacks a single universal native RSS feed; BSE-only stocks can optionally be added later via compliant aggregator APIs. |
| **7** | **Economic Indicators (Macro)** | **RBI DBIE** (`data.rbi.org.in` — Repo Rate, CPI Inflation, G-Sec Yields) | **Official Primary** | Official public Government / Central Bank statistical portal; supports JSON/CSV/Excel exports. | Monthly / Quarterly refresh. | Some series require manual/semi-automated export from DBIE portal when table structures change; stored with exact release date. |
| **8** | **Financial News & Regulatory Updates** | **SEBI Official RSS** + Reputable Financial News RSS (*Mint*, *Economic Times Markets*, *Business Standard*) | **Official + Reputable Media** | **Copyright Compliance (Indian Copyright Act, 1957):** Store **only** headlines, publication timestamps, brief metadata excerpts, and clickable outbound canonical URLs — never copy/republish full paywalled articles. | Twice daily (morning & evening). | Used for context and research discovery, strictly tagged as `third_party_news` vs `official_regulatory`. |

---

## 3. Data Quality, Validation & Staleness Rules

Every ingested record must pass a **Data Gatekeeper** before touching PostgreSQL:

1. **Structural Validation:** Reject negative or zero NAVs/prices, future dates, missing scheme codes/ISINs, or malformed decimals.
2. **Anomaly & Corporate-Action Guard:** If a stock's daily close jumps or drops by **> 20%** in a single day, cross-check `corporate_announcements` for stock splits, bonuses, or demergers before flagging a market-crash alert.
3. **Freshness Classification (Computed Automatically):**
   - **Mutual Fund NAVs:**
     - `current`: `as_of_date` within 2 business days (accounting for weekends & Indian market holidays).
     - `delayed`: 3–5 business days old.
     - `stale`: > 5 business days old (shows an amber warning banner on portfolio valuation).
   - **Stock EOD Prices:**
     - `current`: Latest completed trading day.
     - `stale`: > 3 trading days old.
   - **Mutual Fund Portfolio Holdings:**
     - `current`: Within 45 days (since SEBI allows 10 days after month-end).
     - `stale`: > 60 days old.
   - **Company Fundamentals:**
     - `current`: Latest filed quarter within 120 days.
     - `stale`: > 150 days old.
4. **Zero Silent Fabrication Rule:** If AMFI is unreachable today, portfolio valuation uses the **last verified NAV** and visibly displays *"Valued using NAV as of DD-MMM-YYYY (Sync delayed)"* — it never crashes and never makes up a price.

---

## 4. Portfolio Overlap & Underlying Holdings Data Methodology (Phase 12)

The **Plans** Portfolio Overlap Analyzer (`backend/app/modules/planner/overlap_analyzer.py`) evaluates recommended funds together using verified underlying holdings from `mf_portfolio_holdings`:

1. **Primary Source (₹0 Personal Use):** Official **SEBI-mandated AMC Monthly Portfolio Disclosures** (Excel/CSV published within 10 days of month-end by every Indian AMC), imported via `POST /api/v1/mutual-funds/{scheme_code}/upload-holdings` (parsed by `amc_parser.py` with automatic ISIN validation, asset-class inference for Equity/Debt/Cash/TREPS/Gold/Other, and optional Market-Cap column detection).
2. **Security Matching & Enrichment:**
   - Matches holdings by canonical **12-character ISIN** first (with corporate merger alias normalization, e.g. HDFC Ltd → HDFC Bank, Mindtree → LTIMindtree), falling back to legal-suffix-stripped company names only when ISIN is absent.
   - Enriches missing sectors and market-cap buckets from the local `stocks` table (`stocks.isin`) and the documented **SEBI/AMFI Semi-Annual Market-Cap Classification** reference map (Top 100 = Large Cap, 101–250 = Mid Cap, 251+ = Small Cap). Any security without verified classification remains strictly **`Unclassified`** (never guessed from the mutual fund's SEBI category name).
3. **Strict Honesty & Commercial Upgrade Path:**
   - **No free legal REST API** provides real-time/automated monthly stock holdings across all 44 Indian AMCs simultaneously. Commercial institutional feeds (Morningstar, Accord Fintech, Value Research Enterprise, or CRISIL Fund Data) typically cost ₹15,000–₹75,000+/month and are strictly optional if scaling commercially.
   - At ₹0/month personal use, whenever a fund's monthly holdings have not yet been uploaded, pairwise overlap returns `Unavailable` (`null`) — **never `0%` overlap** — and the portfolio combination selector assigns a neutral diversification score (`50/100`) so missing holdings never produce fake diversification bonuses.

---

## 5. What Cannot Realistically Be Delivered 100% Automatically for ₹0

Being honest upfront saves months of frustration:
1. **Real-Time Tick-by-Tick NSE/BSE Streaming:** Not available for free legally (and unnecessary for long-term personal wealth building — EOD prices are ideal).
2. **Automatic 100% Coverage of All 44 AMCs' Monthly Holdings & Exit-Load/TER Changes:** AMC websites change PDF/Excel layouts without notice. Our pluggable parser handles major AMCs + lets you drop in an official AMC Excel file whenever you research a niche scheme.
3. **Complete Institutional-Grade Indian Stock Fundamentals (10-Year Restated Balance Sheets + Promoter Pledging):** Truly clean, audited, commercial-grade Indian fundamental APIs are paid products (often ₹5,000–₹25,000+/month). For personal ₹0 use, `yfinance` + Official NSE Filings + Web Research fills 80–85% cleanly, with transparent `"Unavailable"` labels for any remaining gaps.
4. **Commercial Multi-User Data Redistribution:** All free/personal feeds listed above are strictly for **your personal, non-commercial deployment**. Before ever launching commercially to other users, you must swap the provider adapters to licensed commercial feeds (SEBI RTAs / NSE Data & Analytics / licensed Indian financial data vendors). Because of our `DataProvider` abstraction, swapping adapters requires **zero changes to the rest of the application**.
