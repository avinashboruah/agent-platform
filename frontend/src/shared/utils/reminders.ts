import type { PendingApproval, ReminderItem } from "../types";

export const NOTIFICATION_LABELS: Record<string, string> = {
  scheduled: "Scheduled",
  claimed: "Preparing to send",
  dispatching: "Sending notification",
  accepted: "Accepted by provider (delivery not confirmed)",
  delivered: "Notification delivered",
  failed: "Notification failed",
  unknown: "Delivery uncertain — not resent",
  missed_summarized: "Missed while notifications were inactive",
  blocked: "Notification blocked",
  skipped: "Notification skipped",
  not_configured: "Notifications not configured",
  worker_error: "Notification worker needs attention",
  test_only: "Test reminder — recreate to enable notifications",
  cancelled: "Cancelled",
  paused: "Paused",
};

export const ATTENTION_STATUSES = new Set([
  "unknown",
  "blocked",
  "not_configured",
  "worker_error",
  "test_only",
]);

export const PAST_STATUSES = new Set([
  "accepted",
  "delivered",
  "failed",
  "cancelled",
  "skipped",
  "missed_summarized",
]);

const REMINDER_ALERT_STATUSES = new Set([
  "unknown",
  "blocked",
  "failed",
  "missed_summarized",
  "not_configured",
  "worker_error",
  "test_only",
]);

export type ReminderSection = "attention" | "upcoming" | "past";

export function classifyReminder(reminder: ReminderItem): ReminderSection {
  if (reminder.state === "cancelled" || reminder.notification_status === "cancelled") {
    return "past";
  }
  if (ATTENTION_STATUSES.has(reminder.notification_status)) {
    return "attention";
  }
  if (PAST_STATUSES.has(reminder.notification_status)) {
    return "past";
  }
  return "upcoming";
}

export function canCancelReminder(reminder: ReminderItem): boolean {
  if (reminder.state === "cancelled" || reminder.notification_status === "cancelled") {
    return false;
  }
  // Daily reminders can always be cancelled to stop future occurrences.
  if (reminder.recurrence === "daily") {
    return true;
  }
  // One-time reminders can only be cancelled before sending starts.
  return (
    reminder.notification_status !== "dispatching" &&
    reminder.notification_status !== "unknown" &&
    !PAST_STATUSES.has(reminder.notification_status)
  );
}

export function canDismissReminder(reminder: ReminderItem): boolean {
  if (reminder.state === "cancelled" || reminder.notification_status === "cancelled") {
    return true;
  }
  if (reminder.recurrence === "daily") {
    return false;
  }
  return (
    PAST_STATUSES.has(reminder.notification_status) ||
    reminder.notification_status === "unknown" ||
    reminder.notification_status === "blocked"
  );
}

export function reminderCancelNote(reminder: ReminderItem): string | null {
  if (reminder.notification_status !== "dispatching") {
    return null;
  }
  return reminder.recurrence === "daily"
    ? "Sending started — cancelling stops future occurrences."
    : "Sending started — cancellation can no longer reliably stop this alert.";
}

export function isReminderAlert(reminder: ReminderItem): boolean {
  if (reminder.state === "cancelled" || reminder.notification_status === "cancelled") {
    return false;
  }
  return REMINDER_ALERT_STATUSES.has(reminder.notification_status);
}

export function formatReminderStatus(reminder: ReminderItem): string {
  const base = NOTIFICATION_LABELS[reminder.notification_status] ?? "Notification status unavailable";
  if (
    reminder.notification_status === "blocked" &&
    reminder.notification_reason === "permission_denied"
  ) {
    return `${base} — permission is disabled`;
  }
  return base;
}

export function formatShortTime(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function summarizeApproval(approval: PendingApproval): string {
  const title = typeof approval.args?.title === "string" ? approval.args.title : null;
  const scheduled =
    typeof approval.args?.scheduled_for === "string"
      ? formatShortTime(approval.args.scheduled_for)
      : null;
  if (approval.tool_name === "tasks.create") {
    return title ? `Save task “${title}”` : "Save a new task";
  }
  if (approval.tool_name === "reminders.create") {
    if (title && scheduled) return `Set reminder “${title}” for ${scheduled}`;
    return title ? `Set reminder “${title}”` : "Set a new reminder";
  }
  if (approval.tool_name === "tasks.update") {
    return title ? `Update task “${title}”` : "Update a task";
  }
  if (approval.tool_name === "tasks.complete") {
    return "Mark a task complete";
  }
  if (approval.tool_name === "tasks.delete") {
    return "Delete a task";
  }
  return `Run ${approval.tool_name}`;
}
