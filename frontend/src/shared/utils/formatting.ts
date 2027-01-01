import type { CalendarEventItem, ChatMessage, ConversationTurn } from "../types";

export const CALENDAR_START_HOUR = 6;
export const CALENDAR_END_HOUR = 22;
export const CALENDAR_HOUR_HEIGHT = 56;
export const CALENDAR_HOURS = Array.from(
  { length: CALENDAR_END_HOUR - CALENDAR_START_HOUR + 1 },
  (_, i) => CALENDAR_START_HOUR + i,
);
export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;

export function timeNow(): string {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function getTimeGreeting(
  preferredName?: string | null,
  timezone?: string,
  now = new Date(),
): { heading: string; subtitle: string } {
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
  const name = preferredName?.trim();
  const base =
    hour >= 5 && hour < 12
      ? { title: "Good morning", subtitle: "What matters most today?" }
      : hour >= 12 && hour < 17
        ? { title: "Good afternoon", subtitle: "What's next on your list?" }
        : { title: "Good evening", subtitle: "Wrapping up or planning tomorrow?" };
  return {
    heading: name ? `${base.title}, ${name}` : base.title,
    subtitle: base.subtitle,
  };
}

export function toIsoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function todayIsoDate(): string {
  return toIsoDate(new Date());
}

/**
 * Convert a local YYYY-MM-DDTHH:MM string into a UTC ISO timestamp, rejecting
 * non-existent local times (for example during a spring-forward DST gap).
 */
export function localDateTimeToIso(localDateTime: string): string {
  const localTime = new Date(localDateTime);
  const expectedHour = Number(localDateTime.slice(11, 13));
  const expectedMinute = Number(localDateTime.slice(14, 16));
  if (
    Number.isNaN(localTime.getTime()) ||
    localTime.getHours() !== expectedHour ||
    localTime.getMinutes() !== expectedMinute
  ) {
    throw new Error("Choose a valid time in your device's time zone.");
  }
  return localTime.toISOString();
}

export function formatHour(hour: number): string {
  const suffix = hour >= 12 ? "PM" : "AM";
  const display = hour % 12 === 0 ? 12 : hour % 12;
  return `${display} ${suffix}`;
}

export function formatCalendarTimeShort(iso: string): string {
  if (!iso.includes("T")) return "All day";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

export function startOfWeekMonday(d: Date): Date {
  const copy = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const day = copy.getDay();
  const diff = day === 0 ? -6 : 1 - day;
  copy.setDate(copy.getDate() + diff);
  return copy;
}

export function eventPosition(ev: CalendarEventItem): { top: number; height: number } | null {
  if (!ev.start.includes("T") || !ev.end.includes("T")) return null;
  const s = new Date(ev.start);
  const e = new Date(ev.end);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return null;
  const startMin = s.getHours() * 60 + s.getMinutes();
  const endMin = Math.max(startMin + 25, e.getHours() * 60 + e.getMinutes());
  const windowStart = CALENDAR_START_HOUR * 60;
  const windowEnd = (CALENDAR_END_HOUR + 1) * 60;
  const clampedStart = Math.max(windowStart, startMin);
  const clampedEnd = Math.min(windowEnd, endMin);
  if (clampedEnd <= clampedStart) return null;
  return {
    top: ((clampedStart - windowStart) / 60) * CALENDAR_HOUR_HEIGHT,
    height: Math.max(24, ((clampedEnd - clampedStart) / 60) * CALENDAR_HOUR_HEIGHT),
  };
}

export function turnsToMessages(turns: ConversationTurn[]): ChatMessage[] {
  const out: ChatMessage[] = [];
  for (const t of turns) {
    const ts = new Date(t.created_at).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
    out.push({
      id: `u-${t.turn_id}`,
      role: "user",
      text: t.user_text,
      mode: t.mode,
      timestamp: ts,
    });
    if (t.status === "processing") {
      out.push({
        id: `a-${t.turn_id}`,
        role: "assistant",
        text: "Still processing…",
        mode: t.mode,
        status: t.status,
        timestamp: ts,
      });
    } else if (t.assistant_reply !== null) {
      out.push({
        id: `a-${t.turn_id}`,
        role: t.status === "failed" ? "error" : "assistant",
        text: t.assistant_reply,
        mode: t.mode,
        status: t.status,
        used_skill: t.used_skill,
        suggested_tasks: t.suggested_tasks,
        suggested_reminders: t.suggested_reminders,
        approval_id: t.approval_id,
        revision: t.approval_revision,
        timestamp: ts,
      });
    }
  }
  return out;
}
