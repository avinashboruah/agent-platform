import type { ViewId } from "./types";

export const MOBILE_BREAKPOINT_QUERY = "(max-width: 767px)";

export const VIEW_TITLES: Record<ViewId, string> = {
  home: "Home",
  more: "More",
  planner: "Planner",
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

export const AGENT_VIEWS: ReadonlySet<ViewId> = new Set(["chat", "tasks", "calendar", "plans"]);

export const AGENT_TABS: ReadonlyArray<{ id: ViewId; label: string }> = [
  { id: "chat", label: "Chat" },
  { id: "tasks", label: "Tasks" },
  { id: "calendar", label: "Calendar" },
  { id: "plans", label: "Reminders & Goals" },
];
