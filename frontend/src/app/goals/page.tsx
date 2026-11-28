"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { Plus, Target, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  authApi,
  type FinancialGoalItem,
  goalsApi,
  type UserPublic,
} from "@/lib/api-client";
import { formatINR } from "@/lib/formatters";

export default function GoalsPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [goals, setGoals] = useState<FinancialGoalItem[]>([]);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Create form state
  const [name, setName] = useState("");
  const [category, setCategory] = useState("wealth");
  const [targetToday, setTargetToday] = useState("500000");
  const [inflation, setInflation] = useState("6.00");
  const [targetDate, setTargetDate] = useState("2030-01-01");
  const [currentSaved, setCurrentSaved] = useState("0");
  const [monthlyCapacity, setMonthlyCapacity] = useState("10000");
  const [priority, setPriority] = useState<"essential" | "important" | "aspirational">(
    "important",
  );

  useEffect(() => {
    async function load() {
      try {
        const [me, list] = await Promise.all([authApi.me(), goalsApi.list()]);
        setUser(me);
        setGoals(list);
      } catch {
        router.push("/login");
      }
    }
    void load();
  }, [router]);

  async function handleCreateGoal(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const created = await goalsApi.create({
        name,
        goal_category: category,
        target_amount_today_inr: targetToday,
        inflation_rate_pct: inflation,
        target_date: targetDate,
        current_saved_inr: currentSaved || "0",
        monthly_contribution_capacity_inr: monthlyCapacity || "0",
        priority,
      });
      setGoals((prev) => [...prev, created]);
      setName("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create goal.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(id: string) {
    await goalsApi.delete(id);
    setGoals((prev) => prev.filter((g) => g.id !== id));
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading Goal Planner...
      </div>
    );
  }

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <div>
        <h1 className="text-2xl font-semibold text-slate-900">
          Financial Goal Planner
        </h1>
        <p className="mt-1 text-sm text-slate-600">
          Every goal is automatically classified into Short (≤3y), Medium (3–7y), or Long (&gt;7y)
          horizon with inflation-adjusted targets and exact monthly SIP scenarios.
        </p>
      </div>

      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {/* Create Goal Card */}
      <form
        onSubmit={(e) => void handleCreateGoal(e)}
        className="mt-6 grid gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs sm:grid-cols-4"
      >
        <div className="sm:col-span-2">
          <label className="block text-xs font-medium text-slate-700">Goal Name</label>
          <input
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g., Buy a Car / House Down Payment / Retirement"
            className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700">Category</label>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="emergency">Emergency Fund</option>
            <option value="vehicle">Vehicle</option>
            <option value="marriage">Marriage</option>
            <option value="house">House</option>
            <option value="education">Higher Education</option>
            <option value="retirement">Retirement</option>
            <option value="wealth">Wealth Creation</option>
            <option value="custom">Custom</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700">Priority</label>
          <select
            value={priority}
            onChange={(e) => setPriority(e.target.value as typeof priority)}
            className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="essential">Essential</option>
            <option value="important">Important</option>
            <option value="aspirational">Aspirational</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700">
            Target in Today&apos;s ₹
          </label>
          <input
            type="number"
            required
            min="1000"
            value={targetToday}
            onChange={(e) => setTargetToday(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700">
            Inflation Assumption (%)
          </label>
          <input
            type="number"
            step="0.5"
            min="0"
            max="20"
            value={inflation}
            onChange={(e) => setInflation(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700">Target Date</label>
          <input
            type="date"
            required
            value={targetDate}
            onChange={(e) => setTargetDate(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700">
            Monthly SIP Capacity (₹)
          </label>
          <input
            type="number"
            min="0"
            value={monthlyCapacity}
            onChange={(e) => setMonthlyCapacity(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700">
            Already Saved (₹)
          </label>
          <input
            type="number"
            min="0"
            value={currentSaved}
            onChange={(e) => setCurrentSaved(e.target.value)}
            className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
          />
        </div>

        <div className="flex items-end sm:col-span-3">
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
          >
            <Plus className="h-4 w-4" />
            {submitting ? "Adding..." : "Add Financial Goal"}
          </button>
        </div>
      </form>

      {/* Goals List */}
      <div className="mt-8 space-y-5">
        {goals.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
            <Target className="mx-auto h-8 w-8 text-slate-400" />
            <h2 className="mt-3 text-base font-semibold text-slate-900">
              No financial goals yet
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Add your first goal above to see inflation-adjusted targets and required monthly SIPs.
            </p>
          </div>
        ) : (
          goals.map((goal) => (
            <div
              key={goal.id}
              className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-lg font-semibold text-slate-900">{goal.name}</h2>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${
                        goal.horizon_bucket === "short"
                          ? "bg-amber-100 text-amber-900"
                          : goal.horizon_bucket === "medium"
                            ? "bg-sky-100 text-sky-900"
                            : "bg-emerald-100 text-emerald-900"
                      }`}
                    >
                      {goal.horizon_bucket}-term ({goal.months_remaining}m)
                    </span>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs capitalize text-slate-700">
                      {goal.priority}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs text-slate-600">{goal.horizon_guidance}</p>
                </div>

                <button
                  type="button"
                  onClick={() => void handleDelete(goal.id)}
                  className="rounded-lg p-2 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>

              <div className="mt-4 grid gap-3 sm:grid-cols-3">
                <div className="rounded-xl bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Target Today</div>
                  <div className="mt-0.5 text-sm font-semibold text-slate-900">
                    {formatINR(goal.target_amount_today_inr, { masked: privacyMasked })}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">
                    Inflation-Adjusted Target ({goal.inflation_rate_pct}%)
                  </div>
                  <div className="mt-0.5 text-sm font-semibold text-slate-900">
                    {formatINR(goal.inflation_adjusted_target_inr, { masked: privacyMasked })}
                  </div>
                </div>
                <div className="rounded-xl bg-slate-50 p-3">
                  <div className="text-xs text-slate-500">Your Planned Monthly SIP</div>
                  <div className="mt-0.5 text-sm font-semibold text-slate-900">
                    {formatINR(goal.monthly_contribution_capacity_inr, {
                      masked: privacyMasked,
                    })}
                  </div>
                </div>
              </div>

              <div className="mt-4 grid gap-3 md:grid-cols-3">
                {goal.scenarios.map((sc) => (
                  <div
                    key={sc.label}
                    className="rounded-xl border border-slate-200 p-3.5"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold uppercase tracking-wide text-slate-700">
                        {sc.label}
                      </span>
                      <span className="text-xs text-slate-500">
                        Assumed {sc.assumed_annual_return_pct}% p.a.
                      </span>
                    </div>
                    <div className="mt-2 text-xs text-slate-600">
                      Required Monthly SIP:{" "}
                      <strong className="text-slate-900">
                        {formatINR(sc.required_monthly_sip_inr, { masked: privacyMasked })}
                      </strong>
                    </div>
                    <div className="mt-1 text-xs text-slate-600">
                      Projected Corpus:{" "}
                      <strong className="text-slate-900">
                        {formatINR(sc.projected_corpus_at_capacity_inr, {
                          masked: privacyMasked,
                        })}
                      </strong>
                    </div>
                  </div>
                ))}
              </div>
              <p className="mt-3 text-[11px] text-slate-500">{goal.disclaimer}</p>
            </div>
          ))
        )}
      </div>
    </AppShell>
  );
}
