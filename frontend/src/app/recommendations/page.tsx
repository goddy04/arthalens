"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, RefreshCw, Sparkles, Target, TrendingUp } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  authApi,
  plannerApi,
  type PortfolioRecommendationBundle,
  type UserPublic,
} from "@/lib/api-client";
import { formatINR } from "@/lib/formatters";

export default function RecommendationsPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [plans, setPlans] = useState<PortfolioRecommendationBundle[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function load() {
      try {
        const [me, list] = await Promise.all([authApi.me(), plannerApi.list()]);
        setUser(me);
        setPlans(list);
        if (list.length > 0) {
          setSelectedId(list[0].id);
        }
      } catch {
        router.push("/login");
      }
    }
    void load();
  }, [router]);

  async function handleGenerate() {
    setGenerating(true);
    setError(null);
    try {
      const created = await plannerApi.generate();
      setPlans((prev) => [created, ...prev.map((p) => ({ ...p, is_active_plan: false }))]);
      setSelectedId(created.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not generate portfolio plan.");
    } finally {
      setGenerating(false);
    }
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading Portfolio Builder...
      </div>
    );
  }

  const current = plans.find((p) => p.id === selectedId) ?? plans[0] ?? null;

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-3 py-0.5 text-xs font-medium text-amber-900 ring-1 ring-amber-200">
            Hypothetical Model Proposal · Grounded in Live AMFI &amp; Historical NAV Data
          </div>
          <h1 className="mt-2 text-2xl font-semibold text-slate-900">
            Personalized Investment Blueprint
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Ranks Direct Growth Indian mutual funds on actual 1Y/3Y/5Y CAGR, Sharpe ratio, and
            drawdown, and checks whether your monthly SIP will actually achieve each goal.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleGenerate()}
          disabled={generating}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
        >
          {generating ? (
            <RefreshCw className="h-4 w-4 animate-spin" />
          ) : (
            <Sparkles className="h-4 w-4" />
          )}
          {generating
            ? "Analyzing Real NAV History..."
            : current
              ? "Regenerate Plan (New Version)"
              : "Generate My First Plan"}
        </button>
      </div>

      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">{error}</div>
      )}

      {plans.length > 1 && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-slate-500">Plan History:</span>
          {plans.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => setSelectedId(p.id)}
              className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                p.id === current?.id
                  ? "bg-slate-900 text-white"
                  : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              v{p.version_number} {p.is_active_plan ? "(Active)" : ""}
            </button>
          ))}
        </div>
      )}

      {!current ? (
        <div className="mt-8 rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <Sparkles className="mx-auto h-8 w-8 text-emerald-700" />
          <h2 className="mt-3 text-base font-semibold text-slate-900">
            Ready to design your first portfolio?
          </h2>
          <p className="mx-auto mt-1 max-w-lg text-sm text-slate-600">
            Make sure you&apos;ve filled in your income, expenses, emergency fund, and goals, then
            click <strong>Generate My First Plan</strong> above.
          </p>
        </div>
      ) : (
        <div className="mt-6 space-y-6">
          {/* Guidance & Readiness Notes */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Plan v{current.version_number} · Monthly Proposed SIP:{" "}
                  <span className="text-emerald-800">
                    {formatINR(current.monthly_investable_inr, { masked: privacyMasked })}
                  </span>
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  Readiness:{" "}
                  <strong className="uppercase">
                    {current.readiness_status.replaceAll("_", " ")}
                  </strong>{" "}
                  · Risk Profile:{" "}
                  <strong className="capitalize">
                    {current.risk_category_used.replaceAll("_", " ")}
                  </strong>
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                {["equity", "debt", "hybrid", "gold"].map((a) => (
                  <span
                    key={a}
                    className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-medium capitalize text-slate-800"
                  >
                    {a}: {current.target_asset_allocation[a] ?? "0"}%
                  </span>
                ))}
              </div>
            </div>

            <ul className="mt-4 space-y-1.5 text-sm text-slate-700">
              {current.guidance_notes.map((note, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
                  <span>{note}</span>
                </li>
              ))}
            </ul>
          </div>

          {/* Goal Achievement Tracker */}
          {current.goal_feasibility && current.goal_feasibility.length > 0 && (
            <div className="space-y-3">
              <div className="flex items-center gap-2">
                <Target className="h-4 w-4 text-emerald-700" />
                <h2 className="text-base font-semibold text-slate-900">
                  Goal Achievement Check — Will This Plan Hit Your Target?
                </h2>
              </div>
              <div className="grid gap-4 md:grid-cols-2">
                {current.goal_feasibility.map((gf, idx) => {
                  const pct = Math.min(100, Math.max(0, Number(gf.achievement_pct)));
                  const isOnTrack = gf.status === "on_track";
                  return (
                    <div
                      key={gf.goal_id ?? idx}
                      className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <div className="text-sm font-semibold text-slate-900">{gf.goal_name}</div>
                          <div className="text-xs text-slate-500">
                            Target date: {gf.target_date} ({gf.months_remaining} months ·{" "}
                            {gf.horizon_bucket}-term)
                          </div>
                        </div>
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                            isOnTrack
                              ? "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200"
                              : gf.status === "partial_shortfall"
                                ? "bg-amber-50 text-amber-900 ring-1 ring-amber-200"
                                : "bg-rose-50 text-rose-800 ring-1 ring-rose-200"
                          }`}
                        >
                          {isOnTrack && <CheckCircle2 className="h-3.5 w-3.5" />}
                          {gf.achievement_pct}% Funded
                        </span>
                      </div>

                      <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                        <div
                          className={`h-full rounded-full ${
                            isOnTrack
                              ? "bg-emerald-600"
                              : gf.status === "partial_shortfall"
                                ? "bg-amber-500"
                                : "bg-rose-500"
                          }`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>

                      <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
                        <div className="rounded-lg bg-slate-50 p-2.5">
                          <div className="text-slate-500">Inflation-Adjusted Target</div>
                          <div className="mt-0.5 font-mono font-semibold text-slate-900">
                            {formatINR(gf.inflation_adjusted_target_inr, {
                              masked: privacyMasked,
                            })}
                          </div>
                        </div>
                        <div className="rounded-lg bg-slate-50 p-2.5">
                          <div className="text-slate-500">Projected at Target Date</div>
                          <div className="mt-0.5 font-mono font-semibold text-emerald-800">
                            {formatINR(gf.projected_corpus_inr, { masked: privacyMasked })}
                          </div>
                        </div>
                        <div className="rounded-lg bg-slate-50 p-2.5">
                          <div className="text-slate-500">Allocated Monthly SIP</div>
                          <div className="mt-0.5 font-mono font-semibold text-slate-900">
                            {formatINR(gf.allocated_monthly_sip_inr, { masked: privacyMasked })}/mo
                          </div>
                        </div>
                        <div className="rounded-lg bg-slate-50 p-2.5">
                          <div className="text-slate-500">
                            Required SIP (~{gf.assumed_return_pct}% p.a.)
                          </div>
                          <div className="mt-0.5 font-mono font-semibold text-slate-900">
                            {formatINR(gf.required_monthly_sip_inr, { masked: privacyMasked })}/mo
                          </div>
                        </div>
                      </div>

                      <p className="mt-3 rounded-xl bg-amber-50/70 p-3 text-xs leading-relaxed text-amber-950">
                        {gf.action_plan}
                      </p>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Scenario Projections */}
          {Object.keys(current.projections).length > 0 && (
            <div className="grid gap-4 md:grid-cols-3">
              {(["conservative", "moderate", "aggressive"] as const).map((sc) => {
                const p = current.projections[sc];
                if (!p) return null;
                return (
                  <div
                    key={sc}
                    className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                        {sc} Scenario
                      </span>
                      <span className="font-mono text-xs text-slate-500">
                        ~{p.assumed_cagr_pct}% p.a.
                      </span>
                    </div>
                    <div className="mt-3 space-y-2 text-xs text-slate-600">
                      <div className="flex justify-between">
                        <span>5-Year Projected Value</span>
                        <strong className="text-slate-900">
                          {formatINR(p.projected_value_5y_inr, { masked: privacyMasked })}
                        </strong>
                      </div>
                      <div className="flex justify-between">
                        <span>10-Year Projected Value</span>
                        <strong className="text-emerald-800">
                          {formatINR(p.projected_value_10y_inr, { masked: privacyMasked })}
                        </strong>
                      </div>
                      <div className="border-t border-slate-100 pt-1.5 text-[11px] text-slate-500">
                        10Y Invested:{" "}
                        {formatINR(p.total_invested_10y_inr, { masked: privacyMasked })}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Goal-Wise Allocation Line Items */}
          <div className="space-y-4">
            <h2 className="text-base font-semibold text-slate-900">
              Data-Backed Direct Growth Fund Shortlist ({current.items.length})
            </h2>

            {current.items.map((item) => {
              const m = item.candidate_metrics;
              return (
                <div
                  key={item.id}
                  className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
                >
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-800">
                          {item.goal_name}
                        </span>
                        <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-medium capitalize text-emerald-800">
                          {item.asset_class} · {item.sebi_category}
                        </span>
                        <span className="text-xs capitalize text-slate-500">
                          ({item.horizon_bucket}-term)
                        </span>
                      </div>

                      <div className="mt-2">
                        {item.candidate_scheme_code ? (
                          <Link
                            href={`/mutual-funds/${item.candidate_scheme_code}`}
                            className="text-base font-semibold text-emerald-800 hover:underline"
                          >
                            {item.candidate_scheme_name} ({item.candidate_scheme_code}) →
                          </Link>
                        ) : (
                          <span className="text-sm font-medium text-slate-700">
                            Category: {item.sebi_category} (Sync AMFI catalog to shortlist a live
                            fund)
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="text-right">
                      <div className="font-mono text-lg font-semibold text-slate-900">
                        {formatINR(item.monthly_amount_inr, { masked: privacyMasked })} / mo
                      </div>
                      <div className="text-xs text-slate-500">{item.allocation_pct}% of plan</div>
                    </div>
                  </div>

                  {/* Real Historical Data Strip */}
                  {m && (
                    <div className="mt-3 grid grid-cols-2 gap-2 rounded-xl border border-emerald-100 bg-emerald-50/40 p-3 text-xs sm:grid-cols-6">
                      <div>
                        <div className="text-[11px] text-slate-500">Latest NAV</div>
                        <div className="font-mono font-semibold text-slate-900">
                          {m.latest_nav ? `₹${Number(m.latest_nav).toFixed(2)}` : "N/A"}
                        </div>
                        <div className="text-[10px] text-slate-400">{m.latest_nav_date ?? ""}</div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">1Y CAGR</div>
                        <div className="font-mono font-semibold text-emerald-800">
                          {m.cagr_1y ? `${m.cagr_1y}%` : "N/A"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">3Y CAGR</div>
                        <div className="font-mono font-semibold text-emerald-800">
                          {m.cagr_3y ? `${m.cagr_3y}%` : "N/A"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">5Y CAGR</div>
                        <div className="font-mono font-semibold text-emerald-800">
                          {m.cagr_5y ? `${m.cagr_5y}%` : "N/A"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">3Y Sharpe</div>
                        <div className="font-mono font-semibold text-slate-900">
                          {m.sharpe_3y ?? "N/A"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">5Y Max Drawdown</div>
                        <div className="font-mono font-semibold text-rose-700">
                          {m.max_drawdown_5y ? `${m.max_drawdown_5y}%` : "N/A"}
                        </div>
                      </div>
                    </div>
                  )}

                  <div className="mt-4 grid gap-4 md:grid-cols-2">
                    <div className="rounded-xl bg-slate-50 p-3.5 text-xs">
                      <div className="flex items-center gap-1.5 font-semibold text-slate-800">
                        <TrendingUp className="h-3.5 w-3.5 text-emerald-700" />
                        Why This Fund &amp; Allocation
                      </div>
                      <ul className="mt-1.5 list-disc space-y-1 pl-4 text-slate-600">
                        {item.rationale.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    </div>
                    <div className="rounded-xl bg-amber-50/70 p-3.5 text-xs">
                      <div className="font-semibold text-amber-900">Key Risks to Understand</div>
                      <ul className="mt-1.5 list-disc space-y-1 pl-4 text-amber-900/90">
                        {item.risks.map((r, i) => (
                          <li key={i}>{r}</li>
                        ))}
                      </ul>
                    </div>
                  </div>

                  {item.alternatives.length > 0 && (
                    <div className="mt-3 text-xs text-slate-600">
                      <span className="font-medium text-slate-700">
                        Runner-up Direct Growth peers:{" "}
                      </span>
                      {item.alternatives.map((alt, idx) => (
                        <span key={alt.scheme_code}>
                          {idx > 0 ? " · " : ""}
                          <Link
                            href={`/mutual-funds/${alt.scheme_code}`}
                            className="text-emerald-700 hover:underline"
                          >
                            {alt.scheme_name}
                            {alt.cagr_3y ? ` (3Y: ${alt.cagr_3y}%)` : ""}
                          </Link>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          <p className="text-xs text-slate-500">{current.disclaimer}</p>
        </div>
      )}
    </AppShell>
  );
}
