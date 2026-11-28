"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Bell,
  Bot,
  Briefcase,
  CandlestickChart,
  Eye,
  EyeOff,
  FileSpreadsheet,
  GitCompare,
  Layers,
  LayoutDashboard,
  LogOut,
  Settings,
  Sparkles,
  Target,
  TrendingUp,
  UserCheck,
} from "lucide-react";
import { authApi, type UserPublic } from "@/lib/api-client";

interface AppShellProps {
  user: UserPublic;
  privacyMasked: boolean;
  onTogglePrivacy: () => void;
  children: React.ReactNode;
}

export function AppShell({
  user,
  privacyMasked,
  onTogglePrivacy,
  children,
}: AppShellProps) {
  const pathname = usePathname();
  const router = useRouter();

  async function handleLogout() {
    try {
      await authApi.logout();
    } finally {
      router.push("/login");
    }
  }

  const navItems = [
    { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    { href: "/ai-manager", label: "AI Manager", icon: Bot },
    { href: "/portfolio", label: "Portfolio", icon: Briefcase },
    { href: "/onboarding", label: "Profile", icon: UserCheck },
    { href: "/goals", label: "Goals", icon: Target },
    { href: "/recommendations", label: "Plan", icon: Sparkles },
    { href: "/mutual-funds", label: "MFs", icon: Layers },
    { href: "/stocks", label: "Stocks", icon: CandlestickChart },
    { href: "/monitoring", label: "Monitor", icon: Activity },
    { href: "/alerts", label: "Alerts", icon: Bell },
    { href: "/reports", label: "Reports", icon: FileSpreadsheet },
    { href: "/settings", label: "Settings", icon: Settings },
    { href: "/mutual-funds/compare", label: "Compare", icon: GitCompare },
  ];

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3 sm:px-6">
          <div className="flex items-center gap-6">
            <Link href="/" className="flex items-center gap-2.5">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-700 text-white">
                <TrendingUp className="h-4 w-4" />
              </div>
              <span className="text-base font-semibold tracking-tight text-slate-900">
                ArthaLens
              </span>
            </Link>

            <nav className="flex items-center gap-1">
              {navItems.map(({ href, label, icon: Icon }) => {
                const active = pathname === href;
                return (
                  <Link
                    key={href}
                    href={href}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition ${
                      active
                        ? "bg-emerald-50 text-emerald-800"
                        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                    }`}
                  >
                    <Icon className="h-4 w-4" />
                    {label}
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onTogglePrivacy}
              title={privacyMasked ? "Show ₹ amounts" : "Hide ₹ amounts"}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              {privacyMasked ? (
                <>
                  <EyeOff className="h-3.5 w-3.5 text-emerald-700" />
                  Hidden
                </>
              ) : (
                <>
                  <Eye className="h-3.5 w-3.5" />
                  Hide ₹
                </>
              )}
            </button>

            <span className="hidden text-xs text-slate-500 sm:inline">
              {user.full_name}
            </span>

            <button
              type="button"
              onClick={() => void handleLogout()}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">{children}</main>

      <footer className="mx-auto max-w-6xl border-t border-slate-200 px-4 py-6 text-xs text-slate-500 sm:px-6">
        Educational &amp; personal wealth planning tool. Not a SEBI-registered
        Investment Adviser. Projections are illustrative and never guaranteed.
      </footer>
    </div>
  );
}
