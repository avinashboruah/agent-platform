import { Suspense, lazy, useEffect, useState } from "react";
import { AudioLines, ChevronLeft, PhoneOff, Settings } from "lucide-react";
import { ApprovalsView } from "../components/ApprovalsView";
import { LifeAgentAvatar } from "../components/LifeAgentAvatar";
import { VIEW_TITLES } from "../shared/constants";
import type { AppController } from "../shared/hooks/useAppController";
import type { ChatController } from "../shared/hooks/useChatController";
import type { ThemeMode } from "../shared/hooks/useTheme";
import {
  TEDDY_BEAR_AVATAR,
  isSleepyHour,
  resolveLifeAgentAvatarState,
} from "../shared/lifeAgentAvatar";
import type { ViewId } from "../shared/types";
import { ChatsDrawer } from "./ChatsDrawer";
import { MobileNav } from "./MobileNav";
import { MobileCalendarView } from "./views/CalendarView";
import { MobileChatView } from "./views/ChatView";
import { MobileHomeView } from "./views/HomeView";
import { MobileMoreView } from "./views/MoreView";
import { MobilePlannerView } from "./views/PlannerView";
import { MobilePlansView } from "./views/PlansView";
import { MobileTasksView } from "./views/TasksView";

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

const MOBILE_TITLES: Partial<Record<ViewId, string>> = {
  tools: "Plugins",
  profile: "Profile",
  tasks: "Tasks",
  calendar: "Calendar",
  plans: "Reminders & Goals",
};

const PLANNER_SUBPAGES: ReadonlySet<ViewId> = new Set(["tasks", "calendar", "plans"]);
const MORE_SUBPAGES: ReadonlySet<ViewId> = new Set([
  "planner",
  "approvals",
  "profile",
  "skills",
  "tools",
  "personality",
  "settings",
]);

export interface ShellProps {
  app: AppController;
  chat: ChatController;
  theme: ThemeMode;
  onSetTheme: (theme: ThemeMode) => void;
}

function TwoLineIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 20 20"
      className="h-4.5 w-4.5"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
    >
      <line x1="4" y1="7.5" x2="16" y2="7.5" />
      <line x1="4" y1="12.5" x2="12" y2="12.5" />
    </svg>
  );
}

