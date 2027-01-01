import {
  Bell,
  CalendarCheck,
  Plug,
  Puzzle,
  Smile,
  UserRound,
} from "lucide-react";
import type { ComponentType } from "react";
import type { ViewId } from "../../shared/types";

interface MobileMoreViewProps {
  notificationCount: number;
  onSelect: (view: ViewId) => void;
}

const MORE_CARDS: ReadonlyArray<{
  id: ViewId;
  label: string;
  icon: ComponentType<{ className?: string }>;
  iconClass: string;
}> = [
  {
    id: "profile",
    label: "Profile",
    icon: UserRound,
    iconClass: "text-amber-300",
  },
  {
    id: "tools",
    label: "Plugins",
    icon: Plug,
    iconClass: "text-teal-300",
  },
  {
    id: "personality",
    label: "Personality",
    icon: Smile,
    iconClass: "text-violet-300",
  },
  {
    id: "skills",
    label: "Skills",
    icon: Puzzle,
    iconClass: "text-sky-300",
  },
  {
    id: "approvals",
    label: "Notifications",
    icon: Bell,
    iconClass: "text-rose-300",
  },
  {
    id: "planner",
    label: "Planner",
    icon: CalendarCheck,
    iconClass: "text-app-accent",
  },
];

export function MobileMoreView({ notificationCount, onSelect }: MobileMoreViewProps) {
  return (
    <div className="px-4 py-5">
      <div className="grid grid-cols-2 gap-3.5">
        {MORE_CARDS.map((card) => {
          const Icon = card.icon;
          const showBadge = card.id === "approvals" && notificationCount > 0;
          return (
            <button
              key={card.id}
              type="button"
              onClick={() => onSelect(card.id)}
              className="relative min-h-[120px] rounded-3xl border border-app-border/90 bg-app-surface/90 p-4.5 flex flex-col items-start justify-between text-left active:bg-app-raised active:border-app-brand transition"
            >
              <div className="w-full flex items-start justify-between gap-2">
                <span className="text-[15px] font-medium text-app-text leading-snug tracking-tight">
                  {card.label}
                </span>
                {showBadge && (
                  <span className="min-w-[20px] h-5 px-1.5 rounded-full bg-app-accent text-app-accent-ink text-[11px] font-bold inline-flex items-center justify-center leading-none tabular-nums shrink-0">
                    {notificationCount}
                  </span>
                )}
              </div>
              <Icon className={`h-6 w-6 ${card.iconClass}`} />
            </button>
          );
        })}
      </div>
    </div>
  );
}
