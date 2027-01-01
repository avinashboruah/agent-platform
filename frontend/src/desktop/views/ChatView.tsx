import {
  Bell,
  Check,
  ChevronDown,
  ChevronRight,
  Info,
  Mic,
  Phone,
  PhoneOff,
  Plus,
  ShieldAlert,
  Sparkles,
  Square,
  Trash2,
  Volume2,
  X,
} from "lucide-react";
import { FormattedReply } from "../../components/FormattedReply";
import { ModelPicker } from "../../components/ModelPicker";
import type { AppController } from "../../shared/hooks/useAppController";
import type { ChatController } from "../../shared/hooks/useChatController";
import { getTimeGreeting } from "../../shared/utils/formatting";
import { formatShortTime, summarizeApproval } from "../../shared/utils/reminders";

interface DesktopChatViewProps {
  app: AppController;
  chat: ChatController;
}

export function DesktopChatView({ app, chat }: DesktopChatViewProps) {
  const { playback, voiceMessage, voiceCall } = chat;
  const persistenceEnabled = app.convSettings?.persistence_enabled !== false;
  const greeting = getTimeGreeting(app.profile?.confirmed?.preferred_name, app.timezone);

  return (
    <div className="flex flex-col h-full max-w-4xl mx-auto">
      <div className="shrink-0 border-b border-app-border bg-app-deep/45 px-6 py-2 space-y-1.5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            {persistenceEnabled ? (
              <>
                <span className="inline-flex items-center rounded-lg border border-app-border bg-app-surface px-2.5 py-1 text-xs font-medium text-app-text">
                  Life Agent chat
                </span>
                {app.activeConversationId && (
                  <button
                    type="button"
                    onClick={() => {
                      if (
                        window.confirm(
                          "Clear this chat now? Tasks, reminders, receipts, approvals, checkpoints, backups, and external provider copies are kept separately.",
                        )
                      ) {
                        void app.handleDeleteConversation();
                      }
                    }}
                    className="inline-flex items-center gap-1 rounded-lg border border-app-border bg-app-surface hover:border-red-400/50 hover:text-red-200 px-2 py-1 text-xs text-app-text-soft transition"
                  >
                    <Trash2 className="h-3 w-3" />
                    Clear chat
                  </button>
                )}
              </>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-lg border border-app-brand/60 bg-app-brand/20 px-2.5 py-1 text-xs text-app-text-soft">
                Temporary chat — not saved
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-[11px] text-app-text-soft cursor-pointer">
              <input
                type="checkbox"
                disabled={app.sending}
                checked={persistenceEnabled}
                onChange={(e) => void app.handleTogglePersistence(e.target.checked)}
                className="accent-app-accent"
              />
              Save chat
            </label>
            <button
              type="button"
              onClick={() => chat.setShowPrivacyNote((open) => !open)}
              aria-expanded={chat.showPrivacyNote}
              className="inline-flex items-center gap-1 text-[11px] text-app-text-muted hover:text-app-accent transition"
            >
              <Info className="h-3.5 w-3.5" />
              Details
            </button>
          </div>
        </div>

        <p className="text-[11px] text-app-text-muted">
          {persistenceEnabled
            ? `Your single ongoing chat is saved by default and auto-cleared after ${app.convSettings?.retention_days ?? 10} days without activity. Turn off “Save chat” for a temporary chat.`
            : "Temporary chat is active: messages here are not saved as conversation history."}
        </p>

        {chat.showPrivacyNote && (
          <div className="rounded-lg border border-app-border bg-app-surface/80 px-3 py-2 text-[11px] text-app-text-soft leading-relaxed">
            After this chat expires ({app.convSettings?.retention_days ?? 10} days idle) or is
            cleared, the agent cannot recall its details unless they were saved separately through
            an approved memory or record workflow. Clearing the chat does not delete tasks,
            reminders, receipts, approvals, checkpoints, backups, or external provider copies. Chat
            messages are never automatically saved as permanent profile facts or long-term memories.
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-5 space-y-4">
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
              className={`max-w-[80%] rounded-3xl px-4.5 py-3 text-sm leading-[1.6] border ${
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
                <div className="mt-2.5 flex items-start gap-1.5 rounded-lg border border-app-brand/60 bg-app-deep/70 px-2.5 py-1.5 text-[11px] text-app-text-soft">
                  <Check className="h-3.5 w-3.5 text-app-accent shrink-0 mt-0.5" />
                  <span>
                    Saved {msg.saved_tasks.length === 1 ? "task" : `${msg.saved_tasks.length} tasks`}
                    :{" "}
                    <span className="text-app-text font-medium">{msg.saved_tasks.join(", ")}</span>
                  </span>
                </div>
              )}

              {msg.role === "assistant" && msg.saved_reminders && msg.saved_reminders.length > 0 && (
                <div className="mt-2.5 flex items-start gap-1.5 rounded-lg border border-app-brand/60 bg-app-deep/70 px-2.5 py-1.5 text-[11px] text-app-text-soft">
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
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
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
                          className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                            done
                              ? "border-app-brand/60 bg-app-brand/20 text-app-accent"
                              : "border-app-border bg-app-deep/80 hover:border-app-accent/60 text-app-text-soft hover:text-app-accent"
                          }`}
                        >
                          {done ? <Check className="h-3 w-3" /> : <Plus className="h-3 w-3" />}
                          {chat.taskPending[key]
                            ? "Saving…"
                            : done
                              ? `${label}: ${title}`
                              : `Save: ${title}`}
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
                          className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium transition ${
                            done
                              ? "border-app-brand/60 bg-app-brand/20 text-app-accent"
                              : "border-app-border bg-app-deep/80 hover:border-app-accent/60 text-app-text-soft hover:text-app-accent"
                          }`}
                        >
                          {done ? <Check className="h-3 w-3" /> : <Bell className="h-3 w-3" />}
                          {chat.reminderPending[key]
                            ? "Setting…"
                            : done
                              ? `${chat.reminderLabels[key] ?? "Set"}: ${rem.title} (${shortTime})`
                              : `Remind: ${rem.title} (${shortTime})`}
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
                          className="inline-flex items-center gap-1 text-[11px] text-app-text-muted hover:text-app-text-soft transition"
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
                  title={
                    app.meta?.speech_configured
                      ? "Play reply aloud (optional)"
                      : "Set up local speech to enable playback"
                  }
                  className="mt-2 inline-flex gap-1 items-center text-xs text-app-text-soft hover:text-app-text disabled:opacity-40"
                >
                  {playback.activeId === msg.id ? (
                    <Square className="h-3 w-3" />
                  ) : (
                    <Volume2 className="h-3 w-3" />
                  )}
                  {playback.activeId === msg.id
                    ? playback.loading
                      ? "Preparing… Stop"
                      : "Stop"
                    : "Listen"}
                </button>
              )}

              <div className="mt-1.5 flex items-center gap-3 text-[11px] text-app-text-muted">
                <span className="tabular-nums">{msg.timestamp}</span>
                {msg.mode && <span className="capitalize">{msg.mode}</span>}
                {msg.status && <span className="capitalize">{msg.status.replace("_", " ")}</span>}
              </div>
            </div>
          </div>
        ))}

        {app.sending && (
          <div className="flex justify-start">
            <div className="rounded-2xl px-4 py-2.5 text-xs border border-app-border bg-app-surface/80 text-app-text-soft flex items-center gap-2.5">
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
                className="rounded-xl border border-app-accent/45 bg-app-accent/8 p-4"
              >
                <div className="flex items-start justify-between gap-3">
                  <div
                    className="flex items-center gap-2 text-app-accent text-xs font-medium"
                    dir="auto"
                  >
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                    <span>{summarizeApproval(a)}</span>
                  </div>
                  <span className="text-[11px] text-app-text-muted tabular-nums">
                    Revision {a.revision}
                  </span>
                </div>
                <details className="mt-2 rounded-lg bg-app-deep border border-app-border px-2.5 py-1.5 text-xs text-app-text-soft">
                  <summary className="cursor-pointer text-[11px] text-app-text-soft hover:text-app-text select-none">
                    View details ({a.tool_name})
                  </summary>
                  <pre className="mt-1.5 overflow-x-auto text-[11px]">
                    {JSON.stringify(a.args, null, 2)}
                  </pre>
                </details>
                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-0.5 text-[11px] text-app-text-muted">
                  <span>Account: {a.account_id}</span>
                  <span>Source: {a.sources.join(", ")}</span>
                  <span className="tabular-nums">Expires: {a.expires_at}</span>
                </div>
                <div className="mt-3 flex gap-2">
                  <button
                    type="button"
                    onClick={() => void app.handleDecide(a.approval_id, a.revision, "approve")}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-app-accent hover:bg-app-accent-hover px-3 py-1.5 text-xs font-semibold text-app-accent-ink transition"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => void app.handleDecide(a.approval_id, a.revision, "decline")}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-app-border bg-app-surface hover:border-app-brand px-3 py-1.5 text-xs font-medium text-app-text-soft transition"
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

      {chat.reminderNotice && (
        <p role="status" className="px-6 py-2 text-xs text-app-accent">
          {chat.reminderNotice}
        </p>
      )}
      {(voiceMessage.error || playback.error || chat.suggestionError) && (
        <p role="alert" className="px-6 py-2 text-xs text-red-200">
          {voiceMessage.error || playback.error || chat.suggestionError}
        </p>
      )}

      <form
        onSubmit={(e) => void chat.handleSubmit(e)}
        className="bg-app-base px-6 py-4 space-y-2.5"
      >
        {voiceCall.voiceState === "consent" && (
          <div className="rounded-xl border border-app-brand bg-app-surface px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs">
            <span className="text-app-text-soft">
              Allow microphone for live voice? This app does not save a recording.
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => void voiceCall.startVoiceCall()}
                className="rounded-lg bg-app-accent hover:bg-app-accent-hover px-3 py-1 font-semibold text-app-accent-ink transition"
              >
                Allow &amp; call
              </button>
              <button
                type="button"
                onClick={voiceCall.cancelConsent}
                className="rounded-lg border border-app-border bg-app-deep px-3 py-1 text-app-text-soft transition"
              >
                Cancel
              </button>
            </div>
          </div>
        )}

        {(voiceCall.voiceState === "connecting" || voiceCall.voiceState === "waiting_agent") && (
          <div className="rounded-xl border border-app-brand bg-app-brand/15 px-3.5 py-2 flex items-center justify-between gap-2 text-xs">
            <span className="flex items-center gap-2 text-app-text-soft font-medium">
              <span className="h-2 w-2 rounded-full bg-app-brand animate-pulse" />
              {voiceCall.voiceState === "connecting"
                ? "Getting voice ready..."
                : "Connected — Life Agent is joining..."}
            </span>
            <button
              type="button"
              onClick={() => void voiceCall.endVoiceCall()}
              className="rounded-lg border border-app-border bg-app-deep px-2.5 py-1 text-app-text-soft hover:text-app-text transition"
            >
              Cancel
            </button>
          </div>
        )}

        {voiceCall.voiceState === "live" && (
          <div className="rounded-xl border border-app-accent/50 bg-app-accent/10 px-3.5 py-2 flex items-center justify-between gap-2 text-xs">
            <span className="flex items-center gap-2 text-app-accent font-medium">
              <span className="h-2 w-2 rounded-full bg-app-accent animate-pulse" />
              Voice call live — speak anytime
            </span>
            <button
              type="button"
              onClick={() => void voiceCall.endVoiceCall()}
              className="inline-flex items-center gap-1 rounded-lg bg-red-500/20 border border-red-400/40 px-2.5 py-1 text-red-200 transition"
            >
              <PhoneOff className="h-3.5 w-3.5" />
              Hang up
            </button>
          </div>
        )}

        {voiceCall.voiceError && (
          <div className="rounded-lg border border-red-400/35 bg-red-500/10 px-3 py-1.5 text-xs text-red-200">
            {voiceCall.voiceError}
          </div>
        )}

        <div className="flex items-center justify-between gap-2 text-xs">
          <div className="inline-flex rounded-xl border border-app-border bg-app-base p-0.5">
            <button
              type="button"
              onClick={() => chat.setMode("preview")}
              className={`rounded-lg px-3 py-1 text-xs font-medium transition ${
                chat.mode === "preview"
                  ? "bg-app-brand/40 text-app-text"
                  : "text-app-text-muted hover:text-app-text"
              }`}
            >
              Preview
            </button>
            <button
              type="button"
              onClick={() => chat.setMode("execute")}
              className={`rounded-lg px-3 py-1 text-xs font-medium transition ${
                chat.mode === "execute"
                  ? "bg-app-accent/20 text-app-accent"
                  : "text-app-text-muted hover:text-app-text"
              }`}
            >
              Execute
            </button>
          </div>

          <ModelPicker
            models={app.models}
            privacyPolicy={app.meta?.privacy_policy ?? "local_only"}
            onSelect={app.refreshAll}
            onOpenSettings={() => app.setActiveView("settings")}
          />
        </div>

        <div className="flex items-center gap-2">
          {voiceMessage.state !== "idle" ? (
            <div
              role="status"
              className="flex-1 min-w-0 h-[42px] flex items-center gap-2.5 rounded-2xl border border-app-brand/75 bg-app-surface px-1.5"
            >
              <button
                type="button"
                onClick={voiceMessage.cancel}
                aria-label="Cancel voice recording"
                title="Cancel"
                className="h-8 w-8 shrink-0 rounded-lg text-app-text-soft hover:text-app-text hover:bg-app-base/70 inline-flex items-center justify-center transition"
              >
                <X className="h-4 w-4" />
              </button>

              {voiceMessage.state === "recording" ? (
                <div className="flex-1 min-w-0 flex items-center gap-2.5">
                  <div
                    className="flex-1 min-w-0 flex items-center justify-center gap-1 h-5 overflow-hidden"
                    aria-hidden="true"
                  >
                    {[0.4, 0.7, 0.95, 0.6, 1, 0.75, 0.5, 0.9, 0.65, 1, 0.55, 0.8, 0.45].map(
                      (weight, idx) => (
                        <span
                          key={idx}
                          className="w-1 rounded-full bg-app-accent transition-[height] duration-75"
                          style={{
                            height: `${Math.max(3, Math.round(voiceMessage.level * weight * 20))}px`,
                          }}
                        />
                      ),
                    )}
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
                  title="Stop & review text"
                  className="h-8 w-8 shrink-0 rounded-lg bg-app-accent hover:bg-app-accent-hover text-app-accent-ink inline-flex items-center justify-center transition"
                >
                  <Check className="h-4 w-4" />
                </button>
              ) : (
                <div className="w-8 shrink-0" aria-hidden="true" />
              )}
            </div>
          ) : (
            <div className="flex-1 min-w-0 flex items-center rounded-2xl border border-app-border bg-app-surface pl-4 pr-1.5 focus-within:ring-2 focus-within:ring-app-accent/60">
              <input
                type="text"
                dir="auto"
                enterKeyHint="send"
                value={chat.text}
                onChange={(e) => chat.setText(e.target.value)}
                placeholder={
                  chat.mode === "preview"
                    ? "Ask Life Agent to draft a task or reminder..."
                    : "Describe a task or reminder..."
                }
                className="flex-1 min-w-0 bg-transparent py-2.5 pr-2 text-sm text-app-text placeholder:text-app-text-muted focus:outline-none"
              />
              <button
                type="button"
                onClick={chat.startVoiceRecording}
                disabled={app.sending || voiceCall.voiceState !== "idle" || !app.meta?.speech_configured}
                aria-label="Record voice message"
                title={
                  app.meta?.speech_configured
                    ? "Record a voice message"
                    : "Set up local speech to enable voice messages"
                }
                className="h-8 w-8 shrink-0 rounded-lg text-app-text-soft hover:text-app-text hover:bg-app-base/60 inline-flex items-center justify-center disabled:opacity-40 transition"
              >
                <Mic className="h-4 w-4" />
              </button>
            </div>
          )}
          {voiceCall.voiceState === "live" || voiceCall.voiceState === "waiting_agent" ? (
            <button
              type="button"
              onClick={() => void voiceCall.endVoiceCall()}
              aria-label="Hang up voice call"
              title="Hang up"
              className="h-[42px] w-[42px] shrink-0 rounded-xl border border-red-400/45 bg-red-500/20 text-red-200 inline-flex items-center justify-center transition"
            >
              <PhoneOff className="h-4 w-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={voiceCall.requestConsent}
              disabled={
                voiceCall.voiceState === "connecting" ||
                voiceMessage.state !== "idle" ||
                !app.meta?.voice_configured
              }
              aria-label="Start live conversation"
              title={
                app.meta?.voice_configured ? "Start live conversation" : "Configure LiveKit in .env"
              }
              className="h-[42px] w-[42px] shrink-0 rounded-xl border border-app-border bg-app-surface hover:border-app-brand text-app-text-soft hover:text-app-accent inline-flex items-center justify-center transition disabled:opacity-50"
            >
              <Phone className="h-4 w-4" />
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
