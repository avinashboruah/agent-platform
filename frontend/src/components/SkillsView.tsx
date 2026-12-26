import { Puzzle } from "lucide-react";
import type { SkillItem } from "../types";

interface SkillsViewProps {
  skills: SkillItem[];
}

export function SkillsView({ skills }: SkillsViewProps) {
  return (
    <div className="p-6 max-w-4xl mx-auto space-y-4">
      <div className="flex items-center gap-2">
        <Puzzle className="h-4 w-4 text-[#fdd48e]" />
        <h2 className="text-sm font-semibold text-[#f3f6fa]">Installed Skills</h2>
      </div>
      <p className="text-xs text-[#8fa7c7]">
        Skills add planning workflows and guidance without granting extra tool access on their own.
      </p>

      {skills.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[#213a5e] bg-[#0a1629]/60 p-6 text-xs text-[#8fa7c7]">
          No skills installed yet. Built-in tasks and approvals work on their own.
        </div>
      ) : (
        <div className="space-y-2">
          {skills.map((s) => (
            <div
              key={s.id}
              className="rounded-xl border border-[#213a5e] bg-[#132642] p-4 flex items-center justify-between gap-3"
            >
              <div>
                <div className="text-sm font-medium text-[#f3f6fa]">
                  {s.id} <span className="text-xs text-[#8fa7c7]">{s.version}</span>
                </div>
                <div className="text-xs text-[#8fa7c7]">
                  Agents: {s.enabled_for_agents.join(", ") || "none"} · Helper scripts off
                </div>
              </div>
              <span className="rounded-md bg-[#0a1629] border border-[#213a5e] px-2 py-0.5 text-[11px] text-[#b9cde6]">
                0 perms
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
