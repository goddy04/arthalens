"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ExternalLink, RefreshCw, Search } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import {
  ApiError,
  authApi,
  type StockAnnouncementItem,
  stocksApi,
  type StockSummaryItem,
  type UserPublic,
} from "@/lib/api-client";

export default function StocksPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [stocks, setStocks] = useState<StockSummaryItem[]>([]);
  const [announcements, setAnnouncements] = useState<StockAnnouncementItem[]>([]);
  const [query, setQuery] = useState("");
  const [lookupSymbol, setLookupSymbol] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async (q?: string) => {
    const [list, anns] = await Promise.all([
      stocksApi.list(q),
      stocksApi.recentAnnouncements(),
    ]);
    setStocks(list);
    setAnnouncements(anns);
  }, []);

  useEffect(() => {
    async function init() {
      try {
        const me = await authApi.me();
        setUser(me);
        await loadData();
      } catch {
        router.push("/login");
      }
    }
    void init();
  }, [router, loadData]);

  async function handleSyncNse() {
    setSyncing(true);
    setError(null);
    setMsg(null);
    try {
      const res = await stocksApi.syncNseAnnouncements();
      setMsg(`Synced ${res.announcements_parsed} official NSE corporate announcements.`);
      await loadData(query);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach NSE RSS feed right now.");
    } finally {
      setSyncing(false);
    }
  }

  function handleDirectLookup(e: FormEvent) {
    e.preventDefault();
    const sym = lookupSymbol.trim().toUpperCase();
    if (sym) {
      router.push(`/stocks/${encodeURIComponent(sym)}`);
    }
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading Stock Explorer...
      </div>
    );
  }

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Indian Stock Explorer</h1>
          <p className="mt-1 text-sm text-slate-600">
            Cached EOD prices &amp; baseline fundamentals (personal research) paired with official
            NSE corporate announcements.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleSyncNse()}
          disabled={syncing}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${syncing ? "animate-spin" : ""}`} />
          {syncing ? "Syncing NSE RSS..." : "Sync Official NSE Filings"}
        </button>
      </div>

      {msg && (
        <div className="mt-4 rounded-xl bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {msg}
        </div>
      )}
      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      <div className="mt-6 grid gap-4 md:grid-cols-2">
        <div className="relative rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <Search className="pointer-events-none absolute left-7 top-6.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              void loadData(e.target.value);
            }}
            placeholder="Filter tracked stocks (e.g., TCS, HDFC, ITC)..."
            className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm outline-none focus:border-emerald-600"
          />
        </div>

        <form
          onSubmit={handleDirectLookup}
          className="flex gap-2 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs"
        >
          <input
            type="text"
            value={lookupSymbol}
            onChange={(e) => setLookupSymbol(e.target.value)}
            placeholder="Analyze any NSE symbol (e.g., TITAN, MARUTI)..."
            className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-sm outline-none focus:border-emerald-600"
          />
          <button
            type="submit"
            className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
          >
            Analyze →
          </button>
        </form>
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs lg:col-span-2">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
              <tr>
                <th className="px-4 py-3">Symbol &amp; Company</th>
                <th className="px-4 py-3">Sector</th>
                <th className="px-4 py-3 text-right">Last EOD Price</th>
                <th className="px-4 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {stocks.map((st) => (
                <tr key={st.nse_symbol} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3">
                    <Link
                      href={`/stocks/${st.nse_symbol}`}
                      className="font-semibold text-slate-900 hover:text-emerald-700 hover:underline"
                    >
                      {st.nse_symbol}
                    </Link>
                    <div className="text-xs text-slate-500">{st.company_name}</div>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600">{st.sector ?? "—"}</td>
                  <td className="px-4 py-3 text-right font-mono text-sm text-slate-900">
                    {st.latest_price ? `₹${st.latest_price}` : "Click to fetch"}
                  </td>
                  <td className="px-4 py-3">
                    {st.latest_price_date ? (
                      <FreshnessBadge
                        freshness={st.freshness}
                        asOfDate={st.latest_price_date}
                        source="Yahoo Finance EOD (Personal)"
                      />
                    ) : (
                      <span className="text-xs text-slate-400">Not cached yet</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <h2 className="text-sm font-semibold text-slate-900">
            Recent NSE Corporate Filings
          </h2>
          {announcements.length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">
              Click <strong>Sync Official NSE Filings</strong> above to pull the latest exchange
              announcements.
            </p>
          ) : (
            <div className="mt-3 max-h-96 space-y-2.5 overflow-y-auto">
              {announcements.slice(0, 12).map((a) => (
                <div key={a.id} className="rounded-xl bg-slate-50 p-3 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-slate-800">
                      {a.nse_symbol ?? "NSE"}
                    </span>
                    {a.is_corporate_action && (
                      <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-medium text-amber-900">
                        Corporate Action
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-slate-700">{a.headline}</p>
                  {a.attachment_url && (
                    <a
                      href={a.attachment_url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 hover:underline"
                    >
                      Source Filing <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
