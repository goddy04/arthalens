"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Activity, AlertTriangle, CheckCircle2, RefreshCw } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  ApiError,
  authApi,
  monitoringApi,
  type MonitoringHealthBundle,
  portfolioApi,
  type UserPublic,
} from "@/lib/api-client";
import { formatINR } from "@/lib/formatters";

export default function MonitoringPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [portfolioId, setPortfolioId] = useState<string | null>(null);
  const [health, setHealth] = useState<MonitoringHealthBundle | null>(null);
  const [running, setRunning] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    async function init() {
      try {
        const [me, portfolios] = await Promise.all([authApi.me(), portfolioApi.list()]);
        setUser(me);
        const pid = portfolios[0].id;
        setPortfolioId(pid);
        const latest = await monitoringApi.getHealth(pid);
        setHealth(latest);
      } catch {
        router.push("/login");
      }
    }
    void init();
  }, [router]);

  async function handleRunCheck() {
    if (!portfolioId) return;
    setRunning(true);
    setError(null);
    setMsg(null);
    try {
      const res = await monitoringApi.runCheck(portfolioId);
      setHealth(res);
      setMsg(
        `Health check complete (Score: ${res.health_score}/100). ${res.new_alerts_created ?? 0} new alert(s) created.`,
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not run monitoring check.");
    } finally {
      setRunning(false);
    }
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading Portfolio Monitoring...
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
          <h1 className="text-2xl font-semibold text-slate-900">
            Portfolio Monitoring &amp; Optimizer
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Checks Regular-plan commission drag, over-concentration, stock overlap, and allocation
            drift against your active Model Plan.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void handleRunCheck()}
          disabled={running}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${running ? "animate-spin" : ""}`} />
          {running ? "Evaluating Portfolio..." : "Run Health Check Now"}
        </button>
      </div>

      {msg && (
        <div className="mt-4 flex items-center justify-between rounded-xl bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          <span>{msg}</span>
          <Link href="/alerts" className="font-medium underline">
            View Alerts →
          </Link>
        </div>
      )}
      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {!health ? (
        <div className="mt-8 rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
          <Activity className="mx-auto h-8 w-8 text-emerald-700" />
          <h2 className="mt-3 text-base font-semibold text-slate-900">
            No monitoring snapshot yet
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Click <strong>Run Health Check Now</strong> to evaluate your portfolio health and
            rebalance drift.
          </p>
        </div>
      ) : (
        <div className="mt-6 space-y-6">
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="text-xs text-slate-500">Portfolio Health Score</div>
              <div className="mt-1 text-3xl font-semibold text-slate-900">
                {health.health_score}
                <span className="text-base font-normal text-slate-500"> / 100</span>
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="text-xs text-slate-500">Optimizer Findings</div>
              <div className="mt-1 text-3xl font-semibold text-slate-900">
                {health.findings.length}
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
              <div className="text-xs text-slate-500">Rebalance Triggers (≥5% Drift)</div>
              <div className="mt-1 text-3xl font-semibold text-slate-900">
                {health.rebalance_actions.length}
              </div>
            </div>
          </div>

          {/* Findings */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <h2 className="text-base font-semibold text-slate-900">Diagnostic Findings</h2>
            {health.findings.length === 0 ? (
              <div className="mt-3 flex items-center gap-2 rounded-xl bg-emerald-50 p-4 text-sm text-emerald-900">
                <CheckCircle2 className="h-5 w-5" />
                No portfolio structure issues detected.
              </div>
            ) : (
              <div className="mt-3 space-y-2.5">
                {health.findings.map((f, idx) => (
                  <div
                    key={idx}
                    className="flex items-start gap-2.5 rounded-xl bg-slate-50 p-3.5 text-sm text-slate-800"
                  >
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                    <span>{f.message}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Rebalance Preview */}
          {health.rebalance_actions.length > 0 && (
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
              <h2 className="text-base font-semibold text-slate-900">
                Rebalance Preview (Simulation Only — Never Auto-Executes)
              </h2>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                    <tr>
                      <th className="px-3 py-2.5">Asset Class</th>
                      <th className="px-3 py-2.5 text-right">Actual %</th>
                      <th className="px-3 py-2.5 text-right">Target %</th>
                      <th className="px-3 py-2.5 text-right">Drift</th>
                      <th className="px-3 py-2.5 text-right">Suggested Adjustment</th>
                      <th className="px-3 py-2.5">Approach</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {health.rebalance_actions.map((a) => (
                      <tr key={a.asset_bucket}>
                        <td className="px-3 py-2.5 font-medium capitalize text-slate-900">
                          {a.asset_bucket}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono">{a.actual_pct}%</td>
                        <td className="px-3 py-2.5 text-right font-mono">{a.target_pct}%</td>
                        <td className="px-3 py-2.5 text-right font-mono">{a.drift_pct}%</td>
                        <td className="px-3 py-2.5 text-right font-mono font-semibold text-slate-900">
                          {formatINR(a.suggested_delta_inr, { masked: privacyMasked })}
                        </td>
                        <td className="px-3 py-2.5 text-slate-600">{a.action_label}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
