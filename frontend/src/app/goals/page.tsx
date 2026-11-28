"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { Pencil, Plus, Target, Trash2 } from "lucide-react";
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
  const [feedback, setFeedback] = useState<string | null>(null);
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

  // Inline edit state
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editCategory, setEditCategory] = useState("wealth");
  const [editTargetToday, setEditTargetToday] = useState("");
  const [editInflation, setEditInflation] = useState("");
  const [editTargetDate, setEditTargetDate] = useState("");
  const [editCurrentSaved, setEditCurrentSaved] = useState("");
  const [editMonthlyCapacity, setEditMonthlyCapacity] = useState("");
  const [editExpectedReturn, setEditExpectedReturn] = useState("");
  const [editPriority, setEditPriority] = useState<"essential" | "important" | "aspirational">(
    "important",
  );
  const [editStatus, setEditStatus] = useState<"active" | "achieved" | "paused">("active");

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
    setFeedback(null);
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
      setFeedback("Goal added! Visit Recommendations to regenerate your investment plan.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create goal.");
    } finally {
      setSubmitting(false);
    }
  }

  function startEditGoal(goal: FinancialGoalItem) {
    setEditingId(goal.id);
    setEditName(goal.name);
    setEditCategory(goal.goal_category);
    setEditTargetToday(goal.target_amount_today_inr);
    setEditInflation(goal.inflation_rate_pct);
    setEditTargetDate(goal.target_date);
    setEditCurrentSaved(goal.current_saved_inr);
    setEditMonthlyCapacity(goal.monthly_contribution_capacity_inr);
    setEditExpectedReturn(goal.expected_return_pct ?? "");
    setEditPriority(goal.priority);
    setEditStatus(
      goal.status === "achieved" || goal.status === "paused" ? goal.status : "active",
    );
    setError(null);
    setFeedback(null);
  }

  async function handleSaveEdit(e: FormEvent, goalId: string) {
    e.preventDefault();
    setError(null);
    setFeedback(null);
    setSubmitting(true);
    try {
      const updated = await goalsApi.update(goalId, {
        name: editName.trim(),
        goal_category: editCategory,
        target_amount_today_inr: editTargetToday,
        inflation_rate_pct: editInflation,
        target_date: editTargetDate,
        current_saved_inr: editCurrentSaved || "0",
        monthly_contribution_capacity_inr: editMonthlyCapacity || "0",
        expected_return_pct: editExpectedReturn.trim() ? editExpectedReturn.trim() : undefined,
        clear_expected_return: !editExpectedReturn.trim(),
        priority: editPriority,
        status: editStatus,
      });
      setGoals((prev) => prev.map((g) => (g.id === goalId ? updated : g)));
      setEditingId(null);
      setFeedback(
        "Goal updated and SIP scenarios recalculated! Regenerate your plan on Recommendations to reflect this change.",
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update goal.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDelete(id: string) {
    setError(null);
    try {
      await goalsApi.delete(id);
      setGoals((prev) => prev.filter((g) => g.id !== id));
      if (editingId === id) setEditingId(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete goal.");
    }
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
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">Financial Goal Planner</h1>
          <p className="mt-1 text-sm text-slate-600">
            Every goal is automatically classified into Short (≤3y), Medium (3–7y), or Long (&gt;7y)
            horizon with inflation-adjusted targets and exact monthly SIP scenarios.
          </p>
        </div>
        <Link
          href="/recommendations"
          className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2 text-xs font-semibold text-emerald-800 hover:bg-emerald-100"
        >
          View Personalized Plan →
        </Link>
      </div>

      {feedback && (
        <div className="mt-4 rounded-xl bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {feedback}
        </div>
      )}
      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">{error}</div>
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
          <label className="block text-xs font-medium text-slate-700">Already Saved (₹)</label>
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
          goals.map((goal) => {
            const isEditing = editingId === goal.id;
            if (isEditing) {
              return (
                <form
                  key={goal.id}
                  onSubmit={(e) => void handleSaveEdit(e, goal.id)}
                  className="rounded-2xl border border-emerald-300 bg-emerald-50/30 p-6 shadow-xs"
                >
                  <div className="mb-4 flex items-center justify-between">
                    <h2 className="text-base font-semibold text-slate-900">
                      Editing Goal: {goal.name}
                    </h2>
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      className="text-xs font-medium text-slate-600 hover:text-slate-900"
                    >
                      Cancel
                    </button>
                  </div>

                  <div className="grid gap-4 sm:grid-cols-4">
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-medium text-slate-700">Goal Name</label>
                      <input
                        type="text"
                        required
                        minLength={2}
                        value={editName}
                        onChange={(e) => setEditName(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">Category</label>
                      <select
                        value={editCategory}
                        onChange={(e) => setEditCategory(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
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
                        value={editPriority}
                        onChange={(e) => setEditPriority(e.target.value as typeof editPriority)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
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
                        step="0.01"
                        value={editTargetToday}
                        onChange={(e) => setEditTargetToday(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">
                        Inflation (%)
                      </label>
                      <input
                        type="number"
                        step="0.5"
                        min="0"
                        max="20"
                        value={editInflation}
                        onChange={(e) => setEditInflation(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">
                        Target Date
                      </label>
                      <input
                        type="date"
                        required
                        value={editTargetDate}
                        onChange={(e) => setEditTargetDate(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">
                        Monthly SIP Capacity (₹)
                      </label>
                      <input
                        type="number"
                        min="0"
                        step="0.01"
                        value={editMonthlyCapacity}
                        onChange={(e) => setEditMonthlyCapacity(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">
                        Already Saved (₹)
                      </label>
                      <input
                        type="number"
                        min="0"
                        step="0.01"
                        value={editCurrentSaved}
                        onChange={(e) => setEditCurrentSaved(e.target.value)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">
                        Expected Return (% p.a., optional)
                      </label>
                      <input
                        type="number"
                        min="0"
                        max="30"
                        step="0.5"
                        value={editExpectedReturn}
                        onChange={(e) => setEditExpectedReturn(e.target.value)}
                        placeholder="Auto (horizon default)"
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-medium text-slate-700">Status</label>
                      <select
                        value={editStatus}
                        onChange={(e) => setEditStatus(e.target.value as typeof editStatus)}
                        className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
                      >
                        <option value="active">Active</option>
                        <option value="paused">Paused</option>
                        <option value="achieved">Achieved</option>
                      </select>
                    </div>
                    <div className="flex items-end justify-end gap-2 sm:col-span-2">
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={submitting}
                        className="rounded-xl bg-emerald-700 px-5 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
                      >
                        {submitting ? "Saving..." : "Save Changes"}
                      </button>
                    </div>
                  </div>
                </form>
              );
            }

            return (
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
                      {goal.status !== "active" && (
                        <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium capitalize text-amber-900 ring-1 ring-amber-200">
                          {goal.status}
                        </span>
                      )}
                    </div>
                    <p className="mt-1.5 text-xs text-slate-600">{goal.horizon_guidance}</p>
                  </div>

                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => startEditGoal(goal)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      title="Edit goal"
                    >
                      <Pencil className="h-3.5 w-3.5" /> Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDelete(goal.id)}
                      className="rounded-lg p-2 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                      title="Delete goal"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>

                {/* Corpus-Based Progress Bar */}
                <div className="mt-4">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-700">
                      Goal Progress (Current Corpus / Inflation-Adjusted Target)
                    </span>
                    <span className="font-mono font-semibold text-emerald-800">
                      {goal.goal_progress_pct ?? "0.00"}%
                    </span>
                  </div>
                  <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className={`h-full rounded-full ${
                        goal.is_goal_achieved ? "bg-emerald-600" : "bg-sky-600"
                      }`}
                      style={{
                        width: `${Math.min(100, Math.max(0, Number(goal.goal_progress_pct ?? 0)))}%`,
                      }}
                    />
                  </div>
                </div>

                {goal.valuation_warning && (
                  <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                    <strong>Market Data Notice:</strong> {goal.valuation_warning}
                  </div>
                )}

                <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                  <div className="rounded-xl bg-emerald-50/70 p-3 ring-1 ring-emerald-200/70">
                    <div className="text-[11px] font-medium text-emerald-900">Current Corpus</div>
                    <div className="mt-0.5 font-mono text-sm font-semibold text-emerald-800">
                      {formatINR(goal.current_corpus_inr ?? "0.00", { masked: privacyMasked })}
                    </div>
                    <div className="text-[10px] text-emerald-700/80">
                      Invested: {formatINR(goal.total_invested_inr ?? "0.00", { masked: privacyMasked })}
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3">
                    <div className="text-[11px] text-slate-500">Monthly Contribution</div>
                    <div className="mt-0.5 font-mono text-sm font-semibold text-slate-900">
                      {formatINR(goal.monthly_contribution_inr ?? "0.00", { masked: privacyMasked })}/mo
                    </div>
                    <div className="text-[10px] text-slate-500">
                      {goal.active_sips_count
                        ? `${goal.active_sips_count} active SIP${goal.active_sips_count > 1 ? "s" : ""}`
                        : "No active SIP linked"}
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3">
                    <div className="text-[11px] text-slate-500">
                      Required SIP ({goal.assumed_return_pct ?? "—"}% p.a.)
                    </div>
                    <div className="mt-0.5 font-mono text-sm font-semibold text-slate-900">
                      {goal.is_goal_achieved
                        ? "₹0 (Achieved)"
                        : `${formatINR(goal.required_monthly_sip_inr ?? "0.00", { masked: privacyMasked })}/mo`}
                    </div>
                    <div className="text-[10px] text-slate-500">
                      Target: {formatINR(goal.inflation_adjusted_target_inr, { masked: privacyMasked })}
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3">
                    <div className="text-[11px] text-slate-500">Monthly Gap</div>
                    <div
                      className={`mt-0.5 font-mono text-sm font-semibold ${
                        goal.monthly_gap_status === "shortfall"
                          ? "text-rose-700"
                          : "text-emerald-700"
                      }`}
                    >
                      {goal.monthly_gap_status === "achieved"
                        ? "Achieved"
                        : goal.monthly_gap_status === "surplus"
                          ? `${formatINR(Math.abs(Number(goal.monthly_gap_inr ?? 0)).toFixed(2), { masked: privacyMasked })} ahead`
                          : goal.monthly_gap_status === "on_target"
                            ? "On Target"
                            : `+${formatINR(goal.monthly_gap_inr ?? "0.00", { masked: privacyMasked })}/mo`}
                    </div>
                    <div className="text-[10px] text-slate-500">Required − Actual</div>
                  </div>
                  <div className="rounded-xl bg-slate-50 p-3">
                    <div className="text-[11px] text-slate-500">Projected Corpus (Est.)</div>
                    <div className="mt-0.5 font-mono text-sm font-semibold text-slate-900">
                      {formatINR(goal.projected_corpus_inr ?? "0.00", { masked: privacyMasked })}
                    </div>
                    <div
                      className={`text-[10px] ${
                        Number(goal.projected_vs_target_delta_inr ?? 0) >= 0
                          ? "text-emerald-700"
                          : "text-rose-700"
                      }`}
                    >
                      {Number(goal.projected_vs_target_delta_inr ?? 0) >= 0
                        ? `+${formatINR(goal.projected_vs_target_delta_inr ?? "0.00", { masked: privacyMasked })} vs target`
                        : `${formatINR(goal.projected_vs_target_delta_inr ?? "0.00", { masked: privacyMasked })} vs target`}
                    </div>
                  </div>
                </div>

                <div className="mt-4 grid gap-3 md:grid-cols-3">
                  {goal.scenarios.map((sc) => (
                    <div key={sc.label} className="rounded-xl border border-slate-200 p-3.5">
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
            );
          })
        )}
      </div>
    </AppShell>
  );
}
