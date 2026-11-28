"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, type FormEvent, useEffect, useState } from "react";
import { GitCompare } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import {
  ApiError,
  authApi,
  mfApi,
  type MFCompareResponse,
  type UserPublic,
} from "@/lib/api-client";

function CompareFundsContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);

  const [codesInput, setCodesInput] = useState(searchParams.get("codes") ?? "");
  const [result, setResult] = useState<MFCompareResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function runCompare(rawCodes: string) {
    const codes = rawCodes
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (codes.length < 2) {
      setError("Enter 2 to 4 AMFI scheme codes separated by commas (or select funds in Explorer).");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await mfApi.compare(codes);
      setResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not compare funds.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    async function init() {
      try {
        const me = await authApi.me();
        setUser(me);
        const initial = searchParams.get("codes");
        if (initial) {
          setCodesInput(initial);
          await runCompare(initial);
        }
      } catch {
        router.push("/login");
      }
    }
    void init();
  }, [router, searchParams]);

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void runCompare(codesInput);
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading Comparison Engine...
      </div>
    );
  }

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <h1 className="text-2xl font-semibold text-slate-900">
        Mutual Fund Comparison Engine
      </h1>
      <p className="mt-1 text-sm text-slate-600">
        Compare 2–4 schemes side by side across rolling consistency, risk-adjusted ratios,
        drawdowns, and pairwise portfolio overlap.
      </p>

      <form
        onSubmit={handleSubmit}
        className="mt-6 flex flex-wrap gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs"
      >
        <input
          type="text"
          value={codesInput}
          onChange={(e) => setCodesInput(e.target.value)}
          placeholder="Enter 2–4 AMFI scheme codes, e.g., 122639, 120503"
          className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2 text-sm outline-none focus:border-emerald-600"
        />
        <button
          type="submit"
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-5 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
        >
          <GitCompare className="h-4 w-4" />
          {loading ? "Comparing..." : "Compare Funds"}
        </button>
      </form>

      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {result && (
        <>
          <div className="mt-6 overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-xs">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-600">
                <tr>
                  <th className="px-4 py-3">Metric</th>
                  {result.funds.map((f) => (
                    <th key={f.scheme.amfi_scheme_code} className="px-4 py-3">
                      <div className="font-semibold text-slate-900">{f.scheme.scheme_name}</div>
                      <div className="mt-1 flex items-center gap-2 font-normal">
                        <span className="capitalize">{f.scheme.plan_type}</span>
                        <FreshnessBadge
                          freshness={f.scheme.freshness}
                          asOfDate={f.scheme.latest_nav_date}
                        />
                      </div>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {[
                  { label: "Category", get: (f: MFCompareResponse["funds"][number]) => f.scheme.sebi_sub_category ?? "—" },
                  { label: "Latest NAV", get: (f: MFCompareResponse["funds"][number]) => (f.scheme.latest_nav ? `₹${f.scheme.latest_nav}` : "—") },
                  { label: "1Y CAGR", get: (f: MFCompareResponse["funds"][number]) => (f.metrics?.cagr_1y ? `${f.metrics.cagr_1y}%` : "Unavailable") },
                  { label: "3Y CAGR", get: (f: MFCompareResponse["funds"][number]) => (f.metrics?.cagr_3y ? `${f.metrics.cagr_3y}%` : "Unavailable") },
                  { label: "5Y CAGR", get: (f: MFCompareResponse["funds"][number]) => (f.metrics?.cagr_5y ? `${f.metrics.cagr_5y}%` : "Unavailable") },
                  { label: "3Y Rolling Median", get: (f: MFCompareResponse["funds"][number]) => (f.metrics?.rolling_3y_median ? `${f.metrics.rolling_3y_median}%` : "Unavailable") },
                  { label: "3Y Volatility", get: (f: MFCompareResponse["funds"][number]) => (f.metrics?.std_dev_3y ? `${f.metrics.std_dev_3y}%` : "Unavailable") },
                  { label: "3Y Sharpe Ratio", get: (f: MFCompareResponse["funds"][number]) => f.metrics?.sharpe_3y ?? "Unavailable" },
                  { label: "3Y Sortino Ratio", get: (f: MFCompareResponse["funds"][number]) => f.metrics?.sortino_3y ?? "Unavailable" },
                  { label: "5Y Max Drawdown", get: (f: MFCompareResponse["funds"][number]) => (f.metrics?.max_drawdown_5y ? `${f.metrics.max_drawdown_5y}%` : "Unavailable") },
                ].map((row) => (
                  <tr key={row.label}>
                    <td className="px-4 py-3 font-medium text-slate-700">{row.label}</td>
                    {result.funds.map((f) => (
                      <td key={f.scheme.amfi_scheme_code} className="px-4 py-3 font-mono text-slate-900">
                        {row.get(f)}
                      </td>
                    ))}
                  </tr>
                ))}
                <tr>
                  <td className="px-4 py-3 font-medium text-slate-700">Suitability Notes</td>
                  {result.funds.map((f) => (
                    <td key={f.scheme.amfi_scheme_code} className="px-4 py-3 text-slate-600">
                      {f.suitability_notes.length > 0
                        ? f.suitability_notes.join(" ")
                        : "Standard Direct Growth profile."}
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>

          {/* Pairwise Overlap */}
          <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h2 className="text-base font-semibold text-slate-900">
              Pairwise Portfolio Overlap
            </h2>
            <div className="mt-4 space-y-3">
              {result.pairwise_overlap.map((ov) => (
                <div
                  key={`${ov.scheme_a}-${ov.scheme_b}`}
                  className="rounded-xl border border-slate-200 p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-slate-900">
                      {ov.scheme_a} ↔ {ov.scheme_b}
                    </span>
                    <span className="rounded-full bg-slate-100 px-3 py-0.5 font-mono text-xs font-semibold text-slate-900">
                      {ov.overlap_pct !== null ? `${ov.overlap_pct}% overlap` : "Holdings unavailable"}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-600">{ov.note}</p>
                </div>
              ))}
            </div>
            <p className="mt-4 text-[11px] text-slate-500">{result.disclaimer}</p>
          </div>
        </>
      )}
    </AppShell>
  );
}

export default function CompareFundsPage() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
          Loading Comparison Engine...
        </div>
      }
    >
      <CompareFundsContent />
    </Suspense>
  );
}
