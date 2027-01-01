import { useEffect, useState } from "react";
import { Bell, CheckCircle2, LogOut, ShieldCheck, Unplug, X } from "lucide-react";
import { api } from "../shared/api";
import type { ThemeMode } from "../shared/hooks/useTheme";
import type { HostMeta, ModelProviderItem, ModelsOverview } from "../shared/types";
import { ThemeToggle } from "./ThemeToggle";

interface SettingsViewProps {
  meta: HostMeta | null;
  models: ModelsOverview | null;
  theme: ThemeMode;
  onSetTheme: (theme: ThemeMode) => void;
  onRefresh: () => Promise<void>;
  onLogout: () => Promise<void>;
}

const KIND_LABELS: Record<ModelProviderItem["kind"], string> = {
  cloud: "Cloud model",
  local: "Runs on your computer",
  hybrid: "Cloud or local URL",
};

export function SettingsView({
  meta,
  models,
  theme,
  onSetTheme,
  onRefresh,
  onLogout,
}: SettingsViewProps) {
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
    <div className="px-4 py-5 md:p-6 max-w-3xl mx-auto space-y-6">
      <section className="space-y-3">
        <div className="space-y-0.5">
          <h2 className="text-sm font-semibold text-app-text">Appearance</h2>
          <p className="text-xs text-app-text-muted">
            Switch between Warm Paper (day) and Dusk Plum (night).
          </p>
        </div>

        <div className="flex items-center justify-between gap-4 rounded-2xl border border-app-border bg-app-surface/70 px-4 py-3.5">
          <div className="min-w-0">
            <div className="text-sm font-medium text-app-text">
              {theme === "dark" ? "Night — Dusk Plum & Linen" : "Day — Warm Paper & Sage"}
            </div>
            <div className="text-xs text-app-text-muted">Saved on this device</div>
          </div>

          <ThemeToggle
            isDark={theme === "dark"}
            onChange={(isDark) => onSetTheme(isDark ? "dark" : "light")}
          />
        </div>
      </section>

      <section className="space-y-3">
        <div className="space-y-0.5">
          <h2 className="text-sm font-semibold text-app-text">AI providers</h2>
          <p className="text-xs text-app-text-muted">
            Connect providers here, then switch between specific models inside Chat.
          </p>
        </div>

        <div className="divide-y divide-app-border border-t border-b border-app-border">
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
                      <CheckCircle2 className="h-3.5 w-3.5 text-app-accent shrink-0" />
                    )}
                    <span className="text-sm font-medium text-app-text truncate">
                      {provider.name}
                    </span>
                    <span className="text-xs text-app-text-muted hidden sm:inline">
                      {KIND_LABELS[provider.kind]}
                    </span>
                  </div>
                  <p className="text-xs text-app-text-muted truncate">{provider.note}</p>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  <span
                    className={`text-xs font-medium hidden sm:inline ${
                      provider.connected ? "text-app-accent" : "text-app-text-muted"
                    }`}
                  >
                    {statusText}
                  </span>
                  <button
                    type="button"
                    onClick={() => openProvider(provider)}
                    className="min-h-[38px] rounded-xl border border-app-border bg-app-surface hover:border-app-brand px-3.5 text-xs font-medium text-app-text transition"
                  >
                    {provider.connected ? "Manage" : "Connect"}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <div className="divide-y divide-app-border border-t border-b border-app-border">
        <section className="py-5 flex items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <Bell className="h-4 w-4 text-app-accent mt-0.5 shrink-0" />
            <div className="space-y-0.5">
              <div className="text-sm font-medium text-app-text">Notifications</div>
              <p className="text-xs text-app-text-muted">Reminder push alerts via Apprise.</p>
            </div>
          </div>
          <span
            className={`text-xs font-medium shrink-0 ${
              meta?.notifications_configured ? "text-app-accent" : "text-app-text-muted"
            }`}
          >
            {meta?.notifications_configured ? "Connected" : "Not configured"}
          </span>
        </section>

        <section className="py-5 flex items-start gap-3">
          <ShieldCheck className="h-4 w-4 text-app-brand mt-0.5 shrink-0" />
          <div className="space-y-0.5">
            <div className="text-sm font-medium text-app-text">Local security</div>
            <p className="text-xs text-app-text-muted max-w-[58ch] leading-relaxed">
              API keys saved in Settings go into your OS keyring and are never sent back to the
              browser. OAuth tokens stay encrypted server-side.
            </p>
          </div>
        </section>

        <section className="py-5 flex items-center justify-between gap-4">
          <div>
            <div className="text-sm font-medium text-app-text">Session</div>
            <p className="text-xs text-app-text-muted">Sign out and clear your session cookie.</p>
          </div>
          <button
            type="button"
            onClick={() => void onLogout()}
            className="min-h-[40px] inline-flex items-center gap-1.5 rounded-xl border border-app-brand/65 bg-app-brand/25 hover:bg-app-brand/40 px-4 text-xs font-medium text-app-text transition shrink-0"
          >
            <LogOut className="h-3.5 w-3.5" />
            Sign out
          </button>
        </section>
      </div>

      {selected && (
        <div className="fixed inset-0 z-40 flex items-center justify-center p-4">
          <div
            className="absolute inset-0 bg-app-scrim/75"
            onClick={() => setSelected(null)}
            aria-hidden="true"
          />
          <div
            role="dialog"
            aria-modal="true"
            aria-label={selected.name}
            className="relative z-10 w-full max-w-md rounded-2xl border border-app-border bg-app-deep p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-app-text">{selected.name}</h3>
                <p className="text-xs text-app-text-muted mt-0.5">{selected.note}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelected(null)}
                aria-label="Close"
                className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-app-text-muted hover:text-app-text hover:bg-app-surface transition"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {!selected.installed && (
              <div className="rounded-lg border border-app-accent/35 bg-app-accent/10 px-3 py-2 text-xs text-app-accent">
                Install the optional package to run requests:{" "}
                <code className="font-mono text-app-accent-hover">{selected.install_hint}</code>
              </div>
            )}

            <div className="space-y-3 border-t border-b border-app-border py-4">
              {selected.requires_base_url && (
                <label className="block space-y-1">
                  <span className="text-xs text-app-text-soft">Base URL</span>
                  <input
                    type="url"
                    value={baseUrl}
                    onChange={(e) => setBaseUrl(e.target.value)}
                    placeholder={
                      selected.id === "ollama"
                        ? "http://127.0.0.1:11434"
                        : "https://openrouter.ai/api/v1"
                    }
                    className="w-full rounded-lg border border-app-border bg-app-surface px-3 py-2 text-xs text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-2 focus:ring-app-accent/60"
                  />
                </label>
              )}

              <label className="block space-y-1">
                <span className="text-xs text-app-text-soft">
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
                  className="w-full rounded-lg border border-app-border bg-app-surface px-3 py-2 text-xs text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-2 focus:ring-app-accent/60"
                />
              </label>

              <label className="block space-y-1">
                <span className="text-xs text-app-text-soft">Default model ID</span>
                <input
                  type="text"
                  value={defaultModel}
                  onChange={(e) => setDefaultModel(e.target.value)}
                  placeholder={selected.default_model}
                  className="w-full rounded-lg border border-app-border bg-app-surface px-3 py-2 text-xs text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-2 focus:ring-app-accent/60"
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

            <div className="flex flex-wrap justify-end gap-2">
              {selected.connected && selected.credential_source === "keyring" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleDisconnect(selected.id)}
                  className="min-h-[40px] inline-flex items-center gap-1.5 rounded-xl border border-red-400/35 bg-red-500/15 hover:bg-red-500/25 disabled:opacity-50 px-3.5 text-xs font-medium text-red-200 transition"
                >
                  <Unplug className="h-3.5 w-3.5" />
                  Disconnect
                </button>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSave()}
                className="min-h-[40px] rounded-xl bg-app-accent hover:bg-app-accent-hover disabled:opacity-50 px-4 text-xs font-semibold text-app-accent-ink transition"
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
