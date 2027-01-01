import { useEffect } from "react";
import { Info, Settings, Trash2, X } from "lucide-react";
import type { AppController } from "../shared/hooks/useAppController";
import type { ChatController } from "../shared/hooks/useChatController";

interface ChatsDrawerProps {
  open: boolean;
  app: AppController;
  chat: ChatController;
  onClose: () => void;
}

export function ChatsDrawer({ open, app, chat, onClose }: ChatsDrawerProps) {
  const persistenceEnabled = app.convSettings?.persistence_enabled !== false;

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex">
      <div
        className="absolute inset-0 bg-app-scrim/75"
        onClick={onClose}
        aria-hidden="true"
      />

      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Chats"
        className="relative z-10 w-[82%] max-w-[320px] h-full bg-app-deep border-r border-app-border flex flex-col pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)]"
      >
        {/* Drawer header */}
        <div className="shrink-0 px-4 pt-3.5 pb-3 border-b border-app-border flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-app-text">Chat</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close chat menu"
            className="h-9 w-9 rounded-full inline-flex items-center justify-center text-app-text-soft active:bg-app-surface"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Single ongoing chat summary */}
        <div className="flex-1 overflow-y-auto px-3 py-3 space-y-2">
          {persistenceEnabled ? (
            <div className="rounded-xl border border-app-brand/65 bg-app-brand/20 px-3.5 py-3 space-y-2">
              <div className="text-sm font-medium text-app-text">Life Agent chat</div>
              <p className="text-xs text-app-text-soft leading-relaxed">
                One ongoing conversation. Saved for {app.convSettings?.retention_days ?? 10} days
                of inactivity.
              </p>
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
                      onClose();
                    }
                  }}
                  className="min-h-[36px] inline-flex items-center gap-1.5 rounded-lg border border-app-border bg-app-surface px-3 text-xs font-medium text-app-text-soft active:text-red-200 active:bg-red-500/10"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Clear chat
                </button>
              )}
            </div>
          ) : (
            <div className="mx-1 my-2 rounded-xl border border-app-brand/60 bg-app-brand/20 px-3 py-2.5 text-xs text-app-text-soft">
              Temporary chat — not saved
            </div>
          )}
        </div>

        {/* Chat mode, save toggle & retention details */}
        <div className="shrink-0 px-4 py-3 border-t border-app-border space-y-2.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="text-app-text-soft">Mode</span>
            <div className="inline-flex rounded-xl border border-app-border bg-app-base p-0.5">
              <button
                type="button"
                onClick={() => chat.setMode("preview")}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                  chat.mode === "preview"
                    ? "bg-app-brand/35 text-app-text"
                    : "text-app-text-muted"
                }`}
              >
                Preview
              </button>
              <button
                type="button"
                onClick={() => chat.setMode("execute")}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium transition ${
                  chat.mode === "execute"
                    ? "bg-app-accent/20 text-app-accent"
                    : "text-app-text-muted"
                }`}
              >
                Execute
              </button>
            </div>
          </div>

          <div className="flex items-center justify-between gap-2">
            <label className="inline-flex items-center gap-2 text-app-text-soft">
              <input
                type="checkbox"
                disabled={app.sending}
                checked={persistenceEnabled}
                onChange={(e) => void app.handleTogglePersistence(e.target.checked)}
                className="accent-app-accent h-4 w-4"
              />
              Save chat
            </label>
            <button
              type="button"
              onClick={() => chat.setShowPrivacyNote((openNote) => !openNote)}
              aria-expanded={chat.showPrivacyNote}
              className="inline-flex items-center gap-1 text-[11px] text-app-text-muted"
            >
              <Info className="h-3.5 w-3.5" />
              Details
            </button>
          </div>
          {chat.showPrivacyNote && (
            <p className="rounded-lg border border-app-border bg-app-surface/80 px-3 py-2 text-[11px] text-app-text-soft leading-relaxed">
              {persistenceEnabled
                ? `Saved by default and auto-deleted after ${app.convSettings?.retention_days ?? 10} days without activity.`
                : "Temporary chat is active: messages here are not saved."}{" "}
              Clearing this chat does not delete tasks, reminders, receipts, approvals, checkpoints,
              backups, or external provider copies.
            </p>
          )}
        </div>

        {/* Bottom bar: Settings */}
        <div className="shrink-0 px-4 py-3 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={() => {
              app.setActiveView("settings");
              onClose();
            }}
            aria-label="Settings"
            className="h-11 w-11 rounded-full border border-app-border bg-app-surface text-app-text-soft inline-flex items-center justify-center active:border-app-brand"
          >
            <Settings className="h-4.5 w-4.5" />
          </button>
        </div>
      </aside>
    </div>
  );
}
