import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { AlertTriangle, Bell, ChevronDown, ChevronRight, Plus, Repeat, Target, X } from "lucide-react";
import { api, browserTimezone, createRequestKey } from "../api";
import { formatReminderStatus } from "../utils/reminders";
import type { GoalItem, HabitCheckinItem, ReminderItem, RoutineItem } from "../types";

type ReminderSection = "attention" | "upcoming" | "past";

const ATTENTION_STATUSES = new Set(["unknown", "blocked", "not_configured", "worker_error", "test_only"]);
const PAST_STATUSES = new Set(["accepted", "delivered", "failed", "cancelled", "skipped", "missed_summarized"]);

function classifyReminder(reminder: ReminderItem): ReminderSection {
  if (reminder.state === "cancelled" || reminder.notification_status === "cancelled") {
    return "past";
  }
  if (ATTENTION_STATUSES.has(reminder.notification_status)) {
    return "attention";
  }
  if (PAST_STATUSES.has(reminder.notification_status)) {
    return "past";
  }
  return "upcoming";
}

function canCancelReminder(reminder: ReminderItem): boolean {
  if (reminder.state === "cancelled" || reminder.notification_status === "cancelled") {
    return false;
  }
  // Daily reminders can always be cancelled to stop future occurrences.
  if (reminder.recurrence === "daily") {
    return true;
  }
  // One-time reminders can only be cancelled before sending starts.
  return (
    reminder.notification_status !== "dispatching" &&
    reminder.notification_status !== "unknown" &&
    !PAST_STATUSES.has(reminder.notification_status)
  );
}

function reminderCancelNote(reminder: ReminderItem): string | null {
  if (reminder.notification_status !== "dispatching") {
    return null;
  }
  return reminder.recurrence === "daily"
    ? "Sending started — cancelling stops future occurrences."
    : "Sending started — cancellation can no longer reliably stop this alert.";
}

function todayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

interface PlansViewProps {
  onRefresh?: () => Promise<void>;
}

