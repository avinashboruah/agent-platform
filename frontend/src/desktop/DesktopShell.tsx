import { Suspense, lazy, useState } from "react";
import { Bell, Brain, LogOut, PanelLeftOpen } from "lucide-react";
import { ApprovalsView } from "../components/ApprovalsView";
import { AGENT_TABS, AGENT_VIEWS, VIEW_TITLES } from "../shared/constants";
import type { AppController } from "../shared/hooks/useAppController";
import type { ChatController } from "../shared/hooks/useChatController";
import type { ThemeMode } from "../shared/hooks/useTheme";
import { Sidebar } from "./Sidebar";
import { DesktopCalendarView } from "./views/CalendarView";
import { DesktopChatView } from "./views/ChatView";
import { DesktopPlansView } from "./views/PlansView";
import { DesktopTasksView } from "./views/TasksView";

const ActivityView = lazy(() =>
  import("../components/ActivityView").then((m) => ({ default: m.ActivityView })),
);
const MemoryView = lazy(() =>
  import("../components/MemoryView").then((m) => ({ default: m.MemoryView })),
);
const PersonalityView = lazy(() =>
  import("../components/PersonalityView").then((m) => ({ default: m.PersonalityView })),
);
const ProfileView = lazy(() =>
  import("../components/ProfileView").then((m) => ({ default: m.ProfileView })),
);
const SettingsView = lazy(() =>
  import("../components/SettingsView").then((m) => ({ default: m.SettingsView })),
);
const SkillsView = lazy(() =>
  import("../components/SkillsView").then((m) => ({ default: m.SkillsView })),
);
const ToolsView = lazy(() =>
  import("../components/ToolsView").then((m) => ({ default: m.ToolsView })),
);

export interface ShellProps {
  app: AppController;
  chat: ChatController;
  theme: ThemeMode;
  onSetTheme: (theme: ThemeMode) => void;
}

export function DesktopShell({ app, chat, theme, onSetTheme }: ShellProps) {
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const desktopView =
    app.activeView === "home" || app.activeView === "more" || app.activeView === "planner"
      ? "chat"
      : app.activeView;
  const inAgent = AGENT_VIEWS.has(desktopView);

  return (
    <div className="h-dvh flex bg-app-base text-app-text overflow-hidden">
      {sidebarOpen && (
        <Sidebar
          activeView={desktopView}
          onSelect={app.setActiveView}
          onCollapse={() => setSidebarOpen(false)}
        />
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 shrink-0 border-b border-app-border bg-app-deep/80 px-5 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            {!sidebarOpen && (
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                aria-label="Show sidebar"
                title="Show sidebar"
                className="inline-flex items-center justify-center h-8 w-8 rounded-lg border border-app-border bg-app-surface hover:border-app-brand text-app-text-soft hover:text-app-accent transition shrink-0"
              >
                <PanelLeftOpen className="h-4 w-4" />
              </button>
            )}
            <h1 className="text-sm font-semibold text-app-text truncate">
              {VIEW_TITLES[desktopView]}
            </h1>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => app.setActiveView("memory")}
              aria-label="Shared Memory"
              title="Shared Memory"
              className={`inline-flex items-center justify-center h-8 w-8 rounded-lg border transition ${
                app.activeView === "memory"
                  ? "border-app-brand bg-app-brand/30 text-app-accent"
                  : "border-app-border bg-app-surface hover:border-app-brand text-app-text-soft hover:text-app-text"
              }`}
            >
              <Brain className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={() => app.setActiveView("approvals")}
              aria-label={
                app.notificationCount > 0
                  ? `Notifications: ${app.notificationCount} needing attention`
                  : "Notifications: all caught up"
              }
              title={
                app.notificationCount > 0
                  ? `${app.notificationCount} notification(s) needing attention`
                  : "No pending notifications"
              }
              className={`relative inline-flex items-center justify-center h-8 w-8 rounded-lg border transition ${
                app.activeView === "approvals"
                  ? "border-app-brand bg-app-brand/30 text-app-accent"
                  : "border-app-border bg-app-surface hover:border-app-brand text-app-text-soft hover:text-app-text"
              }`}
            >
              <Bell className="h-4 w-4" />
              {app.notificationCount > 0 && (
                <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-app-accent text-app-accent-ink text-[10px] font-bold flex items-center justify-center leading-none">
                  {app.notificationCount}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={() => void app.handleLogout()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-app-border bg-app-surface hover:border-app-brand px-2.5 py-1.5 text-xs text-app-text-soft hover:text-app-text transition"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </div>
        </header>

        {inAgent && (
          <div className="flex shrink-0 border-b border-app-border bg-app-deep/45 px-6 gap-2">
            {AGENT_TABS.map((tab) => {
              const isActive = desktopView === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => app.setActiveView(tab.id)}
                  className={`px-3 py-2.5 text-xs font-medium border-b-2 transition ${
                    isActive
                      ? "border-app-accent text-app-text"
                      : "border-transparent text-app-text-muted hover:text-app-text"
                  }`}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>
        )}

        <main className="flex-1 overflow-y-auto">
          <Suspense
            fallback={<div className="p-6 text-center text-xs text-app-text-muted">Loading…</div>}
          >
            {desktopView === "chat" && <DesktopChatView app={app} chat={chat} />}
            {app.activeView === "tasks" && (
              <DesktopTasksView
                tasks={app.tasks}
                onRefresh={app.refreshAll}
                onGoToChat={() => app.setActiveView("chat")}
              />
            )}
            {app.activeView === "calendar" && (
              <DesktopCalendarView
                timezone={app.timezone}
                onOpenTools={() => app.setActiveView("tools")}
              />
            )}
            {app.activeView === "plans" && (
              <DesktopPlansView reminders={app.reminders} onRefresh={app.refreshAll} />
            )}
            {app.activeView === "profile" && (
              <ProfileView
                onSaved={(data) => app.setProfile(data)}
                onFinish={() => app.setActiveView("chat")}
              />
            )}
            {app.activeView === "approvals" && (
              <ApprovalsView
                approvals={app.approvals}
                reminderAlerts={app.reminderAlerts}
                onDecide={app.handleDecide}
                onDismissReminder={app.handleDismissReminder}
                onOpenPlans={() => app.setActiveView("plans")}
              />
            )}
            {app.activeView === "memory" && <MemoryView meta={app.meta} />}
            {app.activeView === "skills" && (
              <SkillsView
                skills={app.skills}
                onEnable={app.handleEnableSkill}
                onDisable={app.handleDisableSkill}
              />
            )}
            {app.activeView === "tools" && (
              <ToolsView
                connectors={app.connectors}
                connectionNotice={app.calendarConnectionNotice}
                onConnect={app.handleConnectConnector}
                onDisconnectGoogleAccount={app.handleDisconnectGoogleAccount}
                onDisconnect={app.handleDisconnect}
                onAgentAccess={app.handleAgentToolAccess}
              />
            )}
            {app.activeView === "personality" && (
              <PersonalityView presets={app.presets} onChangePreset={app.handlePresetChange} />
            )}
            {app.activeView === "activity" && <ActivityView activity={app.activity} />}
            {app.activeView === "settings" && (
              <SettingsView
                meta={app.meta}
                models={app.models}
                theme={theme}
                onSetTheme={onSetTheme}
                onRefresh={app.refreshAll}
                onLogout={app.handleLogout}
              />
            )}
          </Suspense>
        </main>
      </div>
    </div>
  );
}
