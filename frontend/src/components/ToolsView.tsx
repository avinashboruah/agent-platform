import { useEffect, useState, type ComponentType } from "react";
import {
  Calendar,
  CheckSquare,
  FileText,
  FolderOpen,
  Info,
  Mail,
  MoreHorizontal,
  NotebookPen,
  Plug,
  Plus,
  Table2,
  Unplug,
  X,
} from "lucide-react";
import type { McpConnector } from "../types";

interface ToolsViewProps {
  connectors: McpConnector[];
  connectionNotice: string | null;
  onDisconnectGoogleAccount: () => Promise<void>;
  onConnectGoogleService: (connectorId: string) => Promise<void>;
  onDisconnect: (connectorId: string) => Promise<void>;
}

const CONNECTION_NOTICES: Record<string, { text: string; tone: "ok" | "warn" | "error" }> = {
  connected: { text: "Google service connected and verified.", tone: "ok" },
  denied: { text: "Google service connection was cancelled.", tone: "warn" },
  unavailable: { text: "Google sign-in succeeded, but the MCP service could not be verified. Check Google Cloud setup and retry Connect.", tone: "warn" },
  failed: { text: "Google service connection failed. Please try again.", tone: "error" },
};

const TOOL_ICONS: Record<
  string,
  { icon: ComponentType<{ className?: string }>; tileClass: string }
> = {
  "google-calendar": {
    icon: Calendar,
    tileClass: "bg-sky-500/20 text-sky-300 border-sky-400/25",
  },
  gmail: {
    icon: Mail,
    tileClass: "bg-rose-500/20 text-rose-300 border-rose-400/25",
  },
  "google-drive": {
    icon: FolderOpen,
    tileClass: "bg-amber-400/20 text-amber-200 border-amber-300/25",
  },
  "google-docs": {
    icon: FileText,
    tileClass: "bg-blue-500/20 text-blue-300 border-blue-400/25",
  },
  "google-sheets": {
    icon: Table2,
    tileClass: "bg-emerald-500/20 text-emerald-300 border-emerald-400/25",
  },
  "google-tasks": {
    icon: CheckSquare,
    tileClass: "bg-indigo-500/20 text-indigo-300 border-indigo-400/25",
  },
  "local-notes": {
    icon: NotebookPen,
    tileClass: "bg-[#2f7077]/30 text-[#9ad9df] border-[#2f7077]/60",
  },
};

