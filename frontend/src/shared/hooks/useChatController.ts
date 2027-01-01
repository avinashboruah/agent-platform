import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { api, createRequestKey } from "../api";
import { useSpeechPlayback } from "./useSpeechPlayback";
import { useVoiceCall } from "./useVoiceCall";
import { useVoiceMessage } from "./useVoiceMessage";
import type { SuggestedReminder } from "../types";

interface UseChatControllerOptions {
  timezone: string;
  activeConversationId: string | null;
  sending: boolean;
  onSend: (text: string, mode: "preview" | "execute") => Promise<void>;
  onRefresh: () => Promise<void>;
}

/**
 * Shared Chat state and actions hosted above the desktop/mobile shell switch so
 * drafts, suggestion retry keys, voice recordings, and active LiveKit calls
 * survive viewport changes without disconnecting or losing state.
 */
export function useChatController({
  timezone,
  activeConversationId,
  sending,
  onSend,
  onRefresh,
}: UseChatControllerOptions) {
  const [text, setText] = useState("");
  const [showPrivacyNote, setShowPrivacyNote] = useState(false);
  const [mode, setMode] = useState<"preview" | "execute">("execute");
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});
  const [savedSuggestions, setSavedSuggestions] = useState<Record<string, boolean>>({});
  const [taskPending, setTaskPending] = useState<Record<string, boolean>>({});
  const [taskLabels, setTaskLabels] = useState<Record<string, string>>({});
  const taskRequests = useRef(new Map<string, string>());
  const taskBusy = useRef(new Set<string>());
  const [savedReminderSuggestions, setSavedReminderSuggestions] = useState<Record<string, boolean>>(
    {},
  );
  const [suggestionError, setSuggestionError] = useState<string | null>(null);
  const [reminderPending, setReminderPending] = useState<Record<string, boolean>>({});
  const [reminderLabels, setReminderLabels] = useState<Record<string, string>>({});
  const [reminderNotice, setReminderNotice] = useState<string | null>(null);
  const reminderRequests = useRef(new Map<string, string>());
  const reminderBusy = useRef(new Set<string>());

  useEffect(() => {
    setReminderNotice(null);
    setSuggestionError(null);
  }, [activeConversationId]);

  const playback = useSpeechPlayback();
  const voiceCall = useVoiceCall(playback.stop);
  const voiceMessage = useVoiceMessage(async (transcript, submit) => {
    const combined = [text.trim(), transcript.trim()].filter(Boolean).join(" ");
    if (submit) {
      setText("");
      await onSend(combined, mode);
    } else {
      setText(combined);
    }
  });

  const resetForSessionChange = useCallback(() => {
    playback.stop();
    voiceMessage.cancel();
    void voiceCall.endVoiceCall();
    setText("");
    setShowPrivacyNote(false);
    setExpandedSteps({});
    setSavedSuggestions({});
    setTaskPending({});
    setTaskLabels({});
    taskRequests.current.clear();
    taskBusy.current.clear();
    setSavedReminderSuggestions({});
    setSuggestionError(null);
    setReminderPending({});
    setReminderLabels({});
    setReminderNotice(null);
    reminderRequests.current.clear();
    reminderBusy.current.clear();
  }, [playback.stop, voiceCall.endVoiceCall, voiceMessage.cancel]);

  const toggleSteps = useCallback((messageId: string) => {
    setExpandedSteps((prev) => ({ ...prev, [messageId]: !prev[messageId] }));
  }, []);

  const saveSuggestedTask = useCallback(
    async (key: string, title: string) => {
      if (taskBusy.current.has(key)) return;
      taskBusy.current.add(key);
      setTaskPending((prev) => ({ ...prev, [key]: true }));
      setSuggestionError(null);
      setReminderNotice(null);
      const requestKey = taskRequests.current.get(key) ?? `suggestion-${key}`;
      taskRequests.current.set(key, requestKey);
      try {
        const result = await api.createTask(title, requestKey, timezone);
        if (result.status === "verified") {
          setSavedSuggestions((prev) => ({ ...prev, [key]: true }));
          setTaskLabels((prev) => ({
            ...prev,
            [key]: result.replayed ? "Already saved" : "Added",
          }));
          setReminderNotice(
            result.message ??
              (result.replayed ? `Already saved task '${title}'.` : `Saved task '${title}'.`),
          );
        } else if (result.status === "awaiting_approval") {
          setSavedSuggestions((prev) => ({ ...prev, [key]: true }));
          setTaskLabels((prev) => ({ ...prev, [key]: "Approval needed" }));
          setReminderNotice(result.message ?? "Approval required before saving this task.");
        } else {
          setSuggestionError(result.detail ?? result.message ?? "Could not save task.");
        }
        await onRefresh();
      } catch (err) {
        setSuggestionError(err instanceof Error ? err.message : "Could not save task.");
      } finally {
        taskBusy.current.delete(key);
        setTaskPending((prev) => ({ ...prev, [key]: false }));
      }
    },
    [onRefresh, timezone],
  );

  const saveSuggestedReminder = useCallback(
    async (key: string, reminder: SuggestedReminder) => {
      if (reminderBusy.current.has(key)) return;
      reminderBusy.current.add(key);
      setReminderPending((prev) => ({ ...prev, [key]: true }));
      setSuggestionError(null);
      setReminderNotice(null);
      const requestKey = reminderRequests.current.get(key) ?? createRequestKey("reminder");
      reminderRequests.current.set(key, requestKey);
      try {
        const result = await api.createReminder(
          reminder.title,
          reminder.scheduled_for,
          reminder.recurrence === "daily" ? "daily" : "once",
          requestKey,
          timezone,
        );
        setSavedReminderSuggestions((prev) => ({ ...prev, [key]: true }));
        setReminderLabels((prev) => ({
          ...prev,
          [key]: result.duplicate || result.replayed ? "Already exists" : "Set",
        }));
        setReminderNotice(result.message);
        await onRefresh();
      } catch (err) {
        setSuggestionError(err instanceof Error ? err.message : "Could not set reminder.");
      } finally {
        reminderBusy.current.delete(key);
        setReminderPending((prev) => ({ ...prev, [key]: false }));
      }
    },
    [onRefresh, timezone],
  );

  const startVoiceRecording = useCallback(() => {
    playback.stop();
    void voiceMessage.start();
  }, [playback.stop, voiceMessage.start]);

  const handleSubmit = useCallback(
    async (e: FormEvent) => {
      e.preventDefault();
      if (voiceMessage.state === "recording") {
        voiceMessage.stop(true);
        return;
      }
      const cleaned = text.trim();
      if (!cleaned || sending) return;
      setText("");
      await onSend(cleaned, mode);
    },
    [mode, onSend, sending, text, voiceMessage.state, voiceMessage.stop],
  );

  return {
    text,
    setText,
    showPrivacyNote,
    setShowPrivacyNote,
    mode,
    setMode,
    expandedSteps,
    toggleSteps,
    savedSuggestions,
    taskPending,
    taskLabels,
    saveSuggestedTask,
    savedReminderSuggestions,
    reminderPending,
    reminderLabels,
    saveSuggestedReminder,
    reminderNotice,
    suggestionError,
    playback,
    voiceMessage,
    voiceCall,
    startVoiceRecording,
    handleSubmit,
    resetForSessionChange,
  };
}

export type ChatController = ReturnType<typeof useChatController>;
