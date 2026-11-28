"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowRight, Layers, ShieldCheck, Sparkles, Target } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  authApi,
  type FinancialGoalItem,
  goalsApi,
  plannerApi,
  type PortfolioRecommendationBundle,
  profileApi,
  type ProfileBundle,
  type UserPublic,
} from "@/lib/api-client";
import { formatINR } from "@/lib/formatters";

export default function DashboardPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [profile, setProfile] = useState<ProfileBundle | null>(null);
  const [goals, setGoals] = useState<FinancialGoalItem[]>([]);
  const [activePlan, setActivePlan] = useState<PortfolioRecommendationBundle | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);

  useEffect(() => {
    async function load() {
      try {
        const [me, prof, goalList, recs] = await Promise.all([
          authApi.me(),
          profileApi.get(),
          goalsApi.list(),
          plannerApi.list(),
        ]);
        setUser(me);
        setProfile(prof);
        setGoals(goalList);
        setActivePlan(recs.find((r) => r.is_active_plan) ?? recs[0] ?? null);
      } catch {
        router.push("/login");
      }
    }
    void load();
  }, [router]);

  if (!user || !profile) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading your wealth dashboard...
      </div>
    );
  }

  const { readiness, risk_assessment } = profile;

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">
            Welcome, {user.full_name}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Your personal wealth command center — financial readiness, goals, and model
            portfolio blueprint at a glance.
          </p>
        </div>
        <Link
          href="/recommendations"
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800"
        >
          <Sparkles className="h-4 w-4" />
          {activePlan ? "View My Portfolio Plan" : "Generate My First Plan"}
        </Link>
      </div>

      {/* Top KPI Grid */}
      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="text-xs text-slate-500">Monthly Investable Surplus</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">
            {formatINR(readiness.monthly_surplus_inr, { masked: privacyMasked })}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            Savings rate: {readiness.savings_rate_pct ? `${readiness.savings_rate_pct}%` : "—"}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="text-xs text-slate-500">Emergency Buffer</div>
          <div className="mt-1 text-2xl font-semibold text-slate-900">
            {readiness.emergency_fund_months ? `${readiness.emergency_fund_months} mo` : "Not set"}
          </div>
          <div className="mt-1 text-xs text-slate-500">Target: 6.0 months of expenses</div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="text-xs text-slate-500">Risk Profile</div>
          <div className="mt-1 text-xl font-semibold capitalize text-slate-900">
            {risk_assessment
              ? risk_assessment.risk_category.replaceAll("_", " ")
              : "Not assessed"}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {risk_assessment ? `Score: ${risk_assessment.final_risk_score}/100` : "Take 8-question check"}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="text-xs text-slate-500">Planned Monthly SIP (Model)</div>
          <div className="mt-1 text-2xl font-semibold text-emerald-800">
            {activePlan
              ? formatINR(activePlan.monthly_investable_inr, { masked: privacyMasked })
              : "₹0"}
          </div>
          <div className="mt-1 text-xs text-slate-500">
            {activePlan ? `Hypothetical Plan v${activePlan.version_number}` : "No plan generated yet"}
          </div>
        </div>
      </div>

      {/* Main Content Split */}
      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        {/* Readiness & Active Plan */}
        <div className="space-y-6 lg:col-span-2">
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <ShieldCheck className="h-5 w-5 text-emerald-700" />
                <h2 className="text-base font-semibold text-slate-900">
                  Financial Readiness Check
                </h2>
              </div>
              <Link
                href="/onboarding"
                className="text-xs font-medium text-emerald-700 hover:underline"
              >
                Update Profile →
              </Link>
            </div>
            <p className="mt-2 text-sm text-slate-700">{readiness.guidance[0]}</p>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Target Asset Allocation (Hypothetical Model)
                </h2>
                <p className="text-xs text-slate-500">
                  Strictly separated from actual holdings.
                </p>
              </div>
              <Link
                href="/recommendations"
                className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 hover:underline"
              >
                Full Plan <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            {activePlan ? (
              <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                {["equity", "debt", "hybrid", "gold"].map((asset) => (
                  <div key={asset} className="rounded-xl bg-slate-50 p-3.5">
                    <div className="text-xs capitalize text-slate-500">{asset}</div>
                    <div className="mt-1 font-mono text-lg font-semibold text-slate-900">
                      {activePlan.target_asset_allocation[asset] ?? "0.00"}%
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-3 text-sm text-slate-600">
                Complete your Financial Profile and click{" "}
                <strong>Generate My First Plan</strong> to build your personalized allocation.
              </p>
            )}
          </div>
        </div>

        {/* Goals & Quick Actions */}
        <div className="space-y-6">
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Target className="h-4 w-4 text-emerald-700" />
                <h2 className="text-sm font-semibold text-slate-900">
                  Active Goals ({goals.length})
                </h2>
              </div>
              <Link href="/goals" className="text-xs font-medium text-emerald-700 hover:underline">
                Manage →
              </Link>
            </div>

            {goals.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                No goals added yet. Create your first short-, medium-, or long-term goal.
              </p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {goals.slice(0, 4).map((g) => (
                  <div key={g.id} className="rounded-xl bg-slate-50 p-3">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-slate-900">{g.name}</span>
                      <span className="capitalize text-slate-500">{g.horizon_bucket}-term</span>
                    </div>
                    <div className="mt-1 text-[11px] text-slate-600">
                      Future target:{" "}
                      {formatINR(g.inflation_adjusted_target_inr, { masked: privacyMasked })} ·{" "}
                      {g.target_date}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-emerald-700" />
              <h2 className="text-sm font-semibold text-slate-900">Research Indian Funds</h2>
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Explore 14,200+ official AMFI mutual funds with rolling returns, Sharpe, Sortino, and
              overlap analysis.
            </p>
            <Link
              href="/mutual-funds"
              className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-emerald-700 hover:underline"
            >
              Open Mutual Fund Explorer →
            </Link>
          </div>
        </div>
      </div>
    </AppShell>
  );
}
