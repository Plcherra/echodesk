export type Profile = {
  id: string;
  email: string;
  businessName: string;
  businessAddress: string;
  subscriptionStatus: string;
  billingPlan: string | null;
  planId: string | null;
  billingSource: string;
  /** True when users.stripe_customer_id is set. Upgrades must use the billing portal. */
  hasStripeCustomer: boolean;
  includedMinutes: number | null;
  onboardingCompletedAt: string | null;
  calendarId: string | null;
};

export type Receptionist = {
  id: string;
  name: string;
  phoneNumber: string | null;
  status: string;
  calendarId: string | null;
  mode: string;
  greeting: string;
  systemPrompt: string;
  extraInstructions: string;
  voicePresetKey: string;
  voiceCloneId: string | null;
  assistantIdentity: string;
  bookableHours: WeeklyHours;
};

export type DayHours = { open: boolean; start: string; end: string };
export type WeeklyHours = Record<string, DayHours>;

export type CallSummary = {
  id: string;
  receptionistId: string;
  fromNumber: string;
  toNumber: string;
  status: string;
  startedAt: string | null;
  durationSeconds: number;
  outcome: string | null;
  recordingStatus: string | null;
};

export type CallDetail = CallSummary & {
  transcript: string;
  recordingUrl: string | null;
};

export type DashboardData = {
  totalCalls: number;
  totalMinutes: number;
  usageMinutes: number;
  includedMinutes: number | null;
  recentCalls: CallSummary[];
  receptionists: Receptionist[];
};

export type OnboardingStatus = {
  hasActiveSubscription: boolean;
  hasCalendar: boolean;
  hasReceptionist: boolean;
  hasBusinessPhoneNumber: boolean;
  hasBusinessName: boolean;
  businessName: string | null;
  phoneNumber: string | null;
  currentStep: string;
  receptionistId: string | null;
  onboardingCompletedAt: string | null;
};

export type WalkInPolicy = "yes" | "no" | "sometimes" | "";

export type BusinessSettings = {
  businessName: string;
  businessAddress: string;
  walkInPolicy: WalkInPolicy;
  walkInNote: string;
  serviceRequired: boolean;
  defaultAppointmentMinutes: number;
};

export type ServiceItem = {
  id: string;
  name: string;
  durationMinutes: number;
  priceCents: number | null;
};

export type CalendarOption = { id: string; summary: string; primary: boolean };

export type CreateReceptionistInput = {
  name: string;
  calendarId: string;
  voicePresetKey: string;
  greeting: string;
  extraInstructions: string;
  assistantIdentity: string;
  mode: string;
  bookableHours: WeeklyHours;
  consent: boolean;
  areaCode: string;
};

export const WEEKDAYS = [
  ["mon", "Monday"],
  ["tue", "Tuesday"],
  ["wed", "Wednesday"],
  ["thu", "Thursday"],
  ["fri", "Friday"],
  ["sat", "Saturday"],
  ["sun", "Sunday"],
] as const;

/** Matches backend `normalize_bookable_hours`: an all-closed week is rejected and ignored. */
export function bookableHoursError(hours: WeeklyHours): string | null {
  const openDays = Object.values(hours).filter((day) => day.open);
  if (openDays.length === 0) {
    return "At least one day must be open. Closing every day is ignored, and weekday hours stay bookable.";
  }
  for (const day of openDays) {
    if (!/^\d{2}:\d{2}/.test(day.start) || !/^\d{2}:\d{2}/.test(day.end)) {
      return "Each open day needs a start and end time.";
    }
  }
  return null;
}

export function defaultHours(): WeeklyHours {
  const hours: WeeklyHours = {};
  for (const [key] of WEEKDAYS) {
    const weekday = key !== "sat" && key !== "sun";
    hours[key] = { open: weekday, start: "09:00", end: "17:00" };
  }
  return hours;
}

export const VOICE_PRESETS = [
  { key: "chirp_hd_aoede", label: "Natural Female — Aoede" },
  { key: "chirp_hd_kore", label: "Natural Female — Kore" },
  { key: "chirp_hd_leda", label: "Natural Female — Leda" },
  { key: "chirp_hd_zephyr", label: "Natural Female — Zephyr" },
  { key: "chirp_hd_charon", label: "Natural Male — Charon" },
  { key: "chirp_hd_orus", label: "Natural Male — Orus" },
  { key: "chirp_hd_puck", label: "Natural Male — Puck" },
  { key: "chirp_hd_fenrir", label: "Natural Male — Fenrir" },
] as const;

const LEGACY_PRESET_TO_CHIRP: Record<string, string> = {
  friendly_warm: "chirp_hd_aoede",
  professional_calm: "chirp_hd_kore",
  premium_concierge: "chirp_hd_charon",
  energetic_upbeat: "chirp_hd_puck",
  confident_clear: "chirp_hd_fenrir",
};

export function canonicalizeVoicePresetKey(key: string | null | undefined): string {
  const raw = (key || "").trim();
  if (VOICE_PRESETS.some((preset) => preset.key === raw)) return raw;
  return LEGACY_PRESET_TO_CHIRP[raw] || "chirp_hd_kore";
}
