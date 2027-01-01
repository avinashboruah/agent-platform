import { AlertTriangle, Check, ShieldAlert, X } from "lucide-react";
import {
  canDismissReminder,
  formatReminderStatus,
  summarizeApproval,
} from "../shared/utils/reminders";
import type { PendingApproval, ReminderItem } from "../shared/types";

interface ApprovalsViewProps {
  approvals: PendingApproval[];
  reminderAlerts: ReminderItem[];
  onDecide: (approvalId: string, revision: number, decision: "approve" | "decline") => Promise<void>;
  onDismissReminder: (reminderId: string) => Promise<void>;
  onOpenPlans: () => void;
}

export function ApprovalsView({
  approvals,
  reminderAlerts,
  onDecide,
  onDismissReminder,
  onOpenPlans,
}: ApprovalsViewProps) {
  const hasAnything = approvals.length > 0 || reminderAlerts.length > 0;

  return (
    <div className="px-4 py-5 md:p-6 max-w-3xl mx-auto space-y-6">
      {!hasAnything ? (
        <div className="py-12 px-4 text-center rounded-2xl border border-dashed border-app-border bg-app-deep/55 text-sm text-app-text-muted">
          You&apos;re all caught up. No pending approvals or reminder alerts.
        </div>
      ) : (
        <>
          {approvals.length > 0 && (
            <section className="space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-app-accent">
                <ShieldAlert className="h-4 w-4 shrink-0" />
                <span>Needs your decision ({approvals.length})</span>
              </div>
              <div className="divide-y divide-app-border border-t border-b border-app-border">
                {approvals.map((a) => (
                  <div key={a.approval_id} className="py-4 space-y-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-app-text" dir="auto">
                          {summarizeApproval(a)}
                        </div>
                        <div className="text-xs text-app-text-muted mt-0.5">
                          Action: {a.tool_name}
                        </div>
                      </div>
                      <span className="text-xs text-app-text-muted tabular-nums shrink-0">
                        Revision {a.revision}
                      </span>
                    </div>
                    <details className="rounded-lg bg-app-deep border border-app-border px-3 py-2 text-xs text-app-text-soft">
                      <summary className="cursor-pointer text-app-text-soft hover:text-app-text select-none">
                        View technical details
                      </summary>
                      <pre className="mt-2 overflow-x-auto text-[11px] leading-relaxed">
                        {JSON.stringify(a.args, null, 2)}
                      </pre>
                    </details>
                    <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-app-text-muted">
                      <span>Account: {a.account_id}</span>
                      <span>Source: {a.sources.join(", ")}</span>
                      <span className="tabular-nums">Expires: {a.expires_at}</span>
                    </div>
                    <div className="flex gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => onDecide(a.approval_id, a.revision, "approve")}
                        className="flex-1 sm:flex-none min-h-[40px] inline-flex items-center justify-center gap-1.5 rounded-xl bg-app-accent hover:bg-app-accent-hover px-4 text-xs font-semibold text-app-accent-ink transition"
                      >
                        <Check className="h-3.5 w-3.5" />
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => onDecide(a.approval_id, a.revision, "decline")}
                        className="flex-1 sm:flex-none min-h-[40px] inline-flex items-center justify-center gap-1.5 rounded-xl border border-app-border bg-app-surface hover:border-app-brand px-4 text-xs font-medium text-app-text-soft transition"
                      >
                        <X className="h-3.5 w-3.5" />
                        Decline
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {reminderAlerts.length > 0 && (
            <section className="space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2 text-sm font-semibold text-app-accent">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>Reminder alerts ({reminderAlerts.length})</span>
                </div>
                <button
                  type="button"
                  onClick={onOpenPlans}
                  className="text-xs font-medium text-app-text-soft hover:text-app-accent transition"
                >
                  Open Reminders
                </button>
              </div>
              <ul className="divide-y divide-app-border border-t border-b border-app-border">
                {reminderAlerts.map((r) => (
                  <li key={r.reminder_id} className="py-3.5 flex items-start justify-between gap-4">
                    <div className="min-w-0">
                      <div className="text-sm text-app-text truncate" dir="auto">
                        {r.title}
                      </div>
                      <div className="text-xs text-app-text-muted tabular-nums">
                        {r.local_time} &nbsp; {r.recurrence}
                      </div>
                      <div className="text-xs text-app-text-muted mt-0.5">
                        {formatReminderStatus(r)}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      {canDismissReminder(r) && (
                        <button
                          type="button"
                          onClick={() => void onDismissReminder(r.reminder_id)}
                          className="min-h-[36px] rounded-xl border border-app-border bg-app-surface hover:border-app-brand px-3 text-xs font-medium text-app-text-soft transition"
                        >
                          Dismiss
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={onOpenPlans}
                        className="min-h-[36px] rounded-xl border border-app-border bg-app-surface hover:border-app-brand px-3 text-xs font-medium text-app-text-soft transition"
                      >
                        Review
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}
