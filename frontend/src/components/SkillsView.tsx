import { useEffect, useState, type ComponentType } from "react";
import { CalendarClock, Info, MoreHorizontal, Plus, PowerOff, Puzzle, X } from "lucide-react";
import type { SkillItem } from "../types";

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
    tileClass: "bg-[#2f7077]/30 text-[#fdd48e] border-[#2f7077]/60",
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
    <div className="p-5 md:p-8 max-w-4xl mx-auto space-y-5">
      {error && !selected && (
        <div
          role="alert"
          className="rounded-xl border border-red-400/35 bg-red-500/15 px-4 py-2.5 text-xs text-red-200"
        >
          {error}
        </div>
      )}

      {skills.length === 0 ? (
        <p className="text-xs text-[#8fa7c7]">
          No skills available yet. Built-in tasks and approvals work on their own.
        </p>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-x-12 gap-y-2">
          {skills.map((skill) => {
            const visual = SKILL_ICONS[skill.id] ?? {
              icon: Puzzle,
              tileClass: "bg-[#2f7077]/25 text-[#9ad9df] border-[#2f7077]/50",
            };
            const Icon = visual.icon;
            const title = skill.name || skill.id;
            const desc = skill.description || "Workflow guidance for Life Agent.";
            const isEnabled = skill.enabled_for_agents.includes("life-agent");
            const menuOpen = menuId === skill.id;

            return (
              <div
                key={skill.id}
                className="relative flex items-center gap-3.5 px-3 py-3 -mx-3 rounded-xl hover:bg-[#132642]/75 transition"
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
                  <div className="text-sm font-medium text-[#f3f6fa] truncate">{title}</div>
                  <div className="text-xs text-[#8fa7c7] truncate">{desc}</div>
                </button>

                {isEnabled ? (
                  <div className="relative shrink-0">
                    <button
                      type="button"
                      onClick={() => setMenuId(menuOpen ? null : skill.id)}
                      aria-label={`${title} options`}
                      title="Enabled"
                      className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-[#fdd48e] hover:bg-[#0a1629]/70 transition"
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
                        <div className="absolute right-0 mt-1 w-36 z-20 rounded-xl border border-[#213a5e] bg-[#0a1629] p-1 shadow-xl">
                          <button
                            type="button"
                            onClick={() => {
                              setMenuId(null);
                              setSelected(skill);
                            }}
                            className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs text-[#d6e2f0] hover:bg-[#132642] transition"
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
                    className="h-8 w-8 shrink-0 rounded-lg inline-flex items-center justify-center text-[#9cb2ce] hover:text-[#fdd48e] hover:bg-[#0a1629]/70 disabled:opacity-50 transition"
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
            className="absolute inset-0 bg-[#050b16]/75"
            onClick={() => setSelected(null)}
            aria-hidden="true"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label={selected.name || selected.id}
            className="relative z-10 w-full max-w-md rounded-2xl border border-[#213a5e] bg-[#0a1629] p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-[#f3f6fa]">
                  {selected.name || selected.id}
                </h3>
                <p className="text-xs text-[#8fa7c7] mt-0.5">
                  {selected.description || "Workflow guidance for Life Agent."}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                aria-label="Close"
                className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-[#8fa7c7] hover:text-[#f3f6fa] hover:bg-[#132642] transition"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="text-xs text-[#9cb2ce] border-t border-b border-[#213a5e] py-4 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[#6f89ab]">Status</span>
                <span
                  className={`font-medium ${
                    selected.enabled_for_agents.includes("life-agent")
                      ? "text-[#fdd48e]"
                      : "text-[#d6e2f0]"
                  }`}
                >
                  {selected.enabled_for_agents.includes("life-agent") ? "Enabled" : "Not enabled"}
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[#6f89ab]">Version</span>
                <span className="text-[#d6e2f0]">{selected.version}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[#6f89ab]">Access granted</span>
                <span className="text-[#d6e2f0]">None (guidance only)</span>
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

            <div className="flex justify-end gap-2">
              {selected.enabled_for_agents.includes("life-agent") ? (
                <button
                  type="button"
                  disabled={busyId === selected.id}
                  onClick={() => void runAction(selected.id, onDisable)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-red-400/35 bg-red-500/15 hover:bg-red-500/25 disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-red-200 transition"
                >
                  <PowerOff className="h-3.5 w-3.5" />
                  Disable
                </button>
              ) : (
                <button
                  type="button"
                  disabled={busyId === selected.id}
                  onClick={() => void runAction(selected.id, onEnable)}
                  className="rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] disabled:opacity-50 px-4 py-2 text-xs font-semibold text-[#0e1e37] transition"
                >
                  Enable for Life Agent
                </button>
              )}
              <button
                type="button"
                onClick={() => setSelected(null)}
                className="rounded-lg bg-[#2f7077]/40 hover:bg-[#2f7077]/60 border border-[#2f7077] px-4 py-2 text-xs font-medium text-[#f3f6fa] transition"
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