export function MobileShell({ app, chat, theme, onSetTheme }: ShellProps) {
  const [chatsOpen, setChatsOpen] = useState(false);
  const [isGreeting, setIsGreeting] = useState(false);
  const [sleepy, setSleepy] = useState(() => isSleepyHour(app.timezone));
  const [wokenUp, setWokenUp] = useState(false);
  const isChat = app.activeView === "chat";
  const isMore = app.activeView === "more";
  const isHome = app.activeView === "home";
  const backTarget: ViewId | null = PLANNER_SUBPAGES.has(app.activeView)
    ? "planner"
    : MORE_SUBPAGES.has(app.activeView)
      ? "more"
      : null;
  const title = MOBILE_TITLES[app.activeView] ?? VIEW_TITLES[app.activeView];
  const callActive =
    chat.voiceCall.voiceState === "live" || chat.voiceCall.voiceState === "waiting_agent";
  const isSpeakingPlayback = chat.playback.activeId !== null && !chat.playback.loading;

  useEffect(() => {
    if (!isChat) {
      setWokenUp(false);
      return;
    }
    setIsGreeting(true);
    const timer = window.setTimeout(() => setIsGreeting(false), 2400);
    return () => window.clearTimeout(timer);
  }, [isChat]);

  useEffect(() => {
    setSleepy(isSleepyHour(app.timezone));
    const timer = window.setInterval(() => setSleepy(isSleepyHour(app.timezone)), 60000);
    return () => window.clearInterval(timer);
  }, [app.timezone]);

  useEffect(() => {
    if (!wokenUp) return;
    const timer = window.setTimeout(() => setWokenUp(false), 2 * 60 * 1000);
    return () => window.clearTimeout(timer);
  }, [wokenUp]);

  const avatarLook = resolveLifeAgentAvatarState({
    sending: app.sending,
    voiceCallState: chat.voiceCall.voiceState,
    voiceMessageState: chat.voiceMessage.state,
    isSpeakingPlayback,
    pendingApprovalsCount: app.approvals.length,
    isGreeting,
    isSleepy: sleepy && !wokenUp,
  });
  const isSleepingNow =
    typeof avatarLook.state !== "string" && avatarLook.state.id === "sleepy";

  return (
    <div className="relative h-dvh flex flex-col bg-app-base text-app-text overflow-hidden">
      {isHome ? null : isChat || isMore ? (
        <header
          className={`pointer-events-none ${
            isChat
              ? "fixed top-0 inset-x-0 z-30 bg-transparent items-start"
              : "relative z-20 shrink-0 items-center"
          } pt-[calc(0.625rem+env(safe-area-inset-top))] pb-2 px-4 flex justify-between gap-3`}
        >
          <button
            type="button"
            onClick={() => setChatsOpen(true)}
            aria-label="Open chats"
            className={`pointer-events-auto ${
              isChat ? "mt-1.5" : ""
            } h-11 w-11 rounded-full border border-app-border bg-app-surface/90 text-app-text inline-flex items-center justify-center active:border-app-brand transition shrink-0`}
          >
            <TwoLineIcon />
          </button>

          {isChat && (
            <button
              type="button"
              onClick={() => setWokenUp(true)}
              aria-label={isSleepingNow ? "Wake up Teddy Bear" : "Teddy Bear"}
              className="pointer-events-auto rounded-full active:scale-95 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-app-accent"
            >
              <LifeAgentAvatar
                definition={TEDDY_BEAR_AVATAR}
                state={avatarLook.state}
                mood={avatarLook.mood}
                size={88}
                color="#9c6038"
                eyeColor="#1a1620"
              />
            </button>
          )}

          {isMore ? (
            <button
              type="button"
              onClick={() => app.setActiveView("settings")}
              aria-label="Settings"
              className="pointer-events-auto h-11 w-11 rounded-full border border-app-border bg-app-surface/90 text-app-text inline-flex items-center justify-center active:border-app-brand transition"
            >
              <Settings className="h-4.5 w-4.5" />
            </button>
          ) : callActive ? (
            <button
              type="button"
              onClick={() => void chat.voiceCall.endVoiceCall()}
              aria-label="Hang up voice call"
              className="pointer-events-auto mt-1.5 h-11 w-11 rounded-full border border-red-400/45 bg-red-500/20 text-red-200 inline-flex items-center justify-center transition"
            >
              <PhoneOff className="h-4.5 w-4.5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={chat.voiceCall.requestConsent}
              disabled={
                chat.voiceCall.voiceState === "connecting" ||
                chat.voiceMessage.state !== "idle" ||
                !app.meta?.voice_configured
              }
              aria-label="Start live conversation"
              className="pointer-events-auto mt-1.5 h-11 w-11 rounded-full border border-app-border bg-app-surface/90 text-app-text inline-flex items-center justify-center active:border-app-brand disabled:opacity-45 transition"
            >
              <AudioLines className="h-4.5 w-4.5" />
            </button>
          )}
        </header>
      ) : (
        <header className="shrink-0 pt-[env(safe-area-inset-top)] border-b border-app-border bg-app-deep/85">
          <div className="h-14 px-4 flex items-center gap-2 min-w-0">
            {backTarget && (
              <button
                type="button"
                onClick={() => app.setActiveView(backTarget)}
                aria-label={backTarget === "planner" ? "Back to Planner" : "Back to More"}
                className="h-9 w-9 -ml-1.5 rounded-xl inline-flex items-center justify-center text-app-text-soft active:bg-app-surface shrink-0 transition"
              >
                <ChevronLeft className="h-5 w-5" />
              </button>
            )}
            <h1 className="text-[15px] font-semibold text-app-text tracking-tight truncate">
              {title}
            </h1>
          </div>
        </header>
      )}

      <main className={`flex-1 min-h-0 ${isChat ? "overflow-hidden" : "overflow-y-auto pb-[calc(112px+env(safe-area-inset-bottom))]"}`}>
        <Suspense
          fallback={<div className="p-6 text-center text-xs text-app-text-muted">Loading…</div>}
        >
          {app.activeView === "home" && (
            <MobileHomeView
              avatarState={avatarLook.state}
              avatarMood={avatarLook.mood}
              isSleeping={isSleepingNow}
              onWake={() => setWokenUp(true)}
            />
          )}
          {app.activeView === "more" && (
            <MobileMoreView
              notificationCount={app.notificationCount}
              onSelect={app.setActiveView}
            />
          )}
          {app.activeView === "planner" && <MobilePlannerView onSelect={app.setActiveView} />}
          {app.activeView === "chat" && <MobileChatView app={app} chat={chat} />}
          {app.activeView === "tasks" && (
            <MobileTasksView
              tasks={app.tasks}
              onRefresh={app.refreshAll}
              onGoToChat={() => app.setActiveView("chat")}
            />
          )}
          {app.activeView === "calendar" && (
            <MobileCalendarView
              timezone={app.timezone}
              onOpenTools={() => app.setActiveView("tools")}
            />
          )}
          {app.activeView === "plans" && (
            <MobilePlansView reminders={app.reminders} onRefresh={app.refreshAll} />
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

      <ChatsDrawer
        open={chatsOpen}
        app={app}
        chat={chat}
        onClose={() => setChatsOpen(false)}
      />

      <MobileNav activeView={app.activeView} onSelect={app.setActiveView} />
    </div>
  );
}
