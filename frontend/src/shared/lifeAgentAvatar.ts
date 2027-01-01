import type { AvatarDefinition, AvatarMood, AvatarState, AvatarStateDefinition } from "open-bot-avatar";
import type { VoiceCallState } from "./hooks/useVoiceCall";
import {
  CURIOUS_STATE,
  GREETING_STATE,
  LISTENING_STATE,
  SLEEPY_STATE,
  SPEAKING_STATE,
} from "./lifeAgentAvatarStates";

export const TEDDY_BEAR_AVATAR: AvatarDefinition = {
  version: 1,
  id: "teddy-bear",
  name: "Teddy Bear",
  body: {
    path: "M50 25C59 25 64 29 67 29C67 20 72 13 80 13C88 13 92 19 92 27C92 34 88 39 82 41C86 47 88 53 88 60C88 77 72 87 50 87C28 87 12 77 12 60C12 53 14 47 18 41C12 39 8 34 8 27C8 19 12 13 20 13C28 13 33 20 33 29C36 29 41 25 50 25Z",
  },
  eyes: {
    x: 50,
    y: 54,
    spacing: 18,
    scale: 1.12,
  },
};

export interface AvatarStatusInput {
  sending: boolean;
  voiceCallState: VoiceCallState;
  voiceMessageState: "idle" | "starting" | "recording" | "transcribing";
  isSpeakingPlayback: boolean;
  pendingApprovalsCount: number;
  isGreeting: boolean;
  isSleepy: boolean;
}

export function isSleepyHour(timezone?: string, now = new Date()): boolean {
  let hour = now.getHours();
  if (timezone) {
    try {
      const formatted = new Intl.DateTimeFormat("en-US", {
        hour: "numeric",
        hour12: false,
        timeZone: timezone,
      }).format(now);
      const parsed = Number(formatted);
      if (Number.isFinite(parsed)) hour = parsed % 24;
    } catch {
      // Fall back to device hour if timezone is invalid.
    }
  }
  return hour >= 22 || hour < 6;
}

export function resolveLifeAgentAvatarState({
  sending,
  voiceCallState,
  voiceMessageState,
  isSpeakingPlayback,
  pendingApprovalsCount,
  isGreeting,
  isSleepy,
}: AvatarStatusInput): { state: AvatarState | AvatarStateDefinition; mood: AvatarMood } {
  if (sending || voiceMessageState === "transcribing") {
    return { state: "thinking", mood: "neutral" };
  }
  if (voiceCallState === "live" || isSpeakingPlayback) {
    return { state: SPEAKING_STATE, mood: "happy" };
  }
  if (voiceMessageState === "starting" || voiceMessageState === "recording") {
    return { state: LISTENING_STATE, mood: "neutral" };
  }
  if (voiceCallState === "connecting" || voiceCallState === "waiting_agent") {
    return { state: "waiting", mood: "neutral" };
  }
  if (pendingApprovalsCount > 0) {
    return { state: CURIOUS_STATE, mood: "neutral" };
  }
  if (isGreeting) {
    return { state: GREETING_STATE, mood: "happy" };
  }
  if (isSleepy) {
    return { state: SLEEPY_STATE, mood: "neutral" };
  }
  return { state: "idle", mood: "neutral" };
}
