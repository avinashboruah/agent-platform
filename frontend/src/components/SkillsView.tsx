import { useEffect, useState, type ComponentType } from "react";
import { CalendarClock, Info, MoreHorizontal, Plus, PowerOff, Puzzle, X } from "lucide-react";
import type { SkillItem } from "../shared/types";

interface SkillsViewProps {
  skills: SkillItem[];
  onEnable: (skillId: string) => Promise<void>;
  onDisable: (skillId: string) => Promise<void>;
}

const SKILL_ICONS: Record<
  string,
  { icon: ComponentType<{ className?: string }>; tileClass: string }
> = {
  "daily-planning": {
    icon: CalendarClock,
    tileClass: "bg-app-brand/30 text-app-accent border-app-brand/60",
  },
};

export function SkillsView({ skills, onEnable, onDisable }: SkillsViewProps) {
  const [selected, setSelected] = useState<SkillItem | null>(null);
  const [menuId, setMenuId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setSelected(null);
        setMenuId(null);
        setError(null);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function runAction(skillId: string, fn: (id: string) => Promise<void>) {
    setError(null);
    setBusyId(skillId);
    try {
      await fn(skillId);
      setMenuId(null);
      setSelected((cur) => (cur?.id === skillId ? null : cur));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update skill.");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="px-4 py-5 md:p-6 max-w-4xl mx-auto space-y-5">
      {error && !selected && (
        <div
          role="alert"
          className="rounded-xl border border-red-400/35 bg-red-500/15 px-4 py-2.5 text-xs text-red-200"
        >
          {error}
        </div>
      )}

      {skills.length === 0 ? (
        <div className="py-12 px-4 text-center rounded-2xl border border-dashed border-app-border bg-app-deep/55 text-xs text-app-text-muted">
          No skills available yet. Built-in tasks and approvals work on their own.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {skills.map((skill) => {
            const visual = SKILL_ICONS[skill.id] ?? {
              icon: Puzzle,
              tileClass: "bg-app-brand/25 text-app-accent border-app-brand/50",
            };
            const Icon = visual.icon;
            const title = skill.name || skill.id;
            const desc = skill.description || "Workflow guidance for Life Agent.";
            const isEnabled = skill.enabled_for_agents.includes("life-agent");
            const menuOpen = menuId === skill.id;

            return (
              <div
                key={skill.id}
                className="relative flex items-center gap-3.5 px-3.5 py-3 rounded-2xl border border-app-border bg-app-surface/65 hover:bg-app-surface hover:border-app-brand/70 transition"
              >
                <div
                  className={`h-10 w-10 rounded-xl border flex items-center justify-center shrink-0 ${visual.tileClass}`}
                >
                  <Icon className="h-5 w-5" />
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setMenuId(null);
                    setError(null);
                    setSelected(skill);
                  }}
                  className="min-w-0 flex-1 text-left"
                >
                  <div className="text-sm font-medium text-app-text truncate">{title}</div>
                  <div className="text-xs text-app-text-muted truncate">{desc}</div>
                </button>

                {isEnabled ? (
                  <div className="relative shrink-0">
                    <button
                      type="button"
                      onClick={() => setMenuId(menuOpen ? null : skill.id)}
                      aria-label={`${title} options`}
                      title="Enabled"
                      className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-app-accent hover:bg-app-deep/70 transition"
                    >
                      <MoreHorizontal className="h-4.5 w-4.5" />
                    </button>

                    {menuOpen && (
                      <>
                        <div
                          className="fixed inset-0 z-10"
                          onClick={() => setMenuId(null)}
                          aria-hidden="true"
                        />
                        <div className="absolute right-0 mt-1 w-36 z-20 rounded-xl border border-app-border bg-app-deep p-1 shadow-xl">
                          <button
                            type="button"
                            onClick={() => {
                              setMenuId(null);
                              setSelected(skill);
                            }}
                            className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs text-app-text-soft hover:bg-app-surface transition"
                          >
                            <Info className="h-3.5 w-3.5" />
                            Details
                          </button>
                          <button
                            type="button"
                            disabled={busyId === skill.id}
                            onClick={() => void runAction(skill.id, onDisable)}
                            className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs text-red-200 hover:bg-red-500/15 disabled:opacity-50 transition"
                          >
                            <PowerOff className="h-3.5 w-3.5" />
                            Disable
                          </button>
                        </div>
                      </>
                    )}
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={busyId === skill.id}
                    onClick={() => void runAction(skill.id, onEnable)}
                    aria-label={`Enable ${title}`}
                    title="Enable for Life Agent"
                    className="h-8 w-8 shrink-0 rounded-lg inline-flex items-center justify-center text-app-text-soft hover:text-app-accent hover:bg-app-deep/70 disabled:opacity-50 transition"
                  >
                    <Plus className="h-4.5 w-4.5" />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}

      {selected && (
        <div className="fixed inset-0 z-40 flex items-center justify-center p-4">
          <div
            className="absolute inset-0 bg-app-scrim/75"
            onClick={() => setSelected(null)}
            aria-hidden="true"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label={selected.name || selected.id}
            className="relative z-10 w-full max-w-md rounded-2xl border border-app-border bg-app-deep p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-app-text">
                  {selected.name || selected.id}
                </h3>
                <p className="text-xs text-app-text-muted mt-0.5">
                  {selected.description || "Workflow guidance for Life Agent."}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                aria-label="Close"
                className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-app-text-muted hover:text-app-text hover:bg-app-surface transition"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="text-xs text-app-text-soft border-t border-b border-app-border py-4 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-app-text-muted">Status</span>
                <span
                  className={`font-medium ${
                    selected.enabled_for_agents.includes("life-agent")
                      ? "text-app-accent"
                      : "text-app-text-soft"
                  }`}
                >
                  {selected.enabled_for_agents.includes("life-agent") ? "Enabled" : "Not enabled"}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-app-text-muted">Version</span>
                <span className="text-app-text-soft">{selected.version}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-app-text-muted">Access granted</span>
                <span className="text-app-text-soft">None (guidance only)</span>
              </div>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-lg border border-red-400/35 bg-red-500/15 px-3 py-2 text-xs text-red-200"
              >
                {error}
              </div>
            )}

            <div className="flex flex-wrap justify-end gap-2">
              {selected.enabled_for_agents.includes("life-agent") ? (
                <button
                  type="button"
                  disabled={busyId === selected.id}
                  onClick={() => void runAction(selected.id, onDisable)}
                  className="min-h-[40px] inline-flex items-center gap-1.5 rounded-xl border border-red-400/35 bg-red-500/15 hover:bg-red-500/25 disabled:opacity-50 px-3.5 text-xs font-medium text-red-200 transition"
                >
                  <PowerOff className="h-3.5 w-3.5" />
                  Disable
                </button>
              ) : (
                <button
                  type="button"
                  disabled={busyId === selected.id}
                  onClick={() => void runAction(selected.id, onEnable)}
                  className="min-h-[40px] rounded-xl bg-app-accent hover:bg-app-accent-hover disabled:opacity-50 px-4 text-xs font-semibold text-app-accent-ink transition"
                >
                  Enable for Life Agent
                </button>
              )}
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="min-h-[40px] rounded-xl bg-app-brand/40 hover:bg-app-brand/60 border border-app-brand px-4 text-xs font-medium text-app-text transition"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
