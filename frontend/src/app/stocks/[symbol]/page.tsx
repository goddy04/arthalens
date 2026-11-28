"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AlertTriangle, ArrowLeft, CheckCircle2, ExternalLink, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { NavLineChart } from "@/components/NavLineChart";
import {
  ApiError,
  authApi,
  type StockDetailBundle,
  stocksApi,
  type UserPublic,
} from "@/lib/api-client";

export default function StockDetailPage() {
  const params = useParams<{ symbol: string }>();
  const symbol = params.symbol.toUpperCase();
  const router = useRouter();

  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [detail, setDetail] = useState<StockDetailBundle | null>(null);
  const [period, setPeriod] = useState<"1y" | "3y" | "5y" | "10y" | "max">("1y");
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function init() {
      try {
        const [me, det] = await Promise.all([authApi.me(), stocksApi.getDetail(symbol)]);
        setUser(me);
        setDetail(det);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
        } else {
          setError(err instanceof ApiError ? err.message : "Could not load stock analysis.");
        }
      }
    }
    void init();
  }, [router, symbol]);

  async function handleRefresh() {
    setRefreshing(true);
    setError(null);
    try {
      await stocksApi.refresh(symbol);
      const det = await stocksApi.getDetail(symbol);
      setDetail(det);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not refresh quote.");
    } finally {
      setRefreshing(false);
    }
  }

  if (!user || !detail) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        {error ?? `Loading ${symbol} fundamentals & price history...`}
      </div>
    );
  }

  const { stock, fundamentals, red_flags, price_history, announcements } = detail;

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <Link
        href="/stocks"
        className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Stock Explorer
      </Link>

      <div className="mt-4 flex flex-wrap items-start justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-mono text-xs font-semibold text-slate-800">
              NSE: {stock.nse_symbol}
            </span>
            {stock.sector && (
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs text-emerald-800">
                {stock.sector}
              </span>
            )}
            <FreshnessBadge
              freshness={stock.freshness}
              asOfDate={stock.latest_price_date}
              source="Yahoo Finance EOD (Personal)"
            />
          </div>
          <h1 className="mt-2 text-2xl font-semibold text-slate-900">{stock.company_name}</h1>
          <p className="mt-0.5 text-xs text-slate-500">
            Market Cap: {stock.market_cap_crores ? `₹${Number(stock.market_cap_crores).toLocaleString("en-IN")} Cr` : "Unavailable"}
            {stock.industry ? ` · ${stock.industry}` : ""}
          </p>
        </div>

        <div className="flex items-center gap-4">
          <div className="text-right">
            <div className="text-xs text-slate-500">Last EOD Price</div>
            <div className="font-mono text-2xl font-semibold text-slate-900">
              {stock.latest_price ? `₹${stock.latest_price}` : "Unavailable"}
            </div>
            <div className="text-xs text-slate-500">{stock.latest_price_date ?? ""}</div>
          </div>
          <button
            type="button"
            onClick={() => void handleRefresh()}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Price Chart */}
      <div className="mt-6">
        <NavLineChart
          points={price_history}
          period={period}
          onChangePeriod={setPeriod}
        />
      </div>

      {/* Fundamental Red-Flag Panel */}
      <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          Deterministic Fundamental Red-Flag Check
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Evaluates cash flow quality, leverage, profitability, and valuation — ignoring routine
          short-term price noise.
        </p>

        {red_flags.length === 0 ? (
          <div className="mt-4 flex items-center gap-2 rounded-xl bg-emerald-50 p-4 text-sm text-emerald-900">
            <CheckCircle2 className="h-5 w-5 shrink-0" />
            No structural fundamental red flags detected in currently available financial data.
          </div>
        ) : (
          <div className="mt-4 space-y-3">
            {red_flags.map((rf) => (
              <div
                key={rf.code}
                className={`rounded-xl border p-4 text-xs ${
                  rf.severity === "critical"
                    ? "border-rose-200 bg-rose-50 text-rose-900"
                    : rf.severity === "warning"
                      ? "border-amber-200 bg-amber-50 text-amber-900"
                      : "border-sky-200 bg-sky-50 text-sky-900"
                }`}
              >
                <div className="flex items-center gap-2 font-semibold">
                  <AlertTriangle className="h-4 w-4" />
                  <span className="uppercase">[{rf.severity}]</span> {rf.title}
                </div>
                <p className="mt-1.5">{rf.reasoning}</p>
                <p className="mt-1 font-medium">What to investigate: {rf.what_to_check}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Key Ratios Grid */}
      <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          Key Financial Ratios &amp; Cash Flows (TTM)
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Unavailable free-tier fields are explicitly labeled &quot;Unavailable (source gap)&quot; —
          never fabricated.
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 md:grid-cols-4">
          {[
            { label: "P/E Ratio", val: fundamentals?.pe_ratio ? `${fundamentals.pe_ratio}x` : "Unavailable" },
            { label: "P/B Ratio", val: fundamentals?.pb_ratio ? `${fundamentals.pb_ratio}x` : "Unavailable" },
            { label: "EPS (TTM)", val: fundamentals?.eps ? `₹${fundamentals.eps}` : "Unavailable" },
            { label: "ROE", val: fundamentals?.roe_pct ? `${fundamentals.roe_pct}%` : "Unavailable" },
            { label: "ROCE", val: fundamentals?.roce_pct ? `${fundamentals.roce_pct}%` : "Unavailable (source gap)" },
            { label: "Debt / Equity", val: fundamentals?.debt_to_equity ? `${fundamentals.debt_to_equity}x` : "Unavailable" },
            { label: "Dividend Yield", val: fundamentals?.dividend_yield_pct ? `${fundamentals.dividend_yield_pct}%` : "Unavailable" },
            { label: "Revenue (Cr)", val: fundamentals?.revenue_cr ? `₹${fundamentals.revenue_cr} Cr` : "Unavailable" },
            { label: "Net Profit (Cr)", val: fundamentals?.net_profit_cr ? `₹${fundamentals.net_profit_cr} Cr` : "Unavailable" },
            { label: "Operating Cash Flow", val: fundamentals?.operating_cash_flow_cr ? `₹${fundamentals.operating_cash_flow_cr} Cr` : "Unavailable" },
            { label: "Promoter / Insider %", val: fundamentals?.promoter_holding_pct ? `${fundamentals.promoter_holding_pct}%` : "Unavailable" },
            { label: "Institutional %", val: fundamentals?.institutional_holding_pct ? `${fundamentals.institutional_holding_pct}%` : "Unavailable" },
          ].map((m) => (
            <div key={m.label} className="rounded-xl bg-slate-50 p-3.5">
              <div className="text-xs text-slate-500">{m.label}</div>
              <div className="mt-1 font-mono text-sm font-semibold text-slate-900">{m.val}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Corporate Announcements */}
      {announcements.length > 0 && (
        <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <h2 className="text-base font-semibold text-slate-900">
            Official NSE Corporate Announcements
          </h2>
          <div className="mt-3 space-y-2.5">
            {announcements.map((a) => (
              <div key={a.id} className="rounded-xl bg-slate-50 p-3.5 text-xs">
                <div className="font-medium text-slate-900">{a.headline}</div>
                <div className="mt-1 flex items-center gap-3 text-slate-500">
                  <span>{a.published_at.slice(0, 10)}</span>
                  {a.attachment_url && (
                    <a
                      href={a.attachment_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-emerald-700 hover:underline"
                    >
                      Open Official Filing <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </AppShell>
  );
}
