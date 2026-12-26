import { useEffect, useMemo, useState } from "react";
import { Calendar as CalendarIcon, ChevronLeft, ChevronRight, Plus, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { CalendarEventItem } from "../types";

interface CalendarViewProps {
  onOpenTools: () => void;
}

const START_HOUR = 6;
const END_HOUR = 22;
const HOUR_HEIGHT = 56;
const HOURS = Array.from({ length: END_HOUR - START_HOUR + 1 }, (_, i) => START_HOUR + i);
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function toIsoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function formatHour(hour: number): string {
  const suffix = hour >= 12 ? "PM" : "AM";
  const display = hour % 12 === 0 ? 12 : hour % 12;
  return `${display} ${suffix}`;
}

function formatTimeShort(iso: string): string {
  if (!iso.includes("T")) return "All day";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function startOfWeekMonday(d: Date): Date {
  const copy = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const day = copy.getDay();
  const diff = day === 0 ? -6 : 1 - day;
  copy.setDate(copy.getDate() + diff);
  return copy;
}

function eventPosition(ev: CalendarEventItem): { top: number; height: number } | null {
  if (!ev.start.includes("T") || !ev.end.includes("T")) return null;
  const s = new Date(ev.start);
  const e = new Date(ev.end);
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return null;
  const startMin = s.getHours() * 60 + s.getMinutes();
  const endMin = Math.max(startMin + 25, e.getHours() * 60 + e.getMinutes());
  const windowStart = START_HOUR * 60;
  const windowEnd = (END_HOUR + 1) * 60;
  const clampedStart = Math.max(windowStart, startMin);
  const clampedEnd = Math.min(windowEnd, endMin);
  if (clampedEnd <= clampedStart) return null;
  return {
    top: ((clampedStart - windowStart) / 60) * HOUR_HEIGHT,
    height: Math.max(24, ((clampedEnd - clampedStart) / 60) * HOUR_HEIGHT),
  };
}

export function CalendarView({ onOpenTools }: CalendarViewProps) {
  const [selectedDate, setSelectedDate] = useState<Date>(() => new Date());
  const [viewMode, setViewMode] = useState<"day" | "week">("day");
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

  useEffect(() => {
    function handleResize() {
      if (window.innerWidth < 768) setViewMode("day");
    }
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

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

    Promise.all(datesToFetch.map((d) => api.getCalendarEvents(d)))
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
  }, [selectedIso, viewMode, weekDays, reloadTick]);

  function shiftDate(deltaDays: number) {
    const next = new Date(selectedDate);
    next.setDate(selectedDate.getDate() + (viewMode === "week" ? deltaDays * 7 : deltaDays));
    setSelectedDate(next);
  }

  async function handleCreateEvent(e: React.FormEvent) {
    e.preventDefault();
    const cleaned = evSummary.trim();
    if (!cleaned || creating) return;
    setEvError(null);
    setCreating(true);
    try {
      await api.createCalendarEvent(
        cleaned,
        `${selectedIso}T${evStartTime}:00+05:30`,
        `${selectedIso}T${evEndTime}:00+05:30`,
      );
      setEvSummary("");
      setShowCreate(false);
      setReloadTick((t) => t + 1);
    } catch (err) {
      setEvError(err instanceof Error ? err.message : "Could not create event.");
    } finally {
      setCreating(false);
    }
  }

  const now = new Date();
  const nowMinutes = now.getHours() * 60 + now.getMinutes();
  const showNowLine = nowMinutes >= START_HOUR * 60 && nowMinutes <= (END_HOUR + 1) * 60;
  const nowTop = ((nowMinutes - START_HOUR * 60) / 60) * HOUR_HEIGHT;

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

  return (
    <div className="p-4 md:p-6 max-w-5xl mx-auto space-y-4 md:space-y-5">
      {connected && <p className="text-xs text-[#9cb2ce]">Some shared or protected events may require additional Google approval and be omitted here.</p>}
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => shiftDate(-1)}
            aria-label="Previous"
            className="h-8 w-8 rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] text-[#9cb2ce] hover:text-[#f3f6fa] inline-flex items-center justify-center transition"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => setSelectedDate(new Date())}
            className="h-8 px-3 rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] text-xs font-medium text-[#f3f6fa] transition"
          >
            Today
          </button>
          <button
            type="button"
            onClick={() => shiftDate(1)}
            aria-label="Next"
            className="h-8 w-8 rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] text-[#9cb2ce] hover:text-[#f3f6fa] inline-flex items-center justify-center transition"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
          <h2 className="ml-2 text-base font-semibold text-[#f3f6fa] tracking-tight">
            {headingLabel}
          </h2>
        </div>

        <div className="flex items-center gap-2">
          {connected && writeEnabled && (
            <button
              type="button"
              onClick={() => setShowCreate((s) => !s)}
              className="h-8 px-3 rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] text-xs font-semibold text-[#0e1e37] inline-flex items-center gap-1 transition"
            >
              <Plus className="h-3.5 w-3.5" />
              Event
            </button>
          )}
          <button
            type="button"
            onClick={() => setReloadTick((t) => t + 1)}
            aria-label="Refresh calendar"
            className="h-8 w-8 rounded-lg border border-[#213a5e] bg-[#132642] hover:border-[#2f7077] text-[#9cb2ce] hover:text-[#fdd48e] inline-flex items-center justify-center transition"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
          <div className="hidden md:inline-flex rounded-lg border border-[#213a5e] bg-[#0a1629] p-0.5">
            {(["day", "week"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setViewMode(mode)}
                className={`rounded-md px-3 py-1 text-xs font-medium capitalize transition ${
                  viewMode === mode
                    ? "bg-[#2f7077]/40 text-[#f3f6fa]"
                    : "text-[#8fa7c7] hover:text-[#f3f6fa]"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Inline create event form */}
      {showCreate && (
        <form
          onSubmit={(e) => void handleCreateEvent(e)}
          className="rounded-xl border border-[#2f7077] bg-[#132642] p-4 flex flex-wrap items-center gap-2"
        >
          <input
            type="text"
            value={evSummary}
            onChange={(e) => setEvSummary(e.target.value)}
            placeholder="Event title (for example: Study block)"
            className="flex-1 min-w-[180px] rounded-lg border border-[#213a5e] bg-[#0a1629] px-3 py-1.5 text-sm text-[#f3f6fa] placeholder:text-[#6f89ab] focus:outline-none focus:ring-2 focus:ring-[#fdd48e]/60"
          />
          <input
            type="time"
            value={evStartTime}
            onChange={(e) => setEvStartTime(e.target.value)}
            className="rounded-lg border border-[#213a5e] bg-[#0a1629] px-2.5 py-1.5 text-xs text-[#f3f6fa]"
          />
          <span className="text-xs text-[#8fa7c7]">to</span>
          <input
            type="time"
            value={evEndTime}
            onChange={(e) => setEvEndTime(e.target.value)}
            className="rounded-lg border border-[#213a5e] bg-[#0a1629] px-2.5 py-1.5 text-xs text-[#f3f6fa]"
          />
          <button
            type="submit"
            disabled={creating || !evSummary.trim()}
            className="rounded-lg bg-[#fdd48e] hover:bg-[#ffe0a8] disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-[#0e1e37]"
          >
            {creating ? "Saving..." : "Confirm & save"}
          </button>
          <button
            type="button"
            onClick={() => setShowCreate(false)}
            className="rounded-lg border border-[#213a5e] px-2.5 py-1.5 text-xs text-[#9cb2ce]"
          >
            Cancel
          </button>
          {evError && <div className="w-full text-xs text-red-200 pt-1">{evError}</div>}
        </form>
      )}

      {/* Connection notice */}
      {!loading && !connected && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#213a5e] bg-[#132642] px-4 py-3 text-xs">
          <div className="flex items-center gap-2.5 text-[#9cb2ce]">
            <CalendarIcon className="h-4 w-4 text-[#fdd48e] shrink-0" />
            <span>
              {calendarError === "calendar_unavailable"
                ? "Calendar could not load. Try again; no events were confirmed."
                : calendarError === "reconnect_required"
                  ? "Google connection needs attention. Reconnect it in Tools."
                  : "Google Calendar is not connected yet. Showing an open schedule grid."}
            </span>
          </div>
          <button
            type="button"
            onClick={onOpenTools}
            className="rounded-lg bg-[#2f7077]/35 hover:bg-[#2f7077]/55 border border-[#2f7077] px-3 py-1.5 text-xs font-medium text-[#f3f6fa] transition"
          >
            Open Tools
          </button>
        </div>
      )}

      {/* Calendar Grid */}
      {viewMode === "day" ? (
        <div className="rounded-2xl border border-[#213a5e] bg-[#0a1629]/70 overflow-hidden">
          {allDayEvents.length > 0 && (
            <div className="border-b border-[#213a5e] px-4 py-2.5 flex items-center gap-3 bg-[#132642]/50">
              <span className="w-16 text-[11px] text-[#8fa7c7] shrink-0">All day</span>
              <div className="flex flex-wrap gap-2">
                {allDayEvents.map((ev) => (
                  <span
                    key={ev.id}
                    className="rounded-md bg-[#2f7077]/35 border border-[#2f7077] px-2.5 py-1 text-xs text-[#f3f6fa]"
                  >
                    {ev.summary}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="relative flex" style={{ height: HOURS.length * HOUR_HEIGHT }}>
            {/* Hour gutter */}
            <div className="w-14 md:w-20 shrink-0 border-r border-[#213a5e]">
              {HOURS.map((h) => (
                <div
                  key={h}
                  className="pr-2 md:pr-3 text-right text-[10px] md:text-[11px] tabular-nums text-[#6f89ab] -mt-2 first:mt-1"
                  style={{ height: HOUR_HEIGHT }}
                >
                  {formatHour(h)}
                </div>
              ))}
            </div>

            {/* Day timeline */}
            <div className="relative flex-1">
              {HOURS.map((h) => (
                <div
                  key={h}
                  className="border-b border-[#182e4d]"
                  style={{ height: HOUR_HEIGHT }}
                />
              ))}

              {selectedIso === todayIso && showNowLine && (
                <div
                  className="absolute inset-x-0 z-10 flex items-center pointer-events-none"
                  style={{ top: nowTop }}
                >
                  <span className="h-2.5 w-2.5 rounded-full bg-[#fdd48e] -ml-1.5" />
                  <div className="flex-1 h-[1.5px] bg-[#fdd48e]" />
                </div>
              )}

              {visibleEvents.map((ev) => {
                const pos = eventPosition(ev);
                if (!pos) return null;
                return (
                  <div
                    key={ev.id}
                    className="absolute left-3 right-3 rounded-lg bg-[#2f7077]/40 border-l-[3px] border-[#fdd48e] px-3 py-1.5 overflow-hidden"
                    style={{ top: pos.top, height: pos.height }}
                  >
                    <div className="text-xs font-medium text-[#f3f6fa] truncate">{ev.summary}</div>
                    <div className="text-[11px] text-[#cfe0f2] tabular-nums">
                      {formatTimeShort(ev.start)} – {formatTimeShort(ev.end)}
                    </div>
                  </div>
                );
              })}

              {!loading && connected && visibleEvents.length === 0 && (
                <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                  <div className="rounded-xl bg-[#0e1e37]/90 border border-[#213a5e] px-4 py-2 text-xs text-[#8fa7c7]">
                    No events scheduled for this day.
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-2xl border border-[#213a5e] bg-[#0a1629]/70 overflow-x-auto">
          <div className="min-w-[720px]">
            <div className="grid grid-cols-[64px_repeat(7,1fr)] border-b border-[#213a5e]">
              <div />
              {weekDays.map((d, idx) => {
                const iso = toIsoDate(d);
                const isToday = iso === todayIso;
                return (
                  <button
                    key={iso}
                    type="button"
                    onClick={() => {
                      setSelectedDate(d);
                      setViewMode("day");
                    }}
                    className="py-3 text-center border-l border-[#182e4d] hover:bg-[#132642]/60 transition"
                  >
                    <div className="text-[11px] text-[#8fa7c7]">{WEEKDAYS[idx]}</div>
                    <div
                      className={`mt-1 mx-auto h-7 w-7 rounded-full inline-flex items-center justify-center text-xs font-semibold tabular-nums ${
                        isToday ? "bg-[#fdd48e] text-[#0e1e37]" : "text-[#f3f6fa]"
                      }`}
                    >
                      {d.getDate()}
                    </div>
                  </button>
                );
              })}
            </div>

            <div className="grid grid-cols-[64px_repeat(7,1fr)]">
              <div>
                {HOURS.slice(0, 12).map((h) => (
                  <div
                    key={h}
                    className="pr-2.5 text-right text-[11px] tabular-nums text-[#6f89ab] pt-1"
                    style={{ height: 44 }}
                  >
                    {formatHour(h + 2)}
                  </div>
                ))}
              </div>
              {weekDays.map((d) => {
                const iso = toIsoDate(d);
                const dayEvents = eventsByDate[iso] ?? [];
                return (
                  <div key={iso} className="border-l border-[#182e4d] p-1.5 space-y-1.5 min-h-[240px]">
                    {dayEvents.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-md bg-[#2f7077]/35 border-l-2 border-[#fdd48e] px-2 py-1 text-[11px] text-[#f3f6fa]"
                      >
                        <div className="font-medium truncate">{ev.summary}</div>
                        <div className="text-[#cfe0f2] tabular-nums text-[10px]">
                          {formatTimeShort(ev.start)}
                        </div>
                      </div>
                    ))}
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
