"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Database,
  RefreshCw,
  ShieldCheck,
  TrendingUp,
  XCircle,
} from "lucide-react";
import {
  API_BASE_URL,
  type DetailedHealthResponse,
  fetchDetailedHealth,
} from "@/lib/api-client";

type ConnectionState =
  | { kind: "loading" }
  | { kind: "connected"; payload: DetailedHealthResponse }
  | { kind: "offline"; message: string };

export default function HomePage() {
  const [health, setHealth] = useState<ConnectionState>({ kind: "loading" });

  async function checkSystemHealth() {
    setHealth({ kind: "loading" });
    try {
      const payload = await fetchDetailedHealth();
      setHealth({ kind: "connected", payload });
    } catch {
      setHealth({
        kind: "offline",
        message: `Backend not reachable at ${API_BASE_URL}. Start FastAPI to verify connection.`,
      });
    }
  }

  useEffect(() => {
    void checkSystemHealth();
  }, []);

  const apiUp = health.kind === "connected";
  const dbUp =
    health.kind === "connected" && health.payload.data.database.status === "ok";

  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col justify-between px-6 py-12">
      <div>
        <header className="flex items-center justify-between border-b border-slate-200 pb-6">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-700 text-white shadow-sm">
              <TrendingUp className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-xl font-semibold tracking-tight text-slate-900">
                ArthaLens
              </h1>
              <p className="text-xs text-slate-500">
                Personal Wealth Intelligence · India
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/login"
              className="rounded-lg border border-slate-200 px-3.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className="rounded-lg bg-emerald-700 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-emerald-800"
            >
              Get Started
            </Link>
          </div>
        </header>

        <section className="mt-12 grid gap-8 md:grid-cols-5">
          <div className="md:col-span-3">
            <h2 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl">
              Clear financial planning, backed by real math — not guesswork.
            </h2>
            <p className="mt-4 text-base leading-relaxed text-slate-600">
              Built for Indian retail investors to plan goals, research mutual
              funds and stocks with verified provenance, track true XIRR, and
              get plain-English AI explanations grounded strictly in backend
              calculations.
            </p>

            <div className="mt-8 grid gap-4 sm:grid-cols-2">
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <ShieldCheck className="h-5 w-5 text-emerald-700" />
                <h3 className="mt-2 text-sm font-semibold text-slate-900">
                  Zero Brokerage Passwords
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">
                  We never ask for broker logins, UPI PINs, or OTPs, and never
                  execute trades automatically.
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <Database className="h-5 w-5 text-emerald-700" />
                <h3 className="mt-2 text-sm font-semibold text-slate-900">
                  Local-First &amp; Transparent
                </h3>
                <p className="mt-1 text-xs leading-relaxed text-slate-600">
                  Your financial ledger lives in your own PostgreSQL database
                  with exact decimal precision.
                </p>
              </div>
            </div>
          </div>

          <aside className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm md:col-span-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-slate-600" />
                <h3 className="text-sm font-semibold text-slate-900">
                  System Health
                </h3>
              </div>
              <button
                type="button"
                onClick={() => void checkSystemHealth()}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Refresh
              </button>
            </div>

            <div className="mt-5 space-y-3">
              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3.5 py-3">
                <span className="text-xs font-medium text-slate-700">
                  FastAPI Backend
                </span>
                {health.kind === "loading" ? (
                  <span className="text-xs text-slate-500">Checking...</span>
                ) : apiUp ? (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
                    <CheckCircle2 className="h-4 w-4" /> Online
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-rose-700">
                    <XCircle className="h-4 w-4" /> Offline
                  </span>
                )}
              </div>

              <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3.5 py-3">
                <span className="text-xs font-medium text-slate-700">
                  PostgreSQL Database
                </span>
                {health.kind === "loading" ? (
                  <span className="text-xs text-slate-500">Checking...</span>
                ) : dbUp ? (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700">
                    <CheckCircle2 className="h-4 w-4" /> Connected
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-700">
                    <XCircle className="h-4 w-4" /> Not connected
                  </span>
                )}
              </div>
            </div>

            {health.kind === "connected" && dbUp && (
              <p className="mt-4 rounded-lg bg-emerald-50 p-3 text-xs text-emerald-900">
                Connected to{" "}
                <span className="font-mono font-medium">
                  {health.payload.data.database.name}
                </span>{" "}
                ({health.payload.data.database.version}).
              </p>
            )}

            {health.kind === "offline" && (
              <p className="mt-4 rounded-lg bg-rose-50 p-3 text-xs text-rose-800">
                {health.message}
              </p>
            )}
          </aside>
        </section>
      </div>

      <footer className="mt-16 border-t border-slate-200 pt-6 text-xs text-slate-500">
        Educational &amp; personal portfolio tracking tool. Not a SEBI-registered
        Investment Adviser. Market-linked investments are subject to market
        risks; no returns are guaranteed.
      </footer>
    </main>
  );
}
