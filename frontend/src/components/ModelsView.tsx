import { CheckCircle2, CircleDashed, Lock } from "lucide-react";
import type { HostMeta } from "../types";

interface ModelsViewProps {
  meta: HostMeta | null;
}

const PROVIDERS = [
  {
    id: "google",
    name: "Google Gemini",
    role: "Cloud model",
    envKey: "GOOGLE_API_KEY",
    note: "Recommended free-tier starter for planning and chat.",
  },
  {
    id: "openai",
    name: "OpenAI",
    role: "Cloud model",
    envKey: "OPENAI_API_KEY",
    note: "Optional provider for GPT models.",
  },
  {
    id: "anthropic",
    name: "Anthropic",
    role: "Cloud model",
    envKey: "ANTHROPIC_API_KEY",
    note: "Optional provider for Claude models.",
  },
  {
    id: "ollama",
    name: "Ollama",
    role: "Runs on your computer",
    envKey: "OLLAMA_BASE_URL",
    note: "Local inference with no data leaving your machine.",
  },
] as const;

export function ModelsView({ meta }: ModelsViewProps) {
  const configured = new Set(meta?.configured_providers ?? []);
  const isCloud = meta?.privacy_policy === "cloud_allowed";

  return (
    <div className="p-6 max-w-3xl mx-auto space-y-6">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-[#f3f6fa]">Active model</h2>
        <p className="text-sm text-[#fdd48e] font-medium">
          {meta?.model_name ?? "Offline test model"}
        </p>
        <p className="text-xs text-[#9cb2ce]">
          {isCloud
            ? "Cloud AI is turned on for this session."
            : "Private offline mode. Requests stay on your computer."}
        </p>
      </div>

      <div className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
        {PROVIDERS.map((provider) => {
          const ready = configured.has(provider.id);
          return (
            <div key={provider.id} className="py-4 px-2 flex items-start justify-between gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  {ready ? (
                    <CheckCircle2 className="h-4 w-4 text-[#fdd48e] shrink-0" />
                  ) : (
                    <CircleDashed className="h-4 w-4 text-[#6f89ab] shrink-0" />
                  )}
                  <span className="text-sm font-medium text-[#f3f6fa]">{provider.name}</span>
                  <span className="text-xs text-[#6f89ab]">{provider.role}</span>
                </div>
                <p className="text-xs text-[#9cb2ce] pl-6">{provider.note}</p>
              </div>
              <span
                className={`shrink-0 text-xs font-medium ${
                  ready ? "text-[#fdd48e]" : "text-[#6f89ab]"
                }`}
              >
                {ready ? "Key set" : "Not set"}
              </span>
            </div>
          );
        })}
      </div>

      <div className="flex items-start gap-2.5 text-xs text-[#8fa7c7] leading-relaxed">
        <Lock className="h-4 w-4 shrink-0 text-[#2f7077] mt-0.5" />
        <p>
          API keys stay strictly inside your local <code className="text-[#d6e2f0]">.env</code> file
          or OS keyring. The browser only sees whether a provider is configured.
        </p>
      </div>
    </div>
  );
}
