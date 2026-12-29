import { useCallback, useEffect, useRef, useState } from "react";
import { Bell, Brain, LogOut, PanelLeftOpen } from "lucide-react";
import { ApiError, api, browserTimezone, createRequestKey } from "./api";
import { ActivityView } from "./components/ActivityView";
import { ApprovalsView } from "./components/ApprovalsView";
import { CalendarView } from "./components/CalendarView";
import { ChatView } from "./components/ChatView";
import { LoginScreen } from "./components/LoginScreen";
import { MemoryView } from "./components/MemoryView";
import { MobileNav } from "./components/MobileNav";
import { PersonalityView } from "./components/PersonalityView";
import { PlansView } from "./components/PlansView";
import { ProfileView } from "./components/ProfileView";
import { SettingsView } from "./components/SettingsView";
import { Sidebar } from "./components/Sidebar";
import { SkillsView } from "./components/SkillsView";
import { TasksView } from "./components/TasksView";
import { ToolsView } from "./components/ToolsView";
import { isReminderAlert } from "./utils/reminders";
import type {
  ActivityReceipt,
  ChatMessage,
  HostMeta,
  McpConnector,
  ModelsOverview,
  PendingApproval,
  PresetsResponse,
  ProgressStep,
  ReminderItem,
  SkillItem,
  TaskItem,
  ViewId,
  UserProfile,
} from "./types";

const VIEW_TITLES: Record<ViewId, string> = {
  chat: "Life Agent",
  tasks: "Life Agent",
  calendar: "Life Agent",
  plans: "Life Agent",
  approvals: "Notifications",
  memory: "Shared Memory",
  skills: "Skills",
  tools: "Tools",
  personality: "Personality",
  activity: "Activity",
  settings: "Settings",
  profile: "Your profile",
};

const AGENT_TABS: Array<{ id: ViewId; label: string }> = [
  { id: "chat", label: "Chat" },
  { id: "tasks", label: "Tasks" },
  { id: "calendar", label: "Calendar" },
  { id: "plans", label: "Reminders & Goals" },
];

