import { useCallback, useState } from "react";
import { ApiError, api } from "../api";
import type { TaskItem } from "../types";

export type TaskFilter = "open" | "completed" | "all";

export function useTasksController(tasks: TaskItem[], onRefresh: () => Promise<void>) {
  const [filter, setFilter] = useState<TaskFilter>("open");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const visible = tasks.filter((t) => {
    if (filter === "all") return true;
    return filter === "completed" ? t.status === "completed" : t.status !== "completed";
  });

  const openCount = tasks.filter((t) => t.status !== "completed").length;
  const doneCount = tasks.filter((t) => t.status === "completed").length;

  const handleComplete = useCallback(
    async (t: TaskItem) => {
      if (t.status === "completed") return;
      setError(null);
      setBusyId(t.task_id);
      try {
        await api.completeTask(t.task_id, t.version);
        await onRefresh();
      } catch (err) {
        if (err instanceof ApiError && err.status === 202) await onRefresh();
        setError(err instanceof Error ? err.message : "Could not complete task.");
      } finally {
        setBusyId(null);
      }
    },
    [onRefresh],
  );

  const handleSaveEdit = useCallback(
    async (t: TaskItem) => {
      const cleaned = editTitle.trim();
      if (!cleaned) return;
      setError(null);
      setBusyId(t.task_id);
      try {
        await api.updateTask(t.task_id, t.version, cleaned);
        setEditingId(null);
        setEditTitle("");
        await onRefresh();
      } catch (err) {
        if (err instanceof ApiError && err.status === 202) await onRefresh();
        setError(err instanceof Error ? err.message : "Could not update task.");
      } finally {
        setBusyId(null);
      }
    },
    [editTitle, onRefresh],
  );

  const handleDelete = useCallback(
    async (t: TaskItem) => {
      setError(null);
      setBusyId(t.task_id);
      try {
        await api.deleteTask(t.task_id, t.version);
        setConfirmDeleteId(null);
        await onRefresh();
      } catch (err) {
        if (err instanceof ApiError && err.status === 202) await onRefresh();
        setError(err instanceof Error ? err.message : "Could not delete task.");
      } finally {
        setBusyId(null);
      }
    },
    [onRefresh],
  );

  const startEdit = useCallback((t: TaskItem) => {
    setConfirmDeleteId(null);
    setEditingId(t.task_id);
    setEditTitle(t.title);
  }, []);

  const cancelEdit = useCallback(() => {
    setEditingId(null);
    setEditTitle("");
  }, []);

  return {
    filter,
    setFilter,
    visible,
    openCount,
    doneCount,
    editingId,
    editTitle,
    setEditTitle,
    confirmDeleteId,
    setConfirmDeleteId,
    error,
    busyId,
    handleComplete,
    handleSaveEdit,
    handleDelete,
    startEdit,
    cancelEdit,
  };
}
