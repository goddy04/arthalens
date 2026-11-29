"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Pencil,
  RefreshCw,
  Sparkles,
  Target,
  TrendingUp,
  X,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { PortfolioDiversificationPanel } from "@/components/PortfolioDiversificationPanel";
import {
  ApiError,
  authApi,
  goalsApi,
  plannerApi,
  type FundEvaluationBreakdown,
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

  const reloadPlans = useCallback(async () => {
    const list = await plannerApi.list();
    setPlans(list);
    if (list.length > 0) {
      setSelectedId((prev) => (prev && list.some((p) => p.id === prev) ? prev : list[0].id));
    }
  }, []);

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

  async function handleUpdateReturnAssumption(goalId: string, returnPct: string | null) {
    setError(null);
    try {
      await goalsApi.update(goalId, {
        expected_return_pct: returnPct ?? undefined,
        clear_expected_return: returnPct === null,
      });
      await reloadPlans();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update expected return.");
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

  const visibleItems = !current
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
            Hypothetical Model Proposal · Live Corpus &amp; Recurring SIP Tracking
          </div>
          <h1 className="mt-2 text-2xl font-semibold text-slate-900">
            Personalized Investment Blueprint
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Tracks Current Corpus (market value), active Monthly Contributions (SIP schedules),
            Required Monthly SIP, Monthly Gap, and Projected Corpus independently per goal.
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
                  Plan v{current.version_number} · Monthly Model Target:{" "}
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
                  !gf || gf.status === "achieved" || gf.status === "on_track"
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

          {/* Selected Goal: 5-Metric Corpus & Projection Dashboard */}
          {activeFeasibility && (
            <GoalCorpusCard
              gf={activeFeasibility}
              privacyMasked={privacyMasked}
              onUpdateReturn={handleUpdateReturnAssumption}
            />
          )}

          {resolvedGoalTab === "__all__" &&
            current.goal_feasibility &&
            current.goal_feasibility.length > 0 && (
              <div className="space-y-4">
                {current.goal_feasibility.map((gf, idx) => (
                  <GoalCorpusCard
                    key={gf.goal_id ?? idx}
                    gf={gf}
                    privacyMasked={privacyMasked}
                    onUpdateReturn={handleUpdateReturnAssumption}
                  />
                ))}
              </div>
            )}

          {/* Goal-Specific Suggested Investments */}
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-slate-900">
                {resolvedGoalTab === "__all__"
                  ? `Suggested Investments (${visibleItems.length})`
                  : `Suggested Investments for "${resolvedGoalTab}" (${visibleItems.length})`}
              </h2>
              {resolvedGoalTab !== "__all__" && visibleGoalTotalMonthly > 0 && (
                <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-900 ring-1 ring-emerald-200">
                  Suggested Blueprint Split:{" "}
                  {formatINR(visibleGoalTotalMonthly.toFixed(2), { masked: privacyMasked })} / mo
                </span>
              )}
            </div>

            {visibleItems.map((item) => {
              const m = item.candidate_metrics;
              const goalItemsTotal = current.items
                .filter((x) => x.goal_name === item.goal_name)
                .reduce((acc, x) => acc + Number(x.monthly_amount_inr || 0), 0);
              const shareOfGoalPct =
                goalItemsTotal > 0
                  ? ((Number(item.monthly_amount_inr) / goalItemsTotal) * 100).toFixed(0)
                  : null;
              const actualInvested = item.actual_invested_inr ?? "0.00";
              const actualVal = item.actual_current_value_inr;
              const activeSip = item.active_sip_monthly_inr ?? "0.00";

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
                            Category: {item.sebi_category}
                          </span>
                        )}
                      </div>
                    </div>

                    <div className="text-right">
                      <div className="text-[11px] font-medium uppercase tracking-wide text-slate-500">
                        Suggested Allocation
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
                        <div className="mt-2 flex flex-wrap justify-end gap-1.5 text-[11px]">
                          <span
                            className={`rounded-lg px-2 py-0.5 font-medium ${
                              actualVal && Number(actualVal) > 0
                                ? "bg-emerald-50 text-emerald-900 ring-1 ring-emerald-200"
                                : "bg-slate-100 text-slate-600"
                            }`}
                          >
                            Current Value:{" "}
                            <strong className="font-mono">
                              {actualVal !== null && actualVal !== undefined
                                ? formatINR(actualVal, { masked: privacyMasked })
                                : Number(actualInvested) > 0
                                  ? "Unavailable"
                                  : "₹0"}
                            </strong>
                          </span>
                          <span className="rounded-lg bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                            Active SIP:{" "}
                            <strong className="font-mono">
                              {formatINR(activeSip, { masked: privacyMasked })}/mo
                            </strong>
                          </span>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* Real Historical Data Strip */}
                  {m && (
                    <div className="mt-3 grid grid-cols-2 gap-2 rounded-xl border border-emerald-100 bg-emerald-50/40 p-3 text-xs sm:grid-cols-7">
                      <div>
                        <div className="text-[11px] text-slate-500">Latest NAV</div>
                        <div className="font-mono font-semibold text-slate-900">
                          {m.latest_nav ? `₹${Number(m.latest_nav).toFixed(2)}` : "N/A"}
                        </div>
                        <div className="text-[10px] text-slate-400">{m.latest_nav_date ?? ""}</div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">1Y / 3Y / 5Y CAGR</div>
                        <div className="font-mono font-semibold text-emerald-800">
                          {m.cagr_1y ?? "—"}% / {m.cagr_3y ?? "—"}% / {m.cagr_5y ?? "—"}%
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">3Y Sharpe</div>
                        <div className="font-mono font-semibold text-slate-900">
                          {m.sharpe_3y ?? "N/A"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">3Y Sortino</div>
                        <div className="font-mono font-semibold text-slate-900">
                          {m.sortino_3y ?? "N/A"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">3Y Std Dev</div>
                        <div className="font-mono font-semibold text-slate-900">
                          {m.std_dev_3y ? `${m.std_dev_3y}%` : "N/A"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">5Y Max Drawdown</div>
                        <div className="font-mono font-semibold text-rose-700">
                          {m.max_drawdown_5y ? `${m.max_drawdown_5y}%` : "N/A"}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">Expense Ratio</div>
                        <div className="font-mono font-semibold text-slate-900">
                          {m.expense_ratio_pct ? `${m.expense_ratio_pct}%` : "N/A"}
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Category-Specific Evaluation Score, Rolling Returns & Transparent Breakdown */}
                  {item.evaluation && <FundEvaluationPanel ev={item.evaluation} />}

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
                            {alt.overall_score
                              ? ` (Score: ${alt.overall_score}/100${alt.rolling_3y_median ? `, 3Y Med: ${alt.rolling_3y_median}%` : ""})`
                              : alt.cagr_3y
                                ? ` (3Y: ${alt.cagr_3y}%)`
                                : ""}
                          </Link>
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Other Investments (linked to goal, outside Suggested Investments) */}
          {((resolvedGoalTab !== "__all__" && activeOtherInvestments.length > 0) ||
            (resolvedGoalTab === "__all__" && allOtherInvestments.length > 0)) && (
            <div className="space-y-3">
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
                  Goal-linked investments outside the suggested list. Their current market values
                  and active SIPs contribute directly to Current Corpus, Monthly Contribution, and
                  Goal Progress without altering the suggested blueprint.
                </p>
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
                        {oi.valuation_status && oi.valuation_status !== "current" && (
                          <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold uppercase text-amber-900">
                            {oi.valuation_status === "unavailable"
                              ? "Market Value Unavailable"
                              : "Outdated NAV"}
                          </span>
                        )}
                        <span className="text-xs text-slate-500">
                          {oi.transaction_count} txn{oi.transaction_count !== 1 ? "s" : ""}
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

                    <div className="flex flex-wrap items-center gap-5 text-right">
                      <div>
                        <div className="text-[11px] text-slate-500">Invested</div>
                        <div className="font-mono text-sm font-semibold text-slate-700">
                          {formatINR(oi.invested_amount_inr, { masked: privacyMasked })}
                        </div>
                      </div>
                      <div>
                        <div className="text-[11px] text-slate-500">Current Value</div>
                        <div className="font-mono text-sm font-semibold text-emerald-800">
                          {oi.current_value_inr !== null
                            ? formatINR(oi.current_value_inr, { masked: privacyMasked })
                            : "Unavailable"}
                        </div>
                      </div>
                      {Number(oi.active_sip_monthly_inr ?? 0) > 0 && (
                        <div>
                          <div className="text-[11px] text-slate-500">Active SIP</div>
                          <div className="font-mono text-sm font-semibold text-sky-800">
                            {formatINR(oi.active_sip_monthly_inr ?? "0", { masked: privacyMasked })}
                            /mo
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Portfolio Diversification Analysis (Overlap, Sector, Market-Cap & Underlying Asset Exposure) */}
          {current.portfolio_diversification && (
            <PortfolioDiversificationPanel
              report={
                resolvedGoalTab !== "__all__" &&
                current.portfolio_diversification.by_goal?.[resolvedGoalTab]
                  ? current.portfolio_diversification.by_goal[resolvedGoalTab]
                  : current.portfolio_diversification
              }
              scopeLabel={resolvedGoalTab !== "__all__" ? resolvedGoalTab : "Complete Plan"}
            />
          )}

          <p className="text-xs text-slate-500">{current.disclaimer}</p>
        </div>
      )}
    </AppShell>
  );
}

function GoalCorpusCard({
  gf,
  privacyMasked,
  onUpdateReturn,
}: {
  gf: GoalFeasibilityItem;
  privacyMasked: boolean;
  onUpdateReturn: (goalId: string, returnPct: string | null) => Promise<void>;
}) {
  const [editingReturn, setEditingReturn] = useState(false);
  const [returnInput, setReturnInput] = useState(gf.assumed_return_pct);
  const [savingReturn, setSavingReturn] = useState(false);
  const [showBreakdown, setShowBreakdown] = useState(false);

  const currentCorpus = gf.current_corpus_inr ?? "0.00";
  const totalInvested = gf.total_invested_inr ?? "0.00";
  const monthlyContrib = gf.monthly_contribution_inr ?? gf.paying_now_monthly_inr ?? "0.00";
  const reqSip = gf.required_monthly_sip_inr ?? "0.00";
  const monthlyGap = Number(gf.monthly_gap_inr ?? Number(reqSip) - Number(monthlyContrib));
  const gapStatus =
    gf.monthly_gap_status ??
    (gf.is_goal_achieved
      ? "achieved"
      : monthlyGap > 50
        ? "shortfall"
        : monthlyGap < -50
          ? "surplus"
          : "on_target");
  const progressPct = Number(gf.goal_progress_pct ?? gf.achievement_pct ?? 0);
  const barWidth = Math.min(100, Math.max(0, progressPct));
  const isAchieved = Boolean(gf.is_goal_achieved || gf.status === "achieved");
  const isPositiveStatus = isAchieved || gf.status === "on_track";
  const projDelta = Number(gf.projected_vs_target_delta_inr ?? 0);
  const corpusGain = Number(currentCorpus) - Number(totalInvested);

  async function saveReturn(val: string | null) {
    if (!gf.goal_id) return;
    setSavingReturn(true);
    await onUpdateReturn(gf.goal_id, val);
    setSavingReturn(false);
    setEditingReturn(false);
  }

  return (
    <div
      className={`rounded-2xl border p-5 shadow-xs ${
        isPositiveStatus
          ? "border-emerald-200 bg-emerald-50/20"
          : gf.status === "partial_shortfall"
            ? "border-amber-200 bg-amber-50/20"
            : "border-rose-200 bg-rose-50/20"
      }`}
    >
      {/* Header Row */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-slate-900">{gf.goal_name}</h3>
            <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium capitalize text-slate-700 ring-1 ring-slate-200">
              {gf.horizon_bucket}-term · {gf.months_remaining} months ({gf.target_date})
            </span>
          </div>

          <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600">
            <span>Target (inflation-adjusted):</span>
            <strong className="font-mono text-slate-900">
              {formatINR(gf.inflation_adjusted_target_inr, { masked: privacyMasked })}
            </strong>
            <span>·</span>
            {editingReturn && gf.goal_id ? (
              <span className="inline-flex items-center gap-1">
                <span>Assumed Return:</span>
                <input
                  type="number"
                  min="0"
                  max="30"
                  step="0.5"
                  value={returnInput}
                  onChange={(e) => setReturnInput(e.target.value)}
                  className="w-16 rounded-md border border-slate-300 bg-white px-1.5 py-0.5 font-mono text-xs"
                />
                <span>% p.a.</span>
                <button
                  type="button"
                  disabled={savingReturn}
                  onClick={() => void saveReturn(returnInput)}
                  className="rounded bg-emerald-700 p-0.5 text-white hover:bg-emerald-800"
                  title="Save return assumption"
                >
                  <Check className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setEditingReturn(false)}
                  className="rounded bg-slate-200 p-0.5 text-slate-700"
                  title="Cancel"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
                {gf.expected_return_source === "user_custom" && (
                  <button
                    type="button"
                    disabled={savingReturn}
                    onClick={() => void saveReturn(null)}
                    className="ml-1 text-[11px] text-slate-500 underline"
                  >
                    Reset
                  </button>
                )}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1">
                <span>
                  Expected Return:{" "}
                  <strong className="font-mono text-slate-900">{gf.assumed_return_pct}% p.a.</strong>
                  {gf.expected_return_source === "user_custom" ? " (custom)" : " (est.)"}
                </span>
                {gf.goal_id && (
                  <button
                    type="button"
                    onClick={() => {
                      setReturnInput(gf.assumed_return_pct);
                      setEditingReturn(true);
                    }}
                    className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[11px] font-medium text-emerald-700 hover:bg-emerald-100/70"
                    title="Modify expected annual return assumption"
                  >
                    <Pencil className="h-3 w-3" /> Edit
                  </button>
                )}
              </span>
            )}
          </div>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${
            isAchieved
              ? "bg-emerald-700 text-white"
              : gf.status === "on_track"
                ? "bg-emerald-100 text-emerald-900"
                : gf.status === "partial_shortfall"
                  ? "bg-amber-100 text-amber-950"
                  : "bg-rose-100 text-rose-900"
          }`}
        >
          {isAchieved ? (
            <>
              <CheckCircle2 className="h-4 w-4" /> Goal Achieved ({progressPct.toFixed(1)}%)
            </>
          ) : gf.status === "on_track" ? (
            <>
              <CheckCircle2 className="h-4 w-4" /> On Track ({progressPct.toFixed(1)}% accumulated)
            </>
          ) : (
            <>
              <AlertTriangle className="h-4 w-4" /> Shortfall ({progressPct.toFixed(1)}% accumulated)
            </>
          )}
        </span>
      </div>

      {/* Valuation Freshness / Unavailable Market Data Warning */}
      {gf.valuation_warning && (
        <div className="mt-3 flex items-start gap-2 rounded-xl border border-amber-300 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-950">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
          <span>{gf.valuation_warning}</span>
        </div>
      )}

      {/* Goal Progress Bar (strictly Current Corpus / Target) */}
      <div className="mt-3">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-medium text-slate-700">
            Goal Progress (Current Corpus ÷ Target)
          </span>
          <span className="font-mono font-semibold text-slate-900">
            {formatINR(currentCorpus, { masked: privacyMasked })} /{" "}
            {formatINR(gf.inflation_adjusted_target_inr, { masked: privacyMasked })} (
            {progressPct.toFixed(2)}%)
          </span>
        </div>
        <div className="mt-1.5 h-2.5 w-full overflow-hidden rounded-full bg-white ring-1 ring-slate-200/80">
          <div
            className={`h-full rounded-full transition-all ${
              isPositiveStatus
                ? "bg-emerald-600"
                : gf.status === "partial_shortfall"
                  ? "bg-amber-500"
                  : "bg-rose-500"
            }`}
            style={{ width: `${barWidth}%` }}
          />
        </div>
      </div>

      {/* 5 Independent Metrics Strip */}
      <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {/* 1. Current Corpus */}
        <div className="rounded-xl bg-white p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Current Corpus</div>
          <div className="mt-1 font-mono text-base font-semibold text-slate-900">
            {formatINR(currentCorpus, { masked: privacyMasked })}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            Invested: {formatINR(totalInvested, { masked: privacyMasked })}
            {Number(totalInvested) > 0 && gf.valuation_status !== "unavailable" ? (
              <span
                className={`ml-1 font-medium ${
                  corpusGain >= 0 ? "text-emerald-700" : "text-rose-700"
                }`}
              >
                ({corpusGain >= 0 ? "+" : ""}
                {formatINR(corpusGain.toFixed(2), { masked: privacyMasked })})
              </span>
            ) : null}
          </div>
        </div>

        {/* 2. Monthly Contribution (Active Recurring SIPs) */}
        <div className="rounded-xl bg-white p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Monthly Contribution</div>
          <div className="mt-1 font-mono text-base font-semibold text-emerald-800">
            {formatINR(monthlyContrib, { masked: privacyMasked })} / mo
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {gf.active_sips_count ? (
              `${gf.active_sips_count} active recurring SIP${gf.active_sips_count > 1 ? "s" : ""}`
            ) : (
              <Link href="/portfolio" className="text-emerald-700 hover:underline">
                Set recurring SIP →
              </Link>
            )}
          </div>
        </div>

        {/* 3. Required Monthly SIP */}
        <div className="rounded-xl bg-white p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Required Monthly SIP</div>
          <div className="mt-1 font-mono text-base font-semibold text-slate-900">
            {isAchieved
              ? "₹0 (Achieved)"
              : `${formatINR(reqSip, { masked: privacyMasked })} / mo`}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            At {gf.assumed_return_pct}% p.a. compounding
          </div>
        </div>

        {/* 4. Monthly Gap (Required - Actual) */}
        <div className="rounded-xl bg-white p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Monthly Gap</div>
          <div
            className={`mt-1 font-mono text-base font-semibold ${
              gapStatus === "shortfall"
                ? "text-rose-700"
                : gapStatus === "surplus"
                  ? "text-sky-700"
                  : "text-emerald-700"
            }`}
          >
            {gapStatus === "achieved"
              ? "Achieved"
              : gapStatus === "surplus"
                ? `-${formatINR(Math.abs(monthlyGap).toFixed(2), { masked: privacyMasked })} / mo`
                : gapStatus === "on_target"
                  ? "₹0 (On Target)"
                  : `+${formatINR(monthlyGap.toFixed(2), { masked: privacyMasked })} / mo`}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {gapStatus === "achieved"
              ? "Goal already funded"
              : gapStatus === "surplus"
                ? "Contributing above required"
                : gapStatus === "on_target"
                  ? "Matches required SIP"
                  : "Extra monthly SIP needed"}
          </div>
        </div>

        {/* 5. Projected Corpus (Estimate) */}
        <div className="rounded-xl bg-white p-3.5 ring-1 ring-slate-200/80">
          <div className="text-[11px] font-medium text-slate-500">Projected Corpus (Est.)</div>
          <div className="mt-1 font-mono text-base font-semibold text-slate-900">
            {formatINR(gf.projected_corpus_inr, { masked: privacyMasked })}
          </div>
          <div
            className={`mt-0.5 text-[11px] font-medium ${
              projDelta >= 0 ? "text-emerald-700" : "text-rose-700"
            }`}
          >
            {projDelta >= 0
              ? `Above target by ${formatINR(projDelta.toFixed(2), { masked: privacyMasked })}`
              : `Below target by ${formatINR(Math.abs(projDelta).toFixed(2), { masked: privacyMasked })}`}
          </div>
        </div>
      </div>

      {/* Action Plan + Expandable Projection Formula Breakdown */}
      <div className="mt-3 rounded-xl bg-white/90 p-3 text-xs leading-relaxed text-slate-700 ring-1 ring-slate-200/70">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <p className="flex-1">{gf.action_plan}</p>
          <button
            type="button"
            onClick={() => setShowBreakdown((v) => !v)}
            className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
          >
            {showBreakdown ? (
              <>
                Hide Breakdown <ChevronUp className="h-3.5 w-3.5" />
              </>
            ) : (
              <>
                Projection Details <ChevronDown className="h-3.5 w-3.5" />
              </>
            )}
          </button>
        </div>

        {showBreakdown && (
          <div className="mt-3 grid gap-2 border-t border-slate-200 pt-2.5 text-[11px] text-slate-600 sm:grid-cols-3">
            <div>
              <span className="text-slate-500">FV of Existing Corpus:</span>{" "}
              <strong className="font-mono text-slate-900">
                {formatINR(gf.projected_corpus_from_existing_inr ?? "0.00", {
                  masked: privacyMasked,
                })}
              </strong>
            </div>
            <div>
              <span className="text-slate-500">FV of Future Active SIPs:</span>{" "}
              <strong className="font-mono text-slate-900">
                {formatINR(gf.projected_corpus_from_sips_inr ?? "0.00", {
                  masked: privacyMasked,
                })}
              </strong>
            </div>
            <div className="text-slate-500">
              Projections are mathematical estimates at {gf.assumed_return_pct}% p.a., not
              guaranteed returns.
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function FundEvaluationPanel({ ev }: { ev: FundEvaluationBreakdown }) {
  const [expanded, setExpanded] = useState(false);
  const r1 = ev.rolling_summary?.rolling_1y;
  const r3 = ev.rolling_summary?.rolling_3y;
  const r5 = ev.rolling_summary?.rolling_5y;

  return (
    <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-lg bg-slate-900 px-2.5 py-1 font-mono text-xs font-semibold text-white">
            Score {ev.overall_score}/100
          </span>
          <span className="rounded-lg bg-emerald-100 px-2 py-0.5 font-semibold text-emerald-900">
            Rank #{ev.category_rank} of {ev.peer_count} peers
          </span>
          <span className="text-slate-600">{ev.category_model_label}</span>
          <span
            className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
              ev.data_sufficiency === "high"
                ? "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200"
                : ev.data_sufficiency === "moderate"
                  ? "bg-sky-50 text-sky-800 ring-1 ring-sky-200"
                  : "bg-amber-50 text-amber-900 ring-1 ring-amber-200"
            }`}
          >
            Data: {ev.data_sufficiency} ({ev.history_years}y)
          </span>
        </div>

        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
        >
          {expanded ? (
            <>
              Hide Score Breakdown <ChevronUp className="h-3.5 w-3.5" />
            </>
          ) : (
            <>
              Score &amp; Rolling Breakdown <ChevronDown className="h-3.5 w-3.5" />
            </>
          )}
        </button>
      </div>

      {/* Rolling Return Consistency Highlight Strip */}
      {(r1 || r3 || r5) && (
        <div className="mt-2.5 grid gap-2 sm:grid-cols-3">
          {[
            { label: "1Y Rolling", data: r1 },
            { label: "3Y Rolling", data: r3 },
            { label: "5Y Rolling", data: r5 },
          ].map(({ label, data }) => (
            <div key={label} className="rounded-lg bg-white p-2.5 ring-1 ring-slate-200/80">
              <div className="flex items-center justify-between text-[11px] font-semibold text-slate-700">
                <span>{label}</span>
                <span className="font-normal text-slate-400">
                  {data ? `${data.window_count} windows` : "Insufficient history"}
                </span>
              </div>
              {data ? (
                <div className="mt-1 space-y-0.5 text-[11px] text-slate-600">
                  <div>
                    Median <strong className="font-mono text-slate-900">{data.median_pct}%</strong>{" "}
                    · Avg <span className="font-mono">{data.avg_pct}%</span>
                  </div>
                  <div>
                    Range:{" "}
                    <span className="font-mono text-rose-700">{data.worst_pct}%</span> to{" "}
                    <span className="font-mono text-emerald-700">{data.best_pct}%</span>
                  </div>
                  <div>
                    Positive: <strong className="font-mono">{data.positive_pct}%</strong>
                    {data.benchmark_beat_pct ? (
                      <>
                        {" "}
                        · Beat Bench:{" "}
                        <strong className="font-mono text-emerald-800">
                          {data.benchmark_beat_pct}%
                        </strong>
                      </>
                    ) : null}
                  </div>
                </div>
              ) : (
                <div className="mt-1 text-[11px] text-slate-400">
                  Unavailable ({ev.history_years}y NAV history)
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {ev.data_limitation_note && (
        <div className="mt-2 rounded-lg bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900 ring-1 ring-amber-200">
          <strong>Data Coverage Note:</strong> {ev.data_limitation_note}
        </div>
      )}

      {expanded && (
        <div className="mt-3 space-y-3 border-t border-slate-200 pt-3">
          {/* Strengths & Weaknesses */}
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <div className="font-semibold text-emerald-900">Major Strengths</div>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-slate-700">
                {ev.strengths.map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            </div>
            <div>
              <div className="font-semibold text-amber-900">Potential Weaknesses</div>
              {ev.weaknesses.length > 0 ? (
                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-slate-700">
                  {ev.weaknesses.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-[11px] text-slate-500">
                  No major quantitative weaknesses detected relative to category peers.
                </p>
              )}
            </div>
          </div>

          {/* Per-Metric Score Contribution Table */}
          <div className="overflow-x-auto rounded-lg bg-white ring-1 ring-slate-200">
            <table className="w-full text-left text-[11px]">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-2.5 py-1.5">Metric</th>
                  <th className="px-2.5 py-1.5 text-right">Value</th>
                  <th className="px-2.5 py-1.5 text-right">Weight</th>
                  <th className="px-2.5 py-1.5 text-right">Peer Score</th>
                  <th className="px-2.5 py-1.5 text-right">Contribution</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {ev.metric_contributions.map((mc) => (
                  <tr key={mc.metric}>
                    <td className="px-2.5 py-1.5 font-medium text-slate-800">{mc.label}</td>
                    <td className="px-2.5 py-1.5 text-right font-mono text-slate-700">
                      {mc.raw_value !== null ? `${mc.raw_value}${mc.unit}` : "Unavailable"}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono text-slate-500">
                      {mc.weight_pct}%
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono text-slate-800">
                      {mc.normalized_score !== null ? `${mc.normalized_score}/100` : "—"}
                    </td>
                    <td className="px-2.5 py-1.5 text-right font-mono font-semibold text-emerald-800">
                      {mc.weighted_contribution !== null ? `+${mc.weighted_contribution}` : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-500">
            <span>
              Benchmark: <strong>{ev.benchmark_name ?? "Category Peers"}</strong> · Source:{" "}
              {ev.data_source}
            </span>
            <span>
              History since {ev.history_start_date ?? "N/A"} · Updated {ev.as_of_date ?? "N/A"} ·
              Weight Coverage {ev.weight_coverage_pct}%
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
