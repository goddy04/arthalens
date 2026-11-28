# AI & Web Research Architecture

> **Beginner Note:** Think of an AI Large Language Model (LLM) as a brilliant financial communicator who is terrible at doing calculator math in its head and sometimes guesses when it doesn't know an answer. Our architecture solves both problems permanently: **our Python backend does 100% of the math and database lookups**, hands the verified numbers to the AI, and lets the AI explain, compare, and summarize — with clickable citations and zero made-up numbers.

---

## 1. The Golden Rule: Deterministic Math vs. AI Reasoning

| Responsibility | Deterministic Backend Engine (Python `Decimal`) | AI Intelligence Layer (LLM) |
| :--- | :---: | :---: |
| SIP projections, inflation adjustments, required corpus | **100% Backend** | Explains assumptions & scenarios |
| Portfolio valuation, XIRR, CAGR, FIFO tax lots | **100% Backend** | Summarizes performance in plain English |
| Rolling returns, Sharpe, Sortino, Max Drawdown, Overlap % | **100% Backend** | Interprets risk trade-offs for a beginner |
| Readiness check (Emergency fund & high-interest debt gate) | **100% Backend** | Communicates next steps empathetically |
| Asset allocation rules & rebalancing rupee deltas | **100% Backend** | Explains *why* rebalancing helps |
| Comparing 2–4 shortlisted funds qualitatively & explaining risks | Supplies verified metrics table | **Primary AI Strength** |
| Summarizing NSE filings, AMC factsheets, SEBI circulars, news | Fetches & validates source docs | **Primary AI Strength** |
| Answering natural-language "What-If" questions | Executes exact simulation tool | Translates user intent -> calls tool -> explains output |

---

## 2. Hybrid AI Provider Architecture (₹0 Cost + Full Offline Resilience)

All AI features communicate through one clean internal interface (`LLMProvider`). You can switch providers anytime in **Settings** without changing a single feature:

```mermaid
flowchart TB
    UserQ["User Question / Insight Request"]
    Router["AI Orchestrator & Tool Controller"]
    Tools["Deterministic Backend Tools (Profile, Goals, Portfolio, SIP Simulator, MF/Stock Analytics)"]
    Scrubber["PII Scrubber & Privacy Filter"]

    subgraph Providers["Pluggable LLM Providers (Switchable in Settings)"]
        P1["1. Local Ollama (100% Private, Offline, ₹0)"]
        P2["2. Google Gemini Flash Free Tier (PII Scrubbed, ₹0)"]
        P3["3. Groq Free Tier - Llama/Qwen (PII Scrubbed, Fast Overflow, ₹0)"]
        P4["4. Deterministic Template Fallback (Zero LLM Needed, Always Works)"]
    end

    Guard["Compliance & Citation Validator (SEBI Disclaimer + Fact Check)"]
    Reply["Structured Response + Citations + Verified Math Cards"]

    UserQ --> Router
    Router <-->|"1. Fetch Verified Facts & Run Math"| Tools
    Router -->|"2. Prepare Context"| Scrubber
    Scrubber -->|"Full Local Context (Unmasked)"| P1
    Scrubber -->|"Stripped PII / Optional Ratio Mode"| P2
    Scrubber -->|"Stripped PII / Optional Ratio Mode"| P3
    Router -->|"If All LLMs Offline / Rate-Limited"| P4
    P1 & P2 & P3 & P4 --> Guard --> Reply
```

### Provider Details & Verified Trade-Offs
1. **Google Gemini API (Free Tier — Primary Cloud Option):**
   - *Pros:* Strong reasoning, generous Flash-class access, zero strain on your Windows PC.
   - *Verified Privacy Catch:* Google's Free Tier terms state that prompts and responses **may be logged and used by Google to improve models**.
   - *Our Mitigation:* Mandatory **PII Scrubber** + visible Privacy Banner in Settings + optional **Ratio-Only Cloud Mode**.
2. **Groq API (Free Tier — Secondary Cloud Overflow):**
   - *Pros:* Extremely fast inference on open-weight models (Llama / Qwen), great automatic fallback if Gemini hits a `429 Rate Limit`.
   - *Limits:* Per-minute and daily token caps (RPM/TPD).
3. **Local Ollama (100% Private Local Option):**
   - *Pros:* Runs directly on your Windows PC (`http://localhost:11434`). **Zero data ever leaves your computer**, zero rate limits, works completely offline! Recommended models based on your PC RAM: `gemma3:4b` / `qwen2.5:3b` (8 GB RAM) or `qwen2.5:7b` / `llama3.1:8b` (16 GB+ RAM).
4. **Deterministic Fallback Engine (Always-On Safety Net):**
   - If you have no internet AND Ollama is not running, the app gracefully switches to deterministic template summaries (structured tables, rule-based explanations, verified charts). **Core wealth planning, tracking, alerts, and calculators never break.**

