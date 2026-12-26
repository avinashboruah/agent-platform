import { Check, ShieldAlert, X } from "lucide-react";
import type { PendingApproval } from "../types";

interface ApprovalsViewProps {
  approvals: PendingApproval[];
  onDecide: (approvalId: string, revision: number, decision: "approve" | "decline") => Promise<void>;
}

export function ApprovalsView({ approvals, onDecide }: ApprovalsViewProps) {
  return (
    <div className="p-6 max-w-3xl mx-auto">
      {approvals.length === 0 ? (
        <div className="py-12 text-center border-t border-b border-[#213a5e] text-sm text-[#8fa7c7]">
          Nothing waiting for your decision.
        </div>
      ) : (
        <div className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
          {approvals.map((a) => (
            <div key={a.approval_id} className="py-5 space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2 text-sm font-medium text-[#fdd48e]">
                  <ShieldAlert className="h-4 w-4 shrink-0" />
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
      )}
    </div>
  );
}
