import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown, Settings } from "lucide-react";
import { api } from "../api";
import type { ModelsOverview } from "../types";

interface ModelPickerProps {
  models: ModelsOverview | null;
  privacyPolicy: "local_only" | "cloud_allowed";
  onSelect: () => Promise<void>;
  onOpenSettings: () => void;
}

export function ModelPicker({
  models,
  privacyPolicy,
  onSelect,
  onOpenSettings,
}: ModelPickerProps) {
  const [open, setOpen] = useState(false);
  const [customModel, setCustomModel] = useState("");
  const [customProvider, setCustomProvider] = useState("");
  const [liveLists, setLiveLists] = useState<Record<string, string[]>>({});
  const [error, setError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const connected = (models?.providers ?? []).filter(
    (p) => p.connected && (p.is_local || privacyPolicy === "cloud_allowed"),
  );

  useEffect(() => {
    if (!open) return;
    function onDocClick(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onDocClick);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    if (!customProvider && connected.length > 0) {
      setCustomProvider(connected[0].id);
    }
    for (const provider of connected) {
      if (liveLists[provider.id]) continue;
      void api
        .listProviderModels(provider.id)
        .then((res) => {
          setLiveLists((prev) => ({ ...prev, [provider.id]: res.models }));
        })
        .catch(() => {});
    }
  }, [open, connected, customProvider, liveLists]);

  async function choose(providerId: string, modelName: string) {
    setError(null);
    try {
      await api.setActiveModel(providerId, modelName);
      setOpen(false);
      setCustomModel("");
      await onSelect();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not switch model.");
    }
  }

  const activeName = models?.active.model_name ?? "Offline test model";
  const activeProvider = models?.active.provider_id ?? "default";

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        className="inline-flex items-center gap-1.5 rounded-lg border border-[#213a5e] bg-[#0e1e37] hover:border-[#2f7077] px-2.5 py-1 text-xs text-[#d6e2f0] transition max-w-[200px] sm:max-w-[240px]"
      >
        <span className="truncate">{activeName}</span>
        <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[#8fa7c7]" />
      </button>

      {open && (
        <div
          role="menu"
          className="absolute right-0 bottom-full mb-2 w-72 z-30 rounded-xl border border-[#213a5e] bg-[#0a1629] shadow-2xl overflow-hidden"
        >
          <div className="max-h-72 overflow-y-auto p-1.5 space-y-2">
            {connected.map((provider) => {
              const options = liveLists[provider.id]?.length
                ? liveLists[provider.id]
                : provider.models;
              return (
                <div key={provider.id} className="space-y-0.5">
                  <div className="px-2.5 py-1 text-[11px] font-medium text-[#6f89ab]">
                    {provider.name}
                  </div>
                  {options.map((modelId) => {
                    const isActive =
                      activeName === modelId &&
                      (activeProvider === provider.id || activeProvider === "default");
                    return (
                      <button
                        key={`${provider.id}:${modelId}`}
                        type="button"
                        onClick={() => void choose(provider.id, modelId)}
                        className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-xs transition ${
                          isActive
                            ? "bg-[#2f7077]/30 text-[#fdd48e]"
                            : "text-[#d6e2f0] hover:bg-[#132642]"
                        }`}
                      >
                        <span className="truncate">{modelId}</span>
                        {isActive && <Check className="h-3.5 w-3.5 shrink-0" />}
                      </button>
                    );
                  })}
                </div>
              );
            })}

            <div className="space-y-0.5 pt-1 border-t border-[#213a5e]">
              <button
                type="button"
                onClick={() => void choose("offline", "Offline test model")}
                className={`w-full flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg text-xs transition ${
                  activeProvider === "offline"
                    ? "bg-[#2f7077]/30 text-[#fdd48e]"
                    : "text-[#9cb2ce] hover:bg-[#132642]"
                }`}
              >
                <span>Offline test model</span>
                {activeProvider === "offline" && <Check className="h-3.5 w-3.5 shrink-0" />}
              </button>
            </div>
          </div>

          {connected.length > 0 && (
            <div className="p-2 border-t border-[#213a5e] bg-[#0e1e37]/50 space-y-1.5">
              <div className="flex gap-1.5">
                <select
                  aria-label="Provider for custom model"
                  value={customProvider}
                  onChange={(e) => setCustomProvider(e.target.value)}
                  className="rounded-md border border-[#213a5e] bg-[#132642] px-1.5 py-1 text-[11px] text-[#d6e2f0] focus:outline-none"
                >
                  {connected.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  value={customModel}
                  onChange={(e) => setCustomModel(e.target.value)}
                  placeholder="Custom model ID"
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && customModel.trim()) {
                      e.preventDefault();
                      void choose(customProvider || connected[0].id, customModel.trim());
                    }
                  }}
                  className="flex-1 min-w-0 rounded-md border border-[#213a5e] bg-[#132642] px-2 py-1 text-[11px] text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-1 focus:ring-[#fdd48e]/60"
                />
                <button
                  type="button"
                  disabled={!customModel.trim()}
                  onClick={() =>
                    void choose(customProvider || connected[0].id, customModel.trim())
                  }
                  className="rounded-md bg-[#2f7077]/40 hover:bg-[#2f7077]/65 disabled:opacity-40 px-2 py-1 text-[11px] text-[#f3f6fa]"
                >
                  Use
                </button>
              </div>
              {error && <p className="text-[11px] text-red-200 px-0.5">{error}</p>}
            </div>
          )}

          <button
            type="button"
            onClick={() => {
              setOpen(false);
              onOpenSettings();
            }}
            className="w-full flex items-center gap-2 px-3 py-2 border-t border-[#213a5e] text-xs text-[#9cb2ce] hover:text-[#fdd48e] hover:bg-[#132642] transition"
          >
            <Settings className="h-3.5 w-3.5" />
            Manage providers in Settings
          </button>
        </div>
      )}
    </div>
  );
}
