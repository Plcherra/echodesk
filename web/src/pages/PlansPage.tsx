import { useState } from "react";
import { Banner, ErrorText, LegalLinks } from "../components/ui";
import { useData } from "../lib/data";
import { goTo } from "../lib/navigation";
import {
  formatPlanPrice,
  isAppleBilled,
  planAction,
  PUBLIC_PLANS,
  TRIAL_DAYS,
  TRIAL_MINUTES,
} from "../lib/plans";

export function PlansPage() {
  const data = useData();
  const profile = data.profile;
  const billing = {
    planId: profile?.planId ?? null,
    source: profile?.billingSource ?? "",
    entitled:
      profile?.subscriptionStatus === "active" ||
      profile?.subscriptionStatus === "trialing" ||
      profile?.subscriptionStatus === "grace_period",
  };
  const apple = isAppleBilled(billing.source);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  async function buy(planId: string, action: "Subscribe" | "Upgrade") {
    setBusy(planId);
    setError(null);
    const portal =
      action === "Upgrade" && (profile?.billingSource === "stripe" || profile?.hasStripeCustomer);
    try {
      const url = portal ? await data.openBillingPortal() : await data.startCheckout(planId);
      goTo(url);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : portal
            ? "Could not open the billing portal."
            : "Could not start checkout.",
      );
      setBusy(null);
    }
  }

  return (
    <div className="stack">
      <header className="page-head">
        <div>
          <h1>Plans</h1>
          <p className="lede">
            {apple
              ? "Your subscription is billed by Apple. The current plan is marked below."
              : billing.entitled
                ? "Your current plan is marked below. Upgrade opens the billing portal so Stripe changes this subscription instead of starting a second one."
                : `Every plan starts with ${TRIAL_DAYS} days free and ${TRIAL_MINUTES} call minutes. A card is required. You are not charged until the trial ends.`}
          </p>
        </div>
      </header>
      {apple ? (
        <Banner>
          Manage this subscription in your iPhone's Settings → Subscriptions. EchoDesk on the web
          cannot change an Apple plan, so there is no Stripe checkout here.
        </Banner>
      ) : null}
      <ErrorText>{error}</ErrorText>
      <div className="plans">
        {PUBLIC_PLANS.map((plan) => {
          const action = planAction(plan.id, billing);
          const price = formatPlanPrice(plan.priceCents);
          return (
            <article key={plan.id} className={action === "Current" ? "card plan current" : "card plan"}>
              <h2>{plan.name}</h2>
              <p className="lede">1 month</p>
              <p className="plan-price">
                {price}
                <span style={{ fontSize: "1rem", fontWeight: 600 }}>/month</span>
              </p>
              {!billing.entitled && !apple ? (
                <p>
                  <strong>
                    {TRIAL_DAYS} days free, then {price}/month
                  </strong>
                </p>
              ) : null}
              <p className="lede">{plan.includedMinutes.toLocaleString()} minutes per month</p>
              <p className="lede">{plan.overageLabel} / extra minute</p>
              {action ? (
                <button
                  className="btn"
                  type="button"
                  style={{ marginTop: 16 }}
                  disabled={action === "Current" || busy !== null}
                  onClick={() => {
                    if (action === "Subscribe" || action === "Upgrade") void buy(plan.id, action);
                  }}
                >
                  {busy === plan.id
                    ? action === "Upgrade" &&
                      (profile?.billingSource === "stripe" || profile?.hasStripeCustomer)
                      ? "Opening billing portal…"
                      : "Opening checkout…"
                    : action}
                </button>
              ) : null}
            </article>
          );
        })}
      </div>
      <LegalLinks />
    </div>
  );
}