export function PlansView({ onRefresh }: PlansViewProps) {
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [goals, setGoals] = useState<GoalItem[]>([]);
  const [routines, setRoutines] = useState<RoutineItem[]>([]);
  const [checkins, setCheckins] = useState<HabitCheckinItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [remTitle, setRemTitle] = useState("");
  const [remWhen, setRemWhen] = useState(() => `${todayIso()}T18:00`);
  const [remRecurrence, setRemRecurrence] = useState<"once" | "daily">("once");
  const [pastOpen, setPastOpen] = useState(false);
  const [addingReminder, setAddingReminder] = useState(false);
  const [reminderNotice, setReminderNotice] = useState<string | null>(null);
  const reminderBusy = useRef(false);
  const reminderSubmission = useRef<{ signature: string; key: string } | null>(null);

  const [goalTitle, setGoalTitle] = useState("");
  const [routineTitle, setRoutineTitle] = useState("");

  const today = todayIso();

  const loadAll = useCallback(async () => {
    try {
      const [remData, lifeData] = await Promise.all([api.getReminders(), api.getLifeRecords()]);
      setReminders(remData.reminders);
      setGoals(lifeData.goals);
      setRoutines(lifeData.routines);
      setCheckins(lifeData.checkins);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load reminders and goals.");
    }
  }, []);

  useEffect(() => {
    void loadAll();
    const timer = window.setInterval(() => void loadAll(), 15000);
    return () => window.clearInterval(timer);
  }, [loadAll]);

  async function handleAddReminder(e: FormEvent) {
    e.preventDefault();
    const cleaned = remTitle.trim();
    if (!cleaned || !remWhen || reminderBusy.current) return;
    reminderBusy.current = true;
    setAddingReminder(true);
    setReminderNotice(null);
    const signature = JSON.stringify([cleaned, remWhen, remRecurrence]);
    if (reminderSubmission.current?.signature !== signature) {
      reminderSubmission.current = { signature, key: createRequestKey("reminder") };
    }
    setError(null);
    try {
      const localTime = new Date(remWhen);
      if (Number.isNaN(localTime.getTime()) || localTime.getHours() !== Number(remWhen.slice(11, 13)) || localTime.getMinutes() !== Number(remWhen.slice(14, 16))) {
        throw new Error("Choose a valid time in your device's time zone.");
      }
      const result = await api.createReminder(cleaned, localTime.toISOString(), remRecurrence, reminderSubmission.current.key);
      setReminderNotice(result.message);
      reminderSubmission.current = null;
      setRemTitle("");
      await loadAll();
      await onRefresh?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create reminder.");
    } finally {
      reminderBusy.current = false;
      setAddingReminder(false);
    }
  }

  async function handleCancelReminder(id: string) {
    setError(null);
    try {
      await api.cancelReminder(id);
      await loadAll();
      await onRefresh?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not cancel reminder.");
    }
  }

  async function handleAddGoal(e: FormEvent) {
    e.preventDefault();
    const cleaned = goalTitle.trim();
    if (!cleaned) return;
    setError(null);
    try {
      await api.createGoal(cleaned);
      setGoalTitle("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save goal.");
    }
  }

  async function handleAddRoutine(e: FormEvent) {
    e.preventDefault();
    const cleaned = routineTitle.trim();
    if (!cleaned) return;
    setError(null);
    try {
      await api.createRoutine(cleaned, "daily");
      setRoutineTitle("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save routine.");
    }
  }

  async function handleCheckin(routineId: string, status: "done" | "skipped" | "missed") {
    setError(null);
    try {
      await api.checkinRoutine(routineId, today, status);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save check-in.");
    }
  }

  const todayCheckinFor = (routineId: string) =>
    checkins.find((c) => c.routine_id === routineId && c.local_date === today)?.status;

  const attentionReminders: ReminderItem[] = [];
  const upcomingReminders: ReminderItem[] = [];
  const pastReminders: ReminderItem[] = [];
  for (const r of reminders) {
    const bucket = classifyReminder(r);
    if (bucket === "attention") attentionReminders.push(r);
    else if (bucket === "past") pastReminders.push(r);
    else upcomingReminders.push(r);
  }

  function renderReminderRow(r: ReminderItem) {
    const isCancelled = r.state === "cancelled" || r.notification_status === "cancelled";
    const cancelNote = reminderCancelNote(r);
    const showCancel = canCancelReminder(r);
    const cancelLabel =
      r.recurrence === "daily" ? "Stop future occurrences" : "Cancel reminder";
    return (
      <li key={r.reminder_id} className="py-3 flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div
            className={`text-sm truncate ${
              isCancelled ? "text-[#6f89ab] line-through" : "text-[#f3f6fa]"
            }`}
          >
            {r.title}
          </div>
          <div className="text-xs text-[#6f89ab] tabular-nums">
            {r.local_time} &nbsp; {r.recurrence}
          </div>
          <div className="text-xs text-[#8fa7c7]">{formatReminderStatus(r)}</div>
          {cancelNote && <div className="text-[11px] text-[#fdd48e]/90 mt-0.5">{cancelNote}</div>}
          {r.duplicate_of && <div className="text-[11px] text-[#8fa7c7] mt-0.5">Duplicate copy archived; the original reminder is kept.</div>}
        </div>
        {showCancel && (
          <button
            type="button"
            onClick={() => void handleCancelReminder(r.reminder_id)}
            aria-label={cancelLabel}
            title={cancelLabel}
            className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-[#8fa7c7] hover:text-red-300 hover:bg-red-500/10 transition shrink-0"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </li>
    );
  }

  return (
    <div className="p-4 md:p-6 max-w-3xl mx-auto space-y-10">
      {error && (
        <div className="rounded-lg border border-red-400/35 bg-red-500/10 px-3.5 py-2 text-xs text-red-200">
          {error}
        </div>
      )}

      {/* Reminders */}
      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <Bell className="h-4 w-4 text-[#fdd48e]" />
          <h2 className="text-sm font-semibold text-[#f3f6fa]">Reminders</h2>
        </div>

        <p className="text-xs text-[#8fa7c7]">New reminder times use your device's time zone: {browserTimezone()}.</p>
        <form onSubmit={handleAddReminder} className="flex flex-wrap gap-2">
          <input
            type="text"
            value={remTitle}
            onChange={(e) => setRemTitle(e.target.value)}
            placeholder="Workout in 10 minutes"
            className="flex-1 min-w-[180px] rounded-xl border border-[#213a5e] bg-[#132642] px-3.5 py-2 text-sm text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
          />
          <input
            type="datetime-local"
            value={remWhen}
            onChange={(e) => setRemWhen(e.target.value)}
            className="rounded-xl border border-[#213a5e] bg-[#132642] px-3 py-2 text-xs text-[#f3f6fa]"
          />
          <select
            value={remRecurrence}
            onChange={(e) => setRemRecurrence(e.target.value === "daily" ? "daily" : "once")}
            className="rounded-xl border border-[#213a5e] bg-[#132642] px-3 py-2 text-xs text-[#f3f6fa]"
          >
            <option value="once">Once</option>
            <option value="daily">Daily</option>
          </select>
          <button
            type="submit"
            disabled={!remTitle.trim() || addingReminder}
            className="inline-flex items-center gap-1 rounded-xl bg-[#fdd48e] hover:bg-[#ffe0a8] disabled:opacity-50 px-3.5 py-2 text-xs font-semibold text-[#0e1e37] transition"
          >
            <Plus className="h-3.5 w-3.5" />
            {addingReminder ? "Saving…" : "Add"}
          </button>
        </form>
        {reminderNotice && <p className="text-xs text-[#9ad9df]">{reminderNotice}</p>}

        {attentionReminders.length > 0 && (
          <div className="space-y-2 rounded-xl border border-[#fdd48e]/35 bg-[#fdd48e]/5 px-3.5 py-3">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-[#fdd48e]">
              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
              <span>Needs attention ({attentionReminders.length})</span>
            </div>
            <ul className="divide-y divide-[#fdd48e]/15">
              {attentionReminders.map((r) => renderReminderRow(r))}
            </ul>
          </div>
        )}

        <div className="space-y-1.5">
          <div className="text-xs font-medium text-[#9cb2ce]">
            Upcoming{upcomingReminders.length > 0 ? ` (${upcomingReminders.length})` : ""}
          </div>
          {upcomingReminders.length === 0 ? (
            <p className="py-5 text-xs text-[#8fa7c7] border-t border-b border-[#213a5e]">
              No upcoming reminders scheduled.
            </p>
          ) : (
            <ul className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
              {upcomingReminders.map((r) => renderReminderRow(r))}
            </ul>
          )}
        </div>

        {pastReminders.length > 0 && (
          <div className="space-y-1.5">
            <button
              type="button"
              onClick={() => setPastOpen((open) => !open)}
              aria-expanded={pastOpen}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-[#8fa7c7] hover:text-[#f3f6fa] transition"
            >
              {pastOpen ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
              <span>Sent &amp; past ({pastReminders.length})</span>
            </button>
            {pastOpen && (
              <ul className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
                {pastReminders.map((r) => renderReminderRow(r))}
              </ul>
            )}
          </div>
        )}
      </section>

      {/* Goals */}
      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <Target className="h-4 w-4 text-[#fdd48e]" />
          <h2 className="text-sm font-semibold text-[#f3f6fa]">Goals</h2>
        </div>

        <form onSubmit={handleAddGoal} className="flex gap-2">
          <input
            type="text"
            value={goalTitle}
            onChange={(e) => setGoalTitle(e.target.value)}
            placeholder="Land a Python developer role"
            className="flex-1 rounded-xl border border-[#213a5e] bg-[#132642] px-3.5 py-2 text-sm text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
          />
          <button
            type="submit"
            disabled={!goalTitle.trim()}
            className="inline-flex items-center gap-1 rounded-xl bg-[#2f7077]/40 hover:bg-[#2f7077]/60 border border-[#2f7077] disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-[#f3f6fa] transition"
          >
            <Plus className="h-3.5 w-3.5" />
            Add
          </button>
        </form>

        {goals.length === 0 ? (
          <p className="py-5 text-xs text-[#8fa7c7] border-t border-b border-[#213a5e]">
            No goals added yet.
          </p>
        ) : (
          <ul className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
            {goals.map((g) => (
              <li key={g.goal_id} className="py-3 flex items-center justify-between gap-3">
                <span className="text-sm text-[#f3f6fa]">{g.title}</span>
                <span className="text-xs text-[#8fa7c7] capitalize">{g.status}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Routines & Habits */}
      <section className="space-y-4">
        <div className="flex items-center gap-2">
          <Repeat className="h-4 w-4 text-[#fdd48e]" />
          <h2 className="text-sm font-semibold text-[#f3f6fa]">Daily routines</h2>
        </div>

        <form onSubmit={handleAddRoutine} className="flex gap-2">
          <input
            type="text"
            value={routineTitle}
            onChange={(e) => setRoutineTitle(e.target.value)}
            placeholder="Evening workout"
            className="flex-1 rounded-xl border border-[#213a5e] bg-[#132642] px-3.5 py-2 text-sm text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
          />
          <button
            type="submit"
            disabled={!routineTitle.trim()}
            className="inline-flex items-center gap-1 rounded-xl bg-[#2f7077]/40 hover:bg-[#2f7077]/60 border border-[#2f7077] disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-[#f3f6fa] transition"
          >
            <Plus className="h-3.5 w-3.5" />
            Add
          </button>
        </form>

        {routines.length === 0 ? (
          <p className="py-5 text-xs text-[#8fa7c7] border-t border-b border-[#213a5e]">
            No daily routines yet.
          </p>
        ) : (
          <ul className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
            {routines.map((rt) => {
              const status = todayCheckinFor(rt.routine_id);
              return (
                <li
                  key={rt.routine_id}
                  className="py-3 flex flex-wrap items-center justify-between gap-3"
                >
                  <div>
                    <div className="text-sm text-[#f3f6fa]">{rt.title}</div>
                    <div className="text-xs text-[#6f89ab] capitalize">{rt.cadence}</div>
                  </div>
                  <div className="flex gap-1.5">
                    {(["done", "skipped", "missed"] as const).map((choice) => (
                      <button
                        key={choice}
                        type="button"
                        onClick={() => void handleCheckin(rt.routine_id, choice)}
                        className={`rounded-lg px-2.5 py-1 text-xs capitalize border transition ${
                          status === choice
                            ? "bg-[#fdd48e] border-[#fdd48e] text-[#0e1e37] font-semibold"
                            : "bg-[#132642] border-[#213a5e] text-[#9cb2ce] hover:border-[#2f7077]"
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
