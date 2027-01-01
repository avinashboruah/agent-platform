import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, createRequestKey } from "../api";
import { localDateTimeToIso, todayIsoDate } from "../utils/formatting";
import { classifyReminder } from "../utils/reminders";
import type { GoalItem, HabitCheckinItem, ReminderItem, RoutineItem } from "../types";

export function usePlansController(
  reminders: ReminderItem[],
  onRefresh?: () => Promise<void>,
) {
  const [goals, setGoals] = useState<GoalItem[]>([]);
  const [routines, setRoutines] = useState<RoutineItem[]>([]);
  const [checkins, setCheckins] = useState<HabitCheckinItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);

  const [remTitle, setRemTitle] = useState("");
  const [remWhen, setRemWhen] = useState(() => `${todayIsoDate()}T18:00`);
  const [remRecurrence, setRemRecurrence] = useState<"once" | "daily">("once");
  const [pastOpen, setPastOpen] = useState(false);
  const [addingReminder, setAddingReminder] = useState(false);
  const [reminderNotice, setReminderNotice] = useState<string | null>(null);
  const reminderBusy = useRef(false);
  const reminderSubmission = useRef<{ signature: string; key: string } | null>(null);

  const [goalTitle, setGoalTitle] = useState("");
  const [routineTitle, setRoutineTitle] = useState("");

  const today = todayIsoDate();

  const loadAll = useCallback(async () => {
    try {
      const lifeData = await api.getLifeRecords();
      if (!mounted.current) return;
      setGoals(lifeData.goals);
      setRoutines(lifeData.routines);
      setCheckins(lifeData.checkins);
      setError(null);
      await onRefresh?.();
    } catch (err) {
      if (!mounted.current) return;
      setError(err instanceof Error ? err.message : "Could not load reminders and goals.");
    }
  }, [onRefresh]);

  useEffect(() => {
    mounted.current = true;
    void loadAll();
    const timer = window.setInterval(() => {
      if (!document.hidden) void loadAll();
    }, 15000);
    const onVisibility = () => {
      if (!document.hidden) void loadAll();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      mounted.current = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadAll]);

  const handleAddReminder = useCallback(
    async (e: FormEvent) => {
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
        const scheduledIso = localDateTimeToIso(remWhen);
        const result = await api.createReminder(
          cleaned,
          scheduledIso,
          remRecurrence,
          reminderSubmission.current.key,
        );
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
    },
    [loadAll, onRefresh, remRecurrence, remTitle, remWhen],
  );

  const handleCancelReminder = useCallback(
    async (id: string) => {
      setError(null);
      try {
        await api.cancelReminder(id);
        await loadAll();
        await onRefresh?.();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not cancel reminder.");
      }
    },
    [loadAll, onRefresh],
  );

  const handleDismissReminder = useCallback(
    async (id: string) => {
      setError(null);
      try {
        await api.dismissReminder(id);
        await loadAll();
        await onRefresh?.();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not dismiss reminder.");
      }
    },
    [loadAll, onRefresh],
  );

  const handleAddGoal = useCallback(
    async (e: FormEvent) => {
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
    },
    [goalTitle, loadAll],
  );

  const handleAddRoutine = useCallback(
    async (e: FormEvent) => {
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
    },
    [loadAll, routineTitle],
  );

  const handleCheckin = useCallback(
    async (routineId: string, status: "done" | "skipped" | "missed") => {
      setError(null);
      try {
        await api.checkinRoutine(routineId, today, status);
        await loadAll();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not save check-in.");
      }
    },
    [loadAll, today],
  );

  const todayCheckinFor = useCallback(
    (routineId: string) =>
      checkins.find((c) => c.routine_id === routineId && c.local_date === today)?.status,
    [checkins, today],
  );

  const attentionReminders: ReminderItem[] = [];
  const upcomingReminders: ReminderItem[] = [];
  const pastReminders: ReminderItem[] = [];
  for (const r of reminders) {
    const bucket = classifyReminder(r);
    if (bucket === "attention") attentionReminders.push(r);
    else if (bucket === "past") pastReminders.push(r);
    else upcomingReminders.push(r);
  }

  return {
    goals,
    routines,
    error,
    remTitle,
    setRemTitle,
    remWhen,
    setRemWhen,
    remRecurrence,
    setRemRecurrence,
    pastOpen,
    setPastOpen,
    addingReminder,
    reminderNotice,
    goalTitle,
    setGoalTitle,
    routineTitle,
    setRoutineTitle,
    attentionReminders,
    upcomingReminders,
    pastReminders,
    todayCheckinFor,
    handleAddReminder,
    handleCancelReminder,
    handleDismissReminder,
    handleAddGoal,
    handleAddRoutine,
    handleCheckin,
  };
}
