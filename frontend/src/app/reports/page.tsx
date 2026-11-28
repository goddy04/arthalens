"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Download, FileSpreadsheet } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { authApi, reportsApi, type UserPublic } from "@/lib/api-client";
import { formatINR } from "@/lib/formatters";

export default function ReportsPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [cgData, setCgData] = useState<Awaited<ReturnType<typeof reportsApi.capitalGains>> | null>(
    null,
  );

  useEffect(() => {
    async function init() {
      try {
        const [me, cg] = await Promise.all([authApi.me(), reportsApi.capitalGains()]);
        setUser(me);
        setCgData(cg);
      } catch {
        router.push("/login");
      }
    }
    void init();
  }, [router]);

  if (!user || !cgData) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading Financial Reports...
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
            Financial Reports &amp; Tax Estimates
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Export your verified holdings ledger and inspect Indian FIFO STCG/LTCG lot eligibility.
          </p>
        </div>

        <a
          href={reportsApi.portfolioCsvUrl()}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-emerald-800"
        >
          <Download className="h-4 w-4" /> Download Portfolio CSV
        </a>
      </div>

      <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex items-center gap-2">
          <FileSpreadsheet className="h-5 w-5 text-emerald-700" />
          <h2 className="text-base font-semibold text-slate-900">
            Open FIFO Tax-Lot Eligibility ({cgData.open_fifo_lots.length} lots)
          </h2>
        </div>

        {cgData.open_fifo_lots.length === 0 ? (
          <p className="mt-4 text-sm text-slate-500">
            No open mutual fund tax lots recorded yet. Once you add holdings in Portfolio, each SIP
            tranche&apos;s 12-month / 24-month holding clock appears here automatically.
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                <tr>
                  <th className="px-3 py-2.5">Scheme</th>
                  <th className="px-3 py-2.5">Acquired</th>
                  <th className="px-3 py-2.5 text-right">Days Held</th>
                  <th className="px-3 py-2.5 text-right">Units</th>
                  <th className="px-3 py-2.5 text-right">Cost Basis</th>
                  <th className="px-3 py-2.5 text-right">Est. Unrealized Gain</th>
                  <th className="px-3 py-2.5">Tax Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {cgData.open_fifo_lots.map((lot, idx) => (
                  <tr key={`${lot.scheme_code}-${lot.acquired_date}-${idx}`}>
                    <td className="px-3 py-2.5 font-medium text-slate-900">{lot.scheme_name}</td>
                    <td className="px-3 py-2.5 font-mono">{lot.acquired_date}</td>
                    <td className="px-3 py-2.5 text-right font-mono">{lot.holding_days}d</td>
                    <td className="px-3 py-2.5 text-right font-mono">{lot.remaining_units}</td>
                    <td className="px-3 py-2.5 text-right font-mono">
                      {formatINR(lot.cost_basis_inr, { masked: privacyMasked })}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono">
                      {formatINR(lot.estimated_gain_inr, { masked: privacyMasked })}
                    </td>
                    <td className="px-3 py-2.5">
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-800">
                        {lot.tax_classification.replaceAll("_", " ")}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-4 text-xs text-slate-500">{cgData.disclaimer}</p>
      </div>
    </AppShell>
  );
}
