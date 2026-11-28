"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ArrowLeft, Upload } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import { NavLineChart } from "@/components/NavLineChart";
import {
  ApiError,
  authApi,
  mfApi,
  type MFDetailBundle,
  type MFHoldingsBundle,
  type UserPublic,
} from "@/lib/api-client";

export default function MutualFundDetailPage() {
  const params = useParams<{ schemeCode: string }>();
  const schemeCode = params.schemeCode;
  const router = useRouter();

  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [detail, setDetail] = useState<MFDetailBundle | null>(null);
  const [holdings, setHoldings] = useState<MFHoldingsBundle | null>(null);
  const [period, setPeriod] = useState<"1y" | "3y" | "5y" | "10y" | "max">("5y");
  const [navPoints, setNavPoints] = useState<{ date: string; nav: string }[]>([]);
  const [loadingChart, setLoadingChart] = useState(false);

  const [uploadMonth, setUploadMonth] = useState("2026-10-31");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadMsg, setUploadMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadHoldings = useCallback(async () => {
    const h = await mfApi.getHoldings(schemeCode);
    setHoldings(h);
  }, [schemeCode]);

  useEffect(() => {
    async function init() {
      try {
        const [me, det, h] = await Promise.all([
          authApi.me(),
          mfApi.getDetail(schemeCode),
          mfApi.getHoldings(schemeCode),
        ]);
        setUser(me);
        setDetail(det);
        setHoldings(h);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          router.push("/login");
        } else {
          setError(err instanceof ApiError ? err.message : "Could not load fund details.");
        }
      }
    }
    void init();
  }, [router, schemeCode]);

  useEffect(() => {
    if (!detail) return;
    async function loadHistory() {
      setLoadingChart(true);
      try {
        const hist = await mfApi.getNavHistory(schemeCode, period);
        setNavPoints(hist.points);
      } finally {
        setLoadingChart(false);
      }
    }
    void loadHistory();
  }, [detail, schemeCode, period]);

  async function handleUploadHoldings(e: FormEvent) {
    e.preventDefault();
    if (!uploadFile) return;
    setError(null);
    setUploadMsg(null);
    try {
      const res = await mfApi.uploadHoldings(schemeCode, uploadFile, uploadMonth);
      setUploadMsg(
        `Imported ${res.holdings_imported} holdings for disclosure month ${res.disclosure_month}.`,
      );
      setUploadFile(null);
      await loadHoldings();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to parse AMC holdings file.");
    }
  }

  if (!user || !detail) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        {error ?? "Loading fund analytics & historical NAVs..."}
      </div>
    );
  }

  const { scheme, metrics, tax_rule } = detail;

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <Link
        href="/mutual-funds"
        className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Mutual Fund Explorer
      </Link>

      <div className="mt-4 flex flex-wrap items-start justify-between gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
              {scheme.sebi_sub_category ?? scheme.sebi_category ?? "Mutual Fund"}
            </span>
            <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium capitalize text-emerald-800">
              {scheme.plan_type} · {scheme.option_type}
            </span>
            <FreshnessBadge freshness={scheme.freshness} asOfDate={scheme.latest_nav_date} />
          </div>
          <h1 className="mt-2 text-2xl font-semibold text-slate-900">{scheme.scheme_name}</h1>
          <p className="mt-1 text-xs text-slate-500">
            {scheme.amc_name ?? "—"} · AMFI Code: {scheme.amfi_scheme_code}
            {scheme.isin_growth ? ` · ISIN: ${scheme.isin_growth}` : ""}
          </p>
        </div>

        <div className="text-right">
          <div className="text-xs text-slate-500">Latest Official NAV</div>
          <div className="font-mono text-2xl font-semibold text-slate-900">
            {scheme.latest_nav ? `₹${scheme.latest_nav}` : "Unavailable"}
          </div>
          <div className="text-xs text-slate-500">As of {scheme.latest_nav_date ?? "—"}</div>
        </div>
      </div>

      {/* NAV Chart */}
      <div className="mt-6">
        <NavLineChart
          points={navPoints}
          period={period}
          onChangePeriod={setPeriod}
          loading={loadingChart}
        />
      </div>

      {/* Deterministic Quant Metrics */}
      <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          Deterministic Performance &amp; Risk Metrics
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">
          Computed strictly from cached historical NAVs (Sharpe/Sortino use 6.50% India T-Bill
          risk-free proxy). Missing windows are shown as Unavailable, never estimated.
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 md:grid-cols-4">
          {[
            { label: "1Y CAGR", val: metrics?.cagr_1y ? `${metrics.cagr_1y}%` : "Unavailable" },
            { label: "3Y CAGR", val: metrics?.cagr_3y ? `${metrics.cagr_3y}%` : "Unavailable" },
            { label: "5Y CAGR", val: metrics?.cagr_5y ? `${metrics.cagr_5y}%` : "Unavailable" },
            { label: "10Y CAGR", val: metrics?.cagr_10y ? `${metrics.cagr_10y}%` : "Unavailable" },
            {
              label: "3Y Rolling Median",
              val: metrics?.rolling_3y_median ? `${metrics.rolling_3y_median}%` : "Unavailable",
            },
            {
              label: "3Y Rolling Min / Max",
              val:
                metrics?.rolling_3y_min && metrics?.rolling_3y_max
                  ? `${metrics.rolling_3y_min}% / ${metrics.rolling_3y_max}%`
                  : "Unavailable",
            },
            {
              label: "3Y Volatility (Std Dev)",
              val: metrics?.std_dev_3y ? `${metrics.std_dev_3y}%` : "Unavailable",
            },
            {
              label: "5Y Max Drawdown",
              val: metrics?.max_drawdown_5y ? `${metrics.max_drawdown_5y}%` : "Unavailable",
            },
            { label: "3Y Sharpe Ratio", val: metrics?.sharpe_3y ?? "Unavailable" },
            { label: "3Y Sortino Ratio", val: metrics?.sortino_3y ?? "Unavailable" },
            {
              label: "Expense Ratio (TER)",
              val: scheme.expense_ratio_pct ? `${scheme.expense_ratio_pct}%` : "Not in AMFI feed",
            },
            {
              label: "Riskometer",
              val: scheme.riskometer ?? "Verify AMC Factsheet",
            },
          ].map((m) => (
            <div key={m.label} className="rounded-xl bg-slate-50 p-3.5">
              <div className="text-xs text-slate-500">{m.label}</div>
              <div className="mt-1 font-mono text-sm font-semibold text-slate-900">{m.val}</div>
            </div>
          ))}
        </div>
      </div>

      {/* Indian Taxation Card */}
      {tax_rule && (
        <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <h2 className="text-base font-semibold text-slate-900">
            Applicable Indian Taxation ({tax_rule.tax_category.replaceAll("_", " ")})
          </h2>
          <p className="mt-2 text-sm text-slate-700">{tax_rule.notes}</p>
        </div>
      )}

      {/* Portfolio Holdings & AMC Excel/CSV Upload */}
      <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Monthly Portfolio Holdings &amp; Sector Breakdown
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              {holdings?.available
                ? `Disclosure month: ${holdings.disclosure_month} · Top-10 concentration: ${holdings.top10_concentration_pct}%`
                : holdings?.message}
            </p>
          </div>
        </div>

        {uploadMsg && (
          <div className="mt-3 rounded-xl bg-emerald-50 px-4 py-2.5 text-xs text-emerald-900">
            {uploadMsg}
          </div>
        )}
        {error && (
          <div className="mt-3 rounded-xl bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
            {error}
          </div>
        )}

        <form
          onSubmit={(e) => void handleUploadHoldings(e)}
          className="mt-4 flex flex-wrap items-end gap-3 rounded-xl bg-slate-50 p-4"
        >
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Official AMC Monthly Disclosure (.xlsx or .csv)
            </label>
            <input
              type="file"
              accept=".xlsx,.csv"
              onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
              className="mt-1 block text-xs text-slate-600"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700">Disclosure Month</label>
            <input
              type="date"
              value={uploadMonth}
              onChange={(e) => setUploadMonth(e.target.value)}
              className="mt-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
            />
          </div>
          <button
            type="submit"
            disabled={!uploadFile}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-40"
          >
            <Upload className="h-3.5 w-3.5" /> Import Holdings
          </button>
        </form>

        {holdings?.available && (
          <div className="mt-5 grid gap-6 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Top Holdings ({holdings.holdings.length} total)
              </h3>
              <div className="mt-2 max-h-72 overflow-y-auto rounded-xl border border-slate-200">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-3 py-2">Instrument</th>
                      <th className="px-3 py-2">Sector</th>
                      <th className="px-3 py-2 text-right">Weight %</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {holdings.holdings.slice(0, 20).map((h, i) => (
                      <tr key={`${h.instrument_name}-${i}`}>
                        <td className="px-3 py-2 font-medium text-slate-900">
                          {h.instrument_name}
                        </td>
                        <td className="px-3 py-2 text-slate-600">{h.sector ?? "—"}</td>
                        <td className="px-3 py-2 text-right font-mono">{h.weight_pct}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Sector Exposure
              </h3>
              <div className="mt-2 space-y-2">
                {holdings.sector_allocation.slice(0, 8).map((sec) => (
                  <div key={sec.sector} className="rounded-lg bg-slate-50 px-3 py-2 text-xs">
                    <div className="flex justify-between">
                      <span className="font-medium text-slate-800">{sec.sector}</span>
                      <span className="font-mono text-slate-700">{sec.weight_pct}%</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
