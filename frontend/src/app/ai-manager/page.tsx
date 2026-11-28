"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  Bot,
  BookOpen,
  ExternalLink,
  MessageSquarePlus,
  Search,
  Send,
  Shield,
  Sparkles,
  User,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { MarkdownRenderer } from "@/components/MarkdownRenderer";
import {
  aiApi,
  type AIMessageItem,
  ApiError,
  authApi,
  researchApi,
  type ResearchReportItem,
  type UserPublic,
} from "@/lib/api-client";
import { formatINR } from "@/lib/formatters";

const QUICK_PROMPTS = [
  "Review my financial readiness and goals.",
  "Explain STCG vs LTCG mutual fund tax rules in India.",
  "I want to save ₹5 lakh in 3 years. What SIP & horizon rules apply?",
  "What happens if I increase my SIP by ₹2,000 for 10 years?",
  "Liquid Fund vs Arbitrage Fund vs FD — which is better for my tax slab?",
  "Why should I choose Direct Growth over Regular plans?",
];

const RESEARCH_TOPICS = [
  { label: "Indian Equity LTCG & STCG Tax Rules", type: "topic" as const, ref: "" },
  { label: "Direct vs Regular Mutual Fund Cost Drag", type: "topic" as const, ref: "" },
  { label: "Liquid vs Arbitrage Funds for Short-Term Parking", type: "topic" as const, ref: "" },
  { label: "Parag Parikh Flexi Cap Fund Analysis", type: "mutual_fund" as const, ref: "122639" },
];

interface WhatIfSimData {
  label: string;
  monthly_sip_inr: string;
  years: number;
  total_invested_inr: string;
  conservative_rate_pct: string;
  conservative_fv_inr: string;
  moderate_rate_pct: string;
  moderate_fv_inr: string;
  aggressive_rate_pct: string;
  aggressive_fv_inr: string;
}

