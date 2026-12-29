import { AlertTriangle, Check, ShieldAlert, X } from "lucide-react";
import { formatReminderStatus } from "../utils/reminders";
import type { PendingApproval, ReminderItem } from "../types";

interface ApprovalsViewProps {
  approvals: PendingApproval[];
  reminderAlerts: ReminderItem[];
  onDecide: (approvalId: string, revision: number, decision: "approve" | "decline") => Promise<void>;
  onOpenPlans: () => void;
}

export function ApprovalsView({
  approvals,
  reminderAlerts,
  onDecide,
  onOpenPlans,
}: ApprovalsViewProps) {
  const hasAnything = approvals.length > 0 || reminderAlerts.length > 0;

  return (
    <div className="p-4 md:p-6 max-w-3xl mx-auto space-y-8">
      {!hasAnything ? (
        <div className="py-12 text-center border-t border-b border-[#213a5e] text-sm text-[#8fa7c7]">
          You&apos;re all caught up. No pending approvals or reminder alerts.
        </div>
      ) : (
        <>
          {approvals.length > 0 && (
            <section className="space-y-3">
              <div className="flex items-center gap-2 text-xs font-semibold text-[#fdd48e]">
                <ShieldAlert className="h-4 w-4 shrink-0" />
                <span>Needs your decision ({approvals.length})</span>
              </div>
              <div className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
                {approvals.map((a) => (
                  <div key={a.approval_id} className="py-4 space-y-3">
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-2 text-sm font-medium text-[#f3f6fa]">
                        <span>{a.tool_name}</span>
                      </div>
                      <span className="text-xs text-[#8fa7c7] tabular-nums">
                        Revision {a.revision}
                      </span>
                    </div>
                    <pre className="rounded-lg bg-[#0a1629] border border-[#213a5e] p-3 text-xs text-[#d6e2f0] overflow-x-auto">
                      {JSON.stringify(a.args, null, 2)}
                    </pre>
                    <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-[#8fa7c7]">
                      <span>Account: {a.account_id}</span>
                      <span>Source: {a.sources.join(", ")}</span>
                      <span className="tabular-nums">Expires: {a.expires_at}</span>
                    </div>
                    <div className="flex gap-2 pt-1">
                      <button
                        type="button"
                        onClick={() => onDecide(a.approval_id, a.revision, "approve")}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] px-3.5 py-1.5 text-xs font-semibold text-[#0e1e37] transition"
                      >
                        <Check className="h-3.5 w-3.5" />
                        Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => onDecide(a.approval_id, a.revision, "decline")}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] px-3.5 py-1.5 text-xs font-medium text-[#d6e2f0] transition"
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
                <div className="flex items-center gap-2 text-xs font-semibold text-[#fdd48e]">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>Reminder alerts ({reminderAlerts.length})</span>
                </div>
                <button
                  type="button"
                  onClick={onOpenPlans}
                  className="text-xs font-medium text-[#9cb2ce] hover:text-[#fdd48e] transition"
                >
                  Open Reminders
                </button>
              </div>
              <ul className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
                {reminderAlerts.map((r) => (
                  <li key={r.reminder_id} className="py-3.5 flex items-start justify-between gap-4">
                    <div className="min-w-0">
                      <div className="text-sm text-[#f3f6fa] truncate">{r.title}</div>
                      <div className="text-xs text-[#6f89ab] tabular-nums">
                        {r.local_time} &nbsp; {r.recurrence}
                      </div>
                      <div className="text-xs text-[#8fa7c7] mt-0.5">
                        {formatReminderStatus(r)}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={onOpenPlans}
                      className="shrink-0 rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] px-2.5 py-1.5 text-xs text-[#d6e2f0] transition"
                    >
                      Review
                    </button>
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
