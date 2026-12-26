import type {
  ActivityReceipt,
  CalendarResponse,
  HostMeta,
  McpConnector,
  MemoryListResponse,
  PendingApproval,
  PresetsResponse,
  RequestSubmitResponse,
  SkillItem,
  TaskItem,
  VoiceTokenResponse,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: "same-origin",
    ...init,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const msg =
      (typeof data?.detail === "string" && data.detail) ||
      (typeof data?.message === "string" && data.message) ||
      `Request failed (${res.status})`;
    throw new ApiError(res.status, msg);
  }
  return data as T;
}

export const api = {
  login(token: string) {
    return requestJson<{ user_id: string; tenant_id: string }>("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    });
  },
  logout() {
    return requestJson<{ ok: boolean }>("/api/auth/logout", { method: "POST" });
  },
  getMeta() {
    return requestJson<HostMeta>("/api/meta");
  },
  getTasks() {
    return requestJson<{ tasks: TaskItem[] }>("/api/tasks");
  },
  getCalendarEvents(date: string, timezone = "Asia/Kolkata") {
    const qs = new URLSearchParams({ date, timezone }).toString();
    return requestJson<CalendarResponse>(`/api/calendar/events?${qs}`);
  },
  getApprovals() {
    return requestJson<{ pending: PendingApproval[] }>("/api/approvals/pending");
  },
  getActivity() {
    return requestJson<{ activity: ActivityReceipt[] }>("/api/activity");
  },
  getSkills() {
    return requestJson<{ skills: SkillItem[] }>("/api/skills");
  },
  getConnectors() {
    return requestJson<{ connectors: McpConnector[] }>("/api/mcp/connectors");
  },
  disconnectConnector(connectorId: string) {
    return requestJson<{ connector_id: string; status: string }>(
      `/api/mcp/connectors/${encodeURIComponent(connectorId)}/disconnect`,
      { method: "POST" },
    );
  },
  getPresets() {
    return requestJson<PresetsResponse>("/api/presets");
  },
  updatePreset(presetId: string, tone: string) {
    return requestJson<{ agent_id: string; preset_id: string; tone: string }>(
      "/api/presets/life-agent",
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preset_id: presetId, tone }),
      },
    );
  },
  submitRequest(text: string, mode: "preview" | "execute", requestKey?: string) {
    return requestJson<RequestSubmitResponse>("/api/requests", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        version: "1",
        text,
        request_key: requestKey?.trim() || `web-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        timezone: "Asia/Kolkata",
        mode,
      }),
    });
  },
  getMemory() {
    return requestJson<MemoryListResponse>("/api/memory");
  },
  addMemory(text: string, ownerLocked = true) {
    return requestJson<{ record_id: string; revision: number; text: string }>("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, owner_locked: ownerLocked }),
    });
  },
  confirmMemorySuggestion(suggestionId: string) {
    return requestJson<{ record_id: string; revision: number }>(
      `/api/memory/suggestions/${encodeURIComponent(suggestionId)}/confirm`,
      { method: "POST" },
    );
  },
  discardMemorySuggestion(suggestionId: string) {
    return requestJson<{ suggestion_id: string; status: string }>(
      `/api/memory/suggestions/${encodeURIComponent(suggestionId)}/discard`,
      { method: "POST" },
    );
  },
  reviseMemory(recordId: string, expectedRevision: number, newText: string) {
    return requestJson<{ record_id: string; revision: number; text: string }>(
      `/api/memory/${encodeURIComponent(recordId)}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_revision: expectedRevision, new_text: newText }),
      },
    );
  },
  forgetMemory(recordId: string) {
    return requestJson<{ record_id: string; deleted: boolean }>(
      `/api/memory/${encodeURIComponent(recordId)}`,
      { method: "DELETE" },
    );
  },
  getVoiceToken(mediaConsent: boolean) {
    return requestJson<VoiceTokenResponse>("/api/voice/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        media_consent: mediaConsent,
        raw_recording: false,
        store_transcript: false,
      }),
    });
  },
  decideApproval(approvalId: string, expectedRevision: number, decision: "approve" | "decline") {
    return requestJson<{
      approval_id: string;
      revision: number;
      result: { status: string; reply: string };
    }>(`/api/approvals/${encodeURIComponent(approvalId)}/decide`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_revision: expectedRevision, decision }),
    });
  },
};
