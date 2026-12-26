import { useEffect, useState } from "react";
import { Bell, CheckCircle2, LogOut, ShieldCheck, Unplug, X } from "lucide-react";
import { api } from "../api";
import type { HostMeta, ModelProviderItem, ModelsOverview } from "../types";

interface SettingsViewProps {
  meta: HostMeta | null;
  models: ModelsOverview | null;
  onRefresh: () => Promise<void>;
  onLogout: () => Promise<void>;
}

const KIND_LABELS: Record<ModelProviderItem["kind"], string> = {
  cloud: "Cloud model",
  local: "Runs on your computer",
  hybrid: "Cloud or local URL",
};

export function SettingsView({ meta, models, onRefresh, onLogout }: SettingsViewProps) {
  const [selected, setSelected] = useState<ModelProviderItem | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [defaultModel, setDefaultModel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setSelected(null);
        setError(null);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  function openProvider(provider: ModelProviderItem) {
    setSelected(provider);
    setApiKey("");
    setBaseUrl(provider.base_url);
    setDefaultModel(provider.default_model);
    setError(null);
  }

  async function handleSave() {
    if (!selected) return;
    setBusy(true);
    setError(null);
    try {
      await api.connectModelProvider(selected.id, {
        ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
        ...(baseUrl.trim() ? { base_url: baseUrl.trim() } : {}),
        ...(defaultModel.trim() ? { default_model: defaultModel.trim() } : {}),
      });
      setApiKey("");
      setSelected(null);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save provider settings.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDisconnect(providerId: string) {
    setBusy(true);
    setError(null);
    try {
      await api.disconnectModelProvider(providerId);
      setSelected(null);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not disconnect provider.");
    } finally {
      setBusy(false);
    }
  }

  const providers = models?.providers ?? [];

  return (
    <div className="p-5 md:p-6 max-w-3xl mx-auto space-y-8">
      <section className="space-y-3">
        <div className="space-y-0.5">
          <h2 className="text-sm font-semibold text-[#f3f6fa]">AI providers</h2>
          <p className="text-xs text-[#8fa7c7]">
            Connect providers here, then switch between specific models inside Chat.
          </p>
        </div>

        <div className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
          {providers.map((provider) => {
            const statusText = provider.connected
              ? provider.credential_source === "env"
                ? "Env key"
                : "Connected"
              : "Not connected";

            return (
              <div
                key={provider.id}
                className="py-4 flex items-center justify-between gap-4"
              >
                <div className="min-w-0 space-y-0.5">
                  <div className="flex items-center gap-2">
                    {provider.connected && (
                      <CheckCircle2 className="h-3.5 w-3.5 text-[#fdd48e] shrink-0" />
                    )}
                    <span className="text-sm font-medium text-[#f3f6fa] truncate">
                      {provider.name}
                    </span>
                    <span className="text-xs text-[#6f89ab] hidden sm:inline">
                      {KIND_LABELS[provider.kind]}
                    </span>
                  </div>
                  <p className="text-xs text-[#8fa7c7] truncate">{provider.note}</p>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  <span
                    className={`text-xs font-medium hidden sm:inline ${
                      provider.connected ? "text-[#fdd48e]" : "text-[#6f89ab]"
                    }`}
                  >
                    {statusText}
                  </span>
                  <button
                    type="button"
                    onClick={() => openProvider(provider)}
                    className="rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] px-3 py-1.5 text-xs font-medium text-[#f3f6fa] transition"
                  >
                    {provider.connected ? "Manage" : "Connect"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <div className="divide-y divide-[#213a5e] border-t border-b border-[#213a5e]">
        <section className="py-5 flex items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <Bell className="h-4 w-4 text-[#fdd48e] mt-0.5 shrink-0" />
            <div className="space-y-0.5">
              <div className="text-sm font-medium text-[#f3f6fa]">Notifications</div>
              <p className="text-xs text-[#8fa7c7]">Reminder push alerts via Apprise.</p>
            </div>
          </div>
          <span
            className={`text-xs font-medium shrink-0 ${
              meta?.notifications_configured ? "text-[#fdd48e]" : "text-[#6f89ab]"
            }`}
          >
            {meta?.notifications_configured ? "Connected" : "Not configured"}
          </span>
        </section>

        <section className="py-5 flex items-start gap-3">
          <ShieldCheck className="h-4 w-4 text-[#2f7077] mt-0.5 shrink-0" />
          <div className="space-y-0.5">
            <div className="text-sm font-medium text-[#f3f6fa]">Local security</div>
            <p className="text-xs text-[#8fa7c7] max-w-[58ch] leading-relaxed">
              API keys saved in Settings go into your OS keyring and are never sent back to the
              browser. OAuth tokens stay encrypted server-side.
            </p>
          </div>
        </section>

        <section className="py-5 flex items-center justify-between gap-4">
          <div>
            <div className="text-sm font-medium text-[#f3f6fa]">Session</div>
            <p className="text-xs text-[#8fa7c7]">Sign out and clear your session cookie.</p>
          </div>
          <button
            type="button"
            onClick={() => void onLogout()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#2f7077]/65 bg-[#2f7077]/25 hover:bg-[#2f7077]/40 px-3.5 py-2 text-xs font-medium text-[#f3f6fa] transition"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </button>
        </section>
      </div>

      {selected && (
        <div className="fixed inset-0 z-40 flex items-center justify-center p-4">
          <div
            className="absolute inset-0 bg-[#050b16]/75"
            onClick={() => setSelected(null)}
            aria-hidden="true"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label={selected.name}
            className="relative z-10 w-full max-w-md rounded-2xl border border-[#213a5e] bg-[#0a1629] p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-[#f3f6fa]">{selected.name}</h3>
                <p className="text-xs text-[#8fa7c7] mt-0.5">{selected.note}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                aria-label="Close"
                className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-[#8fa7c7] hover:text-[#f3f6fa] hover:bg-[#132642] transition"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {!selected.installed && (
              <div className="rounded-lg border border-[#fdd48e]/35 bg-[#fdd48e]/10 px-3 py-2 text-xs text-[#fdd48e]">
                Install the optional package to run requests:{" "}
                <code className="font-mono text-[#fff1cf]">{selected.install_hint}</code>
              </div>
            )}

            <div className="space-y-3 border-t border-b border-[#213a5e] py-4">
              {selected.requires_base_url && (
                <label className="block space-y-1">
                  <span className="text-xs text-[#9cb2ce]">Base URL</span>
                  <input
                    type="url"
                    value={baseUrl}
                    onChange={(e) => setBaseUrl(e.target.value)}
                    placeholder={
                      selected.id === "ollama"
                        ? "http://127.0.0.1:11434"
                        : "https://openrouter.ai/api/v1"
                    }
                    className="w-full rounded-lg border border-[#213a5e] bg-[#132642] px-3 py-2 text-xs text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
                  />
                </label>
              )}

              <label className="block space-y-1">
                <span className="text-xs text-[#9cb2ce]">
                  {selected.requires_api_key ? "API key" : "API key (optional)"}
                </span>
                <input
                  type="password"
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  autoComplete="off"
                  placeholder={
                    selected.connected ? "Leave blank to keep saved key" : "Paste API key"
                  }
                  className="w-full rounded-lg border border-[#213a5e] bg-[#132642] px-3 py-2 text-xs text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs text-[#9cb2ce]">Default model ID</span>
                <input
                  type="text"
                  value={defaultModel}
                  onChange={(e) => setDefaultModel(e.target.value)}
                  placeholder={selected.default_model}
                  className="w-full rounded-lg border border-[#213a5e] bg-[#132642] px-3 py-2 text-xs text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
                />
              </label>
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-lg border border-red-400/35 bg-red-500/15 px-3 py-2 text-xs text-red-200"
              >
                {error}
              </div>
            )}

            <div className="flex justify-end gap-2">
              {selected.connected && selected.credential_source === "keyring" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleDisconnect(selected.id)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-red-400/35 bg-red-500/15 hover:bg-red-500/25 disabled:opacity-50 px-3 py-2 text-xs font-medium text-red-200 transition"
                >
                  <Unplug className="h-3.5 w-3.5" />
                  Disconnect
                </button>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSave()}
                className="rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] disabled:opacity-50 px-4 py-2 text-xs font-semibold text-[#0e1e37] transition"
              >
                {busy ? "Saving..." : "Save provider"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
