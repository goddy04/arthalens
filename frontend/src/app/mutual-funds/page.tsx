"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { GitCompare, RefreshCw, Search } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import {
  ApiError,
  authApi,
  mfApi,
  type MFSchemeSummary,
  type UserPublic,
} from "@/lib/api-client";

export default function MutualFundsPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);

  const [items, setItems] = useState<MFSchemeSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [totalCatalog, setTotalCatalog] = useState(0);
  const [categories, setCategories] = useState<string[]>([]);
  const [amcs, setAmcs] = useState<string[]>([]);

  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [amc, setAmc] = useState("");
  const [plan, setPlan] = useState("direct");
  const [option, setOption] = useState("growth");
  const [page, setPage] = useState(1);

  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [compareBasket, setCompareBasket] = useState<string[]>([]);

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      const res = await mfApi.list({
        q: query,
        category,
        amc,
        plan,
        option,
        page,
        page_size: 20,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load mutual funds.");
    } finally {
      setLoading(false);
    }
  }, [query, category, amc, plan, option, page]);

  const loadFilters = useCallback(async () => {
    const f = await mfApi.getFilters();
    setTotalCatalog(f.total_schemes);
    setCategories(f.categories);
    setAmcs(f.amcs);
  }, []);

  useEffect(() => {
    async function init() {
      try {
        const me = await authApi.me();
        setUser(me);
        await loadFilters();
      } catch {
        router.push("/login");
      }
    }
    void init();
  }, [router, loadFilters]);

  useEffect(() => {
    if (user) {
      void loadList();
    }
  }, [user, loadList]);

  async function handleSyncAmfi() {
    setSyncing(true);
    setError(null);
    setStatusMsg(null);
    try {
      const res = await mfApi.syncAmfi();
      setStatusMsg(
        `Synced ${res.schemes_upserted.toLocaleString("en-IN")} official AMFI schemes (${res.rows_rejected} invalid rows safely rejected).`,
      );
      await loadFilters();
      await loadList();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not reach AMFI right now. Existing cached schemes remain available.",
      );
    } finally {
      setSyncing(false);
    }
  }

  function toggleCompare(code: string) {
    setCompareBasket((prev) => {
      if (prev.includes(code)) return prev.filter((c) => c !== code);
      if (prev.length >= 4) return prev;
      return [...prev, code];
    });
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading Mutual Fund Explorer...
      </div>
    );
  }

  const totalPages = Math.max(1, Math.ceil(total / 20));

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">
            Mutual Fund Explorer
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Official AMFI daily EOD NAVs ({totalCatalog.toLocaleString("en-IN")} schemes in local
            PostgreSQL). Defaults to <strong>Direct · Growth</strong> plans.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleSyncAmfi()}
          disabled={syncing}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${syncing ? "animate-spin" : ""}`} />
          {syncing ? "Syncing Official AMFI NAVs..." : "Sync Official AMFI NAVs"}
        </button>
      </div>

      {statusMsg && (
        <div className="mt-4 rounded-xl bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {statusMsg}
        </div>
      )}
      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {/* Search & Filters */}
      <div className="mt-6 grid gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs md:grid-cols-5">
        <div className="relative md:col-span-2">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            placeholder="Search by fund name or AMFI code (e.g., Parag Parikh, Nifty 50)..."
            className="w-full rounded-xl border border-slate-300 py-2 pl-9 pr-3 text-sm outline-none focus:border-emerald-600"
          />
        </div>

        <select
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setPage(1);
          }}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
        >
          <option value="">All SEBI Categories</option>
          {categories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>

        <select
          value={amc}
          onChange={(e) => {
            setAmc(e.target.value);
            setPage(1);
          }}
          className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
        >
          <option value="">All AMCs</option>
          {amcs.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>

        <div className="flex gap-2">
          <select
            value={plan}
            onChange={(e) => {
              setPlan(e.target.value);
              setPage(1);
            }}
            className="w-1/2 rounded-xl border border-slate-300 px-2.5 py-2 text-xs"
          >
            <option value="direct">Direct</option>
            <option value="regular">Regular</option>
            <option value="all">All Plans</option>
          </select>
          <select
            value={option}
            onChange={(e) => {
              setOption(e.target.value);
              setPage(1);
            }}
            className="w-1/2 rounded-xl border border-slate-300 px-2.5 py-2 text-xs"
          >
            <option value="growth">Growth</option>
            <option value="idcw_payout">IDCW</option>
            <option value="all">All Opts</option>
          </select>
        </div>
      </div>

      {/* Compare Basket Sticky Bar */}
      {compareBasket.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3">
          <span className="text-xs font-medium text-emerald-900">
            Selected for Comparison ({compareBasket.length}/4):{" "}
            <span className="font-mono">{compareBasket.join(", ")}</span>
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setCompareBasket([])}
              className="text-xs text-slate-600 hover:underline"
            >
              Clear
            </button>
            <Link
              href={`/mutual-funds/compare?codes=${compareBasket.join(",")}`}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-white ${
                compareBasket.length >= 2
                  ? "bg-emerald-700 hover:bg-emerald-800"
                  : "pointer-events-none bg-slate-400"
              }`}
            >
              <GitCompare className="h-3.5 w-3.5" />
              Compare Selected
            </Link>
          </div>
        </div>
      )}

      {/* Results Table */}
      <div className="mt-5 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
        {totalCatalog === 0 ? (
          <div className="p-10 text-center">
            <p className="text-sm font-medium text-slate-900">
              Your local mutual fund catalog is empty.
            </p>
            <p className="mt-1 text-xs text-slate-600">
              Click <strong>Sync Official AMFI NAVs</strong> above to download today&apos;s official
              AMFI feed into PostgreSQL (takes ~2–5 seconds).
            </p>
          </div>
        ) : loading ? (
          <div className="p-10 text-center text-sm text-slate-500">Searching schemes...</div>
        ) : items.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-500">
            No schemes match your filters. Try broadening your search.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-4 py-3">Compare</th>
                  <th className="px-4 py-3">Scheme &amp; AMC</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3 text-right">Latest NAV</th>
                  <th className="px-4 py-3">Freshness</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((item) => {
                  const checked = compareBasket.includes(item.amfi_scheme_code);
                  return (
                    <tr key={item.amfi_scheme_code} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleCompare(item.amfi_scheme_code)}
                          className="h-4 w-4 rounded border-slate-300 accent-emerald-700"
                        />
                      </td>
                      <td className="px-4 py-3">
                        <Link
                          href={`/mutual-funds/${item.amfi_scheme_code}`}
                          className="font-medium text-slate-900 hover:text-emerald-700 hover:underline"
                        >
                          {item.scheme_name}
                        </Link>
                        <div className="mt-0.5 text-xs text-slate-500">
                          {item.amc_name ?? "—"} · Code: {item.amfi_scheme_code} ·{" "}
                          <span className="capitalize">{item.plan_type}</span>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-600">
                        {item.sebi_sub_category ?? item.sebi_category ?? "—"}
                      </td>
                      <td className="px-4 py-3 text-right font-mono text-sm font-medium text-slate-900">
                        {item.latest_nav ? `₹${item.latest_nav}` : "—"}
                        <div className="font-sans text-[11px] font-normal text-slate-500">
                          {item.latest_nav_date ?? ""}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <FreshnessBadge
                          freshness={item.freshness}
                          asOfDate={item.latest_nav_date}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Pagination */}
      {total > 20 && (
        <div className="mt-4 flex items-center justify-between text-xs text-slate-600">
          <span>
            Showing page {page} of {totalPages} ({total.toLocaleString("en-IN")} matching schemes)
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </AppShell>
  );
}