export function ToolsView({
  connectors,
  connectionNotice,
  onConnectGoogleService,
  onDisconnectGoogleAccount,
  onDisconnect,
}: ToolsViewProps) {
  const [selected, setSelected] = useState<McpConnector | null>(null);
  const [menuId, setMenuId] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        setSelected(null);
        setMenuId(null);
        setActionError(null);
      }
    }
    window.addEventListener("keydown", onKey);
      return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function handleConnect(connectorId: string) {
    setActionError(null);
    setBusyId(connectorId);
    try {
      await onConnectGoogleService(connectorId);
      setSelected(null);
      setBusyId(null);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not start Google sign-in.");
      setBusyId(null);
    }
  }

  async function handleDisconnect(connectorId: string) {
    setActionError(null);
    setBusyId(connectorId);
    try {
      await onDisconnect(connectorId);
      setMenuId(null);
      setSelected((cur) => (cur?.connector_id === connectorId ? null : cur));
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not disconnect tool.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleDisconnectAccount() {
    if (!window.confirm("Disconnect your Google account and disable all Google services?")) return;
    setBusyId("google-account");
    setActionError(null);
    try { await onDisconnectGoogleAccount(); setSelected(null); }
    catch (err) { setActionError(err instanceof Error ? err.message : "Could not disconnect Google."); }
    finally { setBusyId(null); }
  }

  const notice = connectionNotice ? CONNECTION_NOTICES[connectionNotice] : null;

  return (
    <div className="p-5 md:p-8 max-w-4xl mx-auto space-y-5">
      {connectors.some(c => c.auth_mode === "oauth_web" && c.connect_available) && (
        <div className="text-xs text-[#9cb2ce] flex justify-between gap-3">
          <span>Google services share sign-in. Enable each separately. Read access only; approval-protected data may be omitted.</span>
          <button type="button" disabled={busyId !== null} onClick={() => void handleDisconnectAccount()} className="text-red-200 shrink-0 disabled:opacity-50">Disconnect Google account</button>
        </div>
      )}
      {actionError && !selected && <p role="alert" className="text-xs text-red-200">{actionError}</p>}
      {notice && (
        <div
          role="status"
          className={`rounded-xl border px-4 py-2.5 text-xs ${
            notice.tone === "ok"
              ? "border-[#2f7077]/60 bg-[#2f7077]/20 text-[#d6f0f2]"
              : notice.tone === "warn"
                ? "border-[#fdd48e]/40 bg-[#fdd48e]/10 text-[#fdd48e]"
                : "border-red-400/35 bg-red-500/15 text-red-200"
          }`}
        >
          {notice.text}
        </div>
      )}

      {actionError && !selected && (
        <div
          role="alert"
          className="rounded-xl border border-red-400/35 bg-red-500/15 px-4 py-2.5 text-xs text-red-200"
        >
          {actionError}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-x-12 gap-y-2">
        {connectors.map((c) => {
          const visual = TOOL_ICONS[c.connector_id] ?? {
            icon: Plug,
            tileClass: "bg-[#2f7077]/25 text-[#fdd48e] border-[#2f7077]/50",
          };
          const Icon = visual.icon;
          const isConnected = c.status === "connected";
          const menuOpen = menuId === c.connector_id;

          return (
            <div
              key={c.connector_id}
              className="relative flex items-center gap-3.5 px-3 py-3 -mx-3 rounded-xl hover:bg-[#132642]/75 transition"
            >
              <div
                className={`h-10 w-10 rounded-xl border flex items-center justify-center shrink-0 ${visual.tileClass}`}
              >
                <Icon className="h-5 w-5" />
              </div>

              <button
                type="button"
                onClick={() => {
                  setMenuId(null);
                  setActionError(null);
                  setSelected(c);
                }}
                className="min-w-0 flex-1 text-left"
              >
                <div className="text-sm font-medium text-[#f3f6fa] truncate">
                  {c.display_name}
                </div>
                <div className="text-xs text-[#8fa7c7] truncate">{c.description}</div>
              </button>

              {isConnected ? (
                <div className="relative shrink-0">
                  <button
                    type="button"
                    onClick={() => setMenuId(menuOpen ? null : c.connector_id)}
                    aria-label={`${c.display_name} options`}
                    title="Connected"
                    className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-[#9cb2ce] hover:text-[#fdd48e] hover:bg-[#0a1629]/70 transition"
                  >
                    <MoreHorizontal className="h-4.5 w-4.5" />
                  </button>

                  {menuOpen && (
                    <>
                      <div
                        className="fixed inset-0 z-10"
                        onClick={() => setMenuId(null)}
                        aria-hidden="true"
                      />
                      <div className="absolute right-0 mt-1 w-36 z-20 rounded-xl border border-[#213a5e] bg-[#0a1629] p-1 shadow-xl">
                        <button
                          type="button"
                          onClick={() => {
                            setMenuId(null);
                            setSelected(c);
                          }}
                          className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs text-[#d6e2f0] hover:bg-[#132642] transition"
                        >
                          <Info className="h-3.5 w-3.5" />
                          Details
                        </button>
                        <button
                          type="button"
                          disabled={busyId === c.connector_id}
                          onClick={() => void handleDisconnect(c.connector_id)}
                          className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs text-red-200 hover:bg-red-500/15 disabled:opacity-50 transition"
                        >
                          <Unplug className="h-3.5 w-3.5" />
                          Disconnect
                        </button>
                      </div>
                    </>
                  )}
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    setActionError(null);
                    setSelected(c);
                  }}
                  aria-label={`Connect ${c.display_name}`}
                  title="Connect"
                  className="h-8 w-8 shrink-0 rounded-lg inline-flex items-center justify-center text-[#9cb2ce] hover:text-[#fdd48e] hover:bg-[#0a1629]/70 transition"
                >
                  <Plus className="h-4.5 w-4.5" />
                </button>
              )}
            </div>
          );
        })}
      </div>

      {/* Details / setup modal (keeps backend details off the main list) */}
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
            aria-label={selected.display_name}
            className="relative z-10 w-full max-w-md rounded-2xl border border-[#213a5e] bg-[#0a1629] p-6 space-y-4 shadow-2xl"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-base font-semibold text-[#f3f6fa]">{selected.display_name}</h3>
                <p className="text-xs text-[#8fa7c7] mt-0.5">{selected.description}</p>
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

            <div className="text-xs text-[#9cb2ce] leading-relaxed border-t border-b border-[#213a5e] py-4 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[#6f89ab]">Status</span>
                <span
                  className={`font-medium ${
                    selected.status === "connected" ? "text-[#fdd48e]" : "text-[#d6e2f0]"
                  }`}
                >
                  {selected.status === "connected" ? "Connected" : "Not connected"}
                </span>
              </div>
              {selected.connected_account && (
                <div className="flex items-center justify-between gap-3">
                  <span className="text-[#6f89ab]">Account</span>
                  <span className="text-[#d6e2f0] truncate">{selected.connected_account}</span>
                </div>
              )}
              <p className="pt-1 text-[#9cb2ce]">{selected.setup_hint}</p>
              {selected.last_error && <p className="text-amber-200">This connection needs verification. Check that its API and MCP service are enabled in Google Cloud, then retry Connect.</p>}
            </div>

            {actionError && (
              <div
                role="alert"
                className="rounded-lg border border-red-400/35 bg-red-500/15 px-3 py-2 text-xs text-red-200"
              >
                {actionError}
              </div>
            )}

            <div className="flex justify-end gap-2">
              {selected.status === "connected" && selected.connect_available && (
                <button type="button" disabled={busyId !== null} onClick={() => void handleConnect(selected.connector_id)} className="text-xs text-[#fdd48e] disabled:opacity-50">Verify connection</button>
              )}
              {selected.status === "connected" ? (
                <button
                  type="button"
                  disabled={busyId === selected.connector_id}
                  onClick={() => void handleDisconnect(selected.connector_id)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-red-400/35 bg-red-500/15 hover:bg-red-500/25 disabled:opacity-50 px-3.5 py-2 text-xs font-medium text-red-200 transition"
                >
                  <Unplug className="h-3.5 w-3.5" />
                  Disconnect
                </button>
              ) : (
                selected.connect_available === true && (
                  <button
                    type="button"
                    disabled={busyId === selected.connector_id}
                    onClick={() => void handleConnect(selected.connector_id)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#fdd48e] hover:bg-[#fce0ad] disabled:opacity-60 px-3.5 py-2 text-xs font-semibold text-[#0e1e37] transition"
                  >
                    {busyId === selected.connector_id ? "Opening Google..." : `Connect ${selected.display_name}`}
                  </button>
                )
              )}
              <button
                type="button"
                onClick={() => {
                  setActionError(null);
                  setSelected(null);
                }}
                className="rounded-lg bg-[#2f7077]/40 hover:bg-[#2f7077]/60 border border-[#2f7077] px-4 py-2 text-xs font-medium text-[#f3f6fa] transition"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
