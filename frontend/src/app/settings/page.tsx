"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { Plus, Shield, Trash2 } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  aiApi,
  authApi,
  profileApi,
  type ProfileBundle,
  type UserPublic,
} from "@/lib/api-client";

export default function SettingsPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [profile, setProfile] = useState<ProfileBundle | null>(null);
  const [providerStatus, setProviderStatus] = useState<Awaited<
    ReturnType<typeof aiApi.providerStatus>
  > | null>(null);
  const [memories, setMemories] = useState<
    { id: string; memory_key: string; memory_value: string; consent_given_at: string }[]
  >([]);
  const [memKey, setMemKey] = useState("");
  const [memVal, setMemVal] = useState("");
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  useEffect(() => {
    async function init() {
      try {
        const [me, prof, pStat, mems] = await Promise.all([
          authApi.me(),
          profileApi.get(),
          aiApi.providerStatus(),
          aiApi.listMemories(),
        ]);
        setUser(me);
        setProfile(prof);
        setProviderStatus(pStat);
        setMemories(mems);
      } catch {
        router.push("/login");
      }
    }
    void init();
  }, [router]);

  async function handlePrivacyChange(
    mode: ProfileBundle["profile"]["privacy_ai_mode"],
  ) {
    if (!profile) return;
    const updated = await profileApi.update({ ...profile.profile, privacy_ai_mode: mode });
    setProfile(updated);
    setSavedMsg(`AI Privacy Mode updated to "${mode.replaceAll("_", " ")}".`);
  }

  async function handleAddMemory(e: FormEvent) {
    e.preventDefault();
    if (!memKey.trim() || !memVal.trim()) return;
    await aiApi.addMemory(memKey.trim(), memVal.trim());
    setMemKey("");
    setMemVal("");
    setMemories(await aiApi.listMemories());
  }

  async function handleDeleteMemory(id: string) {
    await aiApi.deleteMemory(id);
    setMemories(await aiApi.listMemories());
  }

  if (!user || !profile || !providerStatus) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading Settings...
      </div>
    );
  }

  return (
    <AppShell
      user={user}
      privacyMasked={privacyMasked}
      onTogglePrivacy={() => setPrivacyMasked((v) => !v)}
    >
      <h1 className="text-2xl font-semibold text-slate-900">Settings &amp; AI Privacy</h1>
      <p className="mt-1 text-sm text-slate-600">
        Control exactly how the AI Wealth Manager handles your data and manage consented memories.
      </p>

      {savedMsg && (
        <div className="mt-4 rounded-xl bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          {savedMsg}
        </div>
      )}

      {/* AI Privacy Mode Selector */}
      <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex items-center gap-2">
          <Shield className="h-5 w-5 text-emerald-700" />
          <h2 className="text-base font-semibold text-slate-900">AI Privacy Mode</h2>
        </div>
        <p className="mt-1 text-xs text-slate-600">
          Note: Free cloud AI tiers (such as Google Gemini Free) may log prompts to improve models.
          ArthaLens always strips your name, email, phone, and PAN before any cloud call.
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          {(
            [
              {
                id: "anonymized_cloud",
                title: "Anonymized Cloud (Default)",
                desc: "Strips name/email/PAN/phone; allows Local Ollama or Free Gemini/Groq.",
              },
              {
                id: "ratio_only_cloud",
                title: "Ratio-Only Cloud (Extra Strict)",
                desc: "Masks exact ₹ income & balances into ratios/percentages before any cloud call.",
              },
              {
                id: "local_only",
                title: "100% Local Ollama Only",
                desc: "Blocks all cloud LLMs. Uses local Ollama on your PC or offline fallback.",
              },
              {
                id: "disabled",
                title: "Deterministic Offline Only",
                desc: "Disables all LLMs. Uses pure verified backend math summaries.",
              },
            ] as const
          ).map((opt) => {
            const active = profile.profile.privacy_ai_mode === opt.id;
            return (
              <button
                key={opt.id}
                type="button"
                onClick={() => void handlePrivacyChange(opt.id)}
                className={`rounded-xl border p-4 text-left transition ${
                  active
                    ? "border-emerald-600 bg-emerald-50"
                    : "border-slate-200 hover:bg-slate-50"
                }`}
              >
                <div className="text-sm font-semibold text-slate-900">{opt.title}</div>
                <div className="mt-1 text-xs text-slate-600">{opt.desc}</div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Consented AI Preference Memories */}
      <div className="mt-6 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="text-base font-semibold text-slate-900">
          Consented AI Preference Memories
        </h2>
        <p className="mt-1 text-xs text-slate-600">
          Preferences you explicitly choose to share with the AI Wealth Manager (delete anytime).
        </p>

        <form onSubmit={(e) => void handleAddMemory(e)} className="mt-4 flex flex-wrap gap-2">
          <input
            type="text"
            value={memKey}
            onChange={(e) => setMemKey(e.target.value)}
            placeholder="Preference key (e.g., sector_exclusion)"
            className="rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <input
            type="text"
            value={memVal}
            onChange={(e) => setMemVal(e.target.value)}
            placeholder="Value (e.g., Prefer index funds over high-fee active funds)"
            className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-xs"
          />
          <button
            type="submit"
            className="inline-flex items-center gap-1 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-medium text-white"
          >
            <Plus className="h-3.5 w-3.5" /> Save Memory
          </button>
        </form>

        <div className="mt-4 space-y-2">
          {memories.length === 0 ? (
            <p className="text-xs text-slate-500">No saved preference memories yet.</p>
          ) : (
            memories.map((m) => (
              <div
                key={m.id}
                className="flex items-center justify-between rounded-xl bg-slate-50 px-3.5 py-2.5 text-xs"
              >
                <div>
                  <strong className="text-slate-900">{m.memory_key}:</strong>{" "}
                  <span className="text-slate-700">{m.memory_value}</span>
                </div>
                <button
                  type="button"
                  onClick={() => void handleDeleteMemory(m.id)}
                  className="text-slate-400 hover:text-rose-600"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </AppShell>
  );
}
