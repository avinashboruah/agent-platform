import { Check, CheckCircle2, Circle, Pencil, Trash2 } from "lucide-react";
import { useTasksController } from "../../shared/hooks/useTasksController";
import type { TaskItem } from "../../shared/types";

interface MobileTasksViewProps {
  tasks: TaskItem[];
  onRefresh: () => Promise<void>;
  onGoToChat: () => void;
}

export function MobileTasksView({ tasks, onRefresh, onGoToChat }: MobileTasksViewProps) {
  const ctrl = useTasksController(tasks, onRefresh);

  return (
    <div className="px-4 py-5 space-y-5">
      <div className="grid grid-cols-3 rounded-xl border border-app-border bg-app-deep p-1 text-xs">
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
            className={`min-h-[36px] rounded-lg font-medium transition ${
              ctrl.filter === id ? "bg-app-brand/40 text-app-text" : "text-app-text-muted"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {ctrl.error && (
        <div className="rounded-lg border border-red-400/35 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-200">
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
              className="min-h-[42px] rounded-xl bg-app-accent px-5 text-xs font-semibold text-app-accent-ink"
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
              <li key={t.task_id} className="py-3.5 space-y-2.5">
                {isEditing ? (
                  <div className="space-y-2">
                    <input
                      type="text"
                      value={ctrl.editTitle}
                      onChange={(e) => ctrl.setEditTitle(e.target.value)}
                      className="w-full h-10 rounded-lg border border-app-brand bg-app-deep px-3 text-sm text-app-text"
                    />
                    <div className="flex gap-2">
                      <button
                        type="button"
                        disabled={busy || !ctrl.editTitle.trim()}
                        onClick={() => void ctrl.handleSaveEdit(t)}
                        className="flex-1 h-10 inline-flex items-center justify-center gap-1 rounded-lg bg-app-accent text-xs font-semibold text-app-accent-ink disabled:opacity-50"
                      >
                        <Check className="h-3.5 w-3.5" />
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={ctrl.cancelEdit}
                        className="flex-1 h-10 rounded-lg border border-app-border bg-app-surface text-xs text-app-text-soft"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
                    <div className="flex items-start gap-3">
                      <button
                        type="button"
                        disabled={done || busy}
                        onClick={() => void ctrl.handleComplete(t)}
                        aria-label={done ? "Completed" : `Complete ${t.title}`}
                        className="h-8 w-8 -ml-1 inline-flex items-center justify-center shrink-0"
                      >
                        {done ? (
                          <CheckCircle2 className="h-5 w-5 text-app-accent" />
                        ) : (
                          <Circle className="h-5 w-5 text-app-brand" />
                        )}
                      </button>

                      <div className="min-w-0 flex-1 pt-0.5">
                        <div
                          className={`text-sm ${
                            done ? "text-app-text-muted line-through" : "text-app-text"
                          }`}
                        >
                          {t.title}
                        </div>
                        <div className="text-xs text-app-text-muted tabular-nums mt-0.5">
                          {t.timezone} · v{t.version}
                        </div>
                      </div>

                      {!isConfirmingDelete && (
                        <div className="flex items-center shrink-0">
                          {!done && (
                            <button
                              type="button"
                              onClick={() => ctrl.startEdit(t)}
                              aria-label="Edit task"
                              className="h-9 w-9 rounded-lg inline-flex items-center justify-center text-app-text-muted"
                            >
                              <Pencil className="h-4 w-4" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => ctrl.setConfirmDeleteId(t.task_id)}
                            aria-label="Delete task"
                            className="h-9 w-9 rounded-lg inline-flex items-center justify-center text-app-text-muted"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </div>
                      )}
                    </div>

                    {isConfirmingDelete && (
                      <div className="flex gap-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void ctrl.handleDelete(t)}
                          className="flex-1 h-10 rounded-lg bg-red-500/20 border border-red-400/45 text-xs font-medium text-red-200 disabled:opacity-50"
                        >
                          Confirm delete
                        </button>
                        <button
                          type="button"
                          onClick={() => ctrl.setConfirmDeleteId(null)}
                          className="flex-1 h-10 rounded-lg border border-app-border text-xs text-app-text-soft"
                        >
                          Cancel
                        </button>
                      </div>
                    )}
                  </>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