function formatReminderTime(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function timeNow(): string {
  return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function App() {
  const initialCalendarConnection = new URLSearchParams(window.location.search).get(
    "calendar_connection",
  );
  const [authState, setAuthState] = useState<"checking" | "signed_out" | "signed_in">("checking");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [activeView, setActiveView] = useState<ViewId>(
    initialCalendarConnection ? "tools" : "chat",
  );
  const [calendarConnectionNotice] = useState<string | null>(initialCalendarConnection);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [mobileMoreOpen, setMobileMoreOpen] = useState(false);

  const [meta, setMeta] = useState<HostMeta | null>(null);
  const [models, setModels] = useState<ModelsOverview | null>(null);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [approvals, setApprovals] = useState<PendingApproval[]>([]);
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [activity, setActivity] = useState<ActivityReceipt[]>([]);
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [connectors, setConnectors] = useState<McpConnector[]>([]);
  const [presets, setPresets] = useState<PresetsResponse | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sending, setSending] = useState(false);
  const sendBusy = useRef(false);
  const pendingSend = useRef<{ signature: string; key: string } | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const profileOffered = useRef(false);
  const authGeneration = useRef(0);
  const [liveSteps, setLiveSteps] = useState<ProgressStep[]>([]);

  const refreshAll = useCallback(async () => {
    const generation = authGeneration.current;
    try {
      const [
        metaData,
        modelsData,
        tasksData,
        appData,
        remData,
        actData,
        skData,
        conData,
        prData,
        profileData,
      ] = await Promise.all([
        api.getMeta(),
        api.getModels(),
        api.getTasks(),
        api.getApprovals(),
        api.getReminders(),
        api.getActivity(),
        api.getSkills(),
        api.getConnectors(),
        api.getPresets(),
        api.getProfile().catch(() => null),
      ]);
      if (generation !== authGeneration.current) return;
      setMeta(metaData);
      setModels(modelsData);
      setTasks(tasksData.tasks);
      setApprovals(appData.pending);
      setReminders(remData.reminders);
      setActivity(actData.activity);
      setSkills(skData.skills);
      setConnectors(conData.connectors);
      setPresets(prData);
      setProfile(profileData);
      if (profileData?.state === "not_started" && !profileOffered.current && !initialCalendarConnection) {
        profileOffered.current = true;
        setActiveView("profile");
      }
      setAuthState("signed_in");
    } catch (err) {
      if (generation !== authGeneration.current) return;
      if (err instanceof ApiError && err.status === 401) {
        setProfile(null);
        setAuthState("signed_out");
      }
    }
  }, []);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    if (!initialCalendarConnection) return;
    const params = new URLSearchParams(window.location.search);
    params.delete("calendar_connection");
    const query = params.toString();
    window.history.replaceState(
      null,
      "",
      `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`,
    );
  }, [initialCalendarConnection]);

  async function handleLogin(token: string) {
    authGeneration.current++;
    profileOffered.current = false;
    setLoginError(null);
    try {
      await api.login(token);
      await refreshAll();
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : "Sign-in failed.");
    }
  }

  async function handleLogout() {
    authGeneration.current++;
    profileOffered.current = false;
    setProfile(null);
    await api.logout().catch(() => {});
    setAuthState("signed_out");
    setMessages([]);
    setTasks([]);
    setApprovals([]);
    setReminders([]);
    setActivity([]);
    setSkills([]);
    setConnectors([]);
    setPresets(null);
    setMeta(null);
    setModels(null);
  }

  async function handleSend(text: string, mode: "preview" | "execute") {
    if (sendBusy.current) return;
    sendBusy.current = true;
    const signature = JSON.stringify([text, mode]);
    if (pendingSend.current?.signature !== signature) {
      pendingSend.current = { signature, key: createRequestKey() };
    }
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      text,
      mode,
      timestamp: timeNow(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setSending(true);
    setLiveSteps([]);
    const collectedSteps: ProgressStep[] = [];
    try {
      const res = await api.submitRequestStream(text, mode, (step) => {
        collectedSteps.push(step);
        setLiveSteps([...collectedSteps]);
      }, pendingSend.current.key, profile?.confirmed?.timezone ?? browserTimezone());
      pendingSend.current = null;
      const verifiedOps = new Set(
        res.result.receipts.filter((r) => r.state === "verified").map((r) => r.operation_id),
      );
      const savedTasks = (res.result.proposals ?? [])
        .filter((p) => verifiedOps.has(p.operation_id) && p.tool_name === "tasks.create")
        .map((p) => {
          try {
            const args = JSON.parse(p.canonical_args_json) as { title?: unknown };
            return typeof args.title === "string" ? args.title : "";
          } catch {
            return "";
          }
        })
        .filter(Boolean);
      const createdReminderOps = new Set(
        res.result.receipts.filter((r) => r.state === "verified" && r.reason === "reminder_created")
          .map((r) => r.operation_id),
      );
      const savedReminders = (res.result.proposals ?? [])
        .filter((p) => createdReminderOps.has(p.operation_id) && p.tool_name === "reminders.create")
        .map((p) => {
          try {
            const args = JSON.parse(p.canonical_args_json) as {
              title?: unknown;
              scheduled_for?: unknown;
            };
            if (typeof args.title !== "string" || !args.title) return "";
            return typeof args.scheduled_for === "string" && args.scheduled_for
              ? `${args.title} · ${formatReminderTime(args.scheduled_for)}`
              : args.title;
          } catch {
            return "";
          }
        })
        .filter(Boolean);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          text: res.result.reply,
          mode,
          status: res.result.status,
          used_skill: res.used_skill ?? null,
          steps: collectedSteps,
          saved_tasks: savedTasks,
          saved_reminders: savedReminders,
          suggested_tasks: res.suggested_tasks ?? [],
          suggested_reminders: res.suggested_reminders ?? [],
          approval_id: res.approval_id,
          revision: res.revision,
          timestamp: timeNow(),
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "error",
          text: err instanceof Error ? err.message : "Request failed.",
          timestamp: timeNow(),
        },
      ]);
    } finally {
      sendBusy.current = false;
      setSending(false);
      setLiveSteps([]);
      await refreshAll();
    }
  }

  async function handleDecide(
    approvalId: string,
    revision: number,
    decision: "approve" | "decline",
  ) {
    try {
      const res = await api.decideApproval(approvalId, revision, decision);
      setMessages((prev) => [
        ...prev,
        {
          id: `d-${Date.now()}`,
          role: "assistant",
          text: res.result.reply,
          status: res.result.status,
          timestamp: timeNow(),
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `de-${Date.now()}`,
          role: "error",
          text: err instanceof Error ? err.message : "Decision failed.",
          timestamp: timeNow(),
        },
      ]);
    } finally {
      await refreshAll();
    }
  }

  async function handlePresetChange(presetId: string, tone: string) {
    await api.updatePreset(presetId, tone);
    await refreshAll();
  }

  async function handleDisconnect(connectorId: string) {
    await api.disconnectConnector(connectorId);
    await refreshAll();
  }

  async function handleEnableSkill(skillId: string) {
    await api.enableSkill(skillId);
    await refreshAll();
  }

  async function handleDisableSkill(skillId: string) {
    await api.disableSkill(skillId);
    await refreshAll();
  }

  async function handleDisconnectGoogleAccount() {
    await api.disconnectGoogleAccount();
    await refreshAll();
  }

  async function handleConnectGoogleService(connectorId: string) {
    const { authorization_url } = await api.connectGoogleService(connectorId);
    if (authorization_url) window.location.assign(authorization_url);
    else await refreshAll();
  }

  if (authState === "checking") {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#0e1e37] text-xs text-[#8fa7c7]">
        Connecting to local host...
      </div>
    );
  }

  if (authState === "signed_out") {
    return <LoginScreen onLogin={handleLogin} error={loginError} />;
  }

  const inAgent =
    activeView === "chat" ||
    activeView === "tasks" ||
    activeView === "calendar" ||
    activeView === "plans";
  const reminderAlerts = reminders.filter(isReminderAlert);
  const notificationCount = approvals.length + reminderAlerts.length;

  return (
    <div className="h-dvh flex bg-[#0e1e37] text-[#f3f6fa] overflow-hidden">
      {sidebarOpen && (
        <div className="hidden md:flex">
          <Sidebar
            activeView={activeView}
            onSelect={setActiveView}
            onCollapse={() => setSidebarOpen(false)}
          />
        </div>
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 shrink-0 border-b border-[#213a5e] bg-[#0a1629]/80 px-4 md:px-5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            {!sidebarOpen && (
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                aria-label="Show sidebar"
                title="Show sidebar"
                className="hidden md:inline-flex items-center justify-center h-8 w-8 rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] text-[#9cb2ce] hover:text-[#fdd48e] transition shrink-0"
              >
                <PanelLeftOpen className="h-4 w-4" />
              </button>
            )}
            <h1 className="text-sm font-semibold text-[#f3f6fa] truncate">
              {VIEW_TITLES[activeView]}
            </h1>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveView("memory")}
              aria-label="Shared Memory"
              title="Shared Memory"
              className={`hidden md:inline-flex items-center justify-center h-8 w-8 rounded-lg border transition ${
                activeView === "memory"
                  ? "border-[#2f7077] bg-[#2f7077]/30 text-[#fdd48e]"
                  : "border-[#213a5e] bg-[#132642] hover:border-[#2f7077] text-[#9cb2ce] hover:text-[#f3f6fa]"
              }`}
            >
              <Brain className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => setActiveView("approvals")}
              aria-label={
                notificationCount > 0
                  ? `Notifications: ${notificationCount} needing attention`
                  : "Notifications: all caught up"
              }
              title={
                notificationCount > 0
                  ? `${notificationCount} notification(s) needing attention`
                  : "No pending notifications"
              }
              className={`relative inline-flex items-center justify-center h-9 w-9 md:h-8 md:w-8 rounded-lg border transition ${
                activeView === "approvals"
                  ? "border-[#2f7077] bg-[#2f7077]/30 text-[#fdd48e]"
                  : "border-[#213a5e] bg-[#132642] hover:border-[#2f7077] text-[#9cb2ce] hover:text-[#f3f6fa]"
              }`}
            >
              <Bell className="h-4 w-4" />
              {notificationCount > 0 && (
                <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-[#fdd48e] text-[#0e1e37] text-[10px] font-bold flex items-center justify-center leading-none">
                  {notificationCount}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => void handleLogout()}
              className="hidden md:inline-flex items-center gap-1.5 rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] px-2.5 py-1.5 text-xs text-[#9cb2ce] hover:text-[#f3f6fa] transition"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </header>

        {inAgent && (
          <div className="hidden md:flex shrink-0 border-b border-[#213a5e] bg-[#0a1629]/45 px-6 gap-2">
            {AGENT_TABS.map((tab) => {
              const isActive = activeView === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveView(tab.id)}
                  className={`px-3 py-2.5 text-xs font-medium border-b-2 transition ${
                    isActive
                      ? "border-[#fdd48e] text-[#f3f6fa]"
                      : "border-transparent text-[#8fa7c7] hover:text-[#f3f6fa]"
                  }`}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>
        )}

        <main className="flex-1 overflow-y-auto">
          {activeView === "chat" && (
            <ChatView
              messages={messages}
              pendingApprovals={approvals}
              meta={meta}
              models={models}
              sending={sending}
              liveSteps={liveSteps}
              onSend={handleSend}
              onDecide={handleDecide}
              onRefreshModels={refreshAll}
              onOpenSettings={() => setActiveView("settings")}
              timezone={profile?.confirmed?.timezone ?? browserTimezone()}
            />
          )}
          {activeView === "tasks" && (
            <TasksView
              tasks={tasks}
              onRefresh={refreshAll}
              onGoToChat={() => setActiveView("chat")}
            />
          )}
          {activeView === "calendar" && (
            <CalendarView onOpenTools={() => setActiveView("tools")} />
          )}
          {activeView === "plans" && <PlansView onRefresh={refreshAll} />}
          {activeView === "profile" && <ProfileView onSaved={(data) => setProfile(data)} onFinish={() => setActiveView("chat")} />}
          {activeView === "approvals" && (
            <ApprovalsView
              approvals={approvals}
              reminderAlerts={reminderAlerts}
              onDecide={handleDecide}
              onOpenPlans={() => setActiveView("plans")}
            />
          )}
          {activeView === "memory" && <MemoryView meta={meta} />}
          {activeView === "skills" && (
            <SkillsView
              skills={skills}
              onEnable={handleEnableSkill}
              onDisable={handleDisableSkill}
            />
          )}
          {activeView === "tools" && (
            <ToolsView
              connectors={connectors}
              connectionNotice={calendarConnectionNotice}
              onConnectGoogleService={handleConnectGoogleService}
              onDisconnectGoogleAccount={handleDisconnectGoogleAccount}
              onDisconnect={handleDisconnect}
            />
          )}
          {activeView === "personality" && (
            <PersonalityView presets={presets} onChangePreset={handlePresetChange} />
          )}
          {activeView === "activity" && <ActivityView activity={activity} />}
          {activeView === "settings" && (
            <SettingsView
              meta={meta}
              models={models}
              onRefresh={refreshAll}
              onLogout={handleLogout}
            />
          )}
        </main>

        <MobileNav
          activeView={activeView}
          moreOpen={mobileMoreOpen}
          onSelect={setActiveView}
          onToggleMore={setMobileMoreOpen}
          onLogout={handleLogout}
        />
      </div>
    </div>
  );
}
