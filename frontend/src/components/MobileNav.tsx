import { useEffect } from "react";
import {
  Activity,
  Calendar,
  CheckSquare,
  LogOut,
  Menu,
  MessageSquare,
  Plug,
  Puzzle,
  Settings,
  Smile,
  Target,
  X,
  UserRound,
} from "lucide-react";
import type { ViewId } from "../types";

interface MobileNavProps {
  activeView: ViewId;
  moreOpen: boolean;
  onSelect: (view: ViewId) => void;
  onToggleMore: (open: boolean) => void;
  onLogout: () => Promise<void>;
}

const MORE_ITEMS: ReadonlyArray<{
  id: ViewId;
  label: string;
  icon: typeof Puzzle;
}> = [
  { id: "profile", label: "Your profile", icon: UserRound },
  { id: "plans", label: "Reminders & Goals", icon: Target },
  { id: "skills", label: "Skills", icon: Puzzle },
  { id: "tools", label: "Tools", icon: Plug },
  { id: "personality", label: "Personality", icon: Smile },
  { id: "activity", label: "Activity", icon: Activity },
  { id: "settings", label: "Settings", icon: Settings },
];

const MORE_VIEW_IDS: ReadonlySet<ViewId> = new Set(MORE_ITEMS.map((i) => i.id));

export function MobileNav({
  activeView,
  moreOpen,
  onSelect,
  onToggleMore,
  onLogout,
}: MobileNavProps) {
  useEffect(() => {
    if (!moreOpen) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onToggleMore(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [moreOpen, onToggleMore]);

  const tabClass = (active: boolean) =>
    `flex-1 min-h-[52px] flex flex-col items-center justify-center gap-1 text-[11px] font-medium transition ${
      active ? "text-[#fdd48e]" : "text-[#8fa7c7] active:text-[#f3f6fa]"
    }`;

  function pickView(view: ViewId) {
    onSelect(view);
    onToggleMore(false);
  }

  return (
    <>
      {/* Slide-up More drawer */}
      {moreOpen && (
        <div className="md:hidden fixed inset-0 z-40 flex flex-col justify-end">
          <div
            className="absolute inset-0 bg-[#050b16]/70"
            onClick={() => onToggleMore(false)}
            aria-hidden="true"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label="More menu"
            className="relative z-10 rounded-t-2xl border-t border-[#213a5e] bg-[#0a1629] px-4 pt-3 pb-6 space-y-2"
          >
            <div className="flex items-center justify-between px-2 pb-2 border-b border-[#213a5e]">
              <span className="text-sm font-semibold text-[#f3f6fa]">Agent Platform</span>
              <button
                type="button"
                onClick={() => onToggleMore(false)}
                aria-label="Close menu"
                className="h-9 w-9 rounded-lg inline-flex items-center justify-center text-[#9cb2ce] hover:text-[#fdd48e]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-0.5 pt-1">
              {MORE_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = activeView === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => pickView(item.id)}
                    className={`w-full min-h-[44px] flex items-center gap-3 px-3 rounded-lg text-sm transition ${
                      active
                        ? "bg-[#2f7077]/30 text-[#f3f6fa] border border-[#2f7077]/65"
                        : "text-[#9cb2ce] hover:bg-[#132642] border border-transparent"
                    }`}
                  >
                    <Icon className={`h-4 w-4 shrink-0 ${active ? "text-[#fdd48e]" : ""}`} />
                    <span>{item.label}</span>
                  </button>
                );
              })}
            </div>

            <div className="pt-2 border-t border-[#213a5e]">
              <button
                type="button"
                onClick={() => {
                  onToggleMore(false);
                  void onLogout();
                }}
                className="w-full min-h-[44px] flex items-center gap-3 px-3 rounded-lg text-sm text-[#9cb2ce] hover:bg-[#132642] transition"
              >
                <LogOut className="h-4 w-4 shrink-0" />
                <span>Sign out</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Fixed 4-item mobile bottom bar */}
      <nav
        aria-label="Primary navigation"
        className="md:hidden shrink-0 border-t border-[#213a5e] bg-[#0a1629] px-1 flex items-stretch"
      >
        <button type="button" onClick={() => pickView("chat")} className={tabClass(activeView === "chat")}>
          <MessageSquare className="h-4.5 w-4.5" />
          <span>Chat</span>
        </button>
        <button type="button" onClick={() => pickView("tasks")} className={tabClass(activeView === "tasks")}>
          <CheckSquare className="h-4.5 w-4.5" />
          <span>Tasks</span>
        </button>
        <button
          type="button"
          onClick={() => pickView("calendar")}
          className={tabClass(activeView === "calendar")}
        >
          <Calendar className="h-4.5 w-4.5" />
          <span>Calendar</span>
        </button>
        <button
          type="button"
          onClick={() => onToggleMore(!moreOpen)}
          className={tabClass(moreOpen || MORE_VIEW_IDS.has(activeView))}
        >
          <Menu className="h-4.5 w-4.5" />
          <span>More</span>
        </button>
      </nav>
    </>
  );
}
