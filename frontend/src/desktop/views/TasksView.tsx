import { Check, CheckCircle2, Circle, Pencil, Trash2 } from "lucide-react";
import { useTasksController } from "../../shared/hooks/useTasksController";
import type { TaskItem } from "../../shared/types";

interface DesktopTasksViewProps {
  tasks: TaskItem[];
  onRefresh: () => Promise<void>;
  onGoToChat: () => void;
}

export function DesktopTasksView({ tasks, onRefresh, onGoToChat }: DesktopTasksViewProps) {
  const ctrl = useTasksController(tasks, onRefresh);

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-5">
      <div className="flex items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-app-border bg-app-deep p-1 text-xs">
          {(
            [
              ["open", `Open (${ctrl.openCount})`],
              ["completed", `Done (${ctrl.doneCount})`],
              ["all", `All (${tasks.length})`],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => ctrl.setFilter(id)}
              className={`rounded-lg px-3 py-1.5 font-medium transition ${
                ctrl.filter === id
                  ? "bg-app-brand/40 text-app-text"
                  : "text-app-text-muted hover:text-app-text"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {ctrl.error && (
        <div className="rounded-lg border border-red-400/35 bg-red-500/10 px-3.5 py-2 text-xs text-red-200">
          {ctrl.error}
        </div>
      )}

      {ctrl.visible.length === 0 ? (
        <div className="py-12 px-4 text-center space-y-3 rounded-2xl border border-dashed border-app-border bg-app-deep/55">
          <p className="text-sm text-app-text-soft">
            {tasks.length === 0 ? "No tasks saved yet." : "No tasks match this filter."}
          </p>
          {tasks.length === 0 && (
            <button
              type="button"
              onClick={onGoToChat}
              className="min-h-[40px] rounded-xl bg-app-accent hover:bg-app-accent-hover px-4 text-xs font-semibold text-app-accent-ink transition"
            >
              Draft a task in Chat
            </button>
          )}
        </div>
      ) : (
        <ul className="divide-y divide-app-border border-t border-b border-app-border">
          {ctrl.visible.map((t) => {
            const done = t.status === "completed";
            const isEditing = ctrl.editingId === t.task_id;
            const isConfirmingDelete = ctrl.confirmDeleteId === t.task_id;
            const busy = ctrl.busyId === t.task_id;

            return (
              <li
                key={t.task_id}
                className="py-3.5 px-2 space-y-2 hover:bg-app-surface/45 transition"
              >
                {isEditing ? (
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={ctrl.editTitle}
                      onChange={(e) => ctrl.setEditTitle(e.target.value)}
                      className="flex-1 min-w-[180px] rounded-lg border border-app-brand bg-app-deep px-3 py-1.5 text-sm text-app-text focus:outline-none focus:ring-2 focus:ring-app-accent/60"
                    />
                    <button
                      type="button"
                      disabled={busy || !ctrl.editTitle.trim()}
                      onClick={() => void ctrl.handleSaveEdit(t)}
                      className="inline-flex items-center gap-1 rounded-lg bg-app-accent hover:bg-app-accent-hover px-3 py-1.5 text-xs font-semibold text-app-accent-ink disabled:opacity-50"
                    >
                      <Check className="h-3.5 w-3.5" />
                      Save
                    </button>
                    <button
                      type="button"
                      onClick={ctrl.cancelEdit}
                      className="rounded-lg border border-app-border bg-app-surface px-3 py-1.5 text-xs text-app-text-soft"
                    >
                      Cancel
                    </button>
                  </div>
                ) : (
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      disabled={done || busy}
                      onClick={() => void ctrl.handleComplete(t)}
                      aria-label={done ? "Completed" : `Complete ${t.title}`}
                      title={done ? "Completed" : "Mark done"}
                      className="shrink-0 disabled:cursor-default"
                    >
                      {done ? (
                        <CheckCircle2 className="h-4.5 w-4.5 text-app-accent" />
                      ) : (
                        <Circle className="h-4.5 w-4.5 text-app-brand hover:text-app-accent transition" />
                      )}
                    </button>

                    <div className="min-w-0 flex-1">
                      <div
                        className={`text-sm truncate ${
                          done ? "text-app-text-muted line-through" : "text-app-text"
                        }`}
                      >
                        {t.title}
                      </div>
                      <div className="text-xs text-app-text-muted tabular-nums mt-0.5">
                        {t.timezone} &nbsp; v{t.version}
                      </div>
                    </div>

                    {isConfirmingDelete ? (
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void ctrl.handleDelete(t)}
                          className="rounded-lg bg-red-500/20 border border-red-400/45 px-2.5 py-1 text-xs font-medium text-red-200 hover:bg-red-500/30 disabled:opacity-50"
                        >
                          Confirm delete
                        </button>
                        <button
                          type="button"
                          onClick={() => ctrl.setConfirmDeleteId(null)}
                          className="rounded-lg border border-app-border px-2 py-1 text-xs text-app-text-soft"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <div className="flex items-center gap-1 shrink-0">
                        {!done && (
                          <button
                            type="button"
                            onClick={() => ctrl.startEdit(t)}
                            aria-label="Edit task"
                            title="Edit"
                            className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-app-text-muted hover:text-app-text hover:bg-app-surface transition"
                          >
                            <Pencil className="h-3.5 w-3.5" />
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => ctrl.setConfirmDeleteId(t.task_id)}
                          aria-label="Delete task"
                          title="Delete"
                          className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-app-text-muted hover:text-red-300 hover:bg-red-500/10 transition"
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
