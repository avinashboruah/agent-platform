import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Bell, Plus, Repeat, Target, X } from "lucide-react";
import { api } from "../api";
import type { GoalItem, HabitCheckinItem, ReminderItem, RoutineItem } from "../types";

function todayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function PlansView() {
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [goals, setGoals] = useState<GoalItem[]>([]);
  const [routines, setRoutines] = useState<RoutineItem[]>([]);
  const [checkins, setCheckins] = useState<HabitCheckinItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  const [remTitle, setRemTitle] = useState("");
  const [remWhen, setRemWhen] = useState(() => `${todayIso()}T18:00`);
  const [remRecurrence, setRemRecurrence] = useState<"once" | "daily">("once");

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
  }, [loadAll]);

  async function handleAddReminder(e: FormEvent) {
    e.preventDefault();
    const cleaned = remTitle.trim();
    if (!cleaned || !remWhen) return;
    setError(null);
    try {
      await api.createReminder(cleaned, `${remWhen}:00+05:30`, remRecurrence);
      setRemTitle("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create reminder.");
    }
  }

  async function handleCancelReminder(id: string) {
    setError(null);
    try {
      await api.cancelReminder(id);
      await loadAll();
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
            disabled={!remTitle.trim()}
            className="inline-flex items-center gap-1 rounded-xl bg-[#fdd48e] hover:bg-[#ffe0a8] disabled:opacity-50 px-3.5 py-2 text-xs font-semibold text-[#0e1e37] transition"
          >
            <Plus className="h-3.5 w-3.5" />
            Add
          </button>
        </form>

        {reminders.length === 0 ? (
          <p className="py-5 text-xs text-[#8fa7c7] border-t border-b border-[#213a5e]">
            No reminders scheduled yet.
          </p>
        ) : (
          <ul className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
            {reminders.map((r) => (
              <li key={r.reminder_id} className="py-3 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div
                    className={`text-sm truncate ${
                      r.state === "cancelled" ? "text-[#6f89ab] line-through" : "text-[#f3f6fa]"
                    }`}
                  >
                    {r.title}
                  </div>
                  <div className="text-xs text-[#6f89ab] tabular-nums">
                    {r.local_time} &nbsp; {r.recurrence} &nbsp; {r.state}
                  </div>
                </div>
                {r.state !== "cancelled" && (
                  <button
                    type="button"
                    onClick={() => void handleCancelReminder(r.reminder_id)}
                    aria-label="Cancel reminder"
                    className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-[#8fa7c7] hover:text-red-300 hover:bg-red-500/10 transition shrink-0"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </li>
            ))}
          </ul>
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
