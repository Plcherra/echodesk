import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "./api";
import { DEMO_PROFILE, DEMO_RECEPTIONIST, appleDemoProfile, demoCalls, toSummary } from "./demo";
import { includedMinutesFromSummary, usageMinutesFromSummary } from "./dashboardUsage";
import { planIdFromBillingPlan, subscriptionIsEntitled } from "./plans";
import { requireSupabase, supabase } from "./supabase";
import { useAuth } from "./auth";
import {
  canonicalizeVoicePresetKey,
  defaultHours,
  type CalendarOption,
  type CallDetail,
  type CallSummary,
  type CreateReceptionistInput,
  type DashboardData,
  type BusinessSettings,
  type ServiceItem,
  type OnboardingStatus,
  type Profile,
  type Receptionist,
  type WeeklyHours,
} from "./types";

export type DataApi = {
  demo: boolean;
  profile: Profile | null;
  loading: boolean;
  error: string | null;
  refreshProfile: () => Promise<void>;
  loadDashboard: () => Promise<DashboardData>;
  listReceptionists: () => Promise<Receptionist[]>;
  getReceptionist: (id: string) => Promise<Receptionist>;
  saveReceptionist: (
    id: string,
    patch: Partial<Receptionist> & { bookableHours?: WeeklyHours; clearVoiceClone?: boolean },
  ) => Promise<void>;
  createReceptionist: (input: CreateReceptionistInput) => Promise<{ id: string; phoneNumber: string | null }>;
  listCalls: (
    receptionistId?: string,
    offset?: number,
  ) => Promise<{ calls: CallSummary[]; hasMore: boolean }>;
  getCall: (receptionistId: string, callId: string) => Promise<CallDetail>;
  recordingUrl: (receptionistId: string, callId: string) => Promise<string>;
  onboarding: () => Promise<OnboardingStatus>;
  completeOnboarding: () => Promise<void>;
  loadBusiness: () => Promise<BusinessSettings>;
  saveBusiness: (
    name: string,
    address: string,
    extras?: Partial<
      Pick<BusinessSettings, "walkInPolicy" | "walkInNote" | "serviceRequired" | "defaultAppointmentMinutes">
    >,
  ) => Promise<void>;
  listServices: (receptionistId: string) => Promise<ServiceItem[]>;
  saveService: (
    receptionistId: string,
    service: { id?: string; name: string; durationMinutes: number; priceCents: number | null },
  ) => Promise<void>;
  deleteService: (receptionistId: string, serviceId: string) => Promise<void>;
  startCheckout: (planId: string) => Promise<string>;
  openBillingPortal: () => Promise<string>;
  calendarConnectUrl: () => Promise<string>;
  listCalendars: () => Promise<CalendarOption[]>;
  syncCheckoutSession: (sessionId: string) => Promise<void>;
  deleteAccount: () => Promise<void>;
};

export const DataContext = createContext<DataApi | null>(null);

export function useData(): DataApi {
  const value = useContext(DataContext);
  if (!value) throw new Error("useData must be used inside a data provider");
  return value;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" ? (value as Record<string, unknown>) : {};
}

