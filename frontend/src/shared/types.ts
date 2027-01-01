export type ViewId =
  | "home"
  | "more"
  | "planner"
  | "chat"
  | "tasks"
  | "calendar"
  | "plans"
  | "approvals"
  | "memory"
  | "skills"
  | "tools"
  | "personality"
  | "profile"
  | "activity"
  | "settings";

export type ProfileSituation =
  | "working"
  | "studying"
  | "job_search"
  | "business"
  | "caregiving"
  | "mixed";
export type ProfileObstacle =
  | "choosing"
  | "starting"
  | "switching"
  | "remembering"
  | "estimating"
  | "changes";
export type ProfileSupport = "next_action" | "day_plan" | "small_steps" | "check_ins";
export interface ProfileGoal {
  goal_id: string | null;
  version: number | null;
  title: string;
  target_date: string | null;
  main: boolean;
}
export interface ProfileRoutine {
  routine_id: string | null;
  version: number | null;
  title: string;
  cadence: string;
  protection: "fixed" | "preferred";
}
export interface ProfileAnswers {
  preferred_name: string;
  timezone: string;
  situations: ProfileSituation[];
  situation_details: string;
  goals: ProfileGoal[];
  help_choose_priority: boolean;
  day_pattern: "unknown" | "regular" | "varies";
  work_windows: Array<{ days: number[]; start: string; end: string }>;
  routines: ProfileRoutine[];
  obstacles: ProfileObstacle[];
  support: ProfileSupport[];
  check_in: "off" | "day_start" | "block_end" | "custom" | "later";
  check_in_time: string | null;
}
export interface UserProfile {
  revision: number;
  state: "not_started" | "draft" | "completed" | "skipped";
  confirmed: ProfileAnswers | null;
  draft: ProfileAnswers | null;
  summary: string;
  available_goals: Array<{
    goal_id: string;
    version: number;
    title: string;
    target_date: string | null;
    status: string;
  }>;
  available_routines: Array<{
    routine_id: string;
    version: number;
    title: string;
    cadence: string;
    status: string;
  }>;
}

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
  notification_status: string;
  notification_reason: string | null;
  duplicate_of?: string | null;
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
  name?: string;
  description?: string;
  version: string;
  enabled_for_agents: string[];
  helpers_enabled: boolean;
  permissions_granted?: number;
  workflows: string[];
}

export interface McpConnector {
  agent_access_enabled?: boolean;
  agent_model_supports_tools?: boolean;
  agent_blocked_by_privacy?: boolean;
  agent_read_tools?: string[];
  agent_available_read_tools?: number;
  write_enabled?: boolean;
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

export interface ProgressStep {
  step: string;
  label: string;
  skill_name?: string;
}

export interface SuggestedReminder {
  title: string;
  scheduled_for: string;
  recurrence?: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "error";
  text: string;
  mode?: "preview" | "execute";
  status?: string;
  used_skill?: string | null;
  steps?: ProgressStep[];
  saved_tasks?: string[];
  saved_reminders?: string[];
  suggested_tasks?: string[];
  suggested_reminders?: SuggestedReminder[];
  approval_id?: string | null;
  revision?: number | null;
  timestamp: string;
}

export interface ConversationSettings {
  persistence_enabled: boolean;
  retention_days: number;
  retained_separately: string[];
}

export interface ConversationSummary {
  conversation_id: string;
  title: string;
  revision: number;
  next_sequence: number;
  created_at: string;
  last_activity_at: string;
  updated_at: string;
  has_active_turn: boolean;
}

export interface ConversationTurn {
  turn_id: string;
  conversation_id: string;
  request_key: string;
  request_id: string;
  sequence: number;
  mode: "preview" | "execute";
  source: string;
  privacy_policy: string;
  user_text: string;
  assistant_reply: string | null;
  status: string;
  used_skill: string | null;
  operation_ids: string[];
  suggested_tasks: string[];
  suggested_reminders: SuggestedReminder[];
  approval_id: string | null;
  approval_revision: number | null;
  created_at: string;
  updated_at: string;
}

export interface RequestSubmitResponse {
  request_id: string;
  conversation_id?: string | null;
  turn_id?: string | null;
  turn_deleted?: boolean;
  approval_id: string | null;
  revision: number | null;
  replayed: boolean;
  used_skill?: string | null;
  suggested_tasks?: string[];
  suggested_reminders?: SuggestedReminder[];
  result: {
    status: string;
    reply: string;
    receipts: Array<{ operation_id: string; state: string; reason: string; message: string }>;
    proposals: Array<{ operation_id: string; tool_name: string; canonical_args_json: string }>;
  };
}
