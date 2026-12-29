import {
  Activity,
  Layers,
  PanelLeftClose,
  Plug,
  Puzzle,
  Settings,
  Smile,
  Sparkles,
  UserRound,
} from "lucide-react";
import type { ViewId } from "../types";

interface SidebarProps {
  activeView: ViewId;
  onSelect: (view: ViewId) => void;
  onCollapse: () => void;
}

const AGENT_VIEWS: ReadonlySet<ViewId> = new Set(["chat", "tasks", "calendar", "plans"]);

export function Sidebar({ activeView, onSelect, onCollapse }: SidebarProps) {
  const inLifeAgent = AGENT_VIEWS.has(activeView);

  const itemClass = (active: boolean) =>
    `w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm transition ${
      active
        ? "bg-[#2f7077]/30 text-[#f3f6fa] border border-[#2f7077]/65"
        : "text-[#9cb2ce] hover:text-[#f3f6fa] hover:bg-[#132642] border border-transparent"
    }`;

  return (
    <aside className="w-60 shrink-0 border-r border-[#213a5e] bg-[#0a1629] flex flex-col">
      <div className="h-14 px-4 border-b border-[#213a5e] flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="h-8 w-8 rounded-lg bg-[#2f7077]/25 border border-[#2f7077]/55 flex items-center justify-center text-[#fdd48e] shrink-0">
            <Layers className="h-4 w-4" />
          </div>
          <span className="text-sm font-semibold text-[#f3f6fa] tracking-tight truncate">
            Agent Platform
          </span>
        </div>
        <button
          type="button"
          onClick={onCollapse}
          aria-label="Hide sidebar"
          title="Hide sidebar"
          className="inline-flex items-center justify-center h-7 w-7 rounded-md text-[#8fa7c7] hover:text-[#fdd48e] hover:bg-[#132642] transition shrink-0"
        >
          <PanelLeftClose className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 p-3 space-y-5 overflow-y-auto">
        <div className="space-y-1">
          <div className="px-3 pb-1 text-xs font-medium text-[#6f89ab]">Agents</div>
          <button
            type="button"
            onClick={() => onSelect("chat")}
            className={itemClass(inLifeAgent)}
          >
            <Sparkles className={`h-4 w-4 shrink-0 ${inLifeAgent ? "text-[#fdd48e]" : ""}`} />
            <span className="flex-1 text-left truncate">Life Agent</span>
            <span className="h-1.5 w-1.5 rounded-full bg-[#fdd48e] shrink-0" title="Active" />
          </button>
        </div>

        <div className="space-y-1">
          <div className="px-3 pb-1 text-xs font-medium text-[#6f89ab]">Platform</div>
          <button type="button" onClick={() => onSelect("profile")} className={itemClass(activeView === "profile")}>
            <UserRound className={`h-4 w-4 shrink-0 ${activeView === "profile" ? "text-[#fdd48e]" : ""}`} />
            <span>Your profile</span>
          </button>
          <button type="button" onClick={() => onSelect("skills")} className={itemClass(activeView === "skills")}>
            <Puzzle className={`h-4 w-4 shrink-0 ${activeView === "skills" ? "text-[#fdd48e]" : ""}`} />
            <span className="flex-1 text-left">Skills</span>
          </button>
          <button type="button" onClick={() => onSelect("tools")} className={itemClass(activeView === "tools")}>
            <Plug className={`h-4 w-4 shrink-0 ${activeView === "tools" ? "text-[#fdd48e]" : ""}`} />
            <span className="flex-1 text-left">Tools</span>
          </button>
          <button
            type="button"
            onClick={() => onSelect("personality")}
            className={itemClass(activeView === "personality")}
          >
            <Smile className={`h-4 w-4 shrink-0 ${activeView === "personality" ? "text-[#fdd48e]" : ""}`} />
            <span className="flex-1 text-left">Personality</span>
          </button>
          <button type="button" onClick={() => onSelect("activity")} className={itemClass(activeView === "activity")}>
            <Activity className={`h-4 w-4 shrink-0 ${activeView === "activity" ? "text-[#fdd48e]" : ""}`} />
            <span className="flex-1 text-left">Activity</span>
          </button>
        </div>
      </nav>

      <div className="p-3 border-t border-[#213a5e]">
        <button type="button" onClick={() => onSelect("settings")} className={itemClass(activeView === "settings")}>
          <Settings className={`h-4 w-4 shrink-0 ${activeView === "settings" ? "text-[#fdd48e]" : ""}`} />
          <span>Settings</span>
        </button>
      </div>
    </aside>
  );
}
