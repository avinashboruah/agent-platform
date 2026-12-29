import type { ReminderItem } from "../types";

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

const REMINDER_ALERT_STATUSES = new Set([
  "unknown",
  "blocked",
  "failed",
  "missed_summarized",
  "not_configured",
  "worker_error",
  "test_only",
]);

export function isReminderAlert(reminder: ReminderItem): boolean {
  if (reminder.state === "cancelled" || reminder.notification_status === "cancelled") {
    return false;
  }
  return REMINDER_ALERT_STATUSES.has(reminder.notification_status);
}

export function formatReminderStatus(reminder: ReminderItem): string {
  const base = NOTIFICATION_LABELS[reminder.notification_status] ?? "Notification status unavailable";
  if (reminder.notification_status === "blocked" && reminder.notification_reason === "permission_denied") {
    return `${base} — permission is disabled`;
  }
  return base;
}
