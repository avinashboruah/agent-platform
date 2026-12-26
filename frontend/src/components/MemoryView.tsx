import { Brain, Lock } from "lucide-react";
import type { HostMeta } from "../types";

interface MemoryViewProps {
  meta: HostMeta | null;
}

export function MemoryView({ meta }: MemoryViewProps) {
  const modeLabel =
    meta?.memory_mode === "mem0" ? "Local semantic memory (Mem0 + Qdrant)" : "Offline test memory";

  return (
    <div className="p-6 max-w-4xl mx-auto space-y-4">
      <div className="rounded-xl border border-[#213a5e] bg-[#132642] p-5 flex items-start gap-3">
        <Brain className="h-5 w-5 text-[#fdd48e] shrink-0 mt-0.5" />
        <div className="space-y-1">
          <div className="text-sm font-medium text-[#f3f6fa]">Shared across all agents</div>
          <p className="text-xs text-[#9cb2ce] leading-relaxed">
            Storage: <span className="text-[#f3f6fa]">{modeLabel}</span>. Only facts you approve are
            remembered, and you decide which agents can read or share them.
          </p>
        </div>
      </div>

      <div className="rounded-xl border border-dashed border-[#213a5e] bg-[#0a1629]/60 p-6 text-xs text-[#8fa7c7] flex items-center gap-2.5">
        <Lock className="h-4 w-4 shrink-0 text-[#2f7077]" />
        <span>
          Controls to review suggestions, edit preferences, share with agents, or forget items will
          appear here next.
        </span>
      </div>
    </div>
  );
}
