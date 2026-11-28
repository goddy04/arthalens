import { describe, expect, it } from "vitest";
import { formatINR } from "./formatters";

describe("formatINR", () => {
  it("formats Indian lakhs and crores cleanly", () => {
    expect(formatINR("125000")).toBe("₹1,25,000");
    expect(formatINR("12500000")).toBe("₹1,25,00,000");
  });

  it("supports decimal precision when requested", () => {
    expect(formatINR("42183.55", { showDecimals: true })).toBe("₹42,183.55");
  });

  it("masks amounts when privacy mode is enabled", () => {
    expect(formatINR("500000", { masked: true })).toBe("₹ •••••");
  });

  it("never fabricates zero for missing values", () => {
    expect(formatINR(null)).toBe("Unavailable");
    expect(formatINR(undefined)).toBe("Unavailable");
    expect(formatINR("not-a-number")).toBe("Unavailable");
  });
});