interface GoalTargetSimData {
  label: string;
  years: number;
  horizon_bucket: string;
  target_today_inr: string;
  inflation_adjusted_target_inr: string;
  scenarios: Record<
    string,
    { assumed_return_pct: string; required_monthly_sip_inr: string }
  >;
}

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
  const endRef = useRef<HTMLDivElement | null>(null);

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

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length]);

  async function handleNewChat() {
    setError(null);
    try {
      const created = await aiApi.createConversation(`Wealth Chat · ${new Date().toLocaleDateString()}`);
      setConvId(created.id);
      setMessages([]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start a new chat.");
    }
  }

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

  async function runResearch(
    qTopic: string,
    qType: "topic" | "mutual_fund" | "stock",
    qRef?: string,
  ) {
    if (!qTopic.trim()) return;
    setResearching(true);
    setError(null);
    try {
      const rep = await researchApi.generate({
        entity_type: qType,
        entity_ref: qRef?.trim() || undefined,
        query_topic: qTopic.trim(),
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

  async function handleResearch(e: FormEvent) {
    e.preventDefault();
    await runResearch(topic, entityType, entityRef);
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
            Grounded in your real goals, portfolio ledger, AMFI fund data, and verified Indian
            SEBI &amp; Income Tax rules.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-800 ring-1 ring-emerald-200">
            <Shield className="h-3.5 w-3.5" /> Privacy: {privacyMode.replaceAll("_", " ")}
          </span>
          {tab === "chat" && (
            <button
              type="button"
              onClick={() => void handleNewChat()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <MessageSquarePlus className="h-3.5 w-3.5" /> New Chat
            </button>
          )}
        </div>
      </div>

      <div className="mt-5 flex gap-2 border-b border-slate-200 pb-2">
        <button
          type="button"
          onClick={() => setTab("chat")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-medium ${
            tab === "chat" ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-200/70"
          }`}
        >
          <Sparkles className="h-4 w-4" /> Wealth Assistant Chat
        </button>
        <button
          type="button"
          onClick={() => setTab("research")}
          className={`inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-sm font-medium ${
            tab === "research" ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-200/70"
          }`}
        >
          <BookOpen className="h-4 w-4" /> Structured Research Studio ({reports.length})
        </button>
      </div>

      {error && (
        <div className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-sm text-rose-800">{error}</div>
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
                className="rounded-full border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-900 disabled:opacity-50"
              >
                {q}
              </button>
            ))}
          </div>

          <div className="mt-5 max-h-[540px] space-y-5 overflow-y-auto pr-1">
            {messages.length === 0 ? (
              <div className="py-14 text-center">
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200">
                  <Bot className="h-6 w-6" />
                </div>
                <h2 className="mt-3 text-base font-semibold text-slate-900">
                  Ask anything about your finances or Indian mutual funds
                </h2>
                <p className="mx-auto mt-1 max-w-md text-xs text-slate-500">
                  Try asking about STCG/LTCG taxation, saving for a specific target (e.g. &quot;save
                  ₹5 lakh in 3 years&quot;), SIP step-ups, Direct vs Regular plans, or an AMFI
                  scheme code like 122639.
                </p>
              </div>
            ) : (
              messages.map((m) => {
                const isUser = m.role === "user";
                const toolData = (m.verified_tool_data ?? {}) as Record<string, unknown>;
                const whatIf = toolData.what_if_simulation as WhatIfSimData | null | undefined;
                const goalSim = toolData.goal_target_simulation as
                  | GoalTargetSimData
                  | null
                  | undefined;

                return (
                  <div
                    key={m.id}
                    className={`flex items-start gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                  >
                    {!isUser && (
                      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-emerald-700 text-white shadow-xs">
                        <Bot className="h-4 w-4" />
                      </div>
                    )}

                    <div
                      className={`rounded-2xl p-4 ${
                        isUser
                          ? "max-w-xl bg-emerald-700 text-sm text-white shadow-xs"
                          : "w-full max-w-3xl border border-slate-200 bg-white shadow-xs"
                      }`}
                    >
                      {isUser ? (
                        <div className="leading-relaxed">{m.content}</div>
                      ) : (
                        <>
                          {/* Structured Visual Simulation Strip when a calculator ran */}
                          {whatIf && (
                            <div className="mb-3 rounded-xl border border-emerald-200 bg-emerald-50/50 p-3">
                              <div className="text-[11px] font-semibold uppercase tracking-wide text-emerald-900">
                                Verified SIP Calculator · {whatIf.label}
                              </div>
                              <div className="mt-2 grid grid-cols-3 gap-2 text-xs">
                                <div className="rounded-lg bg-white p-2 ring-1 ring-slate-200/70">
                                  <div className="text-[10px] text-slate-500">
                                    Conservative ({whatIf.conservative_rate_pct}%)
                                  </div>
                                  <div className="mt-0.5 font-mono font-semibold text-slate-900">
                                    {formatINR(whatIf.conservative_fv_inr, {
                                      masked: privacyMasked,
                                    })}
                                  </div>
                                </div>
                                <div className="rounded-lg bg-white p-2 ring-1 ring-emerald-300">
                                  <div className="text-[10px] text-emerald-700">
                                    Moderate ({whatIf.moderate_rate_pct}%)
                                  </div>
                                  <div className="mt-0.5 font-mono font-semibold text-emerald-800">
                                    {formatINR(whatIf.moderate_fv_inr, { masked: privacyMasked })}
                                  </div>
                                </div>
                                <div className="rounded-lg bg-white p-2 ring-1 ring-slate-200/70">
                                  <div className="text-[10px] text-slate-500">
                                    Aggressive ({whatIf.aggressive_rate_pct}%)
                                  </div>
                                  <div className="mt-0.5 font-mono font-semibold text-slate-900">
                                    {formatINR(whatIf.aggressive_fv_inr, { masked: privacyMasked })}
                                  </div>
                                </div>
                              </div>
                            </div>
                          )}

                          {goalSim && goalSim.scenarios && (
                            <div className="mb-3 rounded-xl border border-sky-200 bg-sky-50/50 p-3">
                              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-semibold uppercase tracking-wide text-sky-900">
                                <span>Goal Calculator · {goalSim.label}</span>
                                <span>
                                  Inflation Target:{" "}
                                  {formatINR(goalSim.inflation_adjusted_target_inr, {
                                    masked: privacyMasked,
                                  })}
                                </span>
                              </div>
                              <div className="mt-2 grid grid-cols-3 gap-2 text-xs">
                                {(["conservative", "moderate", "aggressive"] as const).map(
                                  (lbl) => {
                                    const sc = goalSim.scenarios[lbl];
                                    if (!sc) return null;
                                    return (
                                      <div
                                        key={lbl}
                                        className="rounded-lg bg-white p-2 ring-1 ring-slate-200/70"
                                      >
                                        <div className="text-[10px] capitalize text-slate-500">
                                          {lbl} ({sc.assumed_return_pct}%)
                                        </div>
                                        <div className="mt-0.5 font-mono font-semibold text-slate-900">
                                          {formatINR(sc.required_monthly_sip_inr, {
                                            masked: privacyMasked,
                                          })}
                                          /mo
                                        </div>
                                      </div>
                                    );
                                  },
                                )}
                              </div>
                            </div>
                          )}

                          <MarkdownRenderer content={m.content} />

                          <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-2.5 text-[11px] text-slate-500">
                            <span className="rounded-full bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                              {m.provider_used === "deterministic_offline"
                                ? "ArthaLens Financial Engine"
                                : (m.provider_used ?? "ArthaLens Engine")}
                            </span>
                            {m.citations.map((c, idx) => (
                              <span
                                key={idx}
                                className="rounded-full bg-emerald-50/70 px-2 py-0.5 text-emerald-800 ring-1 ring-emerald-200/70"
                              >
                                {c.source}
                              </span>
                            ))}
                          </div>
                        </>
                      )}
                    </div>

                    {isUser && (
                      <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-slate-200 text-slate-700">
                        <User className="h-4 w-4" />
                      </div>
                    )}
                  </div>
                );
              })
            )}
            <div ref={endRef} />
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
              placeholder="Ask about Indian MF taxes, goal targets, SIP what-ifs, Direct vs Regular, or AMFI scheme codes..."
              className="flex-1 rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm outline-none focus:border-emerald-600"
            />
            <button
              type="submit"
              disabled={sending || !input.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
            >
              <Send className="h-4 w-4" /> {sending ? "Analyzing..." : "Send"}
            </button>
          </form>
        </div>
      ) : (
        <div className="mt-5 space-y-5">
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <form onSubmit={(e) => void handleResearch(e)} className="grid gap-3 sm:grid-cols-4">
              <select
                value={entityType}
                onChange={(e) => setEntityType(e.target.value as typeof entityType)}
                className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
              >
                <option value="topic">Financial / Regulatory Topic</option>
                <option value="mutual_fund">Mutual Fund (Code or Name)</option>
                <option value="stock">Stock (NSE Symbol)</option>
              </select>
              <input
                type="text"
                value={entityRef}
                onChange={(e) => setEntityRef(e.target.value)}
                placeholder="Code/Name (e.g. 122639, Axis Liquid, TCS)"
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
                className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
              >
                <Search className="h-4 w-4" />
                {researching ? "Researching..." : "Generate Report"}
              </button>
            </form>

            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-medium text-slate-500">Quick Research:</span>
              {RESEARCH_TOPICS.map((rt) => (
                <button
                  key={rt.label}
                  type="button"
                  disabled={researching}
                  onClick={() => void runResearch(rt.label, rt.type, rt.ref)}
                  className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-900"
                >
                  {rt.label}
                </button>
              ))}
            </div>
          </div>

          {reports.map((rep) => (
            <div
              key={rep.id}
              className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold text-slate-900">{rep.query_topic}</h2>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-medium capitalize ${
                    rep.confidence_level === "high"
                      ? "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200"
                      : "bg-slate-100 text-slate-700"
                  }`}
                >
                  Confidence: {rep.confidence_level}
                </span>
              </div>

              <div className="mt-2">
                <MarkdownRenderer content={rep.ai_interpretation_md} />
              </div>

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
                        <li key={i} className="leading-relaxed text-slate-800">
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
                    <p className="mt-1 text-slate-500">
                      None collected (report grounded in verified official sources).
                    </p>
                  ) : (
                    <ul className="mt-2 space-y-2">
                      {rep.third_party_opinions.map((o, i) => (
                        <li key={i} className="leading-relaxed text-slate-700">
                          {o.opinion} ({o.source})
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {rep.conflicting_or_stale_findings.length > 0 && (
                <div className="mt-3 rounded-xl bg-amber-50 p-3 text-xs text-amber-900">
                  <strong>Notes / Source Coverage:</strong>{" "}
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
