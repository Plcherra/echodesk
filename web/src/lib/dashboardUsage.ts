/** Resolve "Minutes this period" from /api/mobile/dashboard-summary. */

export type DashboardSummaryUsage = {
  usage_minutes_realtime?: unknown;
  usage_source?: unknown;
  allocated_minutes?: unknown;
};

export function userPlansUsageIsAuthoritative(summary: DashboardSummaryUsage | null | undefined): boolean {
  return summary?.usage_source === "user_plans" && typeof summary.usage_minutes_realtime === "number";
}

export function usageMinutesFromSummary(summary: DashboardSummaryUsage | null | undefined): number {
  if (userPlansUsageIsAuthoritative(summary) && typeof summary?.usage_minutes_realtime === "number") {
    return summary.usage_minutes_realtime;
  }
  // Older backends always sent a number (0 when user_plans was missing). Keep that
  // path so Stripe/PAYG dashboards still render if usage_source is absent.
  if (typeof summary?.usage_minutes_realtime === "number") {
    return summary.usage_minutes_realtime;
  }
  return 0;
}

export function includedMinutesFromSummary(
  summary: DashboardSummaryUsage | null | undefined,
  fallback: number | null,
): number | null {
  const allocated = summary?.allocated_minutes;
  if (typeof allocated === "number" && allocated > 0) {
    return allocated;
  }
  return fallback;
}
