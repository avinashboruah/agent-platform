import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, browserTimezone, createRequestKey } from "../api";
import { timeNow, turnsToMessages } from "../utils/formatting";
import { formatShortTime, isReminderAlert } from "../utils/reminders";
import type {
  ActivityReceipt,
  ChatMessage,
  ConversationSettings,
  ConversationSummary,
  HostMeta,
  McpConnector,
  ModelsOverview,
  PendingApproval,
  PresetsResponse,
  ProgressStep,
  ReminderItem,
  SkillItem,
  TaskItem,
  UserProfile,
  ViewId,
} from "../types";

export function useAppController(onBeforeSessionReset?: () => void) {
  const initialCalendarConnection = new URLSearchParams(window.location.search).get(
    "calendar_connection",
  );
  const [authState, setAuthState] = useState<"checking" | "signed_out" | "signed_in">("checking");
  const [loginError, setLoginError] = useState<string | null>(null);
  const [activeView, setActiveView] = useState<ViewId>(
    initialCalendarConnection ? "tools" : "chat",
  );
  const [calendarConnectionNotice] = useState<string | null>(initialCalendarConnection);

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
  const [convSettings, setConvSettings] = useState<ConversationSettings | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [pendingChatKeys, setPendingChatKeys] = useState<string[]>([]);
  const [pendingStepsByChat, setPendingStepsByChat] = useState<Record<string, ProgressStep[]>>({});
  const pendingChatsRef = useRef(new Set<string>());
  const pendingSendsRef = useRef(new Map<string, { signature: string; key: string }>());
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const profileOffered = useRef(false);
  const authGeneration = useRef(0);
  const chatGeneration = useRef(0);
  const restoreConversation = useRef(true);
  const sessionResetRef = useRef(onBeforeSessionReset);
  sessionResetRef.current = onBeforeSessionReset;

  const timezone = profile?.confirmed?.timezone ?? browserTimezone();

  const currentChatKey =
    convSettings?.persistence_enabled === false
      ? "__temp__"
      : (activeConversationId ?? "__new__");
  const sending = pendingChatKeys.includes(currentChatKey);
  const liveSteps = pendingStepsByChat[currentChatKey] ?? [];

  const syncPendingChats = useCallback(() => {
    setPendingChatKeys(Array.from(pendingChatsRef.current));
  }, []);

  const refreshAll = useCallback(async () => {
    const generation = authGeneration.current;
    try {
      // Check authentication once before issuing private startup requests.
      const metaData = await api.getMeta();
      if (generation !== authGeneration.current) return;
      const [
        modelsData,
        tasksData,
        appData,
        remData,
        actData,
        skData,
        conData,
        prData,
        profileData,
        cSettings,
        cList,
      ] = await Promise.all([
        api.getModels(),
        api.getTasks(),
        api.getApprovals(),
        api.getReminders(),
        api.getActivity(),
        api.getSkills(),
        api.getConnectors(),
        api.getPresets(),
        api.getProfile().catch(() => null),
        api.getConversationSettings().catch(() => null),
        api.listConversations().catch(() => null),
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
      if (cSettings) setConvSettings(cSettings);
      if (cList) setConversations(cList.conversations);
      if (restoreConversation.current && cSettings && cList) {
        restoreConversation.current = false;
        if (cSettings.persistence_enabled && cList.conversations.length > 0) {
          const version = chatGeneration.current;
          const latestId = cList.conversations[0].conversation_id;
          const detail = await api.getConversation(latestId).catch(() => null);
          if (generation === authGeneration.current && version === chatGeneration.current && detail) {
            setActiveConversationId(latestId);
            setMessages(turnsToMessages(detail.turns));
          }
        }
      }
      if (
        profileData?.state === "not_started" &&
        !profileOffered.current &&
        !initialCalendarConnection
      ) {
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
  }, [initialCalendarConnection]);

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

  const handleLogin = useCallback(
    async (token: string) => {
      sessionResetRef.current?.();
      authGeneration.current++;
      chatGeneration.current++;
      pendingChatsRef.current.clear();
      setPendingChatKeys([]);
      setPendingStepsByChat({});
      restoreConversation.current = true;
      profileOffered.current = false;
      setLoginError(null);
      setMessages([]);
      setActiveConversationId(null);
      pendingSendsRef.current.clear();
      try {
        await api.login(token);
        await refreshAll();
      } catch (err) {
        setLoginError(err instanceof Error ? err.message : "Sign-in failed.");
      }
    },
    [refreshAll],
  );

  const handleLogout = useCallback(async () => {
    sessionResetRef.current?.();
    authGeneration.current++;
    chatGeneration.current++;
    pendingChatsRef.current.clear();
    setPendingChatKeys([]);
    setPendingStepsByChat({});
    restoreConversation.current = true;
    profileOffered.current = false;
    setProfile(null);
    await api.logout().catch(() => {});
    setAuthState("signed_out");
    setMessages([]);
    setConvSettings(null);
    setConversations([]);
    setActiveConversationId(null);
    pendingSendsRef.current.clear();
    setTasks([]);
    setApprovals([]);
    setReminders([]);
    setActivity([]);
    setSkills([]);
    setConnectors([]);
    setPresets(null);
    setMeta(null);
    setModels(null);
  }, []);

  const handleSend = useCallback(
    async (text: string, mode: "preview" | "execute") => {
      const persistenceEnabled = convSettings?.persistence_enabled !== false;
      let trackingKey = persistenceEnabled ? (activeConversationId ?? "__new__") : "__temp__";
      if (pendingChatsRef.current.has(trackingKey)) return;
      pendingChatsRef.current.add(trackingKey);
      syncPendingChats();
      const viewGeneration = chatGeneration.current;
      restoreConversation.current = false;
      const signature = JSON.stringify([text, mode]);
      const existingRetry = pendingSendsRef.current.get(trackingKey);
      const requestKey =
        existingRetry?.signature === signature ? existingRetry.key : createRequestKey();
      pendingSendsRef.current.set(trackingKey, { signature, key: requestKey });
      const userMsg: ChatMessage = {
        id: `u-${Date.now()}`,
        role: "user",
        text,
        mode,
        timestamp: timeNow(),
      };
      setMessages((prev) => [...prev, userMsg]);
      setPendingStepsByChat((prev) => ({ ...prev, [trackingKey]: [] }));
      const collectedSteps: ProgressStep[] = [];
      const generation = authGeneration.current;
      let convId = persistenceEnabled ? activeConversationId : null;
      try {
        if (persistenceEnabled && !convId) {
          const created = await api.createConversation();
          convId = created.conversation_id;
          // Move per-chat tracking from the draft slot to the real conversation id.
          pendingChatsRef.current.delete(trackingKey);
          const savedRetry = pendingSendsRef.current.get(trackingKey);
          pendingSendsRef.current.delete(trackingKey);
          trackingKey = convId;
          pendingChatsRef.current.add(trackingKey);
          if (savedRetry) pendingSendsRef.current.set(trackingKey, savedRetry);
          syncPendingChats();
          setPendingStepsByChat((prev) => {
            const rest = { ...prev };
            delete rest.__new__;
            return { ...rest, [trackingKey]: collectedSteps };
          });
          if (generation === authGeneration.current) {
            setConversations((prev) => [
              created,
              ...prev.filter((c) => c.conversation_id !== created.conversation_id),
            ]);
            if (viewGeneration === chatGeneration.current) {
              setActiveConversationId(convId);
            }
          }
        }
        const res = await api.submitRequestStream(
          text,
          mode,
          (step) => {
            if (generation !== authGeneration.current) return;
            collectedSteps.push(step);
            const stepKey = trackingKey;
            setPendingStepsByChat((prev) => ({ ...prev, [stepKey]: [...collectedSteps] }));
          },
          requestKey,
          timezone,
          convId,
        );
        if (generation === authGeneration.current) {
          pendingSendsRef.current.delete(trackingKey);
        }
        if (generation !== authGeneration.current || viewGeneration !== chatGeneration.current) {
          return;
        }
        if (res.turn_deleted) {
          setActiveConversationId(null);
          setMessages([]);
          return;
        }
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
          res.result.receipts
            .filter((r) => r.state === "verified" && r.reason === "reminder_created")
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
                ? `${args.title} · ${formatShortTime(args.scheduled_for)}`
                : args.title;
            } catch {
              return "";
            }
          })
          .filter(Boolean);
        setMessages((prev) => [
          ...prev,
          {
            id: res.turn_id ? `a-${res.turn_id}` : `a-${res.request_id}`,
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
        if (generation !== authGeneration.current || viewGeneration !== chatGeneration.current) {
          return;
        }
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
        pendingChatsRef.current.delete(trackingKey);
        syncPendingChats();
        setPendingStepsByChat((prev) => {
          if (!(trackingKey in prev)) return prev;
          const next = { ...prev };
          delete next[trackingKey];
          return next;
        });
        if (generation === authGeneration.current) await refreshAll();
      }
    },
    [activeConversationId, convSettings?.persistence_enabled, refreshAll, syncPendingChats, timezone],
  );

  const changeChat = useCallback(() => {
    restoreConversation.current = false;
    chatGeneration.current++;
    setMessages([]);
    return chatGeneration.current;
  }, []);

  const handleSelectConversation = useCallback(
    async (conversationId: string) => {
      const generation = authGeneration.current;
      const version = changeChat();
      setActiveConversationId(conversationId);
      try {
        const detail = await api.getConversation(conversationId);
        if (generation !== authGeneration.current || version !== chatGeneration.current) return;
        setMessages(turnsToMessages(detail.turns));
      } catch (err) {
        if (generation !== authGeneration.current || version !== chatGeneration.current) return;
        setMessages([
          {
            id: "load-error",
            role: "error",
            text: err instanceof Error ? err.message : "Could not open chat.",
            timestamp: timeNow(),
          },
        ]);
      }
    },
    [changeChat],
  );

  const handleNewConversation = useCallback(async () => {
    changeChat();
    setActiveConversationId(null);
  }, [changeChat]);

  const handleDeleteConversation = useCallback(async () => {
    if (!activeConversationId) return;
    const target = activeConversationId;
    const generation = authGeneration.current;
    const version = chatGeneration.current;
    try {
      await api.deleteConversation(target);
      if (generation !== authGeneration.current) return;
      setConversations((prev) => prev.filter((c) => c.conversation_id !== target));
      if (version === chatGeneration.current) {
        changeChat();
        setActiveConversationId(null);
      }
    } catch (err) {
      if (generation !== authGeneration.current || version !== chatGeneration.current) return;
      setMessages((prev) => [
        ...prev,
        {
          id: "delete-error",
          role: "error",
          text: err instanceof Error ? err.message : "Could not delete chat.",
          timestamp: timeNow(),
        },
      ]);
    }
  }, [activeConversationId, changeChat]);

  const handleTogglePersistence = useCallback(
    async (enabled: boolean) => {
      const generation = authGeneration.current;
      try {
        const updated = await api.updateConversationSettings(enabled);
        if (generation !== authGeneration.current) return;
        setConvSettings(updated);
        changeChat();
        setActiveConversationId(null);
        if (enabled) {
          const list = await api.listConversations().catch(() => null);
          if (generation !== authGeneration.current || !list) return;
          setConversations(list.conversations);
          if (list.conversations.length > 0) {
            const singleId = list.conversations[0].conversation_id;
            const detail = await api.getConversation(singleId).catch(() => null);
            if (generation !== authGeneration.current || !detail) return;
            setActiveConversationId(singleId);
            setMessages(turnsToMessages(detail.turns));
          }
        }
      } catch (err) {
        if (generation !== authGeneration.current) return;
        setMessages((prev) => [
          ...prev,
          {
            id: "settings-error",
            role: "error",
            text: err instanceof Error ? err.message : "Could not change chat saving.",
            timestamp: timeNow(),
          },
        ]);
      }
    },
    [changeChat],
  );

  const handleDecide = useCallback(
    async (approvalId: string, revision: number, decision: "approve" | "decline") => {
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
    },
    [refreshAll],
  );

  const handlePresetChange = useCallback(
    async (presetId: string, tone: string) => {
      await api.updatePreset(presetId, tone);
      await refreshAll();
    },
    [refreshAll],
  );

  const handleAgentToolAccess = useCallback(async (connectorId: string, enabled: boolean) => {
    await api.setAgentToolAccess(connectorId, enabled);
    await refreshAll();
  }, [refreshAll]);

  const handleDisconnect = useCallback(
    async (connectorId: string) => {
      await api.disconnectConnector(connectorId);
      await refreshAll();
    },
    [refreshAll],
  );

  const handleEnableSkill = useCallback(
    async (skillId: string) => {
      await api.enableSkill(skillId);
      await refreshAll();
    },
    [refreshAll],
  );

  const handleDisableSkill = useCallback(
    async (skillId: string) => {
      await api.disableSkill(skillId);
      await refreshAll();
    },
    [refreshAll],
  );

  const handleDisconnectGoogleAccount = useCallback(async () => {
    await api.disconnectGoogleAccount();
    await refreshAll();
  }, [refreshAll]);

  const handleConnectConnector = useCallback(
    async (connectorId: string) => {
      const { authorization_url } = await api.connectConnector(connectorId);
      if (authorization_url) window.location.assign(authorization_url);
      else await refreshAll();
    },
    [refreshAll],
  );

  const handleDismissReminder = useCallback(
    async (reminderId: string) => {
      await api.dismissReminder(reminderId);
      await refreshAll();
    },
    [refreshAll],
  );

  const reminderAlerts = reminders.filter(isReminderAlert);
  const notificationCount = approvals.length + reminderAlerts.length;

  return {
    authState,
    loginError,
    activeView,
    setActiveView,
    calendarConnectionNotice,
    meta,
    models,
    tasks,
    approvals,
    reminders,
    reminderAlerts,
    notificationCount,
    activity,
    skills,
    connectors,
    presets,
    messages,
    convSettings,
    conversations,
    activeConversationId,
    sending,
    liveSteps,
    profile,
    setProfile,
    timezone,
    refreshAll,
    handleLogin,
    handleLogout,
    handleSend,
    handleSelectConversation,
    handleNewConversation,
    handleDeleteConversation,
    handleTogglePersistence,
    handleDecide,
    handlePresetChange,
    handleDisconnect,
    handleAgentToolAccess,
    handleEnableSkill,
    handleDisableSkill,
    handleDisconnectGoogleAccount,
    handleConnectConnector,
    handleDismissReminder,
  };
}

export type AppController = ReturnType<typeof useAppController>;
