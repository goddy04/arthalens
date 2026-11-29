"use client";

import Link from "next/link";
import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Info,
  Layers,
  PieChart,
  ShieldAlert,
} from "lucide-react";
import type { PortfolioDiversificationReport } from "@/lib/api-client";

const STATUS_META: Record<
  PortfolioDiversificationReport["status"],
  { label: string; badgeClass: string; borderClass: string }
> = {
  well_diversified: {
    label: "Well Diversified",
    badgeClass: "bg-emerald-100 text-emerald-900",
    borderClass: "border-emerald-200",
  },
  moderate_overlap: {
    label: "Moderate Overlap",
    badgeClass: "bg-sky-100 text-sky-900",
    borderClass: "border-sky-200",
  },
  high_concentration: {
    label: "High Concentration Risk",
    badgeClass: "bg-rose-100 text-rose-900",
    borderClass: "border-rose-200",
  },
  partial_data: {
    label: "Partial Holdings Data",
    badgeClass: "bg-amber-100 text-amber-950",
    borderClass: "border-amber-200",
  },
  unavailable: {
    label: "Holdings Data Unavailable",
    badgeClass: "bg-slate-200 text-slate-800",
    borderClass: "border-slate-200",
  },
};

const FRESHNESS_BADGE: Record<string, string> = {
  current: "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200",
  delayed: "bg-sky-50 text-sky-800 ring-1 ring-sky-200",
  stale: "bg-amber-100 text-amber-950 ring-1 ring-amber-300",
  unavailable: "bg-slate-100 text-slate-600 ring-1 ring-slate-200",
};

