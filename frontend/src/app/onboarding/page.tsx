"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Plus, ShieldAlert, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  authApi,
  type LiabilityItem,
  profileApi,
  type ProfileBundle,
  type RiskQuestion,
  type UserPublic,
} from "@/lib/api-client";
import { formatINR } from "@/lib/formatters";

export default function OnboardingPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [bundle, setBundle] = useState<ProfileBundle | null>(null);
  const [liabilities, setLiabilities] = useState<LiabilityItem[]>([]);
  const [questions, setQuestions] = useState<RiskQuestion[]>([]);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [activeTab, setActiveTab] = useState<"profile" | "liabilities" | "risk">("profile");
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // New liability form
  const [liabType, setLiabType] = useState("credit_card");
  const [lender, setLender] = useState("");
  const [principal, setPrincipal] = useState("");
  const [rate, setRate] = useState("");
  const [emi, setEmi] = useState("");

  useEffect(() => {
    async function load() {
      try {
        const [me, prof, liabs, qs] = await Promise.all([
          authApi.me(),
          profileApi.get(),
          profileApi.listLiabilities(),
          profileApi.getRiskQuestionnaire(),
        ]);
        setUser(me);
        setBundle(prof);
        setLiabilities(liabs);
        setQuestions(qs);
      } catch {
        router.push("/login");
      }
    }
    void load();
  }, [router]);

  async function handleSaveProfile(e: FormEvent) {
    e.preventDefault();
    if (!bundle) return;
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await profileApi.update(bundle.profile);
      setBundle(updated);
      setFeedback("Financial profile saved and readiness metrics recalculated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save profile.");
    } finally {
      setSaving(false);
    }
  }

  async function handleAddLiability(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await profileApi.addLiability({
        liability_type: liabType,
        lender_name: lender || undefined,
        outstanding_principal_inr: principal || "0",
        interest_rate_pct: rate || "0",
        monthly_emi_inr: emi || "0",
      });
      const [prof, liabs] = await Promise.all([
        profileApi.get(),
        profileApi.listLiabilities(),
      ]);
      setBundle(prof);
      setLiabilities(liabs);
      setLender("");
      setPrincipal("");
      setRate("");
      setEmi("");
      setFeedback("Liability added and readiness updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add liability.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDeleteLiability(id: string) {
    await profileApi.deleteLiability(id);
    const [prof, liabs] = await Promise.all([
      profileApi.get(),
      profileApi.listLiabilities(),
    ]);
    setBundle(prof);
    setLiabilities(liabs);
  }

  async function handleSubmitRisk(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      const result = await profileApi.submitRiskAssessment(answers);
      const prof = await profileApi.get();
      setBundle({ ...prof, risk_assessment: result });
      setFeedback(result.explanation ?? "Risk tolerance assessment saved.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Please answer all 8 questions.");
    } finally {
      setSaving(false);
    }
  }

  if (!user || !bundle) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading your financial profile...
      </div>
    );
  }

  const { readiness } = bundle;
  const readinessStyle =
    readiness.readiness_status === "ready"
      ? "border-emerald-200 bg-emerald-50 text-emerald-900"
      : readiness.readiness_status === "needs_emergency_fund"
        ? "border-amber-200 bg-amber-50 text-amber-900"
        : "border-rose-200 bg-rose-50 text-rose-900";

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900">
            Financial Profile &amp; Readiness
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Step 1 of wealth building: understand your cash flow, emergency buffer,
            and true risk capacity before investing.
          </p>
        </div>
        <Link
          href="/goals"
          className="rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800"
        >
          Go to Goal Planner →
        </Link>
      </div>

      {/* Live Readiness Banner */}
      <div className={`mt-6 rounded-2xl border p-5 ${readinessStyle}`}>
        <div className="flex items-start gap-3">
          {readiness.readiness_status === "ready" ? (
            <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" />
          ) : readiness.readiness_status === "needs_emergency_fund" ? (
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
          ) : (
            <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0" />
          )}
          <div className="flex-1">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold uppercase tracking-wide">
                Readiness Status: {readiness.readiness_status.replaceAll("_", " ")}
              </h2>
              {bundle.risk_assessment && (
                <span className="rounded-full bg-white/80 px-3 py-0.5 text-xs font-medium text-slate-800">
                  Risk Profile: {bundle.risk_assessment.risk_category.replaceAll("_", " ")} (
                  {bundle.risk_assessment.final_risk_score}/100)
                </span>
              )}
            </div>
            <p className="mt-1 text-sm">{readiness.guidance[0]}</p>

            <div className="mt-4 grid gap-3 sm:grid-cols-4">
              <div className="rounded-xl bg-white/75 p-3">
                <div className="text-xs text-slate-500">Monthly Surplus</div>
                <div className="mt-0.5 text-base font-semibold text-slate-900">
                  {formatINR(readiness.monthly_surplus_inr, { masked: privacyMasked })}
                </div>
              </div>
              <div className="rounded-xl bg-white/75 p-3">
                <div className="text-xs text-slate-500">Savings Rate</div>
                <div className="mt-0.5 text-base font-semibold text-slate-900">
                  {readiness.savings_rate_pct ? `${readiness.savings_rate_pct}%` : "—"}
                </div>
              </div>
              <div className="rounded-xl bg-white/75 p-3">
                <div className="text-xs text-slate-500">Emergency Buffer</div>
                <div className="mt-0.5 text-base font-semibold text-slate-900">
                  {readiness.emergency_fund_months
                    ? `${readiness.emergency_fund_months} months`
                    : "—"}
                </div>
              </div>
              <div className="rounded-xl bg-white/75 p-3">
                <div className="text-xs text-slate-500">Total Monthly EMIs</div>
                <div className="mt-0.5 text-base font-semibold text-slate-900">
                  {formatINR(readiness.total_monthly_emi_inr, { masked: privacyMasked })}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="mt-6 flex gap-2 border-b border-slate-200 pb-2">
        {[
          { id: "profile", label: "1. Income & Savings" },
          { id: "liabilities", label: `2. Loans & Debt (${liabilities.length})` },
          { id: "risk", label: "3. Risk Assessment" },
        ].map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id as typeof activeTab)}
            className={`rounded-lg px-4 py-2 text-sm font-medium transition ${
              activeTab === tab.id
                ? "bg-slate-900 text-white"
                : "text-slate-600 hover:bg-slate-200/70"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {feedback && (
        <div className="mt-4 rounded-xl bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {feedback}
        </div>
      )}
      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {/* Tab 1: Profile */}
      {activeTab === "profile" && (
        <form
          onSubmit={(e) => void handleSaveProfile(e)}
          className="mt-6 grid gap-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs sm:grid-cols-2"
        >
          {[
            { key: "monthly_income_inr", label: "Monthly Take-Home Income (₹)" },
            { key: "monthly_expenses_inr", label: "Monthly Essential & Regular Expenses (₹)" },
            { key: "emergency_fund_inr", label: "Dedicated Emergency Fund (₹)" },
            { key: "current_savings_inr", label: "Other Liquid Savings (₹)" },
            { key: "expected_income_growth_pct", label: "Expected Annual Income Growth (%)" },
            { key: "tax_slab_pct", label: "Income Tax Slab (%)" },
          ].map(({ key, label }) => (
            <div key={key}>
              <label className="block text-xs font-medium text-slate-700">{label}</label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={String(bundle.profile[key as keyof ProfileBundle["profile"]] ?? "")}
                onChange={(e) =>
                  setBundle({
                    ...bundle,
                    profile: { ...bundle.profile, [key]: e.target.value },
                  })
                }
                className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm outline-none focus:border-emerald-600"
              />
            </div>
          ))}

          <div>
            <label className="block text-xs font-medium text-slate-700">Dependants</label>
            <input
              type="number"
              min="0"
              max="20"
              value={bundle.profile.dependants_count}
              onChange={(e) =>
                setBundle({
                  ...bundle,
                  profile: {
                    ...bundle.profile,
                    dependants_count: Number(e.target.value) || 0,
                  },
                })
              }
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm outline-none focus:border-emerald-600"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700">
              Investing Experience
            </label>
            <select
              value={bundle.profile.investment_experience}
              onChange={(e) =>
                setBundle({
                  ...bundle,
                  profile: {
                    ...bundle.profile,
                    investment_experience: e.target
                      .value as ProfileBundle["profile"]["investment_experience"],
                  },
                })
              }
              className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm outline-none focus:border-emerald-600"
            >
              <option value="beginner">Beginner (just starting out)</option>
              <option value="intermediate">Intermediate (1–3 years)</option>
              <option value="advanced">Advanced (3+ years)</option>
            </select>
          </div>

          <div className="sm:col-span-2">
            <button
              type="submit"
              disabled={saving}
              className="rounded-xl bg-emerald-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save Financial Profile"}
            </button>
          </div>
        </form>
      )}

      {/* Tab 2: Liabilities */}
      {activeTab === "liabilities" && (
        <div className="mt-6 grid gap-6 lg:grid-cols-2">
          <form
            onSubmit={(e) => void handleAddLiability(e)}
            className="space-y-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
          >
            <h3 className="text-base font-semibold text-slate-900">Add a Loan or Debt</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-slate-700">Type</label>
                <select
                  value={liabType}
                  onChange={(e) => setLiabType(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                >
                  <option value="credit_card">Credit Card Balance</option>
                  <option value="personal_loan">Personal Loan</option>
                  <option value="education_loan">Education Loan</option>
                  <option value="vehicle_loan">Vehicle Loan</option>
                  <option value="home_loan">Home Loan</option>
                  <option value="other">Other</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">Lender (optional)</label>
                <input
                  type="text"
                  value={lender}
                  onChange={(e) => setLender(e.target.value)}
                  placeholder="HDFC / SBI"
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">
                  Outstanding Principal (₹)
                </label>
                <input
                  type="number"
                  required
                  min="0"
                  value={principal}
                  onChange={(e) => setPrincipal(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-700">
                  Interest Rate (% p.a.)
                </label>
                <input
                  type="number"
                  required
                  step="0.1"
                  min="0"
                  max="60"
                  value={rate}
                  onChange={(e) => setRate(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div className="sm:col-span-2">
                <label className="block text-xs font-medium text-slate-700">Monthly EMI (₹)</label>
                <input
                  type="number"
                  required
                  min="0"
                  value={emi}
                  onChange={(e) => setEmi(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800"
            >
              <Plus className="h-4 w-4" /> Add Liability
            </button>
          </form>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h3 className="text-base font-semibold text-slate-900">Your Liabilities</h3>
            {liabilities.length === 0 ? (
              <p className="mt-3 text-sm text-slate-500">
                No loans recorded — great! Debt-free cash flow gives you maximum flexibility.
              </p>
            ) : (
              <div className="mt-4 space-y-3">
                {liabilities.map((item) => (
                  <div
                    key={item.id}
                    className="flex items-center justify-between rounded-xl border border-slate-200 p-3.5"
                  >
                    <div>
                      <div className="text-sm font-medium text-slate-900">
                        {item.liability_type.replaceAll("_", " ")}
                        {item.lender_name ? ` · ${item.lender_name}` : ""}
                      </div>
                      <div className="mt-0.5 text-xs text-slate-600">
                        Principal:{" "}
                        {formatINR(item.outstanding_principal_inr, { masked: privacyMasked })} ·
                        Rate: {item.interest_rate_pct}% · EMI:{" "}
                        {formatINR(item.monthly_emi_inr, { masked: privacyMasked })}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleDeleteLiability(item.id)}
                      className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 3: Risk Assessment */}
      {activeTab === "risk" && (
        <form
          onSubmit={(e) => void handleSubmitRisk(e)}
          className="mt-6 space-y-5 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
        >
          <p className="text-sm text-slate-600">
            We measure both your <strong>Financial Capacity</strong> (ability to absorb losses)
            and <strong>Risk Attitude</strong> (comfort with volatility), and use the safer of
            the two to protect your plan.
          </p>

          {questions.map((q, idx) => (
            <div key={q.id} className="rounded-xl border border-slate-200 p-4">
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-medium text-slate-900">
                  {idx + 1}. {q.prompt}
                </p>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium capitalize text-slate-600">
                  {q.dimension}
                </span>
              </div>
              <div className="mt-3 grid gap-2 sm:grid-cols-2">
                {q.options.map((opt) => {
                  const selected = answers[q.id] === opt.value;
                  return (
                    <button
                      key={opt.value}
                      type="button"
                      onClick={() => setAnswers((prev) => ({ ...prev, [q.id]: opt.value }))}
                      className={`rounded-xl border px-3.5 py-2.5 text-left text-xs transition ${
                        selected
                          ? "border-emerald-600 bg-emerald-50 font-medium text-emerald-900"
                          : "border-slate-200 text-slate-700 hover:bg-slate-50"
                      }`}
                    >
                      {opt.label}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}

          <button
            type="submit"
            disabled={saving || Object.keys(answers).length < questions.length}
            className="rounded-xl bg-emerald-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
          >
            {saving ? "Calculating..." : "Calculate My Risk Profile"}
          </button>
        </form>
      )}
    </AppShell>
  );
}
