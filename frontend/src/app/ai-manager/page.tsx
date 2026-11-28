"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import { Bot, ExternalLink, Search, Send, Shield } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import {
  aiApi,
  type AIMessageItem,
  ApiError,
  authApi,
  researchApi,
  type ResearchReportItem,
  type UserPublic,
} from "@/lib/api-client";

const QUICK_PROMPTS = [
  "Review my financial readiness and goals.",
  "What happens if I increase my SIP by ₹2,000 for 10 years?",
  "I want to save ₹5 lakh in 3 years. What horizon rules apply?",
  "Are there any open alerts on my portfolio?",
];

export default function AIManagerPage() {
  const router = useRouter();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [privacyMasked, setPrivacyMasked] = useState(false);
  const [tab, setTab] = useState<"chat" | "research">("chat");

  const [privacyMode, setPrivacyMode] = useState("anonymized_cloud");
  const [convId, setConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<AIMessageItem[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Web Research state
  const [reports, setReports] = useState<ResearchReportItem[]>([]);
  const [topic, setTopic] = useState("");
  const [entityType, setEntityType] = useState<"topic" | "mutual_fund" | "stock">("topic");
  const [entityRef, setEntityRef] = useState("");
  const [researching, setResearching] = useState(false);

  useEffect(() => {
    async function init() {
      try {
        const [me, statusInfo, convs, repList] = await Promise.all([
          authApi.me(),
          aiApi.providerStatus(),
          aiApi.listConversations(),
          researchApi.list(),
        ]);
        setUser(me);
        setPrivacyMode(statusInfo.user_privacy_mode);
        setReports(repList);

        let activeId = convs[0]?.id;
        if (!activeId) {
          const created = await aiApi.createConversation("My Wealth Assistant");
          activeId = created.id;
        }
        setConvId(activeId);
        const msgs = await aiApi.listMessages(activeId);
        setMessages(msgs);
      } catch {
        router.push("/login");
      }
    }
    void init();
  }, [router]);

  async function sendPrompt(text: string) {
    if (!convId || !text.trim()) return;
    setSending(true);
    setError(null);
    const trimmed = text.trim();
    setInput("");
    try {
      const reply = await aiApi.sendMessage(convId, trimmed);
      setMessages((prev) => [
        ...prev,
        {
          id: `local-${Date.now()}`,
          role: "user",
          content: trimmed,
          verified_tool_data: {},
          citations: [],
          provider_used: null,
          privacy_mode_applied: null,
          created_at: new Date().toISOString(),
        },
        reply,
      ]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not send message.");
    } finally {
      setSending(false);
    }
  }

  async function handleResearch(e: FormEvent) {
    e.preventDefault();
    if (!topic.trim()) return;
    setResearching(true);
    setError(null);
    try {
      const rep = await researchApi.generate({
        entity_type: entityType,
        entity_ref: entityRef.trim() || undefined,
        query_topic: topic.trim(),
      });
      setReports((prev) => [rep, ...prev]);
      setTopic("");
      setEntityRef("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not generate research report.");
    } finally {
      setResearching(false);
    }
  }

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-sm text-slate-500">
        Loading AI Wealth Manager...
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
            AI Wealth Manager &amp; Research Studio
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Strictly grounded in verified backend calculations — works with Local Ollama, Free
            Gemini/Groq (PII-scrubbed), or 100% Offline Deterministic Fallback.
          </p>
        </div>

        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800 ring-1 ring-emerald-200">
          <Shield className="h-3.5 w-3.5" /> Privacy: {privacyMode.replaceAll("_", " ")}
        </span>
      </div>

      <div className="mt-5 flex gap-2 border-b border-slate-200 pb-2">
        <button
          type="button"
          onClick={() => setTab("chat")}
          className={`rounded-lg px-4 py-2 text-sm font-medium ${
            tab === "chat" ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-200/70"
          }`}
        >
          Wealth Assistant Chat
        </button>
        <button
          type="button"
          onClick={() => setTab("research")}
          className={`rounded-lg px-4 py-2 text-sm font-medium ${
            tab === "research" ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-200/70"
          }`}
        >
          Structured Web Research ({reports.length})
        </button>
      </div>

      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">
          {error}
        </div>
      )}

      {tab === "chat" ? (
        <div className="mt-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="flex flex-wrap gap-2">
            {QUICK_PROMPTS.map((q) => (
              <button
                key={q}
                type="button"
                disabled={sending}
                onClick={() => void sendPrompt(q)}
                className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs text-slate-700 hover:bg-emerald-50 hover:text-emerald-900"
              >
                {q}
              </button>
            ))}
          </div>

          <div className="mt-5 max-h-[460px] space-y-4 overflow-y-auto pr-1">
            {messages.length === 0 ? (
              <div className="py-12 text-center text-sm text-slate-500">
                <Bot className="mx-auto h-8 w-8 text-emerald-700" />
                <p className="mt-2">
                  Ask a question above or click any starter prompt to run verified calculations.
                </p>
              </div>
            ) : (
              messages.map((m) => (
                <div
                  key={m.id}
                  className={`rounded-2xl p-4 text-sm ${
                    m.role === "user"
                      ? "ml-auto max-w-2xl bg-emerald-700 text-white"
                      : "mr-auto max-w-3xl border border-slate-200 bg-slate-50 text-slate-900"
                  }`}
                >
                  <div className="whitespace-pre-wrap leading-relaxed">{m.content}</div>
                  {m.role === "assistant" && (
                    <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-slate-200 pt-2 text-[11px] text-slate-500">
                      <span>Provider: {m.provider_used ?? "deterministic"}</span>
                      {m.citations.map((c, idx) => (
                        <span
                          key={idx}
                          className="rounded-full bg-white px-2 py-0.5 text-slate-700 ring-1 ring-slate-200"
                        >
                          {c.source}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void sendPrompt(input);
            }}
            className="mt-4 flex gap-2 border-t border-slate-200 pt-4"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about your SIPs, goals, risk, or what-if scenarios..."
              className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm outline-none focus:border-emerald-600"
            />
            <button
              type="submit"
              disabled={sending || !input.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              <Send className="h-4 w-4" /> {sending ? "Thinking..." : "Send"}
            </button>
          </form>
        </div>
      ) : (
        <div className="mt-5 space-y-5">
          <form
            onSubmit={(e) => void handleResearch(e)}
            className="grid gap-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-xs sm:grid-cols-4"
          >
            <select
              value={entityType}
              onChange={(e) => setEntityType(e.target.value as typeof entityType)}
              className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="topic">General Topic</option>
              <option value="mutual_fund">Mutual Fund (AMFI Code)</option>
              <option value="stock">Stock (NSE Symbol)</option>
            </select>
            <input
              type="text"
              value={entityRef}
              onChange={(e) => setEntityRef(e.target.value)}
              placeholder="Optional Code/Symbol (e.g. 122639 or TCS)"
              className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
            <input
              type="text"
              required
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="Research question..."
              className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={researching}
              className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800"
            >
              <Search className="h-4 w-4" />
              {researching ? "Researching..." : "Generate Report"}
            </button>
          </form>

          {reports.map((rep) => (
            <div
              key={rep.id}
              className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold text-slate-900">{rep.query_topic}</h2>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs capitalize text-slate-700">
                  Confidence: {rep.confidence_level}
                </span>
              </div>
              <p className="mt-2 text-sm text-slate-700">{rep.ai_interpretation_md}</p>

              <div className="mt-4 grid gap-4 md:grid-cols-2">
                <div className="rounded-xl bg-emerald-50/70 p-4 text-xs">
                  <div className="font-semibold text-emerald-900">
                    Verified Official Facts ({rep.verified_facts.length})
                  </div>
                  {rep.verified_facts.length === 0 ? (
                    <p className="mt-1 text-slate-600">No official facts matched locally.</p>
                  ) : (
                    <ul className="mt-2 space-y-2">
                      {rep.verified_facts.map((f, i) => (
                        <li key={i} className="text-slate-800">
                          {f.fact}{" "}
                          <a
                            href={f.url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-0.5 font-medium text-emerald-800 underline"
                          >
                            {f.source} <ExternalLink className="h-3 w-3" />
                          </a>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="rounded-xl bg-slate-50 p-4 text-xs">
                  <div className="font-semibold text-slate-800">
                    Third-Party Opinions ({rep.third_party_opinions.length})
                  </div>
                  {rep.third_party_opinions.length === 0 ? (
                    <p className="mt-1 text-slate-500">None collected.</p>
                  ) : (
                    <ul className="mt-2 space-y-2">
                      {rep.third_party_opinions.map((o, i) => (
                        <li key={i} className="text-slate-700">
                          {o.opinion} ({o.source})
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {rep.conflicting_or_stale_findings.length > 0 && (
                <div className="mt-3 rounded-xl bg-amber-50 p-3 text-xs text-amber-900">
                  <strong>Notes / Source Gaps:</strong>{" "}
                  {rep.conflicting_or_stale_findings.join(" ")}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </AppShell>
  );
}
