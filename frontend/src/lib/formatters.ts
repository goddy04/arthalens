/**
 * Indian financial formatting utilities (en-IN).
 *
 * Uses lakh/crore grouping (e.g., ₹1,25,000) and supports decimal strings
 * returned from the backend to avoid floating-point rounding drift.
 */

const INR_FORMATTER = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 2,
});

const INR_WHOLE_FORMATTER = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

export function formatINR(
  value: string | number | null | undefined,
  options: { showDecimals?: boolean; masked?: boolean } = {},
): string {
  if (options.masked) {
    return "₹ •••••";
  }
  if (value === null || value === undefined || value === "") {
    return "Unavailable";
  }
  const numeric = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(numeric)) {
    return "Unavailable";
  }
  return options.showDecimals
    ? INR_FORMATTER.format(numeric)
    : INR_WHOLE_FORMATTER.format(numeric);
}
