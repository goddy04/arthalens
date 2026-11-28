# Cost Analysis & Free-Tier Sustainability Plan

> **Beginner Note:** Many tutorials accidentally hook you into services that look free on Day 1 and surprise you with a credit card bill on Day 31 (or wipe your database after 30 days!). This document verifies the **real limits of every free tool we use** so your personal ArthaLens setup stays reliably at **₹0 / month**.

---

## 1. Monthly Operating Cost Breakdown

### Mode A: Local-First on Your Windows PC *(Our Phase 1–5 Target)*

| Component | Technology | Monthly Cost | Hard Limits / Notes |
| :--- | :--- | :---: | :--- |
| Frontend Server | Next.js (Node.js local) | **₹0** | Unlimited |
| Backend Server | FastAPI + Uvicorn (Python local) | **₹0** | Unlimited |
| Background Worker | Procrastinate (uses PostgreSQL — zero Redis!) | **₹0** | Unlimited |
| Database | PostgreSQL 16+ (Docker / Local Windows) | **₹0** | Bound only by your hard drive |
| Local AI Option | Ollama (`gemma3:4b` / `qwen2.5:7b`) | **₹0** | Zero API limits; requires 8–16 GB RAM |
| Cloud AI Option | Google Gemini Flash Free Tier + Groq Free Tier | **₹0** | RPM/daily quotas; PII scrubbed |
| Financial Data | AMFI, MFapi.in, AMC Excels, Nifty TRI, NSE RSS, RBI DBIE, `yfinance` | **₹0** | Personal/non-commercial use only; polite caching |
| Web Search (Optional) | Tavily Free Tier (1,000 searches/mo) or Local SearXNG | **₹0** | No credit card needed for Tavily free tier |
| Charts & UI | Recharts (MIT) + TradingView Lightweight (Apache 2.0 + attribution) | **₹0** | Open-source |
| Notifications | In-app notification center | **₹0** | Unlimited |
| **TOTAL (Local Mode)** | | **₹0 / month** | **Zero credit card required anywhere** |

---

### Mode B: Future Free Cloud Deployment *(When You Want Access From Phone Anywhere)*

| Component | Recommended Free Provider | Monthly Cost | Verified Free-Tier Limits (2026) | How Our Architecture Stays Inside Limits |
| :--- | :--- | :---: | :--- | :--- |
| **Frontend Hosting** | **Vercel Hobby** *(or Cloudflare Pages)* | **₹0** | Vercel: 100 GB bandwidth/mo, personal use. Cloudflare Pages: unlimited static bandwidth. | Lightweight assets; API calls go directly to backend. |
| **Backend Hosting** | **Render Free Web Service** | **₹0** | 750 instance hours/mo, 5 GB egress, **spins down after 15 mins idle** (~30–50s cold wake). | Acceptable for a personal wealth dashboard; scheduled jobs do NOT rely on Render staying awake. |
| **PostgreSQL DB** | **Neon PostgreSQL Free Tier** | **₹0** | **1 GB storage/project**, 100 CU-hours/mo, scales to zero & auto-wakes in ms. **No 30-day deletion** (unlike Render Free Postgres) and **no 7-day hard pause** (unlike Supabase). | Curated history pruning keeps DB **< 400 MB** (~40% of cap). |
| **Scheduled Cron Jobs** | **GitHub Actions** | **₹0** | 2,000 free mins/mo on private repos (unlimited on public). | Nightly AMFI sync + weekly monitoring takes ~15 mins/month total (< 1% of quota!). |
| **Cloud AI** | **Gemini Free + Groq Free** | **₹0** | Daily/minute token limits. | Response caching + deterministic backend math minimizes token usage; automatic fallback if rate-limited. |
| **Future External Alerts** *(Optional)* | **Telegram Bot API** or **Brevo/Resend Free Tier** | **₹0** | Telegram: free unlimited alerts; Email free tiers: ~100–300 emails/day. | Easy plug-in later via `NotificationChannel`. |
| **TOTAL (Free Cloud Mode)** | | **₹0 / month** | | **Zero mandatory subscriptions** |

---

## 2. Free-Tier Traps We Explicitly Avoided

1. **Render Free PostgreSQL Trap:** Automatically deletes your entire database after **30 days**. We explicitly use **Local Postgres** -> **Neon Free Tier** instead.
2. **Supabase 7-Day Inactivity Pause:** Free Supabase databases pause if untouched for 7 days and require manual dashboard reactivation. Neon auto-wakes seamlessly on the next HTTP query.
3. **Redis Cloud Cost / Complexity:** Free Redis instances have tiny 25–30 MB memory limits and add another service to maintain. Using **Procrastinate on PostgreSQL** eliminates Redis completely.
4. **Database Storage Overflow:** Storing 10 years of daily NAV for all 14,000 Indian mutual fund schemes would exceed 3 GB and force paid DB upgrades. Curated + lazy-cached history keeps storage well under 400 MB.
5. **AI Token Drain:** Never asking the LLM to analyze raw 2,500-row CSV NAV histories! Python computes summary ratios first and sends compact ~500-token JSON summaries to the AI.

---

## 3. Honest Cost Reality: What Cannot Be Free If You Ever Commercialize

If you eventually decide to open ArthaLens to paying external users (commercial SaaS), free personal tiers are **no longer legally or operationally permitted**. Expected commercial upgrade points:
- **Legal / Regulatory:** SEBI Investment Adviser (RIA) registration / legal counsel before offering personalized commercial recommendations.
- **Licensed Indian Market Data:** Commercial AMFI/RTA NAV feeds, NSE Data & Analytics / BSE licensing, and licensed fundamental data vendors.
- **Commercial AI API Tier:** Paid Gemini/OpenAI/Anthropic API tier (Zero Data Retention / no model training on user prompts — typically pay-as-you-go, just a few dollars/month at small scale).
- **Always-On Cloud Compute:** Entry-level VPS / managed Render Starter + paid Neon/Postgres (~₹1,500–₹3,000/month total at early startup scale).

Because every external provider in our codebase sits behind an abstract Python interface (`DataProvider`, `LLMProvider`, `SearchProvider`, `NotificationChannel`), upgrading any single layer later requires **zero architectural rewrite**.
