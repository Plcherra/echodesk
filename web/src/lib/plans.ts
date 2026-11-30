export type PlanId = "starter" | "growth" | "business";

export type PublicPlan = {
  id: PlanId;
  name: string;
  priceCents: number;
  includedMinutes: number;
  overageLabel: string;
};

/** Stripe catalog. Matches backend `stripe_plans.PLAN_DEFS` and the iOS plans. */
export const PUBLIC_PLANS: PublicPlan[] = [
  {
    id: "starter",
    name: "Starter",
    priceCents: 6900,
    includedMinutes: 250,
    overageLabel: "$0.25",
  },
  {
    id: "growth",
    name: "Growth",
    priceCents: 14900,
    includedMinutes: 750,
    overageLabel: "$0.20",
  },
  {
    id: "business",
    name: "Business",
    priceCents: 24900,
    includedMinutes: 1500,
    overageLabel: "$0.18",
  },
];

const RANK: Record<string, number> = {
  starter: 0,
  growth: 1,
  business: 2,
};

export const TRIAL_DAYS = 14;
export const TRIAL_MINUTES = 50;

export type PlanBilling = {
  planId: string | null;
  source: string;
  entitled: boolean;
};

export type PlanAction = "Current" | "Upgrade" | "Subscribe";

export function isAppleBilled(source: string | null | undefined): boolean {
  return (source ?? "").trim().toLowerCase() === "apple";
}

/** `subscription_growth` -> `growth`. */
export function planIdFromBillingPlan(billingPlan: string | null | undefined): string | null {
  const raw = (billingPlan ?? "").trim();
  if (!raw) return null;
  const prefix = "subscription_";
  return raw.startsWith(prefix) ? raw.slice(prefix.length) : raw;
}

export function formatPlanPrice(cents: number): string {
  return `$${(cents / 100).toFixed(0)}`;
}

/**
 * Button label for a plan card.
 * Apple-billed accounts only get "Current" on the active plan. They never see
 * a Stripe Subscribe or Upgrade button.
 */
export function planAction(planId: string, billing: PlanBilling): PlanAction | null {
  if (isAppleBilled(billing.source)) {
    if (billing.entitled && planId === billing.planId) return "Current";
    return null;
  }
  if (billing.entitled && planId === billing.planId) return "Current";
  if (!billing.entitled || !billing.planId) return "Subscribe";
  if ((RANK[planId] ?? -1) > (RANK[billing.planId] ?? -1)) return "Upgrade";
  return null;
}

export function subscriptionIsEntitled(status: string | null | undefined): boolean {
  switch ((status ?? "").toLowerCase()) {
    case "active":
    case "trialing":
    case "grace_period":
      return true;
    default:
      return false;
  }
}
