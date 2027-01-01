import {
  Bell,
  Check,
  ChevronDown,
  ChevronRight,
  Mic,
  PhoneOff,
  Plus,
  ShieldAlert,
  Sparkles,
  Square,
  Volume2,
  X,
} from "lucide-react";
import { FormattedReply } from "../../components/FormattedReply";
import { ModelPicker } from "../../components/ModelPicker";
import type { AppController } from "../../shared/hooks/useAppController";
import type { ChatController } from "../../shared/hooks/useChatController";
import { getTimeGreeting } from "../../shared/utils/formatting";
import { formatShortTime, summarizeApproval } from "../../shared/utils/reminders";

interface MobileChatViewProps {
  app: AppController;
  chat: ChatController;
}

export function MobileChatView({ app, chat }: MobileChatViewProps) {
  const { playback, voiceMessage, voiceCall } = chat;
  const greeting = getTimeGreeting(app.profile?.confirmed?.preferred_name, app.timezone);

  return (
    <div className="relative h-full">
      <div className="chat-bottom-fade h-full overflow-y-auto px-3.5 pt-[calc(112px+env(safe-area-inset-top))] pb-[calc(192px+env(safe-area-inset-bottom))] space-y-3.5">
        {app.messages.length === 0 && (
          <div className="h-full flex flex-col items-center justify-center text-center px-6 py-12">
            <h2 className="text-2xl font-medium text-app-text tracking-tight">
              {greeting.heading}
            </h2>
            <p className="mt-1.5 text-base text-app-text-muted">{greeting.subtitle}</p>
          </div>
        )}

        {app.messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[92%] rounded-3xl px-4 py-3 text-sm leading-[1.6] border ${
                msg.role === "user"
                  ? "bg-app-brand/32 border-app-brand/60 text-app-text"
                  : msg.role === "error"
                    ? "bg-red-500/10 border-red-400/35 text-red-200"
                    : "bg-app-surface/95 border-app-border/85 text-app-text"
              }`}
            >
              {msg.role === "assistant" ? (
                <div dir="auto">
                  <FormattedReply text={msg.text} />
                </div>
              ) : (
                <div dir="auto">{msg.text}</div>
              )}

              {msg.role === "assistant" && msg.saved_tasks && msg.saved_tasks.length > 0 && (
                <div className="mt-2 flex items-start gap-1.5 rounded-lg border border-app-brand/60 bg-app-deep/70 px-2.5 py-1.5 text-[11px] text-app-text-soft">
                  <Check className="h-3.5 w-3.5 text-app-accent shrink-0 mt-0.5" />
                  <span>
                    Saved {msg.saved_tasks.length === 1 ? "task" : `${msg.saved_tasks.length} tasks`}
                    :{" "}
                    <span className="text-app-text font-medium">{msg.saved_tasks.join(", ")}</span>
                  </span>
                </div>
              )}

              {msg.role === "assistant" && msg.saved_reminders && msg.saved_reminders.length > 0 && (
                <div className="mt-2 flex items-start gap-1.5 rounded-lg border border-app-brand/60 bg-app-deep/70 px-2.5 py-1.5 text-[11px] text-app-text-soft">
                  <Bell className="h-3.5 w-3.5 text-app-accent shrink-0 mt-0.5" />
                  <span>
                    Reminder
                    {msg.saved_reminders.length === 1
                      ? " set"
                      : `s set (${msg.saved_reminders.length})`}
                    :{" "}
                    <span className="text-app-text font-medium">
                      {msg.saved_reminders.join(", ")}
                    </span>
                  </span>
                </div>
              )}

              {msg.role === "assistant" &&
                ((msg.suggested_tasks && msg.suggested_tasks.length > 0) ||
                  (msg.suggested_reminders && msg.suggested_reminders.length > 0)) && (
                  <div className="mt-2.5 flex flex-col gap-1.5">
                    {msg.suggested_tasks?.map((title, index) => {
                      const key = `${msg.id}:task:${index}`;
                      const done = chat.savedSuggestions[key];
                      const label = chat.taskLabels[key] ?? "Added";
                      return (
                        <button
                          key={key}
                          type="button"
                          disabled={done || chat.taskPending[key]}
                          onClick={() => void chat.saveSuggestedTask(key, title)}
                          className={`min-h-[36px] inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium text-left transition ${
                            done
                              ? "border-app-brand/60 bg-app-brand/20 text-app-accent"
                              : "border-app-border bg-app-deep/80 text-app-text-soft"
                          }`}
                        >
                          {done ? (
                            <Check className="h-3.5 w-3.5 shrink-0" />
                          ) : (
                            <Plus className="h-3.5 w-3.5 shrink-0" />
                          )}
                          <span className="truncate">
                            {chat.taskPending[key]
                              ? "Saving…"
                              : done
                                ? `${label}: ${title}`
                                : `Save: ${title}`}
                          </span>
                        </button>
                      );
                    })}
                    {msg.suggested_reminders?.map((rem) => {
                      const key = `${msg.id}:rem:${rem.title}:${rem.scheduled_for}:${rem.recurrence ?? "once"}`;
                      const done = chat.savedReminderSuggestions[key];
                      const shortTime = formatShortTime(rem.scheduled_for);
                      return (
                        <button
                          key={key}
                          type="button"
                          disabled={done || app.sending || chat.reminderPending[key]}
                          onClick={() => void chat.saveSuggestedReminder(key, rem)}
                          className={`min-h-[36px] inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium text-left transition ${
                            done
                              ? "border-app-brand/60 bg-app-brand/20 text-app-accent"
                              : "border-app-border bg-app-deep/80 text-app-text-soft"
                          }`}
                        >
                          {done ? (
                            <Check className="h-3.5 w-3.5 shrink-0" />
                          ) : (
                            <Bell className="h-3.5 w-3.5 shrink-0" />
                          )}
                          <span className="truncate">
                            {chat.reminderPending[key]
                              ? "Setting…"
                              : done
                                ? `${chat.reminderLabels[key] ?? "Set"}: ${rem.title} (${shortTime})`
                                : `Remind: ${rem.title} (${shortTime})`}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}

              {msg.role === "assistant" &&
                (msg.used_skill || (msg.steps && msg.steps.length > 0)) && (
                  <div className="mt-2 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      {msg.used_skill && (
                        <span className="inline-flex items-center gap-1 rounded-md border border-app-brand/70 bg-app-brand/25 px-2 py-0.5 text-[11px] font-medium text-app-accent">
                          <Sparkles className="h-3 w-3 shrink-0" />
                          {msg.used_skill}
                        </span>
                      )}
                      {msg.steps && msg.steps.length > 0 && (
                        <button
                          type="button"
                          onClick={() => chat.toggleSteps(msg.id)}
                          className="inline-flex items-center gap-1 text-[11px] text-app-text-muted"
                        >
                          {chat.expandedSteps[msg.id] ? (
                            <ChevronDown className="h-3 w-3" />
                          ) : (
                            <ChevronRight className="h-3 w-3" />
                          )}
                          Steps ({msg.steps.length})
                        </button>
                      )}
                    </div>
                    {chat.expandedSteps[msg.id] && msg.steps && (
                      <ul className="rounded-lg border border-app-border bg-app-deep/70 px-3 py-2 space-y-1 text-[11px] text-app-text-soft">
                        {msg.steps.map((s, idx) => (
                          <li key={idx} className="flex items-center gap-2">
                            <Check className="h-3 w-3 text-app-brand shrink-0" />
                            <span>{s.label}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}

              {msg.role === "assistant" && (
                <button
                  type="button"
                  onClick={() => void playback.play(msg.id, msg.text)}
                  disabled={
                    !app.meta?.speech_configured ||
                    msg.text.length > 2000 ||
                    voiceMessage.state !== "idle" ||
                    voiceCall.voiceState !== "idle"
                  }
                  aria-label={
                    playback.activeId === msg.id ? "Stop spoken reply" : "Play spoken reply"
                  }
                  className="mt-2 min-h-[32px] inline-flex gap-1.5 items-center text-xs text-app-text-soft disabled:opacity-40"
                >
                  {playback.activeId === msg.id ? (
                    <Square className="h-3.5 w-3.5" />
                  ) : (
                    <Volume2 className="h-3.5 w-3.5" />
                  )}
                  {playback.activeId === msg.id
                    ? playback.loading
                      ? "Preparing… Stop"
                      : "Stop"
                    : "Listen"}
                </button>
              )}

              <div className="mt-1 flex items-center gap-3 text-[11px] text-app-text-muted">
                <span className="tabular-nums">{msg.timestamp}</span>
                {msg.mode && <span className="capitalize">{msg.mode}</span>}
                {msg.status && <span className="capitalize">{msg.status.replace("_", " ")}</span>}
              </div>
            </div>
          </div>
        ))}

        {app.sending && (
          <div className="flex justify-start">
            <div className="rounded-2xl px-3.5 py-2 text-xs border border-app-border bg-app-surface/80 text-app-text-soft flex items-center gap-2">
              <span className="h-2 w-2 rounded-full bg-app-accent animate-pulse shrink-0" />
              <span>
                {app.liveSteps.length > 0
                  ? `${app.liveSteps[app.liveSteps.length - 1].label}...`
                  : "Starting..."}
              </span>
            </div>
          </div>
        )}

        {app.approvals.length > 0 && (
          <div className="space-y-2.5 pt-2">
            {app.approvals.map((a) => (
              <div
                key={a.approval_id}
                className="rounded-xl border border-app-accent/45 bg-app-accent/8 p-3.5 space-y-2.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div
                    className="flex items-center gap-2 text-app-accent text-xs font-medium"
                    dir="auto"
                  >
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                    <span>{summarizeApproval(a)}</span>
                  </div>
                  <span className="text-[11px] text-app-text-muted tabular-nums shrink-0">
                    Rev {a.revision}
                  </span>
                </div>
                <details className="rounded-lg bg-app-deep border border-app-border px-2.5 py-1.5 text-xs text-app-text-soft">
                  <summary className="cursor-pointer text-[11px] text-app-text-soft select-none">
                    View details ({a.tool_name})
                  </summary>
                  <pre className="mt-1.5 overflow-x-auto text-[11px]">
                    {JSON.stringify(a.args, null, 2)}
                  </pre>
                </details>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => void app.handleDecide(a.approval_id, a.revision, "approve")}
                    className="flex-1 min-h-[40px] inline-flex items-center justify-center gap-1.5 rounded-lg bg-app-accent px-3 text-xs font-semibold text-app-accent-ink"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => void app.handleDecide(a.approval_id, a.revision, "decline")}
                    className="flex-1 min-h-[40px] inline-flex items-center justify-center gap-1.5 rounded-lg border border-app-border bg-app-surface px-3 text-xs font-medium text-app-text-soft"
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

      <div className="pointer-events-none fixed inset-x-0 bottom-[calc(94px+env(safe-area-inset-bottom))] z-20 bg-transparent">
        {chat.reminderNotice && (
          <p role="status" className="pointer-events-auto mx-3.5 mb-1.5 rounded-xl bg-app-surface/90 border border-app-border px-3 py-1.5 text-xs text-app-accent">
            {chat.reminderNotice}
          </p>
        )}
        {(voiceMessage.error || playback.error || chat.suggestionError) && (
          <p role="alert" className="pointer-events-auto mx-3.5 mb-1.5 rounded-xl bg-app-surface/95 border border-red-400/35 px-3 py-1.5 text-xs text-red-200">
            {voiceMessage.error || playback.error || chat.suggestionError}
          </p>
        )}

        <form
          onSubmit={(e) => void chat.handleSubmit(e)}
          className="pointer-events-none bg-transparent px-3 py-2 space-y-2"
        >
          {voiceCall.voiceState === "consent" && (
            <div className="pointer-events-auto rounded-xl border border-app-brand bg-app-surface p-3 space-y-2 text-xs shadow-lg">
            <p className="text-app-text-soft">
              Allow microphone for live voice? This app does not save a recording.
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => void voiceCall.startVoiceCall()}
                className="flex-1 min-h-[40px] rounded-lg bg-app-accent font-semibold text-app-accent-ink"
              >
                Allow &amp; call
              </button>
              <button
                type="button"
                onClick={voiceCall.cancelConsent}
                className="flex-1 min-h-[40px] rounded-lg border border-app-border bg-app-deep text-app-text-soft"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {(voiceCall.voiceState === "connecting" || voiceCall.voiceState === "waiting_agent") && (
          <div className="pointer-events-auto rounded-xl border border-app-brand bg-app-surface/95 px-3 py-2 flex items-center justify-between gap-2 text-xs">
            <span className="flex items-center gap-2 text-app-text-soft font-medium">
              <span className="h-2 w-2 rounded-full bg-app-brand animate-pulse" />
              {voiceCall.voiceState === "connecting"
                ? "Getting voice ready..."
                : "Life Agent is joining..."}
            </span>
            <button
              type="button"
              onClick={() => void voiceCall.endVoiceCall()}
              className="min-h-[34px] rounded-lg border border-app-border bg-app-deep px-2.5 text-app-text-soft"
            >
              Cancel
            </button>
          </div>
        )}

        {voiceCall.voiceState === "live" && (
          <div className="pointer-events-auto rounded-xl border border-app-accent/50 bg-app-surface/95 px-3 py-2 flex items-center justify-between gap-2 text-xs">
            <span className="flex items-center gap-2 text-app-accent font-medium">
              <span className="h-2 w-2 rounded-full bg-app-accent animate-pulse" />
              Voice call live
            </span>
            <button
              type="button"
              onClick={() => void voiceCall.endVoiceCall()}
              className="min-h-[34px] inline-flex items-center gap-1 rounded-lg bg-red-500/20 border border-red-400/40 px-2.5 text-red-200"
            >
              <PhoneOff className="h-3.5 w-3.5" />
              Hang up
            </button>
          </div>
        )}

        {voiceCall.voiceError && (
          <div className="pointer-events-auto rounded-lg border border-red-400/35 bg-app-surface/95 px-3 py-1.5 text-xs text-red-200">
            {voiceCall.voiceError}
          </div>
        )}

        <div className="pointer-events-none flex items-center justify-end gap-2 text-xs">
          <div className="pointer-events-auto">
            <ModelPicker
              models={app.models}
              privacyPolicy={app.meta?.privacy_policy ?? "local_only"}
              onSelect={app.refreshAll}
              onOpenSettings={() => app.setActiveView("settings")}
            />
          </div>
        </div>

        {voiceMessage.state !== "idle" ? (
          <div
            role="status"
            className="pointer-events-auto h-11 flex items-center gap-2 rounded-full border border-app-brand/75 bg-app-surface px-1.5 shadow-[0_6px_18px_rgba(0,0,0,0.2)]"
          >
            <button
              type="button"
              onClick={voiceMessage.cancel}
              aria-label="Cancel voice recording"
              className="h-8 w-8 shrink-0 rounded-full text-app-text-soft active:bg-app-base/70 inline-flex items-center justify-center"
            >
              <X className="h-4 w-4" />
            </button>

            {voiceMessage.state === "recording" ? (
              <div className="flex-1 min-w-0 flex items-center gap-2">
                <div
                  className="flex-1 min-w-0 flex items-center justify-center gap-1 h-5 overflow-hidden"
                  aria-hidden="true"
                >
                  {[0.45, 0.8, 1, 0.6, 0.9, 0.7, 1, 0.55, 0.85, 0.5].map((weight, idx) => (
                    <span
                      key={idx}
                      className="w-1 rounded-full bg-app-accent transition-[height] duration-75"
                      style={{
                        height: `${Math.max(3, Math.round(voiceMessage.level * weight * 20))}px`,
                      }}
                    />
                  ))}
                </div>
                <span className="text-xs text-app-text-muted tabular-nums shrink-0">
                  {`${Math.floor(voiceMessage.elapsedSeconds / 60)}:${String(voiceMessage.elapsedSeconds % 60).padStart(2, "0")}`}
                </span>
              </div>
            ) : (
              <div className="flex-1 min-w-0 flex items-center justify-center gap-2 text-xs text-app-text-soft">
                <span className="h-2 w-2 rounded-full bg-app-accent animate-pulse shrink-0" />
                <span>
                  {voiceMessage.state === "starting"
                    ? "Opening microphone..."
                    : "Transcribing..."}
                </span>
              </div>
            )}

            {voiceMessage.state === "recording" ? (
              <button
                type="button"
                onClick={() => voiceMessage.stop(false)}
                aria-label="Finish and transcribe"
                className="h-8 w-8 shrink-0 rounded-full bg-app-accent active:bg-app-accent-hover text-app-accent-ink inline-flex items-center justify-center"
              >
                <Check className="h-4 w-4" />
              </button>
            ) : (
              <div className="w-8 shrink-0" aria-hidden="true" />
            )}
          </div>
        ) : (
          <div className="pointer-events-auto flex items-center rounded-full border border-app-border bg-app-surface pl-4 pr-1.5 shadow-[0_6px_18px_rgba(0,0,0,0.2)] focus-within:ring-2 focus-within:ring-app-accent/60">
            <input
              type="text"
              dir="auto"
              enterKeyHint="send"
              value={chat.text}
              onChange={(e) => chat.setText(e.target.value)}
              placeholder={
                chat.mode === "preview" ? "Draft a task or reminder..." : "Ask Life Agent..."
              }
              className="flex-1 min-w-0 h-11 bg-transparent pr-2 text-sm text-app-text placeholder:text-app-text-muted focus:outline-none"
            />
            <button
              type="button"
              onClick={chat.startVoiceRecording}
              disabled={app.sending || voiceCall.voiceState !== "idle" || !app.meta?.speech_configured}
              aria-label="Record voice message"
              className="h-9 w-9 shrink-0 rounded-full text-app-text-soft active:bg-app-base/60 inline-flex items-center justify-center disabled:opacity-40"
            >
              <Mic className="h-4.5 w-4.5" />
            </button>
          </div>
        )}
        </form>
      </div>
    </div>
  );
}
