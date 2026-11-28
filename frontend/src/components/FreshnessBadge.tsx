"use client";

interface FreshnessBadgeProps {
  freshness: "current" | "delayed" | "stale";
  asOfDate?: string | null;
  source?: string;
}

export function FreshnessBadge({
  freshness,
  asOfDate,
  source = "AMFI India Official Daily NAV",
}: FreshnessBadgeProps) {
  const styles =
    freshness === "current"
      ? "bg-emerald-50 text-emerald-800 ring-emerald-200"
      : freshness === "delayed"
        ? "bg-amber-50 text-amber-800 ring-amber-200"
        : "bg-rose-50 text-rose-800 ring-rose-200";

  const label =
    freshness === "current"
      ? "Current EOD"
      : freshness === "delayed"
        ? "Delayed"
        : "Stale";

  return (
    <span
      title={`Source: ${source}${asOfDate ? ` · As of ${asOfDate}` : ""}`}
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ${styles}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          freshness === "current"
            ? "bg-emerald-600"
            : freshness === "delayed"
              ? "bg-amber-500"
              : "bg-rose-500"
        }`}
      />
      {label}
    </span>
  );
}