export function PortfolioDiversificationPanel({
  report,
  scopeLabel,
}: {
  report: PortfolioDiversificationReport;
  scopeLabel?: string;
}) {
  const [showMethodology, setShowMethodology] = useState(false);
  const [showPerFundCap, setShowPerFundCap] = useState(false);
  const [showPerFundAsset, setShowPerFundAsset] = useState(false);
  const [showFreshnessTable, setShowFreshnessTable] = useState(false);

  const meta = STATUS_META[report.status] ?? STATUS_META.unavailable;
  const cap = report.market_cap_exposure.combined;
  const asset = report.overall_asset_exposure;
  const topSectors = report.sector_analysis.combined_sectors.slice(0, 8);
  const sel = report.portfolio_selection;

  return (
    <section
      className={`rounded-2xl border ${meta.borderClass} bg-white p-5 shadow-xs space-y-5`}
    >
      {/* Header & Overall Assessment */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Layers className="h-5 w-5 text-emerald-700" />
            <h2 className="text-base font-semibold text-slate-900">
              Portfolio Diversification Analysis
              {scopeLabel ? ` · ${scopeLabel}` : ""}
            </h2>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${meta.badgeClass}`}
            >
              {report.status === "well_diversified" ? (
                <CheckCircle2 className="h-3.5 w-3.5" />
              ) : report.status === "high_concentration" ? (
                <ShieldAlert className="h-3.5 w-3.5" />
              ) : (
                <AlertTriangle className="h-3.5 w-3.5" />
              )}
              {meta.label}
            </span>
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium capitalize text-slate-700">
              Confidence: {report.confidence}
            </span>
          </div>
          <p className="mt-1.5 max-w-3xl text-xs leading-relaxed text-slate-600">
            {report.summary}
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowMethodology((v) => !v)}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          <Info className="h-3.5 w-3.5" />
          {showMethodology ? "Hide Methodology" : "How Overlap Is Calculated"}
        </button>
      </div>

      {/* Beginner-Friendly Methodology Drawer */}
      {showMethodology && (
        <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700 space-y-2">
          <p className="font-semibold text-slate-900">
            Why different funds or AMCs can still hold the same stocks
          </p>
          <p>
            Two funds from different categories (like a Nifty 50 Index Fund and a Flexi Cap Fund) or
            different AMCs often invest in many of the same large Indian companies (e.g. HDFC Bank,
            ICICI Bank, Reliance, Infosys). Checking actual underlying stock holdings reveals hidden
            concentration before you invest.
          </p>
          <ul className="list-disc pl-4 space-y-1 text-[11px] text-slate-600">
            <li>
              <strong>Pairwise Weighted Overlap:</strong>{" "}
              <code className="rounded bg-white px-1 py-0.5 font-mono text-slate-800">
                {report.methodology.pairwise_overlap_formula}
              </code>{" "}
              (only stocks held in both funds contribute).
            </li>
            <li>
              <strong>Combined Portfolio Exposure:</strong>{" "}
              {report.methodology.combined_exposure_formula}
            </li>
            <li>
              <strong>Security Matching:</strong> {report.methodology.identifier_matching}
            </li>
            <li>
              <strong>Missing-Data Rule:</strong> {report.methodology.missing_data_policy}
            </li>
            <li>
              <strong>Market-Cap Classification:</strong> {report.market_cap_exposure.methodology}
            </li>
            {sel?.methodology && (
              <li>
                <strong>AMC & Portfolio Selection Policy:</strong> {sel.methodology.amc_policy}{" "}
                {sel.methodology.quality_guardrail}
              </li>
            )}
          </ul>
        </div>
      )}

      {/* Key Summary KPI Strip */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl bg-slate-50 p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Average Pairwise Overlap</div>
          <div className="mt-1 font-mono text-lg font-semibold text-slate-900">
            {report.average_pairwise_overlap_pct !== null
              ? `${report.average_pairwise_overlap_pct}%`
              : "Unavailable"}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {report.repeated_stock_exposure_pct !== null
              ? `${report.repeated_stock_exposure_pct}% in repeated stocks`
              : "Requires ≥2 funds with holdings"}
          </div>
        </div>

        <div className="rounded-xl bg-slate-50 p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Highest Overlapping Pair</div>
          <div className="mt-1 font-mono text-lg font-semibold text-slate-900">
            {report.highest_overlapping_pair
              ? `${report.highest_overlapping_pair.overlap_pct}%`
              : "Unavailable"}
          </div>
          <div className="mt-0.5 truncate text-[11px] text-slate-500">
            {report.highest_overlapping_pair
              ? `${report.highest_overlapping_pair.common_stocks_count} common stocks (${
                  report.highest_overlapping_pair.same_amc ? "Same AMC" : "Different AMCs"
                })`
              : "No comparable fund pairs yet"}
          </div>
        </div>

        <div className="rounded-xl bg-slate-50 p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Holdings Data Coverage</div>
          <div className="mt-1 font-mono text-lg font-semibold text-slate-900">
            {report.funds_with_holdings_count} / {report.fund_count} funds
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {report.holdings_coverage_pct}% of portfolio weight disclosed
          </div>
        </div>

        <div className="rounded-xl bg-slate-50 p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">AMC Spread (Secondary)</div>
          <div className="mt-1 font-mono text-lg font-semibold text-slate-900">
            {report.amc_summary.distinct_amcs} AMC
            {report.amc_summary.distinct_amcs !== 1 ? "s" : ""}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {sel
              ? `Combo Score ${sel.composite_score}/100 (${sel.combinations_evaluated} tested)`
              : "Selected by quality + diversification"}
          </div>
        </div>
      </div>

      {/* Portfolio-Level Selection Note (if present) */}
      {sel && (
        <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/40 px-3.5 py-2.5 text-xs text-emerald-950">
          <strong className="font-semibold">Portfolio-Level Selection:</strong>{" "}
          {sel.selection_summary}
          {sel.rejected_candidates_count > 0 && (
            <span className="ml-1 text-emerald-800">
              ({sel.rejected_candidates_count} candidate
              {sel.rejected_candidates_count > 1 ? "s" : ""} filtered out on objective eligibility
              criteria before combination scoring.)
            </span>
          )}
        </div>
      )}

      {/* Warnings & Data Gaps Banner */}
      {report.warnings.length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-3.5 text-xs text-amber-950 space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 font-semibold">
              <AlertTriangle className="h-4 w-4 text-amber-700" />
              Concentration & Data Quality Notices ({report.warnings.length})
            </span>
            {report.funds_with_holdings_count < report.fund_count && (
              <Link
                href="/mutual-funds"
                className="font-semibold text-amber-900 underline hover:text-amber-700"
              >
                Import SEBI AMC Monthly Holdings →
              </Link>
            )}
          </div>
          <ul className="list-disc pl-5 space-y-0.5 text-[11px] leading-relaxed">
            {report.warnings.slice(0, 6).map((w, i) => (
              <li key={i}>{w}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Pairwise Fund Overlap Comparison Table */}
      {report.pairwise_matrix.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
            Pairwise Fund Overlap Comparison
          </h3>
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] text-slate-500">
                <tr>
                  <th className="px-3 py-2 font-medium">Fund Pair</th>
                  <th className="px-3 py-2 font-medium">AMC Relation</th>
                  <th className="px-3 py-2 font-medium">Weighted Overlap</th>
                  <th className="px-3 py-2 font-medium">Common Stocks</th>
                  <th className="px-3 py-2 font-medium">Top Shared Companies</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {report.pairwise_matrix.map((pair) => {
                  const pct = pair.overlap_pct !== null ? Number(pair.overlap_pct) : null;
                  return (
                    <tr key={`${pair.scheme_a_code}-${pair.scheme_b_code}`}>
                      <td className="px-3 py-2.5 font-medium text-slate-900">
                        <div>{pair.scheme_a_name}</div>
                        <div className="text-[11px] font-normal text-slate-500">
                          vs {pair.scheme_b_name}
                        </div>
                      </td>
                      <td className="px-3 py-2.5">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                            pair.same_amc
                              ? "bg-slate-100 text-slate-700"
                              : "bg-sky-50 text-sky-800"
                          }`}
                        >
                          {pair.same_amc ? "Same AMC" : "Different AMCs"}
                        </span>
                      </td>
                      <td className="px-3 py-2.5">
                        {pair.status === "computed" && pct !== null ? (
                          <div className="w-32 space-y-1">
                            <div className="flex items-center justify-between font-mono font-semibold">
                              <span
                                className={
                                  pair.overlap_level === "high"
                                    ? "text-rose-700"
                                    : pair.overlap_level === "moderate"
                                      ? "text-amber-700"
                                      : "text-emerald-700"
                                }
                              >
                                {pair.overlap_pct}%
                              </span>
                              <span className="text-[10px] uppercase text-slate-500">
                                {pair.overlap_level}
                              </span>
                            </div>
                            <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                              <div
                                className={`h-full rounded-full ${
                                  pair.overlap_level === "high"
                                    ? "bg-rose-500"
                                    : pair.overlap_level === "moderate"
                                      ? "bg-amber-500"
                                      : "bg-emerald-500"
                                }`}
                                style={{ width: `${Math.min(100, pct)}%` }}
                              />
                            </div>
                          </div>
                        ) : (
                          <span
                            className="inline-block rounded-md bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600"
                            title={pair.unavailable_reason ?? undefined}
                          >
                            Unavailable
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-slate-700">
                        {pair.status === "computed" ? pair.common_stocks_count : "—"}
                      </td>
                      <td className="px-3 py-2.5 text-[11px] text-slate-600">
                        {pair.status === "computed" && pair.common_stocks.length > 0 ? (
                          pair.common_stocks
                            .slice(0, 3)
                            .map((s) => `${s.instrument_name} (${s.overlap_contribution_pct}%)`)
                            .join(", ")
                        ) : pair.status === "unavailable" ? (
                          <span className="italic text-slate-500">
                            {pair.unavailable_reason}
                          </span>
                        ) : (
                          "No overlapping stocks"
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Common Stock Holdings Across Multiple Funds */}
      {report.common_holdings_across_funds.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
            Common Stocks Held Across Multiple Funds (Portfolio-Weighted)
          </h3>
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 text-[11px] text-slate-500">
                <tr>
                  <th className="px-3 py-2 font-medium">Company (ISIN)</th>
                  <th className="px-3 py-2 font-medium">Sector & Cap</th>
                  <th className="px-3 py-2 font-medium">Held By</th>
                  <th className="px-3 py-2 font-medium text-right">Combined Exposure</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {report.common_holdings_across_funds.slice(0, 10).map((st) => (
                  <tr key={st.security_key}>
                    <td className="px-3 py-2 font-medium text-slate-900">
                      <div>{st.instrument_name}</div>
                      {st.isin && (
                        <div className="font-mono text-[10px] text-slate-500">{st.isin}</div>
                      )}
                    </td>
                    <td className="px-3 py-2 text-[11px] text-slate-600">
                      {st.sector} ·{" "}
                      <span className="capitalize">{st.market_cap_bucket} Cap</span>
                    </td>
                    <td className="px-3 py-2 text-[11px] text-slate-600">
                      {st.fund_breakdown
                        .map((fb) => `${fb.scheme_name} (${fb.fund_holding_weight_pct}%)`)
                        .join(" · ")}
                    </td>
                    <td className="px-3 py-2 text-right font-mono font-semibold text-slate-900">
                      {st.combined_portfolio_exposure_pct}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 3 Visual Exposure Breakdown Cards: Sector, Large/Mid/Small Cap, Overall Asset Exposure */}
      <div className="grid gap-4 lg:grid-cols-3">
        {/* A. Sector Concentration Breakdown */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold text-slate-900">
              <PieChart className="h-3.5 w-3.5 text-emerald-700" />
              Sector Concentration
            </h3>
            <span className="text-[10px] text-slate-500">vs Nifty 50 Ref.</span>
          </div>
          <div className="space-y-2">
            {topSectors.map((sec) => {
              const pct = Number(sec.portfolio_weight_pct);
              return (
                <div key={sec.sector} className="space-y-0.5 text-[11px]">
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`truncate font-medium ${
                        sec.is_disproportionate ? "text-rose-800" : "text-slate-700"
                      }`}
                    >
                      {sec.sector}
                      {sec.is_disproportionate ? " ⚠" : ""}
                    </span>
                    <span className="shrink-0 font-mono text-slate-800">
                      {sec.portfolio_weight_pct}%
                      {sec.vs_benchmark_pct ? (
                        <span className="ml-1 text-[10px] text-slate-500">
                          ({sec.vs_benchmark_pct}%)
                        </span>
                      ) : null}
                    </span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-white ring-1 ring-slate-200/70">
                    <div
                      className={`h-full rounded-full ${
                        sec.is_disproportionate
                          ? "bg-rose-500"
                          : sec.sector === "Unclassified"
                            ? "bg-slate-400"
                            : "bg-emerald-600"
                      }`}
                      style={{ width: `${Math.min(100, pct)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* B. Large / Mid / Small Cap Exposure */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold text-slate-900">
              Underlying Market-Cap Exposure
            </h3>
            <button
              type="button"
              onClick={() => setShowPerFundCap((v) => !v)}
              className="text-[10px] font-medium text-emerald-700 hover:underline"
            >
              {showPerFundCap ? "Hide per-fund" : "Per-fund"}
            </button>
          </div>
          <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-200">
            <div
              className="bg-emerald-600"
              style={{ width: `${Math.min(100, Number(cap.large_pct))}%` }}
              title={`Large Cap: ${cap.large_pct}%`}
            />
            <div
              className="bg-sky-500"
              style={{ width: `${Math.min(100, Number(cap.mid_pct))}%` }}
              title={`Mid Cap: ${cap.mid_pct}%`}
            />
            <div
              className="bg-amber-500"
              style={{ width: `${Math.min(100, Number(cap.small_pct))}%` }}
              title={`Small Cap: ${cap.small_pct}%`}
            />
            <div
              className="bg-slate-400"
              style={{ width: `${Math.min(100, Number(cap.unclassified_pct))}%` }}
              title={`Unclassified: ${cap.unclassified_pct}%`}
            />
          </div>
          <div className="grid grid-cols-2 gap-2 text-[11px]">
            <div className="flex items-center justify-between rounded-lg bg-white px-2.5 py-1.5 ring-1 ring-slate-200/60">
              <span className="flex items-center gap-1.5 text-slate-600">
                <span className="h-2 w-2 rounded-full bg-emerald-600" /> Large Cap
              </span>
              <strong className="font-mono text-slate-900">{cap.large_pct}%</strong>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-white px-2.5 py-1.5 ring-1 ring-slate-200/60">
              <span className="flex items-center gap-1.5 text-slate-600">
                <span className="h-2 w-2 rounded-full bg-sky-500" /> Mid Cap
              </span>
              <strong className="font-mono text-slate-900">{cap.mid_pct}%</strong>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-white px-2.5 py-1.5 ring-1 ring-slate-200/60">
              <span className="flex items-center gap-1.5 text-slate-600">
                <span className="h-2 w-2 rounded-full bg-amber-500" /> Small Cap
              </span>
              <strong className="font-mono text-slate-900">{cap.small_pct}%</strong>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-white px-2.5 py-1.5 ring-1 ring-slate-200/60">
              <span className="flex items-center gap-1.5 text-slate-600">
                <span className="h-2 w-2 rounded-full bg-slate-400" /> Unclassified
              </span>
              <strong className="font-mono text-slate-900">{cap.unclassified_pct}%</strong>
            </div>
          </div>
          <p className="text-[10px] text-slate-500">
            Computed from actual underlying stocks — never assumed from fund category.
          </p>
          {showPerFundCap && (
            <div className="space-y-1.5 border-t border-slate-200 pt-2 text-[10px]">
              {report.market_cap_exposure.per_fund.map((f) => (
                <div key={f.scheme_code} className="flex items-center justify-between gap-2">
                  <span className="truncate font-medium text-slate-700">{f.scheme_name}</span>
                  <span className="shrink-0 font-mono text-slate-600">
                    {f.holdings_available
                      ? `L ${f.large_pct}% · M ${f.mid_pct}% · S ${f.small_pct}%`
                      : "Unavailable"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* C. Overall Underlying Asset Exposure (Equity / Debt / Cash / Gold / Other) */}
        <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold text-slate-900">
              Overall Underlying Asset Exposure
            </h3>
            <button
              type="button"
              onClick={() => setShowPerFundAsset((v) => !v)}
              className="text-[10px] font-medium text-emerald-700 hover:underline"
            >
              {showPerFundAsset ? "Hide per-fund" : "Per-fund"}
            </button>
          </div>
          <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-200">
            <div
              className="bg-emerald-600"
              style={{ width: `${Math.min(100, Number(asset.equity_pct))}%` }}
              title={`Equity: ${asset.equity_pct}%`}
            />
            <div
              className="bg-sky-600"
              style={{ width: `${Math.min(100, Number(asset.debt_pct))}%` }}
              title={`Debt: ${asset.debt_pct}%`}
            />
            <div
              className="bg-teal-400"
              style={{ width: `${Math.min(100, Number(asset.cash_pct))}%` }}
              title={`Cash: ${asset.cash_pct}%`}
            />
            <div
              className="bg-amber-400"
              style={{ width: `${Math.min(100, Number(asset.gold_pct))}%` }}
              title={`Gold: ${asset.gold_pct}%`}
            />
            <div
              className="bg-purple-500"
              style={{ width: `${Math.min(100, Number(asset.other_pct))}%` }}
              title={`Other: ${asset.other_pct}%`}
            />
            <div
              className="bg-slate-400"
              style={{ width: `${Math.min(100, Number(asset.unclassified_pct))}%` }}
              title={`Unclassified: ${asset.unclassified_pct}%`}
            />
          </div>
          <div className="grid grid-cols-2 gap-2 text-[11px]">
            {[
              { label: "Equity", val: asset.equity_pct, color: "bg-emerald-600" },
              { label: "Debt", val: asset.debt_pct, color: "bg-sky-600" },
              { label: "Cash / TREPS", val: asset.cash_pct, color: "bg-teal-400" },
              { label: "Gold", val: asset.gold_pct, color: "bg-amber-400" },
              { label: "Other", val: asset.other_pct, color: "bg-purple-500" },
              { label: "Unclassified", val: asset.unclassified_pct, color: "bg-slate-400" },
            ].map((row) => (
              <div
                key={row.label}
                className="flex items-center justify-between rounded-lg bg-white px-2.5 py-1.5 ring-1 ring-slate-200/60"
              >
                <span className="flex items-center gap-1.5 text-slate-600">
                  <span className={`h-2 w-2 rounded-full ${row.color}`} /> {row.label}
                </span>
                <strong className="font-mono text-slate-900">{row.val}%</strong>
              </div>
            ))}
          </div>
          {showPerFundAsset && (
            <div className="space-y-1.5 border-t border-slate-200 pt-2 text-[10px]">
              {report.overall_asset_exposure.per_fund.map((f) => (
                <div key={f.scheme_code} className="flex items-center justify-between gap-2">
                  <span className="truncate font-medium text-slate-700">{f.scheme_name}</span>
                  <span className="shrink-0 font-mono text-slate-600">
                    {f.holdings_available
                      ? `Eq ${f.equity_pct}% · Debt ${f.debt_pct}% · Cash ${f.cash_pct}%`
                      : "Unclassified"}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Expandable Holdings Freshness & Disclosure Provenance Table */}
      <div className="border-t border-slate-100 pt-3">
        <button
          type="button"
          onClick={() => setShowFreshnessTable((v) => !v)}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700 hover:text-emerald-700"
        >
          {showFreshnessTable ? (
            <>
              Hide Holdings Disclosure Dates & Freshness <ChevronUp className="h-3.5 w-3.5" />
            </>
          ) : (
            <>
              View Holdings Disclosure Dates & Freshness ({report.fund_holdings_status.length}{" "}
              funds) <ChevronDown className="h-3.5 w-3.5" />
            </>
          )}
        </button>

        {showFreshnessTable && (
          <div className="mt-2.5 overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full text-left text-[11px]">
              <thead className="bg-slate-50 text-slate-500">
                <tr>
                  <th className="px-3 py-2 font-medium">Fund (AMC)</th>
                  <th className="px-3 py-2 font-medium text-right">Plan Weight</th>
                  <th className="px-3 py-2 font-medium">Disclosure Month</th>
                  <th className="px-3 py-2 font-medium">Freshness</th>
                  <th className="px-3 py-2 font-medium text-right">Disclosed Weight</th>
                  <th className="px-3 py-2 font-medium">Source</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {report.fund_holdings_status.map((fs) => (
                  <tr key={fs.scheme_code}>
                    <td className="px-3 py-2 font-medium text-slate-900">
                      <Link
                        href={`/mutual-funds/${fs.scheme_code}`}
                        className="hover:text-emerald-700 hover:underline"
                      >
                        {fs.scheme_name}
                      </Link>
                      <div className="text-[10px] font-normal text-slate-500">
                        {fs.amc_name ?? "AMC"} · {fs.sebi_category}
                      </div>
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-slate-800">
                      {fs.portfolio_weight_pct}%
                    </td>
                    <td className="px-3 py-2 font-mono text-slate-700">
                      {fs.disclosure_month ?? "Not imported"}
                    </td>
                    <td className="px-3 py-2">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                          FRESHNESS_BADGE[fs.freshness] ?? FRESHNESS_BADGE.unavailable
                        }`}
                      >
                        {fs.freshness}
                        {fs.age_days !== null ? ` (${fs.age_days}d)` : ""}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right font-mono text-slate-700">
                      {fs.holdings_available ? `${fs.total_disclosed_weight_pct}%` : "—"}
                    </td>
                    <td className="px-3 py-2 text-slate-600">
                      {fs.data_source ?? "Upload SEBI AMC monthly Excel/CSV"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
