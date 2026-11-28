"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Bell, Check, Clock } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  authApi,
  monitoringApi,
  type PortfolioAlertItem,
  type UserPublic,
} from "@/lib/api-client";

export default function AlertsPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [alerts, setAlerts] = useState<PortfolioAlertItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [statusFilter, setStatusFilter] = useState("all");
  const [severityFilter, setSeverityFilter] = useState("all");

  const loadAlerts = useCallback(async () => {
    const [list, notifs] = await Promise.all([
      monitoringApi.listAlerts(statusFilter, severityFilter),
      monitoringApi.listNotifications(),
    ]);
    setAlerts(list);
    setUnreadCount(notifs.unread_count);
  }, [statusFilter, severityFilter]);

  useEffect(() => {
    async function init() {
      try {
        const me = await authApi.me();
        setUser(me);
      } catch {
        router.push("/login");
      }
    }
    void init();
  }, [router]);

  useEffect(() => {
    if (user) void loadAlerts();
  }, [user, loadAlerts]);

  async function handleStatus(
    id: string,
    status: "acknowledged" | "snoozed" | "resolved",
  ) {
    await monitoringApi.updateAlert(id, {
      status,
      snooze_days: status === "snoozed" ? 14 : undefined,
    });
    await loadAlerts();
  }

  async function handleMarkAllRead() {
    await monitoringApi.markAllRead();
    await loadAlerts();
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading Alerts Center...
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
            Alerts &amp; Notifications
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Every alert includes all 6 structured checks: What happened, When, Why it matters,
            Potential impact, What to investigate, and Data reliability.
          </p>
        </div>

        {unreadCount > 0 && (
          <button
            type="button"
            onClick={() => void handleMarkAllRead()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <Check className="h-3.5 w-3.5" /> Mark {unreadCount} unread as read
          </button>
        )}
      </div>

      {/* Filters */}
      <div className="mt-6 flex flex-wrap gap-3">
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
        >
          <option value="all">All Statuses</option>
          <option value="open">Open</option>
          <option value="acknowledged">Acknowledged</option>
          <option value="snoozed">Snoozed</option>
          <option value="resolved">Resolved</option>
        </select>

        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs"
        >
          <option value="all">All Severities</option>
          <option value="critical">Critical</option>
          <option value="warning">Warning</option>
          <option value="info">Info</option>
        </select>
      </div>

      <div className="mt-6 space-y-4">
        {alerts.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-10 text-center">
            <Bell className="mx-auto h-8 w-8 text-slate-400" />
            <h2 className="mt-3 text-base font-semibold text-slate-900">No alerts to show</h2>
            <p className="mt-1 text-sm text-slate-600">
              Run a Portfolio Health Check on the Monitoring page to evaluate your holdings.
            </p>
          </div>
        ) : (
          alerts.map((a) => (
            <div
              key={a.id}
              className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase ${
                        a.severity === "critical"
                          ? "bg-rose-100 text-rose-800"
                          : a.severity === "warning"
                            ? "bg-amber-100 text-amber-900"
                            : "bg-sky-100 text-sky-900"
                      }`}
                    >
                      {a.severity}
                    </span>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] capitalize text-slate-700">
                      {a.status}
                    </span>
                    <span className="text-xs text-slate-500">
                      {a.occurred_at.slice(0, 10)}
                    </span>
                  </div>
                  <h2 className="mt-2 text-base font-semibold text-slate-900">{a.title}</h2>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {a.status === "open" && (
                    <button
                      type="button"
                      onClick={() => void handleStatus(a.id, "acknowledged")}
                      className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Acknowledge
                    </button>
                  )}
                  {a.status !== "snoozed" && a.status !== "resolved" && (
                    <button
                      type="button"
                      onClick={() => void handleStatus(a.id, "snoozed")}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <Clock className="h-3 w-3" /> Snooze 14d
                    </button>
                  )}
                  {a.status !== "resolved" && (
                    <button
                      type="button"
                      onClick={() => void handleStatus(a.id, "resolved")}
                      className="rounded-lg bg-emerald-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-800"
                    >
                      Resolve
                    </button>
                  )}
                </div>
              </div>

              <div className="mt-4 grid gap-3 text-xs md:grid-cols-2">
                <div className="rounded-xl bg-slate-50 p-3">
                  <div className="font-semibold text-slate-800">1. What happened</div>
                  <p className="mt-1 text-slate-600">{a.what_happened}</p>
                </div>
                <div className="rounded-xl bg-slate-50 p-3">
                  <div className="font-semibold text-slate-800">2. Why it matters</div>
                  <p className="mt-1 text-slate-600">{a.why_it_matters}</p>
                </div>
                <div className="rounded-xl bg-slate-50 p-3">
                  <div className="font-semibold text-slate-800">3. Potential impact</div>
                  <p className="mt-1 text-slate-600">{a.potential_impact}</p>
                </div>
                <div className="rounded-xl bg-emerald-50/70 p-3">
                  <div className="font-semibold text-emerald-900">
                    4. What to investigate / consider
                  </div>
                  <p className="mt-1 text-emerald-900/90">{a.recommended_investigation}</p>
                </div>
              </div>
              <p className="mt-3 text-[11px] text-slate-500">
                Data Reliability: {a.data_reliability}
              </p>
            </div>
          ))
        )}
      </div>
    </AppShell>
  );
}
