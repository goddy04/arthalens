"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  RefreshCw,
  Sparkles,
  Target,
  TrendingUp,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  authApi,
  plannerApi,
  type GoalFeasibilityItem,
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
  const [activeGoalTab, setActiveGoalTab] = useState<string>("__first__");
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

  const current = plans.find((p) => p.id === selectedId) ?? plans[0] ?? null;

  // Extract distinct goals present in this plan (user goals first, then Emergency Fund buffer)
  const goalNames = useMemo(() => {
    if (!current) return [];
    const seen = new Set<string>();
    const names: string[] = [];
    for (const gf of current.goal_feasibility ?? []) {
      if (!seen.has(gf.goal_name)) {
        seen.add(gf.goal_name);
        names.push(gf.goal_name);
      }
    }
    for (const item of current.items) {
      if (!seen.has(item.goal_name)) {
        seen.add(item.goal_name);
        names.push(item.goal_name);
      }
    }
    // Sort so custom user goals appear before the Emergency Fund Build-Up tab
    return names.sort((a, b) => {
      const aEf = a.toLowerCase().includes("emergency fund") ? 1 : 0;
      const bEf = b.toLowerCase().includes("emergency fund") ? 1 : 0;
      return aEf - bEf;
    });
  }, [current]);

  const resolvedGoalTab =
    activeGoalTab === "__all__"
      ? "__all__"
      : goalNames.includes(activeGoalTab)
        ? activeGoalTab
        : (goalNames[0] ?? "__all__");

  async function handleGenerate() {
    setGenerating(true);
    setError(null);
    try {
      const created = await plannerApi.generate();
      setPlans((prev) => [created, ...prev.map((p) => ({ ...p, is_active_plan: false }))]);
      setSelectedId(created.id);
      setActiveGoalTab("__first__");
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

  const feasibilityByGoal = new Map<string, GoalFeasibilityItem>();
  for (const gf of current?.goal_feasibility ?? []) {
    feasibilityByGoal.set(gf.goal_name, gf);
  }

  const visibleItems =
    !current
      ? []
      : resolvedGoalTab === "__all__"
        ? current.items
        : current.items.filter((i) => i.goal_name === resolvedGoalTab);

  const visibleGoalTotalMonthly = visibleItems.reduce(
    (acc, it) => acc + Number(it.monthly_amount_inr || 0),
    0,
  );

  const activeFeasibility =
    resolvedGoalTab !== "__all__" ? (feasibilityByGoal.get(resolvedGoalTab) ?? null) : null;

  const activeOtherInvestments = activeFeasibility?.other_investments ?? [];
  const allOtherInvestments =
    resolvedGoalTab === "__all__"
      ? (current?.goal_feasibility ?? []).flatMap((gf) =>
          (gf.other_investments ?? []).map((oi) => ({ ...oi, goal_name: gf.goal_name })),
        )
      : [];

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
            Each goal has its own dedicated fund shortlist and a realistic check comparing what you
            must invest vs. what you&apos;re paying right now.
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
              onClick={() => {
                setSelectedId(p.id);
                setActiveGoalTab("__first__");
              }}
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
          {/* Overall Plan Summary Strip */}
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Plan v{current.version_number} · Total Monthly Investable Surplus:{" "}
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

            {current.guidance_notes.length > 0 && (
              <ul className="mt-3 space-y-1 text-xs text-slate-600">
                {current.guidance_notes.slice(0, 3).map((note, idx) => (
                  <li key={idx} className="flex items-start gap-1.5">
                    <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-700" />
                    <span>{note}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Goal Tabs Bar */}
          {goalNames.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 pb-3">
              <span className="mr-1 inline-flex items-center gap-1 text-xs font-semibold uppercase tracking-wide text-slate-500">
                <Target className="h-3.5 w-3.5 text-emerald-700" /> Select Goal:
              </span>
              {goalNames.map((gName) => {
                const gf = feasibilityByGoal.get(gName);
                const count = current.items.filter((i) => i.goal_name === gName).length;
                const isSelected = resolvedGoalTab === gName;
                const dotColor =
                  !gf || gf.status === "on_track"
                    ? "bg-emerald-500"
                    : gf.status === "partial_shortfall"
                      ? "bg-amber-500"
                      : "bg-rose-500";
                return (
                  <button
                    key={gName}
                    type="button"
                    onClick={() => setActiveGoalTab(gName)}
                    className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                      isSelected
                        ? "bg-slate-900 text-white shadow-xs"
                        : "border border-slate-200 bg-white text-slate-700 hover:border-emerald-300 hover:bg-emerald-50/50"
                    }`}
                  >
                    <span className={`h-2 w-2 rounded-full ${dotColor}`} />
                    <span>{gName}</span>
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                        isSelected ? "bg-white/20 text-white" : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {count} {count === 1 ? "fund" : "funds"}
                    </span>
                  </button>
                );
              })}
              {goalNames.length > 1 && (
                <button
                  type="button"
                  onClick={() => setActiveGoalTab("__all__")}
                  className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                    resolvedGoalTab === "__all__"
                      ? "bg-slate-900 text-white shadow-xs"
                      : "border border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  All Goals ({current.items.length})
                </button>
              )}
            </div>
          )}

          {/* Selected Goal: Realistic Sufficiency Metric Panel ("Will This Be Enough?") */}
          {activeFeasibility && (
            <GoalSufficiencyCard gf={activeFeasibility} privacyMasked={privacyMasked} />
          )}

          {/* All Goals Mode: show compact feasibility cards for every goal */}
          {resolvedGoalTab === "__all__" &&
            current.goal_feasibility &&
            current.goal_feasibility.length > 0 && (
              <div className="grid gap-4 md:grid-cols-2">
                {current.goal_feasibility.map((gf, idx) => (
                  <GoalSufficiencyCard
                    key={gf.goal_id ?? idx}
                    gf={gf}
                    privacyMasked={privacyMasked}
                  />
                ))}
              </div>
            )}

          {/* Goal-Specific Suggested Funds */}
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-slate-900">
                {resolvedGoalTab === "__all__"
                  ? `Suggested Investments (${visibleItems.length})`
                  : `Suggested Investments for "${resolvedGoalTab}" (${visibleItems.length})`}
              </h2>
              {resolvedGoalTab !== "__all__" && visibleGoalTotalMonthly > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-900 ring-1 ring-emerald-200">
                    Required Goal SIP:{" "}
                    {formatINR(visibleGoalTotalMonthly.toFixed(2), { masked: privacyMasked })} / mo
                  </span>
                  {activeFeasibility && (
                    <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700">
                      Paying Right Now:{" "}
                      {formatINR(
                        activeFeasibility.paying_now_monthly_inr ?? "0.00",
                        { masked: privacyMasked },
                      )}
                    </span>
                  )}
                </div>
              )}
            </div>

            {visibleItems.map((item) => {
              const m = item.candidate_metrics;
              const goalItemsTotal = current.items
                .filter((x) => x.goal_name === item.goal_name)
                .reduce((acc, x) => acc + Number(x.monthly_amount_inr || 0), 0);
              const shareRatio =
                goalItemsTotal > 0 ? Number(item.monthly_amount_inr) / goalItemsTotal : 0;
              const shareOfGoalPct = goalItemsTotal > 0 ? (shareRatio * 100).toFixed(0) : null;
              const actualInvested = item.actual_invested_inr ?? "0.00";
              const hasActual = Number(actualInvested) > 0;
              return (
                <div
                  key={item.id}
                  className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
                >
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        {resolvedGoalTab === "__all__" && (
                          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-800">
                            {item.goal_name}
                          </span>
                        )}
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
                      <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                        Required to Attain Goal
                      </div>
                      <div className="font-mono text-lg font-semibold text-slate-900">
                        {formatINR(item.monthly_amount_inr, { masked: privacyMasked })} / mo
                      </div>
                      <div className="text-xs text-slate-500">
                        {shareOfGoalPct
                          ? `${shareOfGoalPct}% of ${item.goal_name}`
                          : `${item.allocation_pct}% of plan`}
                      </div>
                      {item.goal_id && (
                        <div
                          className={`mt-1.5 inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium ${
                            hasActual
                              ? "bg-emerald-50 text-emerald-900 ring-1 ring-emerald-200"
                              : "bg-slate-100 text-slate-600"
                          }`}
                        >
                          <span>Paying Right Now:</span>
                          <span className="font-mono font-semibold">
                            {formatINR(actualInvested, { masked: privacyMasked })}
                          </span>
                          {item.actual_txn_count ? (
                            <span className="text-[10px] opacity-75">
                              ({item.actual_txn_count} txn{item.actual_txn_count > 1 ? "s" : ""})
                            </span>
                          ) : null}
                        </div>
                      )}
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

          {/* Other Investments (linked to this goal but outside Suggested Investments) */}
          {((resolvedGoalTab !== "__all__" && activeOtherInvestments.length > 0) ||
            (resolvedGoalTab === "__all__" && allOtherInvestments.length > 0)) && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">
                    Other Investments{" "}
                    {resolvedGoalTab !== "__all__" ? `for "${resolvedGoalTab}"` : ""} (
                    {resolvedGoalTab !== "__all__"
                      ? activeOtherInvestments.length
                      : allOtherInvestments.length}
                    )
                  </h2>
                  <p className="text-xs text-slate-500">
                    Actual portfolio investments linked to this goal outside the suggested list.
                    They count toward your &quot;Paying Right Now&quot; total and goal progress
                    without modifying the suggested blueprint.
                  </p>
                </div>
              </div>

              <div className="space-y-2.5">
                {(resolvedGoalTab !== "__all__"
                  ? activeOtherInvestments.map((oi) => ({ ...oi, goal_name: resolvedGoalTab }))
                  : allOtherInvestments
                ).map((oi, idx) => (
                  <div
                    key={`${oi.goal_name}-${oi.scheme_code ?? oi.stock_symbol ?? oi.name}-${idx}`}
                    className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-sky-200 bg-sky-50/30 p-4 shadow-xs"
                  >
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        {resolvedGoalTab === "__all__" && (
                          <span className="rounded-full bg-white px-2.5 py-0.5 text-xs font-medium text-slate-800 ring-1 ring-slate-200">
                            {oi.goal_name}
                          </span>
                        )}
                        <span className="rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-medium capitalize text-sky-900">
                          {oi.asset_type.replace("_", " ")}
                          {oi.category ? ` · ${oi.category}` : ""}
                        </span>
                        <span className="text-xs text-slate-500">
                          {oi.transaction_count} transaction
                          {oi.transaction_count > 1 ? "s" : ""}
                        </span>
                      </div>
                      <div className="mt-1.5 text-sm font-semibold text-slate-900">
                        {oi.scheme_code ? (
                          <Link
                            href={`/mutual-funds/${oi.scheme_code}`}
                            className="text-slate-900 hover:text-emerald-700 hover:underline"
                          >
                            {oi.name} ({oi.scheme_code}) →
                          </Link>
                        ) : (
                          oi.name
                        )}
                      </div>
                    </div>

                    <div className="flex items-center gap-5 text-right">
                      <div>
                        <div className="text-[11px] text-slate-500">Total Invested</div>
                        <div className="font-mono text-base font-semibold text-slate-900">
                          {formatINR(oi.invested_amount_inr, { masked: privacyMasked })}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">Current Value</div>
                        <div className="font-mono text-base font-semibold text-emerald-800">
                          {oi.current_value_inr
                            ? formatINR(oi.current_value_inr, { masked: privacyMasked })
                            : "—"}
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          <p className="text-xs text-slate-500">{current.disclaimer}</p>
        </div>
      )}
    </AppShell>
  );
}

function GoalSufficiencyCard({
  gf,
  privacyMasked,
}: {
  gf: GoalFeasibilityItem;
  privacyMasked: boolean;
}) {
  const pct = Math.min(100, Math.max(0, Number(gf.achievement_pct)));
  const isEnough = gf.is_enough ?? gf.status === "on_track";
  const payingNow = gf.paying_now_monthly_inr ?? "0.00";
  const extraNeeded = Number(gf.extra_monthly_sip_needed_inr || 0);

  return (
    <div
      className={`rounded-2xl border p-5 shadow-xs ${
        isEnough
          ? "border-emerald-200 bg-emerald-50/25"
          : gf.status === "partial_shortfall"
            ? "border-amber-200 bg-amber-50/25"
            : "border-rose-200 bg-rose-50/25"
      }`}
    >
      {/* Clear Verdict Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-slate-900">{gf.goal_name}</h3>
            <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium capitalize text-slate-700 ring-1 ring-slate-200">
              {gf.horizon_bucket}-term · {gf.months_remaining} months ({gf.target_date})
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-600">
            Realistic return assumed for this goal&apos;s asset mix:{" "}
            <strong>~{gf.assumed_return_pct}% p.a.</strong>
          </p>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
            isEnough
              ? "bg-emerald-100 text-emerald-900"
              : gf.status === "partial_shortfall"
                ? "bg-amber-100 text-amber-950"
                : "bg-rose-100 text-rose-900"
          }`}
        >
          {isEnough ? (
            <>
              <CheckCircle2 className="h-4 w-4" /> Enough — On Track ({gf.achievement_pct}%)
            </>
          ) : (
            <>
              <AlertTriangle className="h-4 w-4" /> Not Enough Yet ({gf.achievement_pct}% Funded)
            </>
          )}
        </span>
      </div>

      {/* Progress Bar */}
      <div className="mt-3 h-2.5 w-full overflow-hidden rounded-full bg-white ring-1 ring-slate-200/70">
        <div
          className={`h-full rounded-full transition-all ${
            isEnough
              ? "bg-emerald-600"
              : gf.status === "partial_shortfall"
                ? "bg-amber-500"
                : "bg-rose-500"
          }`}
          style={{ width: `${pct}%` }}
        />
      </div>

      {/* 4-Column Realistic Comparison Strip */}
      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl bg-white p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Required to Attain Goal</div>
          <div className="mt-1 font-mono text-base font-semibold text-slate-900">
            {formatINR(gf.required_monthly_sip_inr, { masked: privacyMasked })} / mo
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            Target: {formatINR(gf.inflation_adjusted_target_inr, { masked: privacyMasked })}
          </div>
        </div>

        <div className="rounded-xl bg-white p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Paying Right Now</div>
          <div className="mt-1 font-mono text-base font-semibold text-emerald-800">
            {formatINR(payingNow, { masked: privacyMasked })}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {gf.goal_id
              ? Number(payingNow) > 0
                ? "From actual goal-linked transactions"
                : "Link transactions in Portfolio"
              : `Suggested buffer: ${formatINR(gf.allocated_monthly_sip_inr, { masked: privacyMasked })}/mo`}
          </div>
        </div>

        <div className="rounded-xl bg-white p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Monthly Gap</div>
          <div
            className={`mt-1 font-mono text-base font-semibold ${
              extraNeeded <= 0 ? "text-emerald-700" : "text-rose-700"
            }`}
          >
            {extraNeeded <= 0
              ? "₹0 (Covered)"
              : `+${formatINR(gf.extra_monthly_sip_needed_inr, { masked: privacyMasked })} / mo`}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {extraNeeded <= 0 ? "No extra SIP needed" : "Extra monthly SIP needed"}
          </div>
        </div>

        <div className="rounded-xl bg-white p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Projected Corpus at Target</div>
          <div className="mt-1 font-mono text-base font-semibold text-slate-900">
            {formatINR(gf.projected_corpus_inr, { masked: privacyMasked })}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {Number(gf.shortfall_inr) > 0
              ? `Shortfall: ${formatINR(gf.shortfall_inr, { masked: privacyMasked })}`
              : "Meets or exceeds target"}
          </div>
        </div>
      </div>

      {/* Plain-English Verdict & Action Plan */}
      <div className="mt-3 rounded-xl bg-white/90 p-3 text-xs leading-relaxed text-slate-700 ring-1 ring-slate-200/70">
        {gf.action_plan}
      </div>
    </div>
  );
}
