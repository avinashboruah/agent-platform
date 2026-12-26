import { Plug, Unplug } from "lucide-react";
import type { McpConnector } from "../types";

interface ToolsViewProps {
  connectors: McpConnector[];
  onDisconnect: (connectorId: string) => Promise<void>;
}

const STATUS_STYLES: Record<McpConnector["status"], string> = {
  available: "bg-[#0a1629] text-[#9cb2ce] border-[#213a5e]",
  connected: "bg-[#2f7077]/35 text-[#fdd48e] border-[#2f7077]",
  disconnected: "bg-[#0a1629] text-[#6f89ab] border-[#213a5e]",
  invalidated: "bg-red-500/15 text-red-200 border-red-400/35",
};

export function ToolsView({ connectors, onDisconnect }: ToolsViewProps) {
  return (
    <div className="p-6 max-w-4xl mx-auto space-y-4">
      <div className="flex items-center gap-2">
        <Plug className="h-4 w-4 text-[#fdd48e]" />
        <h2 className="text-sm font-semibold text-[#f3f6fa]">Available Tools</h2>
      </div>
      <p className="text-xs text-[#8fa7c7]">
        Optional external tools start disconnected with zero permissions. Connect only what you want
        your agents to use.
      </p>

      <div className="grid gap-3 md:grid-cols-2">
        {connectors.map((c) => (
          <div
            key={c.connector_id}
            className="rounded-xl border border-[#213a5e] bg-[#132642] p-4 flex flex-col justify-between gap-3"
          >
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div className="text-sm font-medium text-[#f3f6fa]">{c.display_name}</div>
                <span
                  className={`rounded-full border px-2 py-0.5 text-[11px] capitalize ${STATUS_STYLES[c.status]}`}
                >
                  {c.status}
                </span>
              </div>
              <p className="text-xs text-[#9cb2ce] leading-relaxed">{c.description}</p>
              <div className="text-[11px] text-[#6f89ab]">
                Access: {c.requested_scopes.join(", ")} ({c.permissions_granted} granted)
              </div>
              <p className="text-[11px] text-[#6f89ab] border-t border-[#213a5e] pt-2">
                {c.setup_hint}
              </p>
            </div>
            {c.status === "connected" && (
              <button
                type="button"
                onClick={() => onDisconnect(c.connector_id)}
                className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-red-400/35 bg-red-500/10 hover:bg-red-500/20 px-3 py-1.5 text-xs text-red-200 transition"
              >
                <Unplug className="h-3.5 w-3.5" />
                Disconnect
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
