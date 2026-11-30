import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { DataContext, type DataApi } from "../lib/data";
import { appleDemoProfile, DEMO_PROFILE } from "../lib/demo";
import { goTo } from "../lib/navigation";
import { PlansPage } from "./PlansPage";

vi.mock("../lib/navigation", () => ({ goTo: vi.fn() }));

function renderPlans(
  profile: DataApi["profile"],
  actions: Partial<Pick<DataApi, "startCheckout" | "openBillingPortal">> = {},
) {
  const value = {
    demo: true,
    profile,
    loading: false,
    error: null,
    startCheckout: actions.startCheckout ?? (async () => "https://checkout.example"),
    openBillingPortal: actions.openBillingPortal ?? (async () => "https://billing.example"),
  } as unknown as DataApi;
  return render(
    <MemoryRouter>
      <DataContext.Provider value={value}>
        <PlansPage />
      </DataContext.Provider>
    </MemoryRouter>,
  );
}

describe("PlansPage", () => {
  it("marks the Stripe plan Current and offers Upgrade on a higher tier", () => {
    renderPlans(DEMO_PROFILE);
    expect(screen.getByRole("button", { name: "Current" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Upgrade" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "Subscribe" })).not.toBeInTheDocument();
  });

  it("keeps Apple subscribers on Current with no Stripe buy buttons", () => {
    renderPlans(appleDemoProfile());
    expect(screen.getByRole("button", { name: "Current" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Upgrade" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Subscribe" })).not.toBeInTheDocument();
    expect(screen.getByText(/iPhone's Settings/)).toBeInTheDocument();
  });

  it("opens the billing portal for an existing Stripe subscription", async () => {
    const startCheckout = vi.fn(async () => "https://checkout.example");
    const openBillingPortal = vi.fn(async () => "https://billing.example");
    renderPlans(DEMO_PROFILE, { startCheckout, openBillingPortal });
    fireEvent.click(screen.getByRole("button", { name: "Upgrade" }));
    await waitFor(() => expect(goTo).toHaveBeenCalledWith("https://billing.example"));
    expect(openBillingPortal).toHaveBeenCalled();
    expect(startCheckout).not.toHaveBeenCalled();
  });

  it("uses checkout when an entitled account has no Stripe customer yet", async () => {
    const startCheckout = vi.fn(async () => "https://checkout.example");
    const openBillingPortal = vi.fn(async () => "https://billing.example");
    renderPlans(
      { ...DEMO_PROFILE, billingSource: "", hasStripeCustomer: false, planId: "starter" },
      { startCheckout, openBillingPortal },
    );
    const upgrades = screen.getAllByRole("button", { name: "Upgrade" });
    fireEvent.click(upgrades[upgrades.length - 1]);
    await waitFor(() => expect(goTo).toHaveBeenCalledWith("https://checkout.example"));
    expect(startCheckout).toHaveBeenCalledWith("business");
    expect(openBillingPortal).not.toHaveBeenCalled();
  });
});
