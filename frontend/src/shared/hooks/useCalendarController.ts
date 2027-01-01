import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { api } from "../api";
import {
  CALENDAR_END_HOUR,
  CALENDAR_HOUR_HEIGHT,
  CALENDAR_START_HOUR,
  localDateTimeToIso,
  startOfWeekMonday,
  toIsoDate,
} from "../utils/formatting";
import type { CalendarEventItem } from "../types";

export function useCalendarController(timezone: string, defaultMode: "day" | "week" = "day") {
  const [selectedDate, setSelectedDate] = useState<Date>(() => new Date());
  const [viewMode, setViewMode] = useState<"day" | "week">(defaultMode);
  const [connected, setConnected] = useState<boolean>(false);
  const [calendarError, setCalendarError] = useState<string | null>(null);
  const [writeEnabled, setWriteEnabled] = useState(false);
  const [eventsByDate, setEventsByDate] = useState<Record<string, CalendarEventItem[]>>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [reloadTick, setReloadTick] = useState(0);
  const [showCreate, setShowCreate] = useState(false);
  const [evSummary, setEvSummary] = useState("");
  const [evStartTime, setEvStartTime] = useState("10:00");
  const [evEndTime, setEvEndTime] = useState("11:00");
  const [evError, setEvError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const selectedIso = toIsoDate(selectedDate);
  const todayIso = toIsoDate(new Date());

  const weekDays = useMemo(() => {
    const start = startOfWeekMonday(selectedDate);
    return Array.from({ length: 7 }, (_, i) => {
      const d = new Date(start);
      d.setDate(start.getDate() + i);
      return d;
    });
  }, [selectedDate]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    const datesToFetch = viewMode === "day" ? [selectedIso] : weekDays.map(toIsoDate);

    Promise.all(datesToFetch.map((d) => api.getCalendarEvents(d, timezone)))
      .then((results) => {
        if (!active) return;
        const map: Record<string, CalendarEventItem[]> = {};
        let anyConnected = false;
        let latestError: string | null = null;
        let canWrite = true;
        for (const r of results) {
          if (r.connected) anyConnected = true;
          if (r.error) latestError = r.error;
          if (!r.write_enabled) canWrite = false;
          map[r.date] = r.events;
        }
        setConnected(anyConnected);
        setCalendarError(latestError);
        setWriteEnabled(anyConnected && canWrite);
        setEventsByDate(map);
      })
      .catch(() => {
        if (!active) return;
        setConnected(false);
        setCalendarError("calendar_unavailable");
        setWriteEnabled(false);
        setEventsByDate({});
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [selectedIso, viewMode, weekDays, reloadTick, timezone]);

  const shiftDate = useCallback(
    (deltaDays: number) => {
      setSelectedDate((current) => {
        const next = new Date(current);
        next.setDate(current.getDate() + (viewMode === "week" ? deltaDays * 7 : deltaDays));
        return next;
      });
    },
    [viewMode],
  );

  const goToday = useCallback(() => {
    setSelectedDate(new Date());
  }, []);

  const refresh = useCallback(() => {
    setReloadTick((t) => t + 1);
  }, []);

  const handleCreateEvent = useCallback(
    async (e: FormEvent) => {
      e.preventDefault();
      const cleaned = evSummary.trim();
      if (!cleaned || creating) return;
      setEvError(null);
      setCreating(true);
      try {
        const startIso = localDateTimeToIso(`${selectedIso}T${evStartTime}`);
        const endIso = localDateTimeToIso(`${selectedIso}T${evEndTime}`);
        await api.createCalendarEvent(cleaned, startIso, endIso, timezone);
        setEvSummary("");
        setShowCreate(false);
        setReloadTick((t) => t + 1);
      } catch (err) {
        setEvError(err instanceof Error ? err.message : "Could not create event.");
      } finally {
        setCreating(false);
      }
    },
    [creating, evEndTime, evStartTime, evSummary, selectedIso, timezone],
  );

  const now = new Date();
  const nowMinutes = now.getHours() * 60 + now.getMinutes();
  const showNowLine =
    nowMinutes >= CALENDAR_START_HOUR * 60 && nowMinutes <= (CALENDAR_END_HOUR + 1) * 60;
  const nowTop = ((nowMinutes - CALENDAR_START_HOUR * 60) / 60) * CALENDAR_HOUR_HEIGHT;

  const headingLabel =
    viewMode === "day"
      ? selectedDate.toLocaleDateString([], {
          weekday: "long",
          month: "long",
          day: "numeric",
          year: "numeric",
        })
      : `${weekDays[0].toLocaleDateString([], { month: "short", day: "numeric" })} - ${weekDays[6].toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" })}`;

  const visibleEvents = eventsByDate[selectedIso] ?? [];
  const allDayEvents = visibleEvents.filter((ev) => !ev.start.includes("T"));

  return {
    selectedDate,
    setSelectedDate,
    selectedIso,
    todayIso,
    weekDays,
    viewMode,
    setViewMode,
    connected,
    calendarError,
    writeEnabled,
    eventsByDate,
    visibleEvents,
    allDayEvents,
    loading,
    showCreate,
    setShowCreate,
    evSummary,
    setEvSummary,
    evStartTime,
    setEvStartTime,
    evEndTime,
    setEvEndTime,
    evError,
    creating,
    shiftDate,
    goToday,
    refresh,
    handleCreateEvent,
    showNowLine,
    nowTop,
    headingLabel,
  };
}
