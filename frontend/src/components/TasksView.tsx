import { useState } from "react";
import { CheckCircle2, Circle } from "lucide-react";
import type { TaskItem } from "../types";

interface TasksViewProps {
  tasks: TaskItem[];
  onGoToChat: () => void;
}

export function TasksView({ tasks, onGoToChat }: TasksViewProps) {
  const [filter, setFilter] = useState<"open" | "completed" | "all">("open");

  const visible = tasks.filter((t) => {
    if (filter === "all") return true;
    return filter === "completed" ? t.status === "completed" : t.status !== "completed";
  });

  const openCount = tasks.filter((t) => t.status !== "completed").length;
  const doneCount = tasks.filter((t) => t.status === "completed").length;

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-5">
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
            return (
              <li
                key={t.task_id}
                className="py-3.5 px-2 flex items-center gap-3.5 hover:bg-[#132642]/50 transition"
              >
                {done ? (
                  <CheckCircle2 className="h-4.5 w-4.5 shrink-0 text-[#fdd48e]" />
                ) : (
                  <Circle className="h-4.5 w-4.5 shrink-0 text-[#2f7077]" />
                )}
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
                <span className="text-xs text-[#8fa7c7] capitalize">{t.status}</span>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