---

## 3. Privacy Shield: PII Scrubber & Modes

Before sending *any* payload to a cloud LLM (Gemini or Groq), our `PIIScrubber` runs deterministically:
- **Always Stripped:** Full name, email address, phone number, PAN, folio numbers, bank/broker names, and free-text personal notes.
- **4 User-Selectable Privacy Modes (in Settings):**
  1. **`anonymized_cloud` (Default):** Strips all personal identifiers (name/email/folios) while sending numeric figures needed to explain your portfolio accurately.
  2. **`ratio_only_cloud` (Extra Strict):** Replaces exact rupee balances with normalized percentages and broad bands (e.g., *"Monthly surplus ratio: 28%, Goal horizon: 5 years, Equity allocation: 65%"*) — your exact salary and net worth never leave your PC!
  3. **`local_only`:** Routes 100% of AI requests strictly to local Ollama (blocks all cloud LLM calls).
  4. **`disabled`:** Disables LLM generation; uses deterministic explanations only.

---

## 4. Verified Tool-Calling Workflow (Example)

When you ask: *"I earn ₹40,000/month and want ₹5 lakh in 3 years. What happens if I increase my SIP by ₹2,000?"*

1. **Intent Recognition:** The AI Orchestrator sees a financial planning & SIP simulation question.
2. **Backend Tool Execution (Deterministic):**
   - Calls `get_user_readiness_summary(user_id)` -> checks emergency fund & debt.
   - Calls `classify_goal_horizon(target_months=36)` -> returns `Short-Term (≤ 3 years)` + rule: *Do not recommend pure equity for 3-year goals*.
   - Calls `simulate_sip_scenarios(target_inr=500000, months=36, monthly_sip=..., delta_sip=2000)` -> calculates exact `Decimal` outcomes at conservative (6%), moderate (7.5%), and debt/hybrid rates.
3. **Grounded Prompt Assembly:** Only the verified JSON outputs from Step 2 are passed into the LLM prompt with strict instructions: *"Quote ONLY the exact numbers provided in `verified_data`. Do not invent additional statistics. Clearly state assumptions and risks."*
4. **UI Rendering:** The chat shows both the **AI's plain-English explanation** AND an interactive **Verified Calculation Card** rendered directly from the backend JSON (so even if an LLM mistyped a word, the verified math table is right beside it!).

---

## 5. Compliant Web Research Engine

Unlike naive "search-and-summarize" bots that blindly trust unreliable blog snippets, ArthaLens runs a **6-stage verification pipeline**:

```mermaid
flowchart LR
    Q["Research Topic (e.g., Parag Parikh Flexi Cap / TCS Q3 Results)"]
    S1["1. Official First: NSE RSS, SEBI RSS, AMC Docs, RBI DBIE"]
    S2["2. Web Discovery: Tavily Free Tier (1k/mo) or Local SearXNG"]
    S3["3. Source Fetch: Download Public Filing/Page (respecting robots.txt)"]
    S4["4. Extract Claims + Tag Source Tier & Publish Date"]
    S5["5. Cross-Check: Detect Conflicting Figures or Outdated Claims"]
    S6["6. Store Structured Report (Facts | Opinions | Conflicts | AI Synthesis)"]

    Q --> S1 & S2 --> S3 --> S4 --> S5 --> S6
```

### Mandatory Report Structure (Stored in `ai_research_reports`)
Every generated report enforces four distinct sections in JSON and UI:
1. **`verified_facts`**: Concrete figures/events directly backed by Tier-1/Tier-2 sources (AMFI, SEBI, NSE filings, AMC factsheets, RBI), each with clickable source URL & date.
2. **`third_party_opinions`**: Media commentary or analyst forecasts explicitly labeled as opinion—never presented as certainty.
3. **`conflicting_or_stale_findings`**: Explicit callouts if two sources disagree (e.g., an outdated blog citing an old expense ratio vs. the latest AMC factsheet).
4. **`ai_interpretation_md`**: Clear beginner-friendly synthesis explaining what the evidence means for an investor, including key unknowns.

---

## 6. Regulatory & Anti-Hallucination Guardrails

Every AI system prompt and output validator enforces these hard constraints:
- **Never claim to be a SEBI-Registered Investment Adviser (RIA)** or licensed fund manager.
- **Never promise guaranteed returns** or claim any market-linked investment is "risk-free" or "safe".
- **Never suggest immediate panic selling** based on short-term market drops.
- **Always state uncertainty** when underlying data is missing, stale, or unavailable (`"I do not have the latest monthly holdings disclosure for this fund, so I cannot calculate exact stock overlap."`).
- **Explicit Memory Consent:** Whenever the AI notices a reusable user preference (e.g., *"I prefer avoiding tobacco/alcohol stocks"*), it asks permission before saving it to `ai_user_memories`, and users can inspect or delete any memory with one click.
