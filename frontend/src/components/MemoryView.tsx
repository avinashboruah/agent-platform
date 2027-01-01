import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Check, Lock, Pencil, Plus, Trash2, X } from "lucide-react";
import { api } from "../shared/api";
import type { HostMeta, MemoryRecord, MemorySuggestion } from "../shared/types";

interface MemoryViewProps {
  meta: HostMeta | null;
}

export function MemoryView({ meta }: MemoryViewProps) {
  const [records, setRecords] = useState<MemoryRecord[]>([]);
  const [pending, setPending] = useState<MemorySuggestion[]>([]);
  const [loading, setLoading] = useState(true);
  const [newText, setNewText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [shareTarget, setShareTarget] = useState<Record<string, string>>({});

  const loadMemory = useCallback(async () => {
    try {
      const data = await api.getMemory();
      setRecords(data.records);
      setPending(data.pending);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load memory.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMemory();
  }, [loadMemory]);

  async function handleAdd(e: FormEvent) {
    e.preventDefault();
    const cleaned = newText.trim();
    if (!cleaned || saving) return;
    setSaving(true);
    setError(null);
    try {
      await api.addMemory(cleaned, true);
      setNewText("");
      await loadMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save memory.");
    } finally {
      setSaving(false);
    }
  }

  async function handleConfirm(suggestionId: string) {
    setError(null);
    try {
      await api.confirmMemorySuggestion(suggestionId);
      await loadMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not keep suggestion.");
    }
  }

  async function handleDiscard(suggestionId: string) {
    setError(null);
    try {
      await api.discardMemorySuggestion(suggestionId);
      await loadMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not discard suggestion.");
    }
  }

  async function handleSaveEdit(record: MemoryRecord) {
    const cleaned = editText.trim();
    if (!cleaned) return;
    setError(null);
    try {
      await api.reviseMemory(record.record_id, record.revision, cleaned);
      setEditingId(null);
      setEditText("");
      await loadMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update memory.");
    }
  }

  async function handleForget(recordId: string) {
    setError(null);
    try {
      await api.forgetMemory(recordId);
      await loadMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not forget memory.");
    }
  }

  async function handleGrantShare(recordId: string) {
    const target = (shareTarget[recordId] ?? "").trim();
    if (!target) return;
    setError(null);
    try {
      await api.grantMemoryShare(recordId, target);
      setShareTarget((prev) => ({ ...prev, [recordId]: "" }));
      await loadMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not share memory.");
    }
  }

  async function handleRevokeShare(recordId: string, targetAgentId: string) {
    setError(null);
    try {
      await api.revokeMemoryShare(recordId, targetAgentId);
      await loadMemory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not revoke access.");
    }
  }

  const modeLabel =
    meta?.memory_mode === "mem0"
      ? "Semantic search enabled (Mem0 + Qdrant)"
      : "Saved locally (offline search)";

  return (
    <div className="px-4 py-5 md:p-6 max-w-3xl mx-auto space-y-6">
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-app-text tracking-tight">Shared across all agents</h2>
        <p className="text-xs text-app-text-muted max-w-[62ch] leading-relaxed">
          {modeLabel}. Only approved facts are remembered. Forgotten items stay deleted even after
          restoring a backup.
        </p>
      </div>

      {/* Add preference */}
      <form onSubmit={handleAdd} className="flex flex-col sm:flex-row gap-2">
        <input
          type="text"
          value={newText}
          onChange={(e) => setNewText(e.target.value)}
          placeholder="Add a preference (for example: I prefer morning study)"
          className="flex-1 min-w-0 min-h-[42px] rounded-xl border border-app-border bg-app-surface px-4 py-2.5 text-sm text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-2 focus:ring-app-accent/60"
        />
        <button
          type="submit"
          disabled={saving || !newText.trim()}
          className="min-h-[42px] inline-flex items-center justify-center gap-1.5 rounded-xl bg-app-accent hover:bg-app-accent-hover disabled:opacity-50 disabled:cursor-not-allowed px-4 text-sm font-semibold text-app-accent-ink transition shrink-0"
        >
          <Plus className="h-4 w-4" />
          Save
        </button>
      </form>

      {error && (
        <div className="rounded-lg border border-red-400/35 bg-red-500/10 px-3.5 py-2.5 text-xs text-red-200">
          {error}
        </div>
      )}

      {/* Pending suggestions */}
      {pending.length > 0 && (
        <section className="space-y-2">
          <h3 className="text-xs font-medium text-app-accent">Waiting for your review</h3>
          <ul className="divide-y divide-app-border border-t border-b border-app-border">
            {pending.map((sug) => (
              <li key={sug.suggestion_id} className="py-4 flex items-start justify-between gap-4">
                <div className="space-y-1 min-w-0">
                  <div className="text-sm text-app-text">{sug.text}</div>
                  <div className="text-xs text-app-text-muted">
                    Source: {sug.source} &nbsp; Expires {sug.expires_at}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => void handleConfirm(sug.suggestion_id)}
                    className="inline-flex items-center gap-1 rounded-lg bg-app-accent hover:bg-app-accent-hover px-3 py-1.5 text-xs font-semibold text-app-accent-ink transition"
                  >
                    <Check className="h-3.5 w-3.5" />
                    Keep
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDiscard(sug.suggestion_id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-app-border bg-app-surface hover:border-app-brand px-3 py-1.5 text-xs text-app-text-soft transition"
                  >
                    <X className="h-3.5 w-3.5" />
                    Discard
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Saved records */}
      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-medium text-app-text-muted">Remembered</h3>
          <span className="text-xs text-app-text-muted tabular-nums">{records.length}</span>
        </div>

        {loading ? (
          <div className="py-8 text-xs text-app-text-muted">Loading memory...</div>
        ) : records.length === 0 ? (
          <div className="py-10 text-center border-t border-b border-app-border text-sm text-app-text-muted">
            Nothing remembered yet. Add a preference above when you are ready.
          </div>
        ) : (
          <ul className="divide-y divide-app-border border-t border-b border-app-border">
            {records.map((rec) => {
              const isEditing = editingId === rec.record_id;
              return (
                <li key={rec.record_id} className="py-4 space-y-2">
                  {isEditing ? (
                    <div className="flex flex-wrap gap-2">
                      <input
                        type="text"
                        value={editText}
                        onChange={(e) => setEditText(e.target.value)}
                        className="flex-1 min-w-[180px] rounded-xl border border-app-brand bg-app-deep px-3 py-2 text-sm text-app-text focus:outline-none focus:ring-2 focus:ring-app-accent/60"
                      />
                      <button
                        type="button"
                        onClick={() => void handleSaveEdit(rec)}
                        className="min-h-[38px] rounded-xl bg-app-accent hover:bg-app-accent-hover px-3.5 text-xs font-semibold text-app-accent-ink transition"
                      >
                        Save
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(null);
                          setEditText("");
                        }}
                        className="min-h-[38px] rounded-xl border border-app-border bg-app-surface px-3.5 text-xs text-app-text-soft transition"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-start justify-between gap-4">
                      <div className="space-y-1 min-w-0">
                        <div className="text-sm text-app-text">{rec.text}</div>
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-0.5 text-xs text-app-text-muted">
                          <span className="tabular-nums">v{rec.revision}</span>
                          <span>Owner: {rec.owner_agent_id}</span>
                          {rec.owner_locked && (
                            <span className="inline-flex items-center gap-1 text-app-accent">
                              <Lock className="h-3 w-3" />
                              Locked to you
                            </span>
                          )}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 pt-1">
                          {rec.shared_with_agents.map((agentId) => (
                            <button
                              key={agentId}
                              type="button"
                              onClick={() => void handleRevokeShare(rec.record_id, agentId)}
                              title={`Revoke ${agentId} access`}
                              className="inline-flex items-center gap-1 rounded-full border border-app-brand/65 bg-app-brand/20 px-2 py-0.5 text-[11px] text-app-text-soft hover:border-red-400/50 hover:text-red-200 transition"
                            >
                              {agentId}
                              <X className="h-2.5 w-2.5" />
                            </button>
                          ))}
                          <input
                            type="text"
                            value={shareTarget[rec.record_id] ?? ""}
                            onChange={(e) =>
                              setShareTarget((prev) => ({
                                ...prev,
                                [rec.record_id]: e.target.value,
                              }))
                            }
                            onKeyDown={(e) => {
                              if (e.key === "Enter") {
                                e.preventDefault();
                                void handleGrantShare(rec.record_id);
                              }
                            }}
                            placeholder="+ Share with agent"
                            className="w-36 rounded-full border border-app-border bg-app-deep px-2.5 py-0.5 text-[11px] text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-1 focus:ring-app-accent/60"
                          />
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <button
                          type="button"
                          onClick={() => {
                            setEditingId(rec.record_id);
                            setEditText(rec.text);
                          }}
                          aria-label="Edit memory"
                          title="Edit"
                          className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-app-text-muted hover:text-app-text hover:bg-app-surface transition"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleForget(rec.record_id)}
                          aria-label="Forget memory"
                          title="Forget"
                          className="h-8 w-8 rounded-lg inline-flex items-center justify-center text-app-text-muted hover:text-red-300 hover:bg-red-500/10 transition"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </div>
  );
}
