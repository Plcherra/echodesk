import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { DataContext, type DataApi } from "../lib/data";
import { appleDemoProfile, DEMO_PROFILE } from "../lib/demo";
import { PlansPage } from "./PlansPage";

function renderPlans(profile: DataApi["profile"]) {
  const value = {
    demo: true,
    profile,
    loading: false,
    error: null,
    startCheckout: async () => "https://checkout.example",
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
});
