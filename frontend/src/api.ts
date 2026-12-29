import type {
  ActivityReceipt,
  CalendarEventItem,
  CalendarResponse,
  HostMeta,
  LifeRecordsResponse,
  McpConnector,
  MemoryListResponse,
  ModelProviderItem,
  ModelsOverview,
  PendingApproval,
  PresetsResponse,
  ProgressStep,
  ReminderItem,
  ProfileAnswers,
  UserProfile,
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

export function createRequestKey(prefix = "web"): string {
  const id = globalThis.crypto?.randomUUID?.()
    ?? `${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
  return `${prefix}-${id}`;
}

export function browserTimezone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; }
  catch { return "UTC"; }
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
  getProfile() {
    return requestJson<UserProfile>("/api/profile", { cache: "no-store" });
  },
  saveProfile(expectedRevision: number, action: "draft" | "confirm" | "skip", answers?: ProfileAnswers) {
    return requestJson<UserProfile>("/api/profile", {
      method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_revision: expectedRevision, action, answers: answers ?? null }),
    });
  },
  clearProfile(expectedRevision: number) {
    return requestJson<UserProfile>("/api/profile", {
      method: "DELETE", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_revision: expectedRevision }),
    });
  },
  transcribeVoice(audio: Blob, signal: AbortSignal) {
    return requestJson<{ text: string; language: string }>("/api/speech/transcribe", {
      method: "POST", headers: { "Content-Type": audio.type || "audio/webm" }, body: audio, signal,
    });
  },
  async playbackSpeech(text: string, signal: AbortSignal): Promise<Blob> {
    const response = await fetch("/api/speech/playback", {
      method: "POST", credentials: "same-origin", signal,
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new ApiError(response.status, typeof data.detail === "string" ? data.detail : "Speech playback failed.");
    }
    return response.blob();
  },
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
  getModels() {
    return requestJson<ModelsOverview>("/api/models");
  },
  connectModelProvider(
    providerId: string,
    payload: { api_key?: string; base_url?: string; default_model?: string },
  ) {
    return requestJson<{ provider: ModelProviderItem }>(
      `/api/models/providers/${encodeURIComponent(providerId)}/connect`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
    );
  },
  disconnectModelProvider(providerId: string) {
    return requestJson<{ provider_id: string; connected: boolean }>(
      `/api/models/providers/${encodeURIComponent(providerId)}/disconnect`,
      { method: "POST" },
    );
  },
  listProviderModels(providerId: string) {
    return requestJson<{ provider_id: string; models: string[]; source: "live" | "curated" }>(
      `/api/models/providers/${encodeURIComponent(providerId)}/list`,
    );
  },
  setActiveModel(providerId: string, modelName: string) {
    return requestJson<{ active: { provider_id: string; model_name: string; is_local?: boolean } }>(
      "/api/models/active",
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ provider_id: providerId, model_name: modelName }),
      },
    );
  },
  getTasks() {
    return requestJson<{ tasks: TaskItem[] }>("/api/tasks");
  },
  updateTask(taskId: string, expectedVersion: number, title: string, notes?: string | null) {
    return requestJson<TaskItem>(`/api/tasks/${encodeURIComponent(taskId)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        expected_version: expectedVersion,
        title,
        ...(notes !== undefined ? { notes } : {}),
      }),
    });
  },
  completeTask(taskId: string, expectedVersion: number) {
    return requestJson<{ task_id: string; status: string; version: number }>(
      `/api/tasks/${encodeURIComponent(taskId)}/complete`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ expected_version: expectedVersion }),
      },
    );
  },
  deleteTask(taskId: string, expectedVersion: number) {
    const qs = new URLSearchParams({
      expected_version: String(expectedVersion),
      confirmed: "true",
    }).toString();
    return requestJson<{ task_id: string; deleted: boolean }>(
      `/api/tasks/${encodeURIComponent(taskId)}?${qs}`,
      { method: "DELETE" },
    );
  },
  getReminders() {
    return requestJson<{ reminders: ReminderItem[] }>("/api/reminders");
  },
  createReminder(title: string, scheduledForIso: string, recurrence: "once" | "daily", requestKey: string, timezone = browserTimezone()) {
    return requestJson<Pick<ReminderItem, "reminder_id" | "title" | "scheduled_for" | "recurrence" | "state"> & {
      duplicate: boolean; replayed: boolean; message: string; operation_id: string;
    }>("/api/reminders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title,
        request_key: requestKey,
        scheduled_for: scheduledForIso,
        timezone,
        recurrence,
      }),
    });
  },
  cancelReminder(reminderId: string) {
    return requestJson<{ reminder_id: string; state: string }>(
      `/api/reminders/${encodeURIComponent(reminderId)}/cancel`,
      { method: "POST" },
    );
  },
  getLifeRecords() {
    return requestJson<LifeRecordsResponse>("/api/life-records");
  },
  createGoal(title: string, targetDate?: string) {
    return requestJson<{ goal_id: string; title: string }>("/api/goals", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, target_date: targetDate || null }),
    });
  },
  createRoutine(title: string, cadence = "daily") {
    return requestJson<{ routine_id: string; title: string }>("/api/routines", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, cadence }),
    });
  },
  checkinRoutine(routineId: string, localDate: string, status: "done" | "skipped" | "missed") {
    return requestJson<{ checkin_id: string; status: string }>(
      `/api/routines/${encodeURIComponent(routineId)}/checkin`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ local_date: localDate, status }),
      },
    );
  },
  getCalendarEvents(date: string, timezone = "Asia/Kolkata") {
    const qs = new URLSearchParams({ date, timezone }).toString();
    return requestJson<CalendarResponse>(`/api/calendar/events?${qs}`);
  },
  createCalendarEvent(summary: string, startIso: string, endIso: string) {
    return requestJson<{ event: CalendarEventItem }>("/api/calendar/events", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        summary,
        start_iso: startIso,
        end_iso: endIso,
        timezone: "Asia/Kolkata",
        confirmed: true,
      }),
    });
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
  enableSkill(skillId: string) {
    return requestJson<SkillItem>(`/api/skills/${encodeURIComponent(skillId)}/enable`, {
      method: "POST",
    });
  },
  disableSkill(skillId: string, agentId = "life-agent") {
    return requestJson<SkillItem>(`/api/skills/${encodeURIComponent(skillId)}/disable`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ agent_id: agentId }),
    });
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
  disconnectGoogleAccount() {
    return requestJson<{ disconnected: boolean }>("/api/connections/google/disconnect", { method: "POST" });
  },
  connectGoogleService(connectorId: string) {
    return requestJson<{ authorization_url: string | null; connected?: boolean }>(
      `/api/mcp/connectors/${encodeURIComponent(connectorId)}/connect`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      },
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
  submitRequest(text: string, mode: "preview" | "execute", requestKey?: string, timezone = browserTimezone()) {
    return requestJson<RequestSubmitResponse>("/api/requests", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        version: "1",
        text,
        request_key: requestKey?.trim() || createRequestKey(),
        timezone,
        mode,
      }),
    });
  },
  async submitRequestStream(
    text: string,
    mode: "preview" | "execute",
    onStep: (step: ProgressStep) => void,
    requestKey?: string,
    timezone = browserTimezone(),
  ): Promise<RequestSubmitResponse> {
    const res = await fetch("/api/requests/stream", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        version: "1",
        text,
        request_key:
          requestKey?.trim() || createRequestKey(),
        timezone,
        mode,
      }),
    });
    if (!res.ok || !res.body) {
      const msg = await res.text().catch(() => "Request failed.");
      throw new ApiError(res.status, msg || "Request failed.");
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finalPayload: RequestSubmitResponse | null = null;
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split("\n\n");
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        const dataLine = frame
          .split("\n")
          .find((line) => line.startsWith("data: "));
        if (!dataLine) continue;
        const envelope = JSON.parse(dataLine.slice(6)) as {
          type: string;
          payload_json: string;
        };
        const payload = JSON.parse(envelope.payload_json) as Record<string, unknown>;
        if (envelope.type === "activity") {
          onStep({
            step: String(payload.step ?? "step"),
            label: String(payload.label ?? "Working..."),
            skill_name:
              typeof payload.skill_name === "string" ? payload.skill_name : undefined,
          });
        } else if (envelope.type === "error") {
          throw new Error(String(payload.message ?? "Request failed."));
        } else if (envelope.type === "done") {
          finalPayload = payload as unknown as RequestSubmitResponse;
        }
      }
    }
    if (!finalPayload) {
      throw new Error("Connection closed before the reply finished.");
    }
    return finalPayload;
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
  grantMemoryShare(recordId: string, targetAgentId: string) {
    return requestJson<{ record_id: string; shared_with_agents: string[] }>(
      `/api/memory/${encodeURIComponent(recordId)}/grant-share`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_agent_id: targetAgentId }),
      },
    );
  },
  revokeMemoryShare(recordId: string, targetAgentId: string) {
    return requestJson<{ record_id: string; shared_with_agents: string[] }>(
      `/api/memory/${encodeURIComponent(recordId)}/revoke-share`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target_agent_id: targetAgentId }),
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
