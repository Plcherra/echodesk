import { describe, expect, it } from "vitest";
import { planAction, planIdFromBillingPlan } from "./plans";

describe("planAction", () => {
  it("offers Subscribe when the account has no plan", () => {
    expect(planAction("starter", { planId: null, source: "", entitled: false })).toBe("Subscribe");
    expect(planAction("business", { planId: null, source: "stripe", entitled: false })).toBe(
      "Subscribe",
    );
  });

  it("marks the active plan Current and higher tiers Upgrade", () => {
    const billing = { planId: "growth", source: "stripe", entitled: true };
    expect(planAction("starter", billing)).toBeNull();
    expect(planAction("growth", billing)).toBe("Current");
    expect(planAction("business", billing)).toBe("Upgrade");
  });

  it("shows Current for an Apple plan and no Stripe buy buttons", () => {
    const billing = { planId: "starter", source: "apple", entitled: true };
    expect(planAction("starter", billing)).toBe("Current");
    expect(planAction("growth", billing)).toBeNull();
    expect(planAction("business", billing)).toBeNull();
  });

  it("does not offer Stripe checkout when an Apple subscription has lapsed", () => {
    const billing = { planId: "growth", source: "apple", entitled: false };
    expect(planAction("starter", billing)).toBeNull();
    expect(planAction("growth", billing)).toBeNull();
    expect(planAction("business", billing)).toBeNull();
  });
});

describe("planIdFromBillingPlan", () => {
  it("strips the subscription prefix", () => {
    expect(planIdFromBillingPlan("subscription_business")).toBe("business");
    expect(planIdFromBillingPlan("starter")).toBe("starter");
    expect(planIdFromBillingPlan("")).toBeNull();
  });
});
