import { Calendar, CheckSquare, Target } from "lucide-react";
import type { ComponentType } from "react";
import type { ViewId } from "../../shared/types";

interface MobilePlannerViewProps {
  onSelect: (view: ViewId) => void;
}

const PLANNER_CARDS: ReadonlyArray<{
  id: ViewId;
  label: string;
  description: string;
  icon: ComponentType<{ className?: string }>;
  iconClass: string;
}> = [
  {
    id: "tasks",
    label: "Tasks",
    description: "To-dos and open work",
    icon: CheckSquare,
    iconClass: "text-teal-300",
  },
  {
    id: "calendar",
    label: "Calendar",
    description: "Today's schedule",
    icon: Calendar,
    iconClass: "text-sky-300",
  },
  {
    id: "plans",
    label: "Reminders & Goals",
    description: "Alerts, goals, and routines",
    icon: Target,
    iconClass: "text-app-accent",
  },
];

export function MobilePlannerView({ onSelect }: MobilePlannerViewProps) {
  return (
    <div className="px-4 py-5 space-y-3">
      {PLANNER_CARDS.map((card) => {
        const Icon = card.icon;
        return (
          <button
            key={card.id}
            type="button"
            onClick={() => onSelect(card.id)}
            className="w-full min-h-[86px] rounded-3xl border border-app-border/90 bg-app-surface/90 px-4.5 py-4 flex items-center gap-4 text-left active:bg-app-raised active:border-app-brand transition"
          >
            <div className="h-12 w-12 rounded-2xl border border-app-border bg-app-deep/75 inline-flex items-center justify-center shrink-0">
              <Icon className={`h-5 w-5 ${card.iconClass}`} />
            </div>
            <div className="min-w-0">
              <div className="text-[15px] font-medium text-app-text tracking-tight">
                {card.label}
              </div>
              <div className="text-xs text-app-text-muted mt-0.5 leading-relaxed">
                {card.description}
              </div>
            </div>
          </button>
        );
      })}
    </div>
  );
}
