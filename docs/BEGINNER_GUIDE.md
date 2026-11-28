# Beginner's Guide to ArthaLens Architecture

Welcome! You mentioned you have **zero experience building applications from scratch**—this guide is written specifically for you. Come back to this document anytime (even weeks from now!) to remind yourself what every piece of your project does and how everything talks together.

---

## 1. How a Modern Web App Works (The 5-Minute Mental Model)

Imagine your wealth management app is like a **modern private bank branch**:

```mermaid
flowchart LR
    You["You (Web Browser)"] -->|"1. Clicks & Forms"| Front["Frontend: Next.js (The Reception & Screens)"]
    Front -->|"2. Polite JSON Requests (API)"| Back["Backend: FastAPI (The Financial Analysts & Vault Guards)"]
    Back <-->|"3. Save & Read Records"| DB[("Database: PostgreSQL (The Ledger Vault)")]
    Worker["Background Worker: Procrastinate (The Night Shift)"] <-->|"Updates NAVs & Checks Alerts"| DB
    Back <-->|"4. Plain-English Explanations"| AI["AI Layer: Gemini / Groq / Ollama"]
```

1. **Frontend (`frontend/` — Next.js + React + TypeScript):**
   - Everything you see and click in Chrome/Edge (`http://localhost:3000`).
   - Shows charts, forms, tables, and buttons.
   - **Important Rule:** The frontend NEVER trusts itself with secrets or final financial math—it always asks the Backend for verified numbers.

2. **Backend (`backend/` — Python + FastAPI):**
   - The "brain" running on your computer (`http://localhost:8000`).
   - Checks who you are (authentication), validates every input, calculates XIRR/SIP/tax math with exact decimals, talks to market feeds, and controls the AI.
   - Bonus for beginners: Visiting `http://localhost:8000/docs` opens an interactive webpage where you can see and test every backend action with buttons!

3. **Database (PostgreSQL):**
   - Permanent, ultra-reliable storage (`localhost:5432`).
   - Even if you close your browser or restart Windows, your goals, profile, transactions, and historical NAVs stay safely saved in structured tables.

4. **Background Worker (Procrastinate):**
   - Some jobs take 10–60 seconds (like downloading 14,000 mutual fund NAVs from AMFI or checking all your funds for warnings).
   - Instead of freezing your screen, the Backend drops a note into PostgreSQL, and the **Background Worker** picks it up quietly in the background.

5. **AI Intelligence Layer (Hybrid Gemini / Groq / Local Ollama):**
   - Reads verified summaries from the Backend and explains them like a patient mentor.
   - Protected by a **PII Scrubber** that removes your personal details before anything goes to a free cloud AI—or runs 100% offline on your PC via **Ollama**.

---

## 2. Plain-English Glossary of Terms We Use

### Software Engineering Terms
- **API (Application Programming Interface):** A structured set of URLs (like `/api/v1/goals`) that the Frontend calls to ask the Backend to read or save data.
- **JSON:** A simple text format (`{"monthly_income": "50000"}`) used to send structured data between Frontend and Backend.
- **ORM (SQLAlchemy) & Migrations (Alembic):** Instead of writing fragile raw database commands by hand, SQLAlchemy lets Python talk safely to PostgreSQL, and Alembic keeps versioned history files whenever we add a new table or column.
- **Environment Variables (`.env`):** A private local text file storing passwords and API keys on your PC. It is listed in `.gitignore` so it is **never** accidentally uploaded to GitHub.
- **HttpOnly Cookie:** A secure login badge stored by your browser that JavaScript code cannot read—protecting your session even if an attacker tries to inject malicious scripts.
- **Argon2id:** A modern one-way cryptographic scrambling method for passwords. Even if someone stole your database file, they could never reverse-engineer your password.
- **Docker:** A lightweight tool that runs PostgreSQL cleanly inside an isolated mini-box on Windows without cluttering your system (optional—you can also install PostgreSQL directly on Windows!).

### Indian FinTech Terms Built Into Our App
- **NAV (Net Asset Value):** The per-unit price of a mutual fund, officially updated once every business night by the fund house (AMC) and published via **AMFI**.
- **Direct Plan vs. Regular Plan:** Direct plans are bought without broker commissions and have a lower **Expense Ratio (TER)**—saving significant money over 10–20 years. Regular plans include ongoing distributor commissions.
- **Growth vs. IDCW:** *Growth* keeps profits reinvested to compound; *IDCW* (Income Distribution cum Capital Withdrawal) pays out taxable distributions.
- **TRI (Total Return Index):** A fair benchmark (like Nifty 50 TRI) that includes both stock price gains AND dividends—used to judge whether a mutual fund truly beat the market.
- **XIRR (Extended Internal Rate of Return):** The most accurate way to calculate your true yearly return when you invest different amounts on different dates (like monthly SIPs + occasional lump sums).
- **Rolling Returns:** Instead of checking just *one* lucky 3-year window ending today, rolling returns check *every possible* 3-year window over history to measure how consistent a fund really is.
- **Sharpe / Sortino / Max Drawdown:**
  - *Sharpe Ratio:* Extra return earned per unit of total ups-and-downs (higher is better).
  - *Sortino Ratio:* Like Sharpe, but only penalizes *downside* drops (ignores upside surges!).
  - *Max Drawdown:* The worst peak-to-bottom drop a fund ever suffered—tells you how scary a market crash could feel.
- **FIFO (First-In, First-Out):** Indian tax rule meaning when you sell mutual fund units, the *oldest* units you bought are treated as sold first.
- **STCG / LTCG (Short-Term / Long-Term Capital Gains):** Indian tax categories depending on how long you held each tranche of units and whether the fund is equity-oriented or debt-oriented (Section 50AA).
- **CAS PDF:** *Consolidated Account Statement* — an official single PDF from CAMS / KFintech / MFCentral listing all your Indian mutual fund holdings and transactions across every app/broker.

---

## 3. Repository Map (What Will Live Where)

Once you approve the architecture and we begin Phase 0, your workspace will stay cleanly organized like this:

```text
1Percentclub/
├── README.md                    # Quick index & project overview
├── DEVELOPMENT_PROGRESS.md      # Living tracker of completed & next steps
├── docker-compose.yml           # 1-command local PostgreSQL setup (Phase 0)
├── docs/                        # All 11 architecture & design blueprints
│   ├── PRODUCT_REQUIREMENTS.md
│   ├── SYSTEM_ARCHITECTURE.md
│   ├── DATABASE_SCHEMA.md
│   ├── API_SPECIFICATION.md
│   ├── FINANCIAL_DATA_SOURCES.md
│   ├── AI_ARCHITECTURE.md
│   ├── SECURITY_DESIGN.md
│   ├── COST_ANALYSIS.md
│   ├── DEVELOPMENT_ROADMAP.md
│   ├── TESTING_STRATEGY.md
│   └── BEGINNER_GUIDE.md        # <-- You are here!
├── backend/                     # Python FastAPI server + math + data + AI (Phase 0+)
├── frontend/                    # Next.js TypeScript web app (Phase 0+)
└── scripts/                     # Local DB backup & helper scripts (Phase 0+)
```

---

## 4. How We Will Work Together Going Forward

1. **You are always in control:** We never move to a new phase until the current phase works and makes sense to you.
2. **Every command explained:** Whenever I give you a terminal command to run in Windows PowerShell, I will explain *what* it does and *why* we are running it.
3. **Errors are learning moments:** If something fails, I will explain the exact root cause in plain English before fixing it.
4. **No fake shortcuts:** We will never fake live prices or skip tests just to look fast.
