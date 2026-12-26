export type ViewId =
  | "chat"
  | "tasks"
  | "calendar"
  | "plans"
  | "approvals"
  | "memory"
  | "skills"
  | "tools"
  | "personality"
  | "activity"
  | "settings";

export interface CalendarEventItem {
  id: string;
  summary: string;
  start: string;
  end: string;
  etag?: string;
}

export interface CalendarResponse {
  connected: boolean;
  write_enabled?: boolean;
  error?: string | null;
  date: string;
  timezone: string;
  events: CalendarEventItem[];
}

export interface TaskItem {
  task_id: string;
  title: string;
  timezone: string;
  status: string;
  priority?: number;
  notes?: string | null;
  next_action?: string | null;
  version: number;
}

export interface ReminderItem {
  reminder_id: string;
  title: string;
  message: string;
  timezone: string;
  scheduled_for: string;
  local_time: string;
  recurrence: "once" | "daily";
  state: string;
}

export interface GoalItem {
  goal_id: string;
  title: string;
  status: string;
  target_date: string | null;
}

export interface RoutineItem {
  routine_id: string;
  title: string;
  cadence: string;
  status: string;
}

export interface HabitCheckinItem {
  checkin_id: string;
  routine_id: string;
  local_date: string;
  status: "done" | "skipped" | "missed";
}

export interface LifeRecordsResponse {
  goals: GoalItem[];
  routines: RoutineItem[];
  checkins: HabitCheckinItem[];
}

export interface PendingApproval {
  approval_id: string;
  operation_id: string;
  revision: number;
  expires_at: string;
  tool_name: string;
  account_id: string;
  sources: string[];
  args: Record<string, unknown>;
}

export interface ActivityReceipt {
  operation_id: string;
  state: string;
  reason: string;
  next_step: string;
  evidence_type: string | null;
  target: string | null;
  resource_version: string | null;
  message: string;
  created_at: string;
}

export interface SkillItem {
  id: string;
  version: string;
  enabled_for_agents: string[];
  helpers_enabled: boolean;
  workflows: string[];
}

export interface McpConnector {
  connector_id: string;
  display_name: string;
  description: string;
  auth_mode: string;
  requested_scopes: string[];
  setup_hint: string;
  status: "available" | "connected" | "disconnected" | "invalidated";
  connected_account?: string | null;
  connect_available?: boolean;
  tool_count: number;
  tools: string[];
  permissions_granted: number;
  last_error: string | null;
}

export interface PresetOption {
  preset_id: string;
  label: string;
  description: string;
  allowed_tones: string[];
}

export interface PresetsResponse {
  active: { preset_id: string; tone: string };
  available: PresetOption[];
}

export interface ModelProviderItem {
  id: string;
  name: string;
  kind: "cloud" | "local" | "hybrid";
  note: string;
  installed: boolean;
  install_hint: string;
  connected: boolean;
  credential_source: "env" | "keyring" | "none";
  requires_api_key: boolean;
  requires_base_url: boolean;
  base_url: string;
  default_model: string;
  models: string[];
  is_local: boolean;
}

export interface ActiveModelInfo {
  provider_id: string;
  model_name: string;
  is_local: boolean;
}

export interface ModelsOverview {
  active: ActiveModelInfo;
  providers: ModelProviderItem[];
}

export interface HostMeta {
  model_name: string;
  privacy_policy: "local_only" | "cloud_allowed";
  memory_mode: string;
  notifications_configured: boolean;
  voice_configured?: boolean;
  speech_configured?: boolean;
  configured_providers?: string[];
}

export interface VoiceTokenResponse {
  url: string;
  room: string;
  token: string;
  expires_in_seconds: number;
}

export interface MemoryRecord {
  record_id: string;
  owner_agent_id: string;
  shared_with_agents: string[];
  text: string;
  revision: number;
  source: string;
  owner_locked: boolean;
  updated_at: string;
}

export interface MemorySuggestion {
  suggestion_id: string;
  owner_agent_id: string;
  proposed_shared_with: string[];
  text: string;
  source: string;
  expires_at: string;
}

export interface MemoryListResponse {
  memory_mode: string;
  records: MemoryRecord[];
  pending: MemorySuggestion[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "error";
  text: string;
  mode?: "preview" | "execute";
  status?: string;
  approval_id?: string | null;
  revision?: number | null;
  timestamp: string;
}

export interface RequestSubmitResponse {
  request_id: string;
  approval_id: string | null;
  revision: number | null;
  replayed: boolean;
  result: {
    status: string;
    reply: string;
    receipts: Array<{ state: string; message: string }>;
    proposals: Array<{ tool_name: string; canonical_args_json: string }>;
  };
}
