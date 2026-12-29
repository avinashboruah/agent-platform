import { useEffect, useRef, useState, type FormEvent } from "react";
import { Bell, Check, ChevronDown, ChevronRight, Mic, Phone, PhoneOff, Plus, Send, ShieldAlert, Sparkles, Square, Volume2, X } from "lucide-react";
import { Room, RoomEvent, Track } from "livekit-client";
import { api, createRequestKey } from "../api";
import { useVoiceMessage } from "../hooks/useVoiceMessage";
import { useSpeechPlayback } from "../hooks/useSpeechPlayback";
import { ModelPicker } from "./ModelPicker";
import type { ChatMessage, HostMeta, ModelsOverview, PendingApproval, ProgressStep, SuggestedReminder } from "../types";

function renderInlineBold(text: string) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return parts.map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? (
      <strong key={i} className="font-semibold text-[#f3f6fa]">
        {part.slice(2, -2)}
      </strong>
    ) : (
      <span key={i}>{part}</span>
    ),
  );
}

function FormattedReply({ text }: { text: string }) {
  const lines = text.split("\n");
  const blocks: Array<{ kind: "list"; items: string[] } | { kind: "text"; content: string }> = [];
  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) continue;
    if (trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
      const item = trimmed.slice(2);
      const last = blocks[blocks.length - 1];
      if (last && last.kind === "list") {
        last.items.push(item);
      } else {
        blocks.push({ kind: "list", items: [item] });
      }
    } else {
      blocks.push({ kind: "text", content: trimmed });
    }
  }
  return (
    <div className="space-y-1.5">
      {blocks.map((block, idx) =>
        block.kind === "list" ? (
          <ul key={idx} className="list-disc pl-4 space-y-1 text-[#edf2f8]">
            {block.items.map((item, j) => (
              <li key={j}>{renderInlineBold(item)}</li>
            ))}
          </ul>
        ) : (
          <p key={idx}>{renderInlineBold(block.content)}</p>
        ),
      )}
    </div>
  );
}

