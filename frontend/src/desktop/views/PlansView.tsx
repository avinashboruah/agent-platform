import { AlertTriangle, Bell, ChevronDown, ChevronRight, Plus, Repeat, Target, X } from "lucide-react";
import { browserTimezone } from "../../shared/api";
import { usePlansController } from "../../shared/hooks/usePlansController";
import type { ReminderItem } from "../../shared/types";
import {
  canCancelReminder,
  canDismissReminder,
  formatReminderStatus,
  reminderCancelNote,
} from "../../shared/utils/reminders";

interface DesktopPlansViewProps {
  reminders: ReminderItem[];
  onRefresh?: () => Promise<void>;
}

export function DesktopPlansView({ reminders, onRefresh }: DesktopPlansViewProps) {
  const plans = usePlansController(reminders, onRefresh);

  function renderReminderRow(r: ReminderItem) {
    const isCancelled = r.state === "cancelled" || r.notification_status === "cancelled";
    const cancelNote = reminderCancelNote(r);
    const showCancel = canCancelReminder(r);
    const showDismiss = canDismissReminder(r);
    const cancelLabel =
      r.recurrence === "daily" ? "Stop future occurrences" : "Cancel reminder";
    return (
      <li key={r.reminder_id} className="py-3 flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div
            className={`text-sm truncate ${
              isCancelled ? "text-app-text-muted line-through" : "text-app-text"
            }`}
          >
            {r.title}
          </div>
          <div className="text-xs text-app-text-muted tabular-nums">
            {r.local_time} &nbsp; {r.recurrence}
          </div>
          <div className="text-xs text-app-text-muted">{formatReminderStatus(r)}</div>
          {cancelNote && <div className="text-[11px] text-app-accent/90 mt-0.5">{cancelNote}</div>}
          {r.duplicate_of && (
            <div className="text-[11px] text-app-text-muted mt-0.5">
              Duplicate copy archived; the original reminder is kept.
            </div>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {showDismiss && (
            <button
              type="button"
              onClick={() => void plans.handleDismissReminder(r.reminder_id)}
              className="rounded-lg border border-app-border px-2.5 py-1 text-[11px] font-medium text-app-text-soft hover:text-app-text hover:border-app-brand transition"
            >
              Dismiss
            </button>
          )}
          {showCancel && (
            <button
              type="button"
              onClick={() => void plans.handleCancelReminder(r.reminder_id)}
              aria-label={cancelLabel}
              title={cancelLabel}
              className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-app-text-muted hover:text-red-300 hover:bg-red-500/10 transition shrink-0"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </li>
    );
  }

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-10">
      {plans.error && (
        <div className="rounded-lg border border-red-400/35 bg-red-500/10 px-3.5 py-2 text-xs text-red-200">
          {plans.error}
        </div>
      )}

      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <Bell className="h-4 w-4 text-app-accent" />
          <h2 className="text-sm font-semibold text-app-text">Reminders</h2>
        </div>

        <p className="text-xs text-app-text-muted">
          New reminder times use your device&apos;s time zone: {browserTimezone()}.
        </p>
        <form onSubmit={(e) => void plans.handleAddReminder(e)} className="flex flex-wrap gap-2">
          <input
            type="text"
            value={plans.remTitle}
            onChange={(e) => plans.setRemTitle(e.target.value)}
            placeholder="Workout in 10 minutes"
            className="flex-1 min-w-[200px] rounded-xl border border-app-border bg-app-surface px-3.5 py-2 text-sm text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-2 focus:ring-app-accent/60"
          />
          <input
            type="datetime-local"
            value={plans.remWhen}
            onChange={(e) => plans.setRemWhen(e.target.value)}
            className="rounded-xl border border-app-border bg-app-surface px-3 py-2 text-xs text-app-text"
          />
          <select
            value={plans.remRecurrence}
            onChange={(e) =>
              plans.setRemRecurrence(e.target.value === "daily" ? "daily" : "once")
            }
            className="rounded-xl border border-app-border bg-app-surface px-3 py-2 text-xs text-app-text"
          >
            <option value="once">Once</option>
            <option value="daily">Daily</option>
          </select>
          <button
            type="submit"
            disabled={!plans.remTitle.trim() || plans.addingReminder}
            className="inline-flex items-center gap-1 rounded-xl bg-app-accent hover:bg-app-accent-hover disabled:opacity-50 px-3.5 py-2 text-xs font-semibold text-app-accent-ink transition"
          >
            <Plus className="h-3.5 w-3.5" />
            {plans.addingReminder ? "Saving…" : "Add"}
          </button>
        </form>
        {plans.reminderNotice && <p className="text-xs text-app-accent">{plans.reminderNotice}</p>}

        {plans.attentionReminders.length > 0 && (
          <div className="space-y-2 rounded-xl border border-app-accent/35 bg-app-accent/5 px-3.5 py-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-app-accent">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>Needs attention ({plans.attentionReminders.length})</span>
            </div>
            <ul className="divide-y divide-app-accent/15">
              {plans.attentionReminders.map(renderReminderRow)}
            </ul>
          </div>
        )}

        <div className="space-y-1.5">
          <div className="text-xs font-medium text-app-text-soft">
            Upcoming{plans.upcomingReminders.length > 0 ? ` (${plans.upcomingReminders.length})` : ""}
          </div>
          {plans.upcomingReminders.length === 0 ? (
            <p className="py-5 text-xs text-app-text-muted border-t border-b border-app-border">
              No upcoming reminders scheduled.
            </p>
          ) : (
            <ul className="divide-y divide-app-border border-t border-b border-app-border">
              {plans.upcomingReminders.map(renderReminderRow)}
            </ul>
          )}
        </div>

        {plans.pastReminders.length > 0 && (
          <div className="space-y-1.5">
            <button
              type="button"
              onClick={() => plans.setPastOpen((open) => !open)}
              aria-expanded={plans.pastOpen}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-app-text-muted hover:text-app-text transition"
            >
              {plans.pastOpen ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
              <span>Sent &amp; past ({plans.pastReminders.length})</span>
            </button>
            {plans.pastOpen && (
              <ul className="divide-y divide-app-border border-t border-b border-app-border">
                {plans.pastReminders.map(renderReminderRow)}
              </ul>
            )}
          </div>
        )}
      </section>

      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <Target className="h-4 w-4 text-app-accent" />
          <h2 className="text-sm font-semibold text-app-text">Goals</h2>
        </div>

        <form onSubmit={(e) => void plans.handleAddGoal(e)} className="flex gap-2">
          <input
            type="text"
            value={plans.goalTitle}
            onChange={(e) => plans.setGoalTitle(e.target.value)}
            placeholder="Land a Python developer role"
            className="flex-1 rounded-xl border border-app-border bg-app-surface px-3.5 py-2 text-sm text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-2 focus:ring-app-accent/60"
          />
          <button
            type="submit"
            disabled={!plans.goalTitle.trim()}
            className="inline-flex items-center gap-1 rounded-xl bg-app-brand/40 hover:bg-app-brand/60 border border-app-brand disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-app-text transition"
          >
            <Plus className="h-3.5 w-3.5" />
            Add
          </button>
        </form>

        {plans.goals.length === 0 ? (
          <p className="py-5 text-xs text-app-text-muted border-t border-b border-app-border">
            No goals added yet.
          </p>
        ) : (
          <ul className="divide-y divide-app-border border-t border-b border-app-border">
            {plans.goals.map((g) => (
              <li key={g.goal_id} className="py-3 flex items-center justify-between gap-3">
                <span className="text-sm text-app-text">{g.title}</span>
                <span className="text-xs text-app-text-muted capitalize">{g.status}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <Repeat className="h-4 w-4 text-app-accent" />
          <h2 className="text-sm font-semibold text-app-text">Daily routines</h2>
        </div>

        <form onSubmit={(e) => void plans.handleAddRoutine(e)} className="flex gap-2">
          <input
            type="text"
            value={plans.routineTitle}
            onChange={(e) => plans.setRoutineTitle(e.target.value)}
            placeholder="Evening workout"
            className="flex-1 rounded-xl border border-app-border bg-app-surface px-3.5 py-2 text-sm text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-2 focus:ring-app-accent/60"
          />
          <button
            type="submit"
            disabled={!plans.routineTitle.trim()}
            className="inline-flex items-center gap-1 rounded-xl bg-app-brand/40 hover:bg-app-brand/60 border border-app-brand disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-app-text transition"
          >
            <Plus className="h-3.5 w-3.5" />
            Add
          </button>
        </form>

        {plans.routines.length === 0 ? (
          <p className="py-5 text-xs text-app-text-muted border-t border-b border-app-border">
            No daily routines yet.
          </p>
        ) : (
          <ul className="divide-y divide-app-border border-t border-b border-app-border">
            {plans.routines.map((rt) => {
              const status = plans.todayCheckinFor(rt.routine_id);
              return (
                <li
                  key={rt.routine_id}
                  className="py-3 flex flex-wrap items-center justify-between gap-3"
                >
                  <div>
                    <div className="text-sm text-app-text">{rt.title}</div>
                    <div className="text-xs text-app-text-muted capitalize">{rt.cadence}</div>
                  </div>
                  <div className="flex gap-1.5">
                    {(["done", "skipped", "missed"] as const).map((choice) => (
                      <button
                        key={choice}
                        type="button"
                        onClick={() => void plans.handleCheckin(rt.routine_id, choice)}
                        className={`rounded-lg px-2.5 py-1 text-xs capitalize border transition ${
                          status === choice
                            ? "bg-app-accent border-app-accent text-app-accent-ink font-semibold"
                            : "bg-app-surface border-app-border text-app-text-soft hover:border-app-brand"
                        }`}
                      >
                        {choice}
                      </button>
                    ))}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
