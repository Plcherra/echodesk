import { describe, expect, it } from "vitest";
import { includedMinutesFromSummary, usageMinutesFromSummary } from "./dashboardUsage";

describe("usageMinutesFromSummary", () => {
  it("uses user_plans usage even when it is 0 after a reset", () => {
    expect(
      usageMinutesFromSummary({
        usage_source: "user_plans",
        usage_minutes_realtime: 0,
        allocated_minutes: 750,
      }),
    ).toBe(0);
  });

  it("uses user_plans usage when minutes have been consumed", () => {
    expect(
      usageMinutesFromSummary({
        usage_source: "user_plans",
        usage_minutes_realtime: 12.5,
      }),
    ).toBe(12.5);
  });

  it("falls back to a numeric realtime value from older backends", () => {
    expect(usageMinutesFromSummary({ usage_minutes_realtime: 0 })).toBe(0);
    expect(usageMinutesFromSummary({ usage_minutes_realtime: 40 })).toBe(40);
  });

  it("returns 0 when the summary has no usage field", () => {
    expect(usageMinutesFromSummary({})).toBe(0);
    expect(usageMinutesFromSummary(null)).toBe(0);
  });
});

describe("includedMinutesFromSummary", () => {
  it("prefers allocated minutes from user_plans over stale metadata", () => {
    expect(
      includedMinutesFromSummary(
        { usage_source: "user_plans", allocated_minutes: 750 },
        250,
      ),
    ).toBe(750);
  });

  it("keeps the metadata fallback when allocated minutes are missing", () => {
    expect(includedMinutesFromSummary({ allocated_minutes: null }, 250)).toBe(250);
    expect(includedMinutesFromSummary({}, 250)).toBe(250);
  });
});
