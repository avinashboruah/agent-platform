import type { ActivityReceipt } from "../types";

interface ActivityViewProps {
  activity: ActivityReceipt[];
}

const STATE_TONE: Record<string, string> = {
  verified: "text-[#fdd48e]",
  accepted: "text-[#8dd0d6]",
  blocked: "text-[#fdd48e]",
  failed: "text-red-300",
  unknown: "text-[#8fa7c7]",
};

export function ActivityView({ activity }: ActivityViewProps) {
  return (
    <div className="p-6 max-w-3xl mx-auto">
      {activity.length === 0 ? (
        <div className="py-12 text-center border-t border-b border-[#213a5e] text-sm text-[#8fa7c7]">
          No activity yet.
        </div>
      ) : (
        <ul className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
          {activity.map((item) => (
            <li
              key={`${item.operation_id}-${item.created_at}`}
              className="py-3.5 flex items-start justify-between gap-4"
            >
              <div className="min-w-0">
                <div className="text-sm text-[#f3f6fa]">{item.message}</div>
                <div className="text-xs text-[#6f89ab] mt-0.5 tabular-nums">
                  {item.reason} &nbsp; {item.created_at}
                </div>
              </div>
              <span
                className={`shrink-0 text-xs font-medium capitalize ${
                  STATE_TONE[item.state] ?? "text-[#8fa7c7]"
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
