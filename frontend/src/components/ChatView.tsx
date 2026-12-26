import { useEffect, useRef, useState, type FormEvent } from "react";
import { Check, Mic, PhoneOff, Send, ShieldAlert, X } from "lucide-react";
import { Room, RoomEvent, Track } from "livekit-client";
import { api } from "../api";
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
  const [voiceState, setVoiceState] = useState<
    "idle" | "consent" | "connecting" | "waiting_agent" | "live"
  >("idle");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const roomRef = useRef<Room | null>(null);
  const audioHostRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    return () => {
      if (roomRef.current) {
        void roomRef.current.disconnect();
        roomRef.current = null;
      }
    };
  }, []);

  async function startVoiceCall() {
    setVoiceError(null);
    setVoiceState("connecting");
    try {
      const bundle = await api.getVoiceToken(true);
      const room = new Room();
      room.on(RoomEvent.ParticipantConnected, () => {
        setVoiceState("live");
      });
      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind === Track.Kind.Audio && audioHostRef.current) {
          const el = track.attach();
          audioHostRef.current.appendChild(el);
          setVoiceState("live");
        }
      });
      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        track.detach().forEach((el) => el.remove());
      });
      room.on(RoomEvent.Disconnected, () => {
        if (audioHostRef.current) {
          audioHostRef.current.innerHTML = "";
        }
        roomRef.current = null;
        setVoiceState("idle");
      });
      await room.connect(bundle.url, bundle.token);
      await room.localParticipant.setMicrophoneEnabled(true);
      roomRef.current = room;
      setVoiceState(room.remoteParticipants.size > 0 ? "live" : "waiting_agent");
    } catch (err) {
      if (roomRef.current) {
        await roomRef.current.disconnect();
        roomRef.current = null;
      }
      setVoiceError(err instanceof Error ? err.message : "Could not start voice call.");
      setVoiceState("idle");
    }
  }

  async function endVoiceCall() {
    const room = roomRef.current;
    if (room) {
      try {
        const payload = new TextEncoder().encode(JSON.stringify({ type: "session.close" }));
        await room.localParticipant.publishData(payload, { reliable: true });
      } catch {
        // Disconnect cleanly even if data channel already closed.
      }
      await room.disconnect();
      roomRef.current = null;
    }
    if (audioHostRef.current) {
      audioHostRef.current.innerHTML = "";
    }
    setVoiceState("idle");
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const cleaned = text.trim();
    if (!cleaned || sending) return;
    setText("");
    await onSend(cleaned, mode);
  }

  return (
    <div className="flex flex-col h-full max-w-4xl mx-auto">
      <div ref={audioHostRef} className="hidden" aria-hidden="true" />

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
        {voiceState === "consent" && (
          <div className="rounded-xl border border-[#2f7077] bg-[#132642] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-[#d6e2f0]">
              Allow microphone for live voice? Nothing is recorded.
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => void startVoiceCall()}
                className="rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] px-3 py-1 font-semibold text-[#0e1e37] transition"
              >
                Allow &amp; call
              </button>
              <button
                type="button"
                onClick={() => setVoiceState("idle")}
                className="rounded-lg border border-[#213a5e] bg-[#0a1629] px-3 py-1 text-[#9cb2ce] transition"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {(voiceState === "connecting" || voiceState === "waiting_agent") && (
          <div className="rounded-xl border border-[#2f7077] bg-[#2f7077]/15 px-3.5 py-2 flex items-center justify-between gap-2 text-xs">
            <span className="flex items-center gap-2 text-[#cfe0f2] font-medium">
              <span className="h-2 w-2 rounded-full bg-[#2f7077] animate-pulse" />
              {voiceState === "connecting"
                ? "Getting voice ready..."
                : "Connected — Life Agent is joining..."}
            </span>
            <button
              type="button"
              onClick={() => void endVoiceCall()}
              className="rounded-lg border border-[#213a5e] bg-[#0a1629] px-2.5 py-1 text-[#9cb2ce] hover:text-[#f3f6fa] transition"
            >
              Cancel
            </button>
          </div>
        )}

        {voiceState === "live" && (
          <div className="rounded-xl border border-[#fdd48e]/50 bg-[#fdd48e]/10 px-3.5 py-2 flex items-center justify-between gap-2 text-xs">
            <span className="flex items-center gap-2 text-[#fdd48e] font-medium">
              <span className="h-2 w-2 rounded-full bg-[#fdd48e] animate-pulse" />
              Voice call live — speak anytime
            </span>
            <button
              type="button"
              onClick={() => void endVoiceCall()}
              className="inline-flex items-center gap-1 rounded-lg bg-red-500/20 border border-red-400/40 px-2.5 py-1 text-red-200 transition"
            >
              <PhoneOff className="h-3.5 w-3.5" />
              Hang up
            </button>
          </div>
        )}

        {voiceError && (
          <div className="rounded-lg border border-red-400/35 bg-red-500/10 px-3 py-1.5 text-xs text-red-200">
            {voiceError}
          </div>
        )}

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
            className="flex-1 min-w-0 rounded-xl border border-[#213a5e] bg-[#132642] px-4 py-2.5 text-sm text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
          />
          {voiceState === "live" || voiceState === "waiting_agent" ? (
            <button
              type="button"
              onClick={() => void endVoiceCall()}
              aria-label="Hang up voice call"
              title="Hang up"
              className="h-[42px] w-[42px] shrink-0 rounded-xl border border-red-400/45 bg-red-500/20 text-red-200 inline-flex items-center justify-center transition"
            >
              <PhoneOff className="h-4 w-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => {
                setVoiceError(null);
                setVoiceState("consent");
              }}
              disabled={voiceState === "connecting"}
              aria-label="Start voice call"
              title={meta?.voice_configured ? "Start voice call" : "Configure LiveKit in .env"}
              className="h-[42px] w-[42px] shrink-0 rounded-xl border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] text-[#9cb2ce] hover:text-[#fdd48e] inline-flex items-center justify-center transition disabled:opacity-50"
            >
              <Mic className="h-4 w-4" />
            </button>
          )}
          <button
            type="submit"
            disabled={sending || !text.trim()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#fdd48e] hover:bg-[#ffe0a8] disabled:opacity-50 disabled:cursor-not-allowed px-4 py-2.5 text-sm font-semibold text-[#0e1e37] transition"
          >
            <Send className="h-4 w-4" />
            <span className="hidden sm:inline">{sending ? "..." : "Send"}</span>
          </button>
        </div>
      </form>
    </div>
  );
}
