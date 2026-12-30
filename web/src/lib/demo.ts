import demoRecordingUrl from "../assets/demo-recording.wav";
import { defaultHours, type CallDetail, type CallSummary, type Profile, type Receptionist } from "./types";

export const DEMO_PROFILE: Profile = {
  id: "demo-user",
  email: "owner@mapleandco.example",
  businessName: "Maple & Co.",
  businessAddress: "18 Grove Street, Brooklyn, NY",
  subscriptionStatus: "active",
  billingPlan: "subscription_growth",
  planId: "growth",
  billingSource: "stripe",
  hasStripeCustomer: true,
  includedMinutes: 750,
  onboardingCompletedAt: "2026-11-02T15:00:00Z",
  calendarId: "owner@mapleandco.example",
};

export function appleDemoProfile(): Profile {
  return {
    ...DEMO_PROFILE,
    billingPlan: "subscription_starter",
    planId: "starter",
    billingSource: "apple",
    hasStripeCustomer: false,
    includedMinutes: 250,
    subscriptionStatus: "active",
  };
}

export const DEMO_RECEPTIONIST: Receptionist = {
  id: "rec-maple",
  name: "Ava",
  phoneNumber: "+12125550148",
  status: "active",
  calendarId: "owner@mapleandco.example",
  mode: "business",
  greeting: "Thanks for calling Maple & Co. This is Ava. How can I help you today?",
  systemPrompt: "You book haircuts, color, and consultations. Confirm the service, the stylist if they have one, and the time.",
  extraInstructions: "Last appointment starts at 6pm. Mention street parking on Grove.",
  voicePresetKey: "chirp_hd_aoede",
  voiceCloneId: null,
  assistantIdentity: "Ava at Maple & Co.",
  bookableHours: defaultHours(),
};

const CALLS: CallDetail[] = [
  {
    id: "call-2041",
    receptionistId: "rec-maple",
    fromNumber: "+17185550110",
    toNumber: "+12125550148",
    status: "completed",
    startedAt: "2026-11-28T18:42:00Z",
    durationSeconds: 146,
    outcome: "Booked",
    recordingStatus: "available",
    transcript: [
      "Caller: Hi, I need a haircut this Thursday if you have anything after 2.",
      "Ava: I can do Thursday at 2:30 with Jordan, or 4:00 with Sam. Which works better?",
      "Caller: 2:30 is perfect.",
      "Ava: You're booked for Thursday at 2:30 with Jordan. I'll text a confirmation to this number.",
    ].join("\n"),
    recordingUrl: demoRecordingUrl,
  },
  {
    id: "call-2036",
    receptionistId: "rec-maple",
    fromNumber: "+19175550177",
    toNumber: "+12125550148",
    status: "completed",
    startedAt: "2026-11-27T14:05:00Z",
    durationSeconds: 72,
    outcome: "Message",
    recordingStatus: "available",
    transcript: [
      "Caller: Can you tell Jordan I need to move Friday's color to next week?",
      "Ava: I'll pass that along and have the studio text you with the new time.",
    ].join("\n"),
    recordingUrl: demoRecordingUrl,
  },
];

export function demoCalls(): CallDetail[] {
  return CALLS.map((call) => ({ ...call }));
}

export function toSummary(call: CallDetail): CallSummary {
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
}