function str(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function profileFromRow(row: Record<string, unknown>, fallbackEmail: string): Profile {
  const meta = asRecord(row.billing_plan_metadata);
  const included = meta.included_minutes;
  return {
    id: str(row.id),
    email: str(row.email) || fallbackEmail,
    businessName: str(row.business_name),
    businessAddress: str(row.business_address),
    subscriptionStatus: str(row.subscription_status),
    billingPlan: str(row.billing_plan) || null,
    planId: planIdFromBillingPlan(str(row.billing_plan)),
    billingSource: str(meta.billing_source),
    hasStripeCustomer: Boolean(str(row.stripe_customer_id)),
    includedMinutes: typeof included === "number" ? included : null,
    onboardingCompletedAt: str(row.onboarding_completed_at) || null,
    calendarId: str(row.calendar_id) || null,
  };
}

function receptionistFromRow(row: Record<string, unknown>): Receptionist {
  const hours = asRecord(row.bookable_hours);
  const weekly = asRecord(hours.weekly ?? hours);
  const bookableHours = defaultHours();
  for (const key of Object.keys(bookableHours)) {
    const day = asRecord(weekly[key]);
    if (Object.keys(day).length === 0) continue;
    bookableHours[key] = {
      open: Boolean(day.open),
      start: str(day.start) || "09:00",
      end: str(day.end) || "17:00",
    };
  }
  const phone = str(row.inbound_phone_number) || str(row.phone_number) || null;
  return {
    id: str(row.id),
    name: str(row.name) || "Receptionist",
    phoneNumber: phone,
    status: str(row.status) || "active",
    calendarId: str(row.calendar_id) || null,
    mode: str(row.mode) || "personal",
    greeting: str(row.greeting),
    systemPrompt: str(row.system_prompt),
    extraInstructions: str(row.extra_instructions),
    voicePresetKey: canonicalizeVoicePresetKey(str(row.voice_preset_key) || "chirp_hd_kore"),
    voiceCloneId: str(row.voice_clone_id) || null,
    assistantIdentity: str(row.assistant_identity),
    bookableHours,
  };
}

function callFromRow(row: Record<string, unknown>, receptionistId: string): CallDetail {
  return {
    id: str(row.id),
    receptionistId: str(row.receptionist_id) || receptionistId,
    fromNumber: str(row.from_number),
    toNumber: str(row.to_number),
    status: str(row.status),
    startedAt: str(row.started_at) || null,
    durationSeconds: typeof row.duration_seconds === "number" ? row.duration_seconds : 0,
    outcome: str(row.outcome) || null,
    recordingStatus: str(row.recording_status) || null,
    transcript: str(row.transcript),
    recordingUrl: null,
  };
}

async function accessToken(): Promise<string> {
  const client = requireSupabase();
  const { data, error } = await client.auth.getSession();
  if (error) throw error;
  const token = data.session?.access_token;
  if (!token) throw new Error("Your session expired. Sign in again.");
  return token;
}

const RECEPTIONIST_COLUMNS =
  "id, name, phone_number, inbound_phone_number, status, calendar_id, mode, greeting, system_prompt, extra_instructions, voice_preset_key, voice_clone_id, assistant_identity, bookable_hours, deleted_at";

const CALL_PAGE_SIZE = 50;

async function listOwnedReceptionists(userId: string | undefined): Promise<Receptionist[]> {
  if (!userId) return [];
  const client = requireSupabase();
  const { data, error: readError } = await client
    .from("receptionists")
    .select(RECEPTIONIST_COLUMNS)
    .eq("user_id", userId)
    .order("created_at", { ascending: false });
  if (readError) throw readError;
  return (data ?? [])
    .map((row) => asRecord(row))
    .filter((row) => !row.deleted_at)
    .map(receptionistFromRow);
}

export function LiveDataProvider({ children }: { children: ReactNode }) {
  const { session } = useAuth();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function refreshProfile() {
    const client = requireSupabase();
    const user = session?.user;
    if (!user) {
      setProfile(null);
      return;
    }
    try {
      const token = await accessToken();
      await api("/api/mobile/profile/ensure", { method: "POST", body: {}, token });
    } catch {
      // Profile read below still works if the repair endpoint is unavailable.
    }
    const { data, error: readError } = await client
      .from("users")
      .select(
        "id, email, business_name, business_address, subscription_status, billing_plan, billing_plan_metadata, onboarding_completed_at, calendar_id, stripe_customer_id",
      )
      .eq("id", user.id)
      .maybeSingle();
    if (readError) throw readError;
    setProfile(profileFromRow(asRecord(data), user.email ?? ""));
  }

  useEffect(() => {
    let active = true;
    setLoading(true);
    refreshProfile()
      .then(() => {
        if (active) setError(null);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load your account.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
    // refreshProfile closes over the current session.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.user?.id]);

  const value = useMemo<DataApi>(() => {
    return {
      demo: false,
      profile,
      loading,
      error,
      refreshProfile,
      async loadDashboard() {
        const userId = session?.user.id;
        if (!userId) throw new Error("Not signed in.");
        const token = await accessToken();
        const receptionists = await listOwnedReceptionists(session?.user.id);
        let totalCalls = 0;
        let totalMinutes = 0;
        let usageMinutes = 0;
        let includedMinutes = profile?.includedMinutes ?? null;
        let recent: CallSummary[] = [];
        try {
          const summary = await api<Record<string, unknown>>("/api/mobile/dashboard-summary", { token });
          totalCalls = typeof summary.total_calls === "number" ? summary.total_calls : 0;
          totalMinutes = typeof summary.total_minutes === "number" ? summary.total_minutes : 0;
          usageMinutes = usageMinutesFromSummary(summary);
          includedMinutes = includedMinutesFromSummary(summary, includedMinutes);
          const rows = Array.isArray(summary.recent_calls) ? summary.recent_calls : [];
          recent = rows.map((row) => {
            const call = callFromRow(asRecord(row), "");
            return {
              id: call.id,
              receptionistId: call.receptionistId,
              fromNumber: call.fromNumber,
              toNumber: call.toNumber,
              status: call.status,
              startedAt: call.startedAt,
              durationSeconds: call.durationSeconds,
              outcome: call.outcome,
              recordingStatus: call.recordingStatus,
            };
          });
        } catch {
          // Dashboard still renders receptionists if the summary call fails.
        }
        return {
          totalCalls,
          totalMinutes,
          usageMinutes,
          includedMinutes,
          recentCalls: recent,
          receptionists,
        };
      },
      listReceptionists() {
        return listOwnedReceptionists(session?.user.id);
      },
      async getReceptionist(id) {
        const token = await accessToken();
        const row = await api<Record<string, unknown>>(`/api/mobile/receptionists/${id}`, { token });
        const listed = (await listOwnedReceptionists(session?.user.id)).find((item) => item.id === id);
        const fromApi = receptionistFromRow(row);
        return listed ? { ...listed, ...fromApi, bookableHours: listed.bookableHours } : fromApi;
      },
      async saveReceptionist(id, patch) {
        const token = await accessToken();
        const body: Record<string, unknown> = {};
        if ("greeting" in patch) body.greeting = patch.greeting ?? "";
        if ("systemPrompt" in patch) body.system_prompt = patch.systemPrompt ?? "";
        if ("extraInstructions" in patch) body.extra_instructions = patch.extraInstructions ?? "";
        if ("voicePresetKey" in patch) body.voice_preset_key = patch.voicePresetKey;
        if (patch.clearVoiceClone) body.voice_clone_id = null;
        if ("assistantIdentity" in patch) body.assistant_identity = patch.assistantIdentity ?? "";
        if ("mode" in patch) body.mode = patch.mode;
        await api(`/api/mobile/receptionists/${id}`, { method: "PATCH", body, token });
        const client = requireSupabase();
        const extra: Record<string, unknown> = {};
        if (patch.name) extra.name = patch.name;
        if (patch.bookableHours) extra.bookable_hours = { weekly: patch.bookableHours };
        if (Object.keys(extra).length > 0) {
          const { error: writeError } = await client.from("receptionists").update(extra).eq("id", id);
          if (writeError) throw writeError;
        }
      },
      async createReceptionist(input) {
        const token = await accessToken();
        const result = await api<{ id?: string; phoneNumber?: string }>("/api/mobile/receptionists/create", {
          method: "POST",
          token,
          body: {
            name: input.name,
            calendar_id: input.calendarId,
            voice_preset_key: input.voicePresetKey,
            greeting: input.greeting,
            extra_instructions: input.extraInstructions,
            assistant_identity: input.assistantIdentity,
            mode: input.mode,
            bookable_hours: { weekly: input.bookableHours },
            consent: input.consent,
            area_code: input.areaCode || "212",
            services: [],
            staff: [],
          },
        });
        return { id: result.id ?? "", phoneNumber: result.phoneNumber ?? null };
      },
      async listCalls(receptionistId, offset = 0) {
        const token = await accessToken();
        const ids = receptionistId
          ? [receptionistId]
          : (await listOwnedReceptionists(session?.user.id)).map((item) => item.id);
        const groups = await Promise.all(
          ids.map(async (id) => {
            const result = await api<{ calls?: unknown[] }>(
              `/api/mobile/receptionists/${id}/call-history?limit=${CALL_PAGE_SIZE}&offset=${offset}`,
              { token },
            );
            return (result.calls ?? []).map((row) => {
              const call = callFromRow(asRecord(row), id);
              return {
                id: call.id,
                receptionistId: call.receptionistId || id,
                fromNumber: call.fromNumber,
                toNumber: call.toNumber,
                status: call.status,
                startedAt: call.startedAt,
                durationSeconds: call.durationSeconds,
                outcome: call.outcome,
                recordingStatus: call.recordingStatus,
              };
            });
          }),
        );
        const calls = groups.flat().sort((a, b) => (b.startedAt ?? "").localeCompare(a.startedAt ?? ""));
        return { calls, hasMore: groups.some((group) => group.length === CALL_PAGE_SIZE) };
      },
      async getCall(receptionistId, callId) {
        const token = await accessToken();
        const result = await api<{ call?: Record<string, unknown> }>(
          `/api/mobile/receptionists/${receptionistId}/calls/${callId}`,
          { token },
        );
        if (!result.call) throw new Error("Call not found");
        return callFromRow(result.call, receptionistId);
      },
      async recordingUrl(receptionistId, callId) {
        const token = await accessToken();
        const result = await api<{ url?: string }>(
          `/api/mobile/receptionists/${receptionistId}/calls/${callId}/recording-url`,
          { token },
        );
        if (!result.url) throw new Error("Recording is not available.");
        return result.url;
      },
      async onboarding() {
        const token = await accessToken();
        const result = await api<Record<string, unknown>>("/api/mobile/onboarding-status", { token });
        return {
          hasActiveSubscription: Boolean(result.hasActiveSubscription),
          hasCalendar: Boolean(result.hasCalendar),
          hasReceptionist: Boolean(result.hasReceptionist),
          hasBusinessPhoneNumber: Boolean(result.hasBusinessPhoneNumber),
          hasBusinessName: Boolean(result.hasBusinessName) || Boolean(str(result.businessName)),
          businessName: str(result.businessName) || null,
          phoneNumber: str(result.phoneNumber) || null,
          currentStep: str(result.currentStep) || "business_profile",
          receptionistId: str(result.receptionistId) || null,
          onboardingCompletedAt: str(result.onboardingCompletedAt) || null,
        };
      },
      async completeOnboarding() {
        const token = await accessToken();
        await api("/api/mobile/onboarding/complete", { method: "POST", body: {}, token });
        await refreshProfile();
      },
      async loadBusiness() {
        const token = await accessToken();
        const result = await api<Record<string, unknown>>("/api/mobile/settings/business", { token });
        const policy = str(result.walk_in_policy);
        return {
          businessName: str(result.business_name),
          businessAddress: str(result.business_address),
          walkInPolicy: policy === "yes" || policy === "no" || policy === "sometimes" ? policy : "",
          walkInNote: str(result.walk_in_note),
          serviceRequired: Boolean(result.service_required),
          defaultAppointmentMinutes:
            typeof result.default_appointment_minutes === "number"
              ? result.default_appointment_minutes
              : 30,
        };
      },
      async saveBusiness(name, address, extras) {
        const token = await accessToken();
        if (!name.trim()) throw new Error("Business name is required.");
        const body: Record<string, unknown> = {
          business_name: name.trim(),
          business_address: address,
        };
        if (extras && "walkInPolicy" in extras) body.walk_in_policy = extras.walkInPolicy || null;
        if (extras && "walkInNote" in extras) body.walk_in_note = extras.walkInNote || null;
        if (extras && "serviceRequired" in extras) body.service_required = Boolean(extras.serviceRequired);
        if (extras && "defaultAppointmentMinutes" in extras) {
          body.default_appointment_minutes = extras.defaultAppointmentMinutes;
        }
        await api("/api/mobile/settings/business", {
          method: "PATCH",
          token,
          body,
        });
        await refreshProfile();
      },
      async listServices(receptionistId) {
        const client = requireSupabase();
        const { data, error: readError } = await client
          .from("services")
          .select("id, name, duration_minutes, price_cents")
          .eq("receptionist_id", receptionistId)
          .order("name");
        if (readError) throw readError;
        return (data ?? []).map((row) => {
          const item = asRecord(row);
          const price = typeof item.price_cents === "number" ? item.price_cents : null;
          return {
            id: str(item.id),
            name: str(item.name),
            durationMinutes: typeof item.duration_minutes === "number" ? item.duration_minutes : 0,
            priceCents: price && price > 0 ? price : null,
          };
        });
      },
      async saveService(receptionistId, service) {
        const client = requireSupabase();
        const payload = {
          name: service.name.trim(),
          duration_minutes: service.durationMinutes,
          price_cents: service.priceCents && service.priceCents > 0 ? service.priceCents : 0,
        };
        if (!payload.name) throw new Error("Service name is required.");
        if (service.id) {
          const { error: updateError } = await client
            .from("services")
            .update(payload)
            .eq("id", service.id)
            .eq("receptionist_id", receptionistId);
          if (updateError) throw updateError;
          return;
        }
        const { error: insertError } = await client.from("services").insert({
          ...payload,
          receptionist_id: receptionistId,
        });
        if (insertError) throw insertError;
      },
      async deleteService(receptionistId, serviceId) {
        const client = requireSupabase();
        const { error: deleteError } = await client
          .from("services")
          .delete()
          .eq("id", serviceId)
          .eq("receptionist_id", receptionistId);
        if (deleteError) throw deleteError;
      },
      async startCheckout(planId) {
        const token = await accessToken();
        const result = await api<{ url?: string }>("/api/mobile/checkout", {
          method: "POST",
          token,
          body: { plan_id: planId, return_scheme: "web" },
        });
        if (!result.url) throw new Error("Stripe did not return a checkout link.");
        return result.url;
      },
      async openBillingPortal() {
        const token = await accessToken();
        const result = await api<{ url?: string }>("/api/mobile/billing-portal", {
          method: "POST",
          token,
          body: { return_scheme: "web" },
        });
        if (!result.url) throw new Error("Stripe did not return a billing portal link.");
        return result.url;
      },
      async calendarConnectUrl() {
        const token = await accessToken();
        // "dashboard" is a browser return. "onboarding" is reserved for the mobile deep link.
        const result = await api<{ url?: string }>("/api/mobile/google-auth-url?return_to=dashboard", {
          token,
        });
        if (!result.url) throw new Error("Could not start Google Calendar connection.");
        return result.url;
      },
      async listCalendars() {
        const token = await accessToken();
        const result = await api<{ calendars?: Record<string, unknown>[] }>("/api/mobile/google/calendars", {
          token,
        });
        return (result.calendars ?? []).map((row) => ({
          id: str(row.id),
          summary: str(row.summary) || str(row.id),
          primary: Boolean(row.primary),
        }));
      },
      async syncCheckoutSession(sessionId) {
        const token = await accessToken();
        await api("/api/mobile/sync-session", {
          method: "POST",
          token,
          body: { session_id: sessionId },
        });
        await refreshProfile();
      },
      async deleteAccount() {
        const token = await accessToken();
        await api("/api/mobile/account", { method: "DELETE", token });
        if (supabase) await supabase.auth.signOut();
      },
    };
    // refreshProfile is recreated each render and used inside the object.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profile, loading, error, session?.user?.id]);

  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
}

export function DemoDataProvider({ children }: { children: ReactNode }) {
  const [params] = useSearchParams();
  const billingOverride = params.get("billing");
  const [profile, setProfile] = useState<Profile>(
    billingOverride === "apple" ? appleDemoProfile() : DEMO_PROFILE,
  );
  const [receptionists, setReceptionists] = useState<Receptionist[]>([{ ...DEMO_RECEPTIONIST }]);
  const [calls] = useState(demoCalls);

  useEffect(() => {
    setProfile(billingOverride === "apple" ? appleDemoProfile() : DEMO_PROFILE);
  }, [billingOverride]);

  const value = useMemo<DataApi>(
    () => ({
      demo: true,
      profile,
      loading: false,
      error: null,
      async refreshProfile() {},
      async loadDashboard() {
        const entitled = subscriptionIsEntitled(profile.subscriptionStatus);
        const usageMinutes = entitled ? 186 : 0;
        return {
          totalCalls: calls.length,
          totalMinutes: calls.reduce((sum, call) => sum + call.durationSeconds, 0) / 60,
          usageMinutes,
          includedMinutes: profile.includedMinutes,
          recentCalls: calls.map(toSummary),
          receptionists,
        };
      },
      async listReceptionists() {
        return receptionists;
      },
      async getReceptionist(id) {
        const found = receptionists.find((item) => item.id === id);
        if (!found) throw new Error("Receptionist not found");
        return found;
      },
      async saveReceptionist(id, patch) {
        setReceptionists((current) =>
          current.map((item) =>
            item.id === id
              ? { ...item, ...patch, voiceCloneId: patch.clearVoiceClone ? null : item.voiceCloneId }
              : item,
          ),
        );
      },
      async createReceptionist(input) {
        const id = `rec-${Math.random().toString(36).slice(2, 8)}`;
        setReceptionists((current) => [
          {
            id,
            name: input.name,
            phoneNumber: "+12125550199",
            status: "active",
            calendarId: input.calendarId,
            mode: input.mode,
            greeting: input.greeting,
            systemPrompt: "",
            extraInstructions: input.extraInstructions,
            voicePresetKey: input.voicePresetKey,
            voiceCloneId: null,
            assistantIdentity: input.assistantIdentity,
            bookableHours: input.bookableHours,
          },
          ...current,
        ]);
        return { id, phoneNumber: "+12125550199" };
      },
      async listCalls(receptionistId, offset = 0) {
        const rows = calls
          .filter((call) => !receptionistId || call.receptionistId === receptionistId)
          .map(toSummary);
        return { calls: offset > 0 ? [] : rows, hasMore: false };
      },
      async getCall(receptionistId, callId) {
        const found = calls.find(
          (call) => call.id === callId && call.receptionistId === receptionistId,
        );
        if (!found) throw new Error("Call not found");
        return found;
      },
      async recordingUrl(_receptionistId, callId) {
        const found = calls.find((call) => call.id === callId);
        if (!found?.recordingUrl) throw new Error("Recording is not available.");
        return found.recordingUrl;
      },
      async onboarding() {
        return {
          hasActiveSubscription: subscriptionIsEntitled(profile.subscriptionStatus),
          hasCalendar: Boolean(profile.calendarId),
          hasReceptionist: receptionists.length > 0,
          hasBusinessPhoneNumber: receptionists.some((item) => item.phoneNumber),
          hasBusinessName: Boolean(profile.businessName.trim()),
          businessName: profile.businessName || null,
          phoneNumber: receptionists[0]?.phoneNumber ?? null,
          currentStep: "done",
          receptionistId: receptionists[0]?.id ?? null,
          onboardingCompletedAt: profile.onboardingCompletedAt,
        };
      },
      async completeOnboarding() {
        setProfile((current) => ({
          ...current,
          onboardingCompletedAt: new Date().toISOString(),
        }));
      },
      async loadBusiness() {
        return {
          businessName: profile.businessName,
          businessAddress: profile.businessAddress,
          walkInPolicy: "no",
          walkInNote: "",
          serviceRequired: false,
          defaultAppointmentMinutes: 30,
        };
      },
      async saveBusiness(name, address) {
        if (!name.trim()) throw new Error("Business name is required.");
        setProfile((current) => ({
          ...current,
          businessName: name,
          businessAddress: address,
        }));
      },
      async listServices() {
        return [
          { id: "svc-standard", name: "Standard visit", durationMinutes: 30, priceCents: 4000 },
          { id: "svc-extended", name: "Extended visit", durationMinutes: 90, priceCents: 12000 },
          { id: "svc-consult", name: "Short consult", durationMinutes: 15, priceCents: null },
        ];
      },
      async saveService() {},
      async deleteService() {},
      async startCheckout() {
        throw new Error("Checkout is disabled in the sample preview.");
      },
      async openBillingPortal() {
        throw new Error("The billing portal is disabled in the sample preview.");
      },
      async calendarConnectUrl() {
        throw new Error("Google Calendar connection is disabled in the sample preview.");
      },
      async listCalendars() {
        return [{ id: "primary", summary: "Maple & Co. calendar", primary: true }];
      },
      async syncCheckoutSession() {},
      async deleteAccount() {
        throw new Error("Account deletion is disabled in the sample preview.");
      },
    }),
    [profile, receptionists, calls],
  );

  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
}
