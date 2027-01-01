import type { ActivityReceipt } from "../shared/types";

interface ActivityViewProps {
  activity: ActivityReceipt[];
}

const STATE_TONE: Record<string, string> = {
  verified: "text-app-accent",
  accepted: "text-app-accent",
  blocked: "text-app-accent",
  failed: "text-red-300",
  unknown: "text-app-text-muted",
};

export function ActivityView({ activity }: ActivityViewProps) {
  return (
    <div className="px-4 py-5 md:p-6 max-w-3xl mx-auto">
      {activity.length === 0 ? (
        <div className="py-12 px-4 text-center rounded-2xl border border-dashed border-app-border bg-app-deep/55 text-sm text-app-text-muted">
          No activity yet.
        </div>
      ) : (
        <ul className="divide-y divide-app-border border-t border-b border-app-border">
          {activity.map((item) => (
            <li
              key={`${item.operation_id}-${item.created_at}`}
              className="py-3.5 flex items-start justify-between gap-4"
            >
              <div className="min-w-0">
                <div className="text-sm text-app-text">{item.message}</div>
                <div className="text-xs text-app-text-muted mt-0.5 tabular-nums">
                  {item.reason} &nbsp; {item.created_at}
                </div>
              </div>
              <span
                className={`shrink-0 text-xs font-medium capitalize ${
                  STATE_TONE[item.state] ?? "text-app-text-muted"
                }`}
              >
                {item.state}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
