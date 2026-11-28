"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Briefcase, Check, Pencil, Plus, Trash2, X } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { FreshnessBadge } from "@/components/FreshnessBadge";
import {
  ApiError,
  authApi,
  type FinancialGoalItem,
  goalsApi,
  portfolioApi,
  type PortfolioHoldingItem,
  type PortfolioSummaryBundle,
  type PortfolioTransactionItem,
  type SipPlanItem,
  type UserPublic,
  type WatchlistEntry,
} from "@/lib/api-client";
import { formatINR } from "@/lib/formatters";

export default function PortfolioPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [portfolioId, setPortfolioId] = useState<string | null>(null);
  const [summary, setSummary] = useState<PortfolioSummaryBundle | null>(null);
  const [txns, setTxns] = useState<PortfolioTransactionItem[]>([]);
  const [sips, setSips] = useState<SipPlanItem[]>([]);
  const [watchlist, setWatchlist] = useState<WatchlistEntry[]>([]);
  const [goals, setGoals] = useState<FinancialGoalItem[]>([]);
  const [tab, setTab] = useState<"holdings" | "transactions" | "sips" | "watchlist">("holdings");

  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Manual Transaction Form (Amount-First, optional Units & NAV, optional Current Value, optional Goal)
  const [schemeCode, setSchemeCode] = useState("122639");
  const [selectedGoalId, setSelectedGoalId] = useState("");
  const [txnType, setTxnType] = useState<"buy" | "sip" | "sell">("sip");
  const [txnDate, setTxnDate] = useState("2026-01-05");
  const [grossAmount, setGrossAmount] = useState("");
  const [manualCurrentVal, setManualCurrentVal] = useState("");
  const [trackUnits, setTrackUnits] = useState(false);
  const [units, setUnits] = useState("");
  const [price, setPrice] = useState("");
  const [notes, setNotes] = useState("");

  // Inline Holding Current Value Editor
  const [editingHoldingId, setEditingHoldingId] = useState<string | null>(null);
  const [editHoldingVal, setEditHoldingVal] = useState("");

  // Inline Transaction Ledger Editor
  const [editingTxnId, setEditingTxnId] = useState<string | null>(null);
  const [editTxnGoalId, setEditTxnGoalId] = useState("");
  const [editTxnType, setEditTxnType] = useState<"buy" | "sip" | "sell">("sip");
  const [editTxnDate, setEditTxnDate] = useState("");
  const [editTxnAmount, setEditTxnAmount] = useState("");
  const [editTxnTrackUnits, setEditTxnTrackUnits] = useState(false);
  const [editTxnUnits, setEditTxnUnits] = useState("");
  const [editTxnPrice, setEditTxnPrice] = useState("");
  const [editTxnNotes, setEditTxnNotes] = useState("");

  // SIP Form
  const [sipScheme, setSipScheme] = useState("122639");
  const [sipGoalId, setSipGoalId] = useState("");
  const [sipAmount, setSipAmount] = useState("5000");
  const [sipFreq, setSipFreq] = useState<"monthly" | "weekly" | "quarterly">("monthly");
  const [sipDay, setSipDay] = useState("5");
  const [sipStart, setSipStart] = useState("2026-01-05");
  const [sipEnd, setSipEnd] = useState("");

  // Inline SIP Editor
  const [editingSipId, setEditingSipId] = useState<string | null>(null);
  const [editSipAmount, setEditSipAmount] = useState("");
  const [editSipFreq, setEditSipFreq] = useState<"monthly" | "weekly" | "quarterly">("monthly");
  const [editSipGoalId, setEditSipGoalId] = useState("");
  const [editSipEnd, setEditSipEnd] = useState("");

  // Watchlist Form
  const [watchScheme, setWatchScheme] = useState("");
  const [watchNotes, setWatchNotes] = useState("");

  const refreshPortfolio = useCallback(async (pid: string) => {
    const [sum, txList, sipList, wl] = await Promise.all([
      portfolioApi.getSummary(pid),
      portfolioApi.listTransactions(pid),
      portfolioApi.listSips(pid),
      portfolioApi.listWatchlist(),
    ]);
    setSummary(sum);
    setTxns(txList);
    setSips(sipList);
    setWatchlist(wl);
  }, []);

  useEffect(() => {
    async function init() {
      try {
        const [me, list, goalList] = await Promise.all([
          authApi.me(),
          portfolioApi.list(),
          goalsApi.list(),
        ]);
        setUser(me);
        setGoals(goalList);
        const pid = list[0].id;
        setPortfolioId(pid);
        await refreshPortfolio(pid);
      } catch {
        router.push("/login");
      }
    }
    void init();
  }, [router, refreshPortfolio]);

  async function handleAddTxn(e: FormEvent) {
    e.preventDefault();
    if (!portfolioId) return;
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      const payload: Parameters<typeof portfolioApi.addTransaction>[1] = {
        scheme_code: schemeCode.trim(),
        goal_id: selectedGoalId || null,
        txn_type: txnType,
        txn_date: txnDate,
        notes: notes.trim() || undefined,
      };
      if (trackUnits) {
        payload.units = units;
        payload.price_per_unit = price;
        if (grossAmount.trim()) payload.gross_amount_inr = grossAmount.trim();
      } else {
        payload.gross_amount_inr = grossAmount.trim();
      }
      if (manualCurrentVal.trim()) {
        payload.manual_current_value_inr = manualCurrentVal.trim();
      }
      await portfolioApi.addTransaction(portfolioId, payload);
      await refreshPortfolio(portfolioId);
      setGrossAmount("");
      setManualCurrentVal("");
      setUnits("");
      setPrice("");
      setNotes("");
      setFeedback("Transaction recorded, portfolio totals recomputed, and linked goal updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not record transaction.");
    } finally {
      setSaving(false);
    }
  }

  function startEditHolding(h: PortfolioHoldingItem) {
    setEditingHoldingId(h.holding_id);
    setEditHoldingVal(h.manual_current_value_inr ?? h.current_value_inr ?? h.invested_amount_inr);
    setError(null);
  }

  async function saveHoldingValuation(
    holdingId: string,
    mode: "manual" | "nav",
    manualVal?: string,
  ) {
    if (!portfolioId) return;
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      await portfolioApi.updateHoldingValuation(portfolioId, holdingId, {
        valuation_mode: mode,
        manual_current_value_inr: mode === "manual" ? manualVal : undefined,
      });
      setEditingHoldingId(null);
      await refreshPortfolio(portfolioId);
      setFeedback(
        mode === "manual"
          ? "Manual current value updated and P/L + XIRR recalculated."
          : "Switched holding back to automatic AMFI NAV valuation.",
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update valuation.");
    } finally {
      setSaving(false);
    }
  }

  function startEditTxn(t: PortfolioTransactionItem) {
    setEditingTxnId(t.id);
    setEditTxnGoalId(t.goal_id ?? "");
    setEditTxnType(
      t.txn_type === "buy" || t.txn_type === "sell" || t.txn_type === "sip" ? t.txn_type : "buy",
    );
    setEditTxnDate(t.txn_date);
    setEditTxnAmount(t.gross_amount_inr);
    const hasUnits = Boolean(t.units && t.price_per_unit);
    setEditTxnTrackUnits(hasUnits);
    setEditTxnUnits(t.units ?? "");
    setEditTxnPrice(t.price_per_unit ?? "");
    setEditTxnNotes(t.notes ?? "");
    setError(null);
  }

  async function handleSaveEditTxn(txnId: string) {
    if (!portfolioId) return;
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      const payload: Parameters<typeof portfolioApi.updateTransaction>[2] = {
        txn_type: editTxnType,
        txn_date: editTxnDate,
        notes: editTxnNotes,
      };
      if (editTxnGoalId) {
        payload.goal_id = editTxnGoalId;
        payload.clear_goal = false;
      } else {
        payload.clear_goal = true;
      }
      if (editTxnTrackUnits && editTxnUnits.trim() && editTxnPrice.trim()) {
        payload.units = editTxnUnits.trim();
        payload.price_per_unit = editTxnPrice.trim();
        payload.clear_units = false;
      } else {
        payload.clear_units = true;
        payload.gross_amount_inr = editTxnAmount.trim();
      }
      await portfolioApi.updateTransaction(portfolioId, txnId, payload);
      setEditingTxnId(null);
      await refreshPortfolio(portfolioId);
      setFeedback("Transaction updated and holdings, XIRR, and linked goal totals recalculated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update transaction.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDeleteTxn(id: string) {
    if (!portfolioId) return;
    setError(null);
    try {
      await portfolioApi.deleteTransaction(portfolioId, id);
      await refreshPortfolio(portfolioId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not delete transaction.");
    }
  }

  async function handleCreateSip(e: FormEvent) {
    e.preventDefault();
    if (!portfolioId) return;
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      await portfolioApi.createSip(portfolioId, {
        scheme_code: sipScheme.trim(),
        goal_id: sipGoalId || null,
        amount_inr: sipAmount,
        day_of_month: Number(sipDay) || 5,
        frequency: sipFreq,
        start_date: sipStart,
        end_date: sipEnd || null,
      });
      await refreshPortfolio(portfolioId);
      setSipEnd("");
      setFeedback("Recurring SIP saved and goal Monthly Contribution updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save SIP plan.");
    } finally {
      setSaving(false);
    }
  }

  function startEditSip(sip: SipPlanItem) {
    setEditingSipId(sip.id);
    setEditSipAmount(sip.amount_inr);
    setEditSipFreq(
      sip.frequency === "weekly" || sip.frequency === "quarterly" ? sip.frequency : "monthly",
    );
    setEditSipGoalId(sip.goal_id ?? "");
    setEditSipEnd(sip.end_date ?? "");
    setError(null);
  }

  async function handleSaveEditSip(sipId: string) {
    if (!portfolioId) return;
    setSaving(true);
    setError(null);
    setFeedback(null);
    try {
      await portfolioApi.updateSip(portfolioId, sipId, {
        amount_inr: editSipAmount,
        frequency: editSipFreq,
        goal_id: editSipGoalId || undefined,
        clear_goal: !editSipGoalId,
        end_date: editSipEnd || undefined,
        clear_end_date: !editSipEnd,
      });
      setEditingSipId(null);
      await refreshPortfolio(portfolioId);
      setFeedback("Recurring SIP updated and goal Monthly Contribution recalculated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not update SIP plan.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSipStatus(id: string, status: "active" | "paused" | "cancelled") {
    if (!portfolioId) return;
    await portfolioApi.updateSipStatus(portfolioId, id, status);
    await refreshPortfolio(portfolioId);
  }

  async function handleAddWatchlist(e: FormEvent) {
    e.preventDefault();
    if (!portfolioId || !watchScheme.trim()) return;
    setError(null);
    try {
      await portfolioApi.addWatchlist({
        scheme_code: watchScheme.trim(),
        thesis_notes: watchNotes.trim() || undefined,
      });
      setWatchScheme("");
      setWatchNotes("");
      await refreshPortfolio(portfolioId);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add to watchlist.");
    }
  }

  async function handleDeleteWatchlist(id: string) {
    if (!portfolioId) return;
    await portfolioApi.deleteWatchlist(id);
    await refreshPortfolio(portfolioId);
  }

  if (!user || !summary) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading your portfolio ledger...
      </div>
    );
  }

  const s = summary.summary;

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-0.5 text-xs font-medium text-emerald-800 ring-1 ring-emerald-200">
            Actual Holdings Ledger · Isolated from Hypothetical Plans &amp; Watchlists
          </span>
          <h1 className="mt-2 text-2xl font-semibold text-slate-900">
            {summary.portfolio.name}
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Track by Invested Amount (₹) + Current Value (₹), or optionally by Units &amp; official
            AMFI daily NAV.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setTab("transactions")}
          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800"
        >
          <Plus className="h-4 w-4" /> Record Manual Transaction
        </button>
      </div>

      {/* KPI Strip */}
      <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="text-xs text-slate-500">Total Invested</div>
          <div className="mt-1 text-xl font-semibold text-slate-900">
            {formatINR(s.total_invested_inr, { masked: privacyMasked })}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="text-xs text-slate-500">Current Value</div>
          <div className="mt-1 text-xl font-semibold text-slate-900">
            {formatINR(s.current_value_inr, { masked: privacyMasked })}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="text-xs text-slate-500">Unrealized P/L</div>
          <div
            className={`mt-1 text-xl font-semibold ${
              Number(s.unrealized_gain_inr) >= 0 ? "text-emerald-700" : "text-rose-700"
            }`}
          >
            {formatINR(s.unrealized_gain_inr, { masked: privacyMasked })}
          </div>
          <div className="text-[11px] text-slate-500">
            {s.absolute_return_pct ? `${s.absolute_return_pct}% abs` : "—"}
          </div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="text-xs text-slate-500">Portfolio XIRR</div>
          <div className="mt-1 text-xl font-semibold text-slate-900">
            {s.xirr_pct ? `${s.xirr_pct}%` : "N/A"}
          </div>
          <div className="text-[11px] text-slate-500">Shown for holdings ≥ 30d</div>
        </div>
        <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
          <div className="text-xs text-slate-500">Active Monthly SIPs</div>
          <div className="mt-1 text-xl font-semibold text-slate-900">
            {formatINR(s.active_monthly_sip_inr, { masked: privacyMasked })}
          </div>
          <div className="text-[11px] text-slate-500">
            Realized gain: {formatINR(s.realized_gain_inr, { masked: privacyMasked })}
          </div>
        </div>
      </div>

      {/* Tabs */}
      <div className="mt-6 flex flex-wrap gap-2 border-b border-slate-200 pb-2">
        {[
          { id: "holdings", label: `Holdings (${summary.holdings.length})` },
          { id: "transactions", label: `Transactions (${txns.length})` },
          { id: "sips", label: `SIP Plans (${sips.length})` },
          { id: "watchlist", label: `Watchlist (${watchlist.length})` },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id as typeof tab)}
            className={`rounded-lg px-4 py-2 text-sm font-medium ${
              tab === t.id ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-200/70"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {feedback && (
        <div className="mt-4 rounded-xl bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {feedback}
        </div>
      )}
      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">{error}</div>
      )}

      {/* Tab 1: Holdings */}
      {tab === "holdings" && (
        <div className="mt-5 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          {summary.holdings.length === 0 ? (
            <div className="p-10 text-center">
              <Briefcase className="mx-auto h-8 w-8 text-slate-400" />
              <h2 className="mt-3 text-base font-semibold text-slate-900">
                No actual holdings recorded yet
              </h2>
              <p className="mt-1 text-sm text-slate-600">
                Record your mutual fund investment under <strong>Transactions</strong> by entering
                the amount invested (₹) and current value (₹) — no units required.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-4 py-3">Scheme</th>
                    <th className="px-4 py-3 text-right">Units / Mode</th>
                    <th className="px-4 py-3 text-right">Invested</th>
                    <th className="px-4 py-3 text-right">Current Value</th>
                    <th className="px-4 py-3 text-right">Gain / XIRR</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {summary.holdings.map((h) => {
                    const isEditing = editingHoldingId === h.holding_id;
                    return (
                      <tr key={h.holding_id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3">
                          <Link
                            href={`/mutual-funds/${h.scheme_code}`}
                            className="font-semibold text-slate-900 hover:text-emerald-700 hover:underline"
                          >
                            {h.scheme_name}
                          </Link>
                          <div className="mt-1 flex flex-wrap items-center gap-2">
                            <span className="text-slate-500">{h.scheme_code}</span>
                            <span
                              className={`rounded-full px-2 py-0.5 text-[10px] font-medium ${
                                h.valuation_mode === "manual"
                                  ? "bg-amber-50 text-amber-900 ring-1 ring-amber-200"
                                  : "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200"
                              }`}
                            >
                              {h.valuation_mode === "manual" ? "Manual Value" : "Auto AMFI NAV"}
                            </span>
                            {h.valuation_mode === "nav" && (
                              <FreshnessBadge
                                freshness={h.freshness}
                                asOfDate={h.latest_nav_date}
                              />
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-right font-mono">
                          {h.total_units ? (
                            <>
                              <div>{h.total_units}</div>
                              <div className="text-[11px] text-slate-500">
                                Avg ₹{h.avg_cost_price} · NAV {h.latest_nav ? `₹${h.latest_nav}` : "—"}
                              </div>
                            </>
                          ) : (
                            <span className="font-sans text-slate-500">Amount-only (₹)</span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right font-mono">
                          {formatINR(h.invested_amount_inr, { masked: privacyMasked })}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {isEditing ? (
                            <div className="flex flex-col items-end gap-1.5">
                              <div className="flex items-center gap-1">
                                <input
                                  type="number"
                                  step="0.01"
                                  min="0"
                                  value={editHoldingVal}
                                  onChange={(e) => setEditHoldingVal(e.target.value)}
                                  className="w-28 rounded-lg border border-slate-300 px-2 py-1 text-right font-mono text-xs"
                                  placeholder="Current ₹"
                                />
                                <button
                                  type="button"
                                  disabled={saving || !editHoldingVal.trim()}
                                  onClick={() =>
                                    void saveHoldingValuation(
                                      h.holding_id,
                                      "manual",
                                      editHoldingVal.trim(),
                                    )
                                  }
                                  className="rounded-lg bg-emerald-700 p-1 text-white hover:bg-emerald-800 disabled:opacity-50"
                                  title="Save manual current value"
                                >
                                  <Check className="h-3.5 w-3.5" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setEditingHoldingId(null)}
                                  className="rounded-lg bg-slate-100 p-1 text-slate-600 hover:bg-slate-200"
                                  title="Cancel"
                                >
                                  <X className="h-3.5 w-3.5" />
                                </button>
                              </div>
                              {h.total_units && (
                                <button
                                  type="button"
                                  disabled={saving}
                                  onClick={() => void saveHoldingValuation(h.holding_id, "nav")}
                                  className="text-[11px] font-medium text-emerald-700 hover:underline"
                                >
                                  Switch back to Auto AMFI NAV
                                </button>
                              )}
                            </div>
                          ) : (
                            <div className="flex flex-col items-end">
                              <span className="font-mono font-semibold text-slate-900">
                                {h.current_value_inr
                                  ? formatINR(h.current_value_inr, { masked: privacyMasked })
                                  : "Not set"}
                              </span>
                              <button
                                type="button"
                                onClick={() => startEditHolding(h)}
                                className="mt-0.5 inline-flex items-center gap-1 text-[11px] font-medium text-emerald-700 hover:underline"
                              >
                                <Pencil className="h-3 w-3" /> Update Value
                              </button>
                            </div>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right font-mono">
                          <div
                            className={
                              Number(h.unrealized_gain_inr ?? 0) >= 0
                                ? "font-semibold text-emerald-700"
                                : "font-semibold text-rose-700"
                            }
                          >
                            {h.unrealized_gain_inr !== null
                              ? formatINR(h.unrealized_gain_inr, { masked: privacyMasked })
                              : "—"}
                          </div>
                          <div className="text-[11px] text-slate-500">
                            {h.absolute_return_pct ? `${h.absolute_return_pct}% · ` : ""}
                            XIRR: {h.xirr_pct ? `${h.xirr_pct}%` : "<30d"}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Tab 2: Transactions */}
      {tab === "transactions" && (
        <div className="mt-5 grid gap-6 lg:grid-cols-3">
          <form
            onSubmit={(e) => void handleAddTxn(e)}
            className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
          >
            <h2 className="text-sm font-semibold text-slate-900">Record Manual Transaction</h2>
            <p className="text-xs text-slate-500">
              Just enter how much you invested (₹) and your current value (₹). No units required!
            </p>
            <div>
              <label className="block text-xs text-slate-600">AMFI Scheme Code</label>
              <input
                type="text"
                required
                value={schemeCode}
                onChange={(e) => setSchemeCode(e.target.value)}
                placeholder="e.g., 122639"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Which financial goal is this investment for?
              </label>
              <select
                value={selectedGoalId}
                onChange={(e) => setSelectedGoalId(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Not linked to any specific goal</option>
                {goals.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name} ({g.horizon_bucket}-term)
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs text-slate-600">Type</label>
                <select
                  value={txnType}
                  onChange={(e) => setTxnType(e.target.value as typeof txnType)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-2.5 py-2 text-sm"
                >
                  <option value="sip">SIP</option>
                  <option value="buy">Lump Sum Buy</option>
                  <option value="sell">Redeem / Sell</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-slate-600">Date</label>
                <input
                  type="date"
                  required
                  value={txnDate}
                  onChange={(e) => setTxnDate(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-2.5 py-2 text-sm"
                />
              </div>
            </div>

            {!trackUnits ? (
              <div>
                <label className="block text-xs text-slate-600">
                  Amount {txnType === "sell" ? "Redeemed" : "Invested"} (₹)
                </label>
                <input
                  type="number"
                  step="0.01"
                  required
                  min="1"
                  value={grossAmount}
                  onChange={(e) => setGrossAmount(e.target.value)}
                  placeholder="e.g., 10000"
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            ) : (
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-xs text-slate-600">Units</label>
                  <input
                    type="number"
                    step="0.0001"
                    required
                    min="0.0001"
                    value={units}
                    onChange={(e) => setUnits(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <div>
                  <label className="block text-xs text-slate-600">Purchase/Sell NAV (₹)</label>
                  <input
                    type="number"
                    step="0.0001"
                    required
                    min="0.0001"
                    value={price}
                    onChange={(e) => setPrice(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="block text-xs text-slate-600">
                Current Value of Holding (₹){" "}
                <span className="text-slate-400">(optional — overrides NAV)</span>
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={manualCurrentVal}
                onChange={(e) => setManualCurrentVal(e.target.value)}
                placeholder="e.g., 10650"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>

            <label className="flex items-center gap-2 pt-1 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={trackUnits}
                onChange={(e) => setTrackUnits(e.target.checked)}
                className="rounded border-slate-300"
              />
              Optional: Track by Units &amp; Purchase NAV instead
            </label>

            <div>
              <label className="block text-xs text-slate-600">Notes (optional)</label>
              <input
                type="text"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <button
              type="submit"
              disabled={saving}
              className="w-full rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save Transaction"}
            </button>
          </form>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-2">
            <h2 className="text-sm font-semibold text-slate-900">Transaction Ledger</h2>
            {txns.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">No transactions recorded yet.</p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {txns.map((t) => {
                  const isEditing = editingTxnId === t.id;
                  if (isEditing) {
                    return (
                      <div
                        key={t.id}
                        className="space-y-3 rounded-xl border border-emerald-300 bg-emerald-50/40 p-3.5 text-xs"
                      >
                        <div className="font-semibold text-slate-900">
                          Editing: {t.scheme_name} ({t.scheme_code})
                        </div>
                        <div>
                          <label className="block text-[11px] font-medium text-slate-700">
                            Which financial goal is this investment for?
                          </label>
                          <select
                            value={editTxnGoalId}
                            onChange={(e) => setEditTxnGoalId(e.target.value)}
                            className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                          >
                            <option value="">Not linked to any specific goal</option>
                            {goals.map((g) => (
                              <option key={g.id} value={g.id}>
                                {g.name} ({g.horizon_bucket}-term)
                              </option>
                            ))}
                          </select>
                        </div>
                        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                          <div>
                            <label className="block text-[11px] text-slate-600">Type</label>
                            <select
                              value={editTxnType}
                              onChange={(e) =>
                                setEditTxnType(e.target.value as typeof editTxnType)
                              }
                              className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                            >
                              <option value="sip">SIP</option>
                              <option value="buy">Lump Sum Buy</option>
                              <option value="sell">Redeem / Sell</option>
                            </select>
                          </div>
                          <div>
                            <label className="block text-[11px] text-slate-600">Date</label>
                            <input
                              type="date"
                              value={editTxnDate}
                              onChange={(e) => setEditTxnDate(e.target.value)}
                              className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                            />
                          </div>
                          {!editTxnTrackUnits && (
                            <div>
                              <label className="block text-[11px] text-slate-600">
                                Amount (₹)
                              </label>
                              <input
                                type="number"
                                step="0.01"
                                min="1"
                                value={editTxnAmount}
                                onChange={(e) => setEditTxnAmount(e.target.value)}
                                className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                              />
                            </div>
                          )}
                        </div>
                        {editTxnTrackUnits && (
                          <div className="grid grid-cols-2 gap-2">
                            <div>
                              <label className="block text-[11px] text-slate-600">Units</label>
                              <input
                                type="number"
                                step="0.0001"
                                min="0.0001"
                                value={editTxnUnits}
                                onChange={(e) => setEditTxnUnits(e.target.value)}
                                className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                              />
                            </div>
                            <div>
                              <label className="block text-[11px] text-slate-600">NAV (₹)</label>
                              <input
                                type="number"
                                step="0.0001"
                                min="0.0001"
                                value={editTxnPrice}
                                onChange={(e) => setEditTxnPrice(e.target.value)}
                                className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                              />
                            </div>
                          </div>
                        )}
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <label className="flex items-center gap-1.5 text-[11px] text-slate-600">
                            <input
                              type="checkbox"
                              checked={editTxnTrackUnits}
                              onChange={(e) => setEditTxnTrackUnits(e.target.checked)}
                            />
                            Track with Units &amp; NAV
                          </label>
                          <input
                            type="text"
                            value={editTxnNotes}
                            onChange={(e) => setEditTxnNotes(e.target.value)}
                            placeholder="Notes"
                            className="flex-1 rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs"
                          />
                        </div>
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => setEditingTxnId(null)}
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1 font-medium text-slate-700 hover:bg-slate-50"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            disabled={saving}
                            onClick={() => void handleSaveEditTxn(t.id)}
                            className="rounded-lg bg-emerald-700 px-3 py-1 font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
                          >
                            {saving ? "Saving..." : "Save Changes"}
                          </button>
                        </div>
                      </div>
                    );
                  }

                  return (
                    <div
                      key={t.id}
                      className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-xs"
                    >
                      <div>
                        <div className="flex flex-wrap items-center gap-1.5 font-semibold text-slate-900">
                          <span className="uppercase text-emerald-700">{t.txn_type}</span> ·{" "}
                          <span>{t.scheme_name}</span>
                          {t.goal_name && (
                            <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-medium text-sky-800 ring-1 ring-sky-200">
                              Goal: {t.goal_name}
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 text-slate-600">
                          {t.txn_date} ·{" "}
                          {t.units && t.price_per_unit
                            ? `${t.units} units @ ₹${t.price_per_unit} = `
                            : "Amount-only · "}
                          <strong>
                            {formatINR(t.gross_amount_inr, { masked: privacyMasked })}
                          </strong>
                          {t.notes ? <span className="text-slate-400"> · {t.notes}</span> : null}
                        </div>
                      </div>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => startEditTxn(t)}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                          title="Edit transaction"
                        >
                          <Pencil className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleDeleteTxn(t.id)}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                          title="Delete transaction"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 3: SIP Plans */}
      {tab === "sips" && (
        <div className="mt-5 grid gap-6 lg:grid-cols-3">
          <form
            onSubmit={(e) => void handleCreateSip(e)}
            className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
          >
            <h2 className="text-sm font-semibold text-slate-900">Track Recurring SIP</h2>
            <p className="text-xs text-slate-500">
              Active SIPs linked to a goal drive your goal&apos;s ongoing Monthly Contribution and
              corpus projection.
            </p>
            <div>
              <label className="block text-xs text-slate-600">AMFI Scheme Code</label>
              <input
                type="text"
                required
                value={sipScheme}
                onChange={(e) => setSipScheme(e.target.value)}
                placeholder="e.g., 122639"
                className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Which financial goal is this SIP for?
              </label>
              <select
                value={sipGoalId}
                onChange={(e) => setSipGoalId(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Not linked to any specific goal</option>
                {goals.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name} ({g.horizon_bucket}-term)
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs text-slate-600">SIP Amount (₹)</label>
                <input
                  type="number"
                  required
                  min="100"
                  step="0.01"
                  value={sipAmount}
                  onChange={(e) => setSipAmount(e.target.value)}
                  placeholder="Amount (₹)"
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600">Frequency</label>
                <select
                  value={sipFreq}
                  onChange={(e) => setSipFreq(e.target.value as typeof sipFreq)}
                  className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-2.5 py-2 text-sm"
                >
                  <option value="monthly">Monthly</option>
                  <option value="weekly">Weekly</option>
                  <option value="quarterly">Quarterly</option>
                </select>
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs text-slate-600">SIP Day (1–28)</label>
                <input
                  type="number"
                  min="1"
                  max="28"
                  value={sipDay}
                  onChange={(e) => setSipDay(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600">Start Date</label>
                <input
                  type="date"
                  required
                  value={sipStart}
                  onChange={(e) => setSipStart(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-2.5 py-2 text-sm"
                />
              </div>
            </div>
            <div>
              <label className="block text-xs text-slate-600">End Date (optional)</label>
              <input
                type="date"
                value={sipEnd}
                onChange={(e) => setSipEnd(e.target.value)}
                className="mt-1 w-full rounded-xl border border-slate-300 px-2.5 py-2 text-sm"
              />
            </div>
            <button
              type="submit"
              disabled={saving}
              className="w-full rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
            >
              Add Recurring SIP
            </button>
          </form>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-2">
            <h2 className="text-sm font-semibold text-slate-900">Your Recurring SIP Schedules</h2>
            {sips.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">
                No recurring SIP schedules tracked yet. Add an active SIP on the left to power your
                goal&apos;s ongoing Monthly Contribution.
              </p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {sips.map((sip) => {
                  if (editingSipId === sip.id) {
                    return (
                      <div
                        key={sip.id}
                        className="space-y-2.5 rounded-xl border border-emerald-300 bg-emerald-50/40 p-3.5 text-xs"
                      >
                        <div className="font-semibold text-slate-900">
                          Editing SIP: {sip.scheme_name}
                        </div>
                        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                          <div>
                            <label className="block text-[11px] text-slate-600">Amount (₹)</label>
                            <input
                              type="number"
                              min="100"
                              step="0.01"
                              value={editSipAmount}
                              onChange={(e) => setEditSipAmount(e.target.value)}
                              className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                            />
                          </div>
                          <div>
                            <label className="block text-[11px] text-slate-600">Frequency</label>
                            <select
                              value={editSipFreq}
                              onChange={(e) => setEditSipFreq(e.target.value as typeof editSipFreq)}
                              className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                            >
                              <option value="monthly">Monthly</option>
                              <option value="weekly">Weekly</option>
                              <option value="quarterly">Quarterly</option>
                            </select>
                          </div>
                          <div>
                            <label className="block text-[11px] text-slate-600">Goal</label>
                            <select
                              value={editSipGoalId}
                              onChange={(e) => setEditSipGoalId(e.target.value)}
                              className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                            >
                              <option value="">No specific goal</option>
                              {goals.map((g) => (
                                <option key={g.id} value={g.id}>
                                  {g.name}
                                </option>
                              ))}
                            </select>
                          </div>
                          <div>
                            <label className="block text-[11px] text-slate-600">End Date</label>
                            <input
                              type="date"
                              value={editSipEnd}
                              onChange={(e) => setEditSipEnd(e.target.value)}
                              className="mt-0.5 w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                            />
                          </div>
                        </div>
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => setEditingSipId(null)}
                            className="rounded-lg border border-slate-300 bg-white px-3 py-1 font-medium text-slate-700"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            disabled={saving}
                            onClick={() => void handleSaveEditSip(sip.id)}
                            className="rounded-lg bg-emerald-700 px-3 py-1 font-medium text-white hover:bg-emerald-800"
                          >
                            Save SIP
                          </button>
                        </div>
                      </div>
                    );
                  }
                  return (
                    <div
                      key={sip.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 p-3 text-xs"
                    >
                      <div>
                        <div className="flex flex-wrap items-center gap-1.5 font-semibold text-slate-900">
                          <span>{sip.scheme_name}</span>
                          {sip.goal_name && (
                            <span className="rounded-full bg-sky-50 px-2 py-0.5 text-[10px] font-medium text-sky-800 ring-1 ring-sky-200">
                              Goal: {sip.goal_name}
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 text-slate-600">
                          {formatINR(sip.amount_inr, { masked: privacyMasked })} / {sip.frequency}
                          {sip.frequency !== "monthly" && sip.monthly_equivalent_inr
                            ? ` (~${formatINR(sip.monthly_equivalent_inr, { masked: privacyMasked })}/mo)`
                            : ""}{" "}
                          · Day {sip.day_of_month}
                          {sip.end_date ? ` · Ends ${sip.end_date}` : ""} ·{" "}
                          <strong className="capitalize">{sip.status}</strong>
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => startEditSip(sip)}
                          className="rounded-lg border border-slate-200 px-2 py-1 font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Edit
                        </button>
                        {sip.status !== "active" && (
                          <button
                            type="button"
                            onClick={() => void handleSipStatus(sip.id, "active")}
                            className="rounded-lg bg-emerald-50 px-2.5 py-1 font-medium text-emerald-800"
                          >
                            Resume
                          </button>
                        )}
                        {sip.status === "active" && (
                          <button
                            type="button"
                            onClick={() => void handleSipStatus(sip.id, "paused")}
                            className="rounded-lg bg-amber-50 px-2.5 py-1 font-medium text-amber-900"
                          >
                            Pause
                          </button>
                        )}
                        {sip.status !== "cancelled" && (
                          <button
                            type="button"
                            onClick={() => void handleSipStatus(sip.id, "cancelled")}
                            className="rounded-lg bg-rose-50 px-2.5 py-1 font-medium text-rose-800"
                          >
                            Cancel
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 4: Watchlist */}
      {tab === "watchlist" && (
        <div className="mt-5 grid gap-6 lg:grid-cols-3">
          <form
            onSubmit={(e) => void handleAddWatchlist(e)}
            className="space-y-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs"
          >
            <h2 className="text-sm font-semibold text-slate-900">Add to Watchlist</h2>
            <p className="text-xs text-slate-500">
              Watchlist funds never affect your actual net worth or XIRR.
            </p>
            <input
              type="text"
              required
              value={watchScheme}
              onChange={(e) => setWatchScheme(e.target.value)}
              placeholder="AMFI Scheme Code"
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="text"
              value={watchNotes}
              onChange={(e) => setWatchNotes(e.target.value)}
              placeholder="Why are you watching this fund?"
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              className="w-full rounded-xl bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
            >
              Add to Watchlist
            </button>
          </form>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-2">
            <h2 className="text-sm font-semibold text-slate-900">Watched Schemes</h2>
            {watchlist.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">Your watchlist is empty.</p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {watchlist.map((w) => (
                  <div
                    key={w.id}
                    className="flex items-center justify-between rounded-xl border border-slate-200 p-3 text-xs"
                  >
                    <div>
                      <Link
                        href={`/mutual-funds/${w.scheme_code}`}
                        className="font-semibold text-slate-900 hover:text-emerald-700 hover:underline"
                      >
                        {w.scheme_name}
                      </Link>
                      <div className="text-slate-600">
                        NAV: {w.latest_nav ? `₹${w.latest_nav}` : "—"} · {w.thesis_notes ?? "No notes"}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleDeleteWatchlist(w.id)}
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
    </AppShell>
  );
}
