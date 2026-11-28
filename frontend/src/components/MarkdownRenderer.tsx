"use client";

import type { ReactNode } from "react";

function renderInline(text: string): ReactNode[] {
  // Parse **bold**, `code`, and *italic* safely into React nodes (zero dangerouslySetInnerHTML)
  const tokenRe = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g;
  const parts = text.split(tokenRe);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold text-slate-900">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded-md bg-slate-200/75 px-1.5 py-0.5 font-mono text-[11px] font-medium text-slate-800"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return (
        <em key={idx} className="italic text-slate-600">
          {part.slice(1, -1)}
        </em>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export function MarkdownRenderer({ content }: { content: string }) {
  const lines = content.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let listItems: { text: string; nested: boolean }[] = [];

  const flushList = (keyPrefix: string) => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul key={keyPrefix} className="my-2 space-y-1.5 text-sm text-slate-700">
        {listItems.map((item, idx) => (
          <li
            key={idx}
            className={`flex items-start gap-2 ${item.nested ? "ml-5 text-xs text-slate-600" : ""}`}
          >
            <span
              className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${
                item.nested ? "bg-slate-400" : "bg-emerald-600"
              }`}
            />
            <span className="leading-relaxed">{renderInline(item.text)}</span>
          </li>
        ))}
      </ul>,
    );
    listItems = [];
  };

  lines.forEach((rawLine, i) => {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      flushList(`ul-${i}`);
      return;
    }

    if (trimmed.startsWith("### ")) {
      flushList(`ul-${i}`);
      blocks.push(
        <h3
          key={`h3-${i}`}
          className="mt-3.5 first:mt-0 border-b border-slate-200/80 pb-1 text-sm font-semibold text-slate-900"
        >
          {renderInline(trimmed.slice(4))}
        </h3>,
      );
      return;
    }

    if (trimmed.startsWith("## ")) {
      flushList(`ul-${i}`);
      blocks.push(
        <h2 key={`h2-${i}`} className="mt-4 first:mt-0 text-base font-semibold text-slate-900">
          {renderInline(trimmed.slice(3))}
        </h2>,
      );
      return;
    }

    if (rawLine.startsWith("  - ") || rawLine.startsWith("    - ")) {
      listItems.push({ text: trimmed.slice(2), nested: true });
      return;
    }

    if (trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
      listItems.push({ text: trimmed.slice(2), nested: false });
      return;
    }

    flushList(`ul-${i}`);
    const isDisclaimer = trimmed.startsWith("*") && trimmed.endsWith("*") && trimmed.length > 10;
    blocks.push(
      <p
        key={`p-${i}`}
        className={
          isDisclaimer
            ? "mt-3 rounded-lg bg-slate-100/80 px-3 py-2 text-[11px] leading-relaxed text-slate-600"
            : "my-1.5 text-sm leading-relaxed text-slate-700"
        }
      >
        {renderInline(trimmed)}
      </p>,
    );
  });

  flushList("ul-end");
  return <div className="space-y-1">{blocks}</div>;
}
