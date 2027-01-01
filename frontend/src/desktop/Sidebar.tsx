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
import { AGENT_VIEWS } from "../shared/constants";
import type { ViewId } from "../shared/types";

interface SidebarProps {
  activeView: ViewId;
  onSelect: (view: ViewId) => void;
  onCollapse: () => void;
}

export function Sidebar({ activeView, onSelect, onCollapse }: SidebarProps) {
  const inLifeAgent = AGENT_VIEWS.has(activeView);

  const itemClass = (active: boolean) =>
    `w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm transition ${
      active
        ? "bg-app-brand/30 text-app-text border border-app-brand/65"
        : "text-app-text-soft hover:text-app-text hover:bg-app-surface border border-transparent"
    }`;

  return (
    <aside className="w-60 shrink-0 border-r border-app-border bg-app-deep flex flex-col">
      <div className="h-14 px-4 border-b border-app-border flex items-center justify-between gap-2">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="h-8 w-8 rounded-lg bg-app-brand/25 border border-app-brand/55 flex items-center justify-center text-app-accent shrink-0">
            <Layers className="h-4 w-4" />
          </div>
          <span className="text-sm font-semibold text-app-text tracking-tight truncate">
            Agent Platform
          </span>
        </div>
        <button
          type="button"
          onClick={onCollapse}
          aria-label="Hide sidebar"
          title="Hide sidebar"
          className="inline-flex items-center justify-center h-7 w-7 rounded-md text-app-text-muted hover:text-app-accent hover:bg-app-surface transition shrink-0"
        >
          <PanelLeftClose className="h-4 w-4" />
        </button>
      </div>

      <nav className="flex-1 p-3 space-y-5 overflow-y-auto">
        <div className="space-y-1">
          <div className="px-3 pb-1 text-xs font-medium text-app-text-muted">Agents</div>
          <button
            type="button"
            onClick={() => onSelect("chat")}
            className={itemClass(inLifeAgent)}
          >
            <Sparkles className={`h-4 w-4 shrink-0 ${inLifeAgent ? "text-app-accent" : ""}`} />
            <span className="flex-1 text-left truncate">Life Agent</span>
            <span className="h-1.5 w-1.5 rounded-full bg-app-accent shrink-0" title="Active" />
          </button>
        </div>

        <div className="space-y-1">
          <div className="px-3 pb-1 text-xs font-medium text-app-text-muted">Platform</div>
          <button
            type="button"
            onClick={() => onSelect("profile")}
            className={itemClass(activeView === "profile")}
          >
            <UserRound
              className={`h-4 w-4 shrink-0 ${activeView === "profile" ? "text-app-accent" : ""}`}
            />
            <span>Your profile</span>
          </button>
          <button
            type="button"
            onClick={() => onSelect("skills")}
            className={itemClass(activeView === "skills")}
          >
            <Puzzle
              className={`h-4 w-4 shrink-0 ${activeView === "skills" ? "text-app-accent" : ""}`}
            />
            <span className="flex-1 text-left">Skills</span>
          </button>
          <button
            type="button"
            onClick={() => onSelect("tools")}
            className={itemClass(activeView === "tools")}
          >
            <Plug
              className={`h-4 w-4 shrink-0 ${activeView === "tools" ? "text-app-accent" : ""}`}
            />
            <span className="flex-1 text-left">Tools</span>
          </button>
          <button
            type="button"
            onClick={() => onSelect("personality")}
            className={itemClass(activeView === "personality")}
          >
            <Smile
              className={`h-4 w-4 shrink-0 ${activeView === "personality" ? "text-app-accent" : ""}`}
            />
            <span className="flex-1 text-left">Personality</span>
          </button>
          <button
            type="button"
            onClick={() => onSelect("activity")}
            className={itemClass(activeView === "activity")}
          >
            <Activity
              className={`h-4 w-4 shrink-0 ${activeView === "activity" ? "text-app-accent" : ""}`}
            />
            <span className="flex-1 text-left">Activity</span>
          </button>
        </div>
      </nav>

      <div className="p-3 border-t border-app-border">
        <button
          type="button"
          onClick={() => onSelect("settings")}
          className={itemClass(activeView === "settings")}
        >
          <Settings
            className={`h-4 w-4 shrink-0 ${activeView === "settings" ? "text-app-accent" : ""}`}
          />
          <span>Settings</span>
        </button>
      </div>
    </aside>
  );
}
