import { describe, expect, it } from "vitest";
import { bookableHoursError, defaultHours } from "./types";

describe("bookableHoursError", () => {
  it("accepts the default weekday schedule", () => {
    expect(bookableHoursError(defaultHours())).toBeNull();
  });

  it("rejects a week with every day closed", () => {
    const hours = defaultHours();
    for (const day of Object.values(hours)) day.open = false;
    expect(bookableHoursError(hours)).toMatch(/at least one day/i);
  });
});