function formatShortTime(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

interface ChatViewProps {
  timezone: string;
  messages: ChatMessage[];
  pendingApprovals: PendingApproval[];
  meta: HostMeta | null;
  models: ModelsOverview | null;
  sending: boolean;
  liveSteps: ProgressStep[];
  onSend: (text: string, mode: "preview" | "execute") => Promise<void>;
  onDecide: (approvalId: string, revision: number, decision: "approve" | "decline") => Promise<void>;
  onRefreshModels: () => Promise<void>;
  onOpenSettings: () => void;
}

export function ChatView({
  messages,
  pendingApprovals,
  meta,
  models,
  sending,
  liveSteps,
  onSend,
  onDecide,
  onRefreshModels,
  onOpenSettings,
  timezone,
}: ChatViewProps) {
  const [text, setText] = useState("");
  const [mode, setMode] = useState<"preview" | "execute">("execute");
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});
  const [savedSuggestions, setSavedSuggestions] = useState<Record<string, boolean>>({});
  const [savedReminderSuggestions, setSavedReminderSuggestions] = useState<Record<string, boolean>>({});
  const [suggestionError, setSuggestionError] = useState<string | null>(null);
  const [reminderPending, setReminderPending] = useState<Record<string, boolean>>({});
  const [reminderLabels, setReminderLabels] = useState<Record<string, string>>({});
  const [reminderNotice, setReminderNotice] = useState<string | null>(null);
  const reminderRequests = useRef(new Map<string, string>());
  const reminderBusy = useRef(new Set<string>());

  async function saveSuggestedReminder(key: string, reminder: SuggestedReminder) {
    if (reminderBusy.current.has(key)) return;
    reminderBusy.current.add(key);
    setReminderPending((prev) => ({ ...prev, [key]: true }));
    setSuggestionError(null);
    setReminderNotice(null);
    const requestKey = reminderRequests.current.get(key) ?? createRequestKey("reminder");
    reminderRequests.current.set(key, requestKey);
    try {
      const result = await api.createReminder(reminder.title, reminder.scheduled_for,
        reminder.recurrence === "daily" ? "daily" : "once", requestKey, timezone);
      setSavedReminderSuggestions((prev) => ({ ...prev, [key]: true }));
      setReminderLabels((prev) => ({ ...prev, [key]: result.duplicate || result.replayed ? "Already exists" : "Set" }));
      setReminderNotice(result.message);
      await onRefreshModels();
    } catch (err) {
      setSuggestionError(err instanceof Error ? err.message : "Could not set reminder.");
    } finally {
      reminderBusy.current.delete(key);
      setReminderPending((prev) => ({ ...prev, [key]: false }));
    }
  }
  const [voiceState, setVoiceState] = useState<
    "idle" | "consent" | "connecting" | "waiting_agent" | "live"
  >("idle");
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const playback = useSpeechPlayback();
  const voiceMessage = useVoiceMessage(async (transcript, submit) => {
    const combined = [text.trim(), transcript.trim()].filter(Boolean).join(" ");
    if (submit) { setText(""); await onSend(combined, mode); }
    else setText(combined);
  });
  const roomRef = useRef<Room | null>(null);
  const callGeneration = useRef(0);
  const audioHostRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    return () => {
      callGeneration.current++;
      if (roomRef.current) {
        void roomRef.current.disconnect();
        roomRef.current = null;
      }
    };
  }, []);

  async function startVoiceCall() {
    const attempt = ++callGeneration.current;
    playback.stop();
    setVoiceError(null);
    setVoiceState("connecting");
    try {
      const bundle = await api.getVoiceToken(true);
      if (attempt !== callGeneration.current) return;
      const room = new Room();
      roomRef.current = room;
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
        if (roomRef.current !== room) return;
        if (audioHostRef.current) {
          audioHostRef.current.innerHTML = "";
        }
        roomRef.current = null;
        setVoiceState("idle");
      });
      await room.connect(bundle.url, bundle.token);
      if (attempt !== callGeneration.current) { await room.disconnect(); return; }
      await room.localParticipant.setMicrophoneEnabled(true);
      if (attempt !== callGeneration.current) { await room.disconnect(); return; }
      roomRef.current = room;
      setVoiceState(room.remoteParticipants.size > 0 ? "live" : "waiting_agent");
    } catch (err) {
      if (attempt !== callGeneration.current) return;
      if (roomRef.current) {
        await roomRef.current.disconnect();
        roomRef.current = null;
      }
      setVoiceError(err instanceof Error ? err.message : "Could not start voice call.");
      setVoiceState("idle");
    }
  }

  async function endVoiceCall() {
    callGeneration.current++;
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
    if (voiceMessage.state === "recording") { voiceMessage.stop(true); return; }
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
              <span className="text-[#fdd48e] font-medium">Execute</span> to run permitted actions. Some actions need approval.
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
              {msg.role === "assistant" ? <FormattedReply text={msg.text} /> : <div>{msg.text}</div>}
              {msg.role === "assistant" && msg.saved_tasks && msg.saved_tasks.length > 0 && (
                <div className="mt-2.5 flex items-start gap-1.5 rounded-lg border border-[#2f7077]/60 bg-[#0a1629]/70 px-2.5 py-1.5 text-[11px] text-[#d6f0f2]">
                  <Check className="h-3.5 w-3.5 text-[#fdd48e] shrink-0 mt-0.5" />
                  <span>
                    Saved {msg.saved_tasks.length === 1 ? "task" : `${msg.saved_tasks.length} tasks`}:{" "}
                    <span className="text-[#f3f6fa] font-medium">
                      {msg.saved_tasks.join(", ")}
                    </span>
                  </span>
                </div>
              )}
              {msg.role === "assistant" && msg.saved_reminders && msg.saved_reminders.length > 0 && (
                <div className="mt-2.5 flex items-start gap-1.5 rounded-lg border border-[#2f7077]/60 bg-[#0a1629]/70 px-2.5 py-1.5 text-[11px] text-[#d6f0f2]">
                  <Bell className="h-3.5 w-3.5 text-[#fdd48e] shrink-0 mt-0.5" />
                  <span>
                    Reminder{msg.saved_reminders.length === 1 ? " set" : `s set (${msg.saved_reminders.length})`}:{" "}
                    <span className="text-[#f3f6fa] font-medium">
                      {msg.saved_reminders.join(", ")}
                    </span>
                  </span>
                </div>
              )}
              {msg.role === "assistant" &&
                ((msg.suggested_tasks && msg.suggested_tasks.length > 0) ||
                  (msg.suggested_reminders && msg.suggested_reminders.length > 0)) && (
                <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                  {msg.suggested_tasks?.map((title) => {
                    const key = `${msg.id}:task:${title}`;
                    const done = savedSuggestions[key];
                    return (
                      <button
                        key={key}
                        type="button"
                        disabled={done || sending}
                        onClick={() => {
                          setSavedSuggestions((prev) => ({ ...prev, [key]: true }));
                          void onSend(`Add task: ${title}`, "execute");
                        }}
                        className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                          done
                            ? "border-[#2f7077]/60 bg-[#2f7077]/20 text-[#9ad9df]"
                            : "border-[#213a5e] bg-[#0a1629]/80 hover:border-[#fdd48e]/60 text-[#d6e2f0] hover:text-[#fdd48e]"
                        }`}
                      >
                        {done ? <Check className="h-3 w-3" /> : <Plus className="h-3 w-3" />}
                        {done ? `Added: ${title}` : `Save: ${title}`}
                      </button>
                    );
                  })}
                  {msg.suggested_reminders?.map((rem) => {
                    const key = `${msg.id}:rem:${rem.title}:${rem.scheduled_for}:${rem.recurrence ?? "once"}`;
                    const done = savedReminderSuggestions[key];
                    const shortTime = formatShortTime(rem.scheduled_for);
                    return (
                      <button
                        key={key}
                        type="button"
                        disabled={done || sending || reminderPending[key]}
                        onClick={() => void saveSuggestedReminder(key, rem)}
                        className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                          done
                            ? "border-[#2f7077]/60 bg-[#2f7077]/20 text-[#9ad9df]"
                            : "border-[#213a5e] bg-[#0a1629]/80 hover:border-[#fdd48e]/60 text-[#d6e2f0] hover:text-[#fdd48e]"
                        }`}
                      >
                        {done ? <Check className="h-3 w-3" /> : <Bell className="h-3 w-3" />}
                        {reminderPending[key] ? "Setting…" : done
                          ? `${reminderLabels[key] ?? "Set"}: ${rem.title} (${shortTime})`
                          : `Remind: ${rem.title} (${shortTime})`}
                      </button>
                    );
                  })}
                </div>
              )}
              {msg.role === "assistant" && (msg.used_skill || (msg.steps && msg.steps.length > 0)) && (
                <div className="mt-2 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    {msg.used_skill && (
                      <span className="inline-flex items-center gap-1 rounded-md border border-[#2f7077]/70 bg-[#2f7077]/25 px-2 py-0.5 text-[11px] font-medium text-[#fdd48e]">
                        <Sparkles className="h-3 w-3 shrink-0" />
                        {msg.used_skill}
                      </span>
                    )}
                    {msg.steps && msg.steps.length > 0 && (
                      <button
                        type="button"
                        onClick={() =>
                          setExpandedSteps((prev) => ({ ...prev, [msg.id]: !prev[msg.id] }))
                        }
                        className="inline-flex items-center gap-1 text-[11px] text-[#8fa7c7] hover:text-[#d6e2f0] transition"
                      >
                        {expandedSteps[msg.id] ? (
                          <ChevronDown className="h-3 w-3" />
                        ) : (
                          <ChevronRight className="h-3 w-3" />
                        )}
                        Steps ({msg.steps.length})
                      </button>
                    )}
                  </div>
                  {expandedSteps[msg.id] && msg.steps && (
                    <ul className="rounded-lg border border-[#213a5e] bg-[#0a1629]/70 px-3 py-2 space-y-1 text-[11px] text-[#9cb2ce]">
                      {msg.steps.map((s, idx) => (
                        <li key={idx} className="flex items-center gap-2">
                          <Check className="h-3 w-3 text-[#2f7077] shrink-0" />
                          <span>{s.label}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
              {msg.role === "assistant" && (
                <button type="button" onClick={() => void playback.play(msg.id, msg.text)}
                  disabled={!meta?.speech_configured || msg.text.length > 2000 || voiceMessage.state !== "idle" || voiceState !== "idle"}
                  aria-label={playback.activeId === msg.id ? "Stop spoken reply" : "Play spoken reply"}
                  title={meta?.speech_configured ? "Play reply aloud (optional)" : "Set up local speech to enable playback"}
                  className="mt-2 inline-flex gap-1 items-center text-xs text-[#9cb2ce] disabled:opacity-40">
                  {playback.activeId === msg.id ? <Square className="h-3 w-3" /> : <Volume2 className="h-3 w-3" />}
                  {playback.activeId === msg.id ? (playback.loading ? "Preparing… Stop" : "Stop") : "Listen"}
                </button>
              )}
              <div className="mt-1.5 flex items-center gap-3 text-[11px] text-[#8fa7c7]">
                <span className="tabular-nums">{msg.timestamp}</span>
                {msg.mode && <span className="capitalize">{msg.mode}</span>}
                {msg.status && <span className="capitalize">{msg.status.replace("_", " ")}</span>}
              </div>
            </div>
          </div>
        ))}

        {sending && (
          <div className="flex justify-start">
            <div className="rounded-2xl px-4 py-2.5 text-xs border border-[#213a5e] bg-[#132642]/80 text-[#cfe0f2] flex items-center gap-2.5">
              <span className="h-2 w-2 rounded-full bg-[#fdd48e] animate-pulse shrink-0" />
              <span>
                {liveSteps.length > 0
                  ? `${liveSteps[liveSteps.length - 1].label}...`
                  : "Starting..."}
              </span>
            </div>
          </div>
        )}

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

      {reminderNotice && <p role="status" className="px-4 py-2 text-xs text-[#9ad9df]">{reminderNotice}</p>}
      {(voiceMessage.error || playback.error || suggestionError) && (
        <p role="alert" className="px-4 py-2 text-xs text-red-200">{voiceMessage.error || playback.error || suggestionError}</p>
      )}
      {voiceMessage.state !== "idle" && (
        <div
          role="status"
          className="mx-4 md:mx-6 mb-2 rounded-xl border border-[#2f7077]/65 bg-[#132642] px-3.5 py-2 flex flex-wrap items-center justify-between gap-3 text-xs"
        >
          <div className="flex items-center gap-3 min-w-0">
            {voiceMessage.state === "recording" ? (
              <div className="flex items-end gap-0.5 h-4 shrink-0" aria-hidden="true">
                {[0.55, 0.9, 1, 0.8, 0.5].map((weight, idx) => (
                  <span
                    key={idx}
                    className="w-1 rounded-full bg-[#fdd48e] transition-[height] duration-75"
                    style={{ height: `${Math.max(4, Math.round(voiceMessage.level * weight * 16))}px` }}
                  />
                ))}
              </div>
            ) : (
              <span className="h-2 w-2 rounded-full bg-[#fdd48e] animate-pulse shrink-0" />
            )}
            <span className="text-[#f3f6fa] font-medium">
              {voiceMessage.state === "recording"
                ? "Listening"
                : voiceMessage.state === "starting"
                  ? "Opening microphone..."
                  : "Transcribing locally..."}
            </span>
            {voiceMessage.state === "recording" && (
              <span className="text-[#8fa7c7] tabular-nums">
                {`${Math.floor(voiceMessage.elapsedSeconds / 60)}:${String(voiceMessage.elapsedSeconds % 60).padStart(2, "0")} / 1:00`}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {voiceMessage.state === "recording" && (
              <button
                type="button"
                onClick={() => voiceMessage.stop(false)}
                className="rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] px-2.5 py-1 font-semibold text-[#0e1e37] transition"
              >
                Done &amp; review
              </button>
            )}
            <button
              type="button"
              onClick={voiceMessage.cancel}
              className="rounded-lg border border-[#213a5e] bg-[#0a1629] hover:border-[#2f7077] px-2.5 py-1 text-[#9cb2ce] hover:text-[#f3f6fa] transition"
            >
              Cancel
            </button>
          </div>
        </div>
      )}
      <form
        onSubmit={handleSubmit}
        className="border-t border-[#213a5e] bg-[#0a1629]/80 px-4 md:px-6 py-3 md:py-4 space-y-2.5"
      >
        {voiceState === "consent" && (
          <div className="rounded-xl border border-[#2f7077] bg-[#132642] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-[#d6e2f0]">
              Allow microphone for live voice? This app does not save a recording.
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

          <ModelPicker
            models={models}
            privacyPolicy={meta?.privacy_policy ?? "local_only"}
            onSelect={onRefreshModels}
            onOpenSettings={onOpenSettings}
          />
        </div>

        <div className="flex gap-2">
          <input
            type="text"
            disabled={voiceMessage.state !== "idle"}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={
              mode === "preview"
                ? "Ask Life Agent to draft a task or reminder..."
                : "Describe a task or reminder..."
            }
            className="flex-1 min-w-0 rounded-xl border border-[#213a5e] bg-[#132642] px-4 py-2.5 text-sm text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
          />
          <button type="button" onClick={() => { playback.stop(); void voiceMessage.start(); }}
            disabled={sending || voiceMessage.state !== "idle" || voiceState !== "idle" || !meta?.speech_configured}
            aria-label="Record voice message" title={meta?.speech_configured ? "Record a voice message" : "Set up local speech to enable voice messages"}
            className="h-[42px] w-[42px] shrink-0 rounded-xl border border-[#213a5e] bg-[#132642] text-[#9cb2ce] inline-flex items-center justify-center disabled:opacity-40">
            <Mic className="h-4 w-4" />
          </button>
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
              disabled={voiceState === "connecting" || voiceMessage.state !== "idle" || !meta?.voice_configured}
              aria-label="Start live conversation"
              title={meta?.voice_configured ? "Start live conversation" : "Configure LiveKit in .env"}
              className="h-[42px] w-[42px] shrink-0 rounded-xl border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] text-[#9cb2ce] hover:text-[#fdd48e] inline-flex items-center justify-center transition disabled:opacity-50"
            >
              <Phone className="h-4 w-4" />
            </button>
          )}
          <button
            type="submit"
            disabled={sending || (voiceMessage.state !== "idle" && voiceMessage.state !== "recording") || (!text.trim() && voiceMessage.state !== "recording")}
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
