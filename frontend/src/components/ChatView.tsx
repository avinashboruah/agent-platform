import { useState, type FormEvent } from "react";
import { Check, Send, ShieldAlert, X } from "lucide-react";
import type { ChatMessage, HostMeta, PendingApproval } from "../types";

interface ChatViewProps {
  messages: ChatMessage[];
  pendingApprovals: PendingApproval[];
  meta: HostMeta | null;
  sending: boolean;
  onSend: (text: string, mode: "preview" | "execute") => Promise<void>;
  onDecide: (approvalId: string, revision: number, decision: "approve" | "decline") => Promise<void>;
}

export function ChatView({
  messages,
  pendingApprovals,
  meta,
  sending,
  onSend,
  onDecide,
}: ChatViewProps) {
  const [text, setText] = useState("");
  const [mode, setMode] = useState<"preview" | "execute">("preview");

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const cleaned = text.trim();
    if (!cleaned || sending) return;
    setText("");
    await onSend(cleaned, mode);
  }

  return (
    <div className="flex flex-col h-full max-w-4xl mx-auto">
      <div className="flex-1 overflow-y-auto px-4 md:px-6 py-4 md:py-5 space-y-4">
        {messages.length === 0 && (
          <div className="rounded-2xl border border-dashed border-[#213a5e] bg-[#0a1629]/60 p-8 text-center my-8">
            <h2 className="text-base font-medium text-[#f3f6fa] mb-1">Start a conversation</h2>
            <p className="text-xs text-[#8fa7c7] max-w-md mx-auto">
              Use <span className="text-[#f3f6fa] font-medium">Preview</span> to draft without saving, or{" "}
              <span className="text-[#fdd48e] font-medium">Execute</span> to ask for approval before saving.
            </p>
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[90%] md:max-w-[80%] rounded-2xl px-4 py-3 text-sm leading-relaxed border ${
                msg.role === "user"
                  ? "bg-[#2f7077]/35 border-[#2f7077]/70 text-[#f3f6fa]"
                  : msg.role === "error"
                    ? "bg-red-500/10 border-red-400/35 text-red-200"
                    : "bg-[#132642] border-[#213a5e] text-[#edf2f8]"
              }`}
            >
              <div>{msg.text}</div>
                <div className="mt-1.5 flex items-center gap-3 text-[11px] text-[#8fa7c7]">
                  <span className="tabular-nums">{msg.timestamp}</span>
                  {msg.mode && <span className="capitalize">{msg.mode}</span>}
                  {msg.status && <span className="capitalize">{msg.status.replace("_", " ")}</span>}
                </div>
            </div>
          </div>
        ))}

        {pendingApprovals.length > 0 && (
          <div className="space-y-2.5 pt-2">
            {pendingApprovals.map((a) => (
              <div
                key={a.approval_id}
                className="rounded-xl border border-[#fdd48e]/45 bg-[#fdd48e]/8 p-4"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-2 text-[#fdd48e] text-xs font-medium">
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                    <span>Approval needed for {a.tool_name}</span>
                  </div>
                  <span className="text-[11px] text-[#8fa7c7] tabular-nums">
                    Revision {a.revision}
                  </span>
                </div>
                <pre className="mt-2 rounded-lg bg-[#0a1629] border border-[#213a5e] p-2.5 text-xs text-[#d6e2f0] overflow-x-auto">
                  {JSON.stringify(a.args, null, 2)}
                </pre>
                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-0.5 text-[11px] text-[#8fa7c7]">
                  <span>Account: {a.account_id}</span>
                  <span>Source: {a.sources.join(", ")}</span>
                  <span className="tabular-nums">Expires: {a.expires_at}</span>
                </div>
                <div className="mt-3 flex gap-2">
                  <button
                    type="button"
                    onClick={() => onDecide(a.approval_id, a.revision, "approve")}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] px-3 py-1.5 text-xs font-semibold text-[#0e1e37] transition"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => onDecide(a.approval_id, a.revision, "decline")}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] px-3 py-1.5 text-xs font-medium text-[#d6e2f0] transition"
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

      <form
        onSubmit={handleSubmit}
        className="border-t border-[#213a5e] bg-[#0a1629]/80 px-4 md:px-6 py-3 md:py-4 space-y-2.5"
      >
        <div className="flex items-center justify-between gap-2 text-xs">
          <div className="inline-flex rounded-lg border border-[#213a5e] bg-[#0e1e37] p-0.5">
            <button
              type="button"
              onClick={() => setMode("preview")}
              className={`rounded-md px-2.5 py-1 text-xs transition ${
                mode === "preview"
                  ? "bg-[#2f7077]/40 text-[#f3f6fa]"
                  : "text-[#8fa7c7] hover:text-[#f3f6fa]"
              }`}
            >
              Preview
            </button>
            <button
              type="button"
              onClick={() => setMode("execute")}
              className={`rounded-md px-2.5 py-1 text-xs transition ${
                mode === "execute"
                  ? "bg-[#fdd48e]/20 text-[#fdd48e]"
                  : "text-[#8fa7c7] hover:text-[#f3f6fa]"
              }`}
            >
              Execute
            </button>
          </div>

          {meta && (
            <span className="text-[11px] text-[#6f89ab]">
              {meta.model_name} ·{" "}
              {meta.privacy_policy === "cloud_allowed" ? "Cloud AI" : "Private (offline)"}
            </span>
          )}
        </div>

        <div className="flex gap-2">
          <input
            type="text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={
              mode === "preview"
                ? "Ask Life Agent to draft a task..."
                : "Describe a task to save (asks approval first)..."
            }
            className="flex-1 rounded-xl border border-[#213a5e] bg-[#132642] px-4 py-2.5 text-sm text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
          />
          <button
            type="submit"
            disabled={sending || !text.trim()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#fdd48e] hover:bg-[#ffe0a8] disabled:opacity-50 disabled:cursor-not-allowed px-4 py-2.5 text-sm font-semibold text-[#0e1e37] transition"
          >
            <Send className="h-4 w-4" />
            {sending ? "..." : "Send"}
          </button>
        </div>
      </form>
    </div>
  );
}
