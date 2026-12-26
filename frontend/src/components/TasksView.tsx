import { useState } from "react";
import { Check, CheckCircle2, Circle, Pencil, Trash2 } from "lucide-react";
import { api } from "../api";
import type { TaskItem } from "../types";

interface TasksViewProps {
  tasks: TaskItem[];
  onRefresh: () => Promise<void>;
  onGoToChat: () => void;
}

export function TasksView({ tasks, onRefresh, onGoToChat }: TasksViewProps) {
  const [filter, setFilter] = useState<"open" | "completed" | "all">("open");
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

  async function handleComplete(t: TaskItem) {
    if (t.status === "completed") return;
    setError(null);
    setBusyId(t.task_id);
    try {
      await api.completeTask(t.task_id, t.version);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not complete task.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleSaveEdit(t: TaskItem) {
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
      setError(err instanceof Error ? err.message : "Could not update task.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(t: TaskItem) {
    setError(null);
    setBusyId(t.task_id);
    try {
      await api.deleteTask(t.task_id, t.version);
      setConfirmDeleteId(null);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete task.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="p-4 md:p-6 max-w-3xl mx-auto space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-lg border border-[#213a5e] bg-[#0a1629] p-0.5 text-xs">
          {(
            [
              ["open", `Open (${openCount})`],
              ["completed", `Done (${doneCount})`],
              ["all", `All (${tasks.length})`],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setFilter(id)}
              className={`rounded-md px-3 py-1 font-medium transition ${
                filter === id
                  ? "bg-[#2f7077]/40 text-[#f3f6fa]"
                  : "text-[#8fa7c7] hover:text-[#f3f6fa]"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-400/35 bg-red-500/10 px-3.5 py-2 text-xs text-red-200">
          {error}
        </div>
      )}

      {visible.length === 0 ? (
        <div className="py-12 text-center space-y-3 border-t border-b border-[#213a5e]">
          <p className="text-sm text-[#9cb2ce]">
            {tasks.length === 0 ? "No tasks saved yet." : "No tasks match this filter."}
          </p>
          {tasks.length === 0 && (
            <button
              type="button"
              onClick={onGoToChat}
              className="rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] px-4 py-2 text-xs font-semibold text-[#0e1e37] transition"
            >
              Draft a task in Chat
            </button>
          )}
        </div>
      ) : (
        <ul className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
          {visible.map((t) => {
            const done = t.status === "completed";
            const isEditing = editingId === t.task_id;
            const isConfirmingDelete = confirmDeleteId === t.task_id;
            const busy = busyId === t.task_id;

            return (
              <li
                key={t.task_id}
                className="py-3.5 px-2 space-y-2 hover:bg-[#132642]/45 transition"
              >
                {isEditing ? (
                  <div className="flex flex-wrap gap-2">
                    <input
                      type="text"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="flex-1 min-w-[180px] rounded-lg border border-[#2f7077] bg-[#0a1629] px-3 py-1.5 text-sm text-[#f3f6fa] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
                    />
                    <button
                      type="button"
                      disabled={busy || !editTitle.trim()}
                      onClick={() => void handleSaveEdit(t)}
                      className="inline-flex items-center gap-1 rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] px-3 py-1.5 text-xs font-semibold text-[#0e1e37] disabled:opacity-50"
                    >
                      <Check className="h-3.5 w-3.5" />
                      Save
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditingId(null);
                        setEditTitle("");
                      }}
                      className="rounded-lg border border-[#213a5e] bg-[#132642] px-3 py-1.5 text-xs text-[#d6e2f0]"
                    >
                      Cancel
                    </button>
                  </div>
                ) : (
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      disabled={done || busy}
                      onClick={() => void handleComplete(t)}
                      aria-label={done ? "Completed" : `Complete ${t.title}`}
                      title={done ? "Completed" : "Mark done"}
                      className="shrink-0 disabled:cursor-default"
                    >
                      {done ? (
                        <CheckCircle2 className="h-4.5 w-4.5 text-[#fdd48e]" />
                      ) : (
                        <Circle className="h-4.5 w-4.5 text-[#2f7077] hover:text-[#fdd48e] transition" />
                      )}
                    </button>

                    <div className="min-w-0 flex-1">
                      <div
                        className={`text-sm truncate ${
                          done ? "text-[#8fa7c7] line-through" : "text-[#f3f6fa]"
                        }`}
                      >
                        {t.title}
                      </div>
                      <div className="text-xs text-[#6f89ab] tabular-nums mt-0.5">
                        {t.timezone} &nbsp; v{t.version}
                      </div>
                    </div>

                    {isConfirmingDelete ? (
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleDelete(t)}
                          className="rounded-lg bg-red-500/20 border border-red-400/45 px-2.5 py-1 text-xs font-medium text-red-200 hover:bg-red-500/30 disabled:opacity-50"
                        >
                          Confirm delete
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="rounded-lg border border-[#213a5e] px-2 py-1 text-xs text-[#9cb2ce]"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <div className="flex items-center gap-1 shrink-0">
                        {!done && (
                          <button
                            type="button"
                            onClick={() => {
                              setConfirmDeleteId(null);
                              setEditingId(t.task_id);
                              setEditTitle(t.title);
                            }}
                            aria-label="Edit task"
                            title="Edit"
                            className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-[#8fa7c7] hover:text-[#f3f6fa] hover:bg-[#132642] transition"
                          >
                            <Pencil className="h-3.5 w-3.5" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(t.task_id)}
                          aria-label="Delete task"
                          title="Delete"
                          className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-[#8fa7c7] hover:text-red-300 hover:bg-red-500/10 transition"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
