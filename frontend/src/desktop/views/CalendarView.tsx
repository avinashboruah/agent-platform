import { Calendar as CalendarIcon, ChevronLeft, ChevronRight, Plus, RefreshCw } from "lucide-react";
import { useCalendarController } from "../../shared/hooks/useCalendarController";
import {
  CALENDAR_HOUR_HEIGHT,
  CALENDAR_HOURS,
  WEEKDAYS,
  eventPosition,
  formatCalendarTimeShort,
  formatHour,
  toIsoDate,
} from "../../shared/utils/formatting";

interface DesktopCalendarViewProps {
  timezone: string;
  onOpenTools: () => void;
}

export function DesktopCalendarView({ timezone, onOpenTools }: DesktopCalendarViewProps) {
  const cal = useCalendarController(timezone, "day");

  return (
    <div className="p-6 max-w-5xl mx-auto space-y-5">
      {cal.connected && (
        <p className="text-xs text-app-text-soft">
          Some shared or protected events may require additional Google approval and be omitted
          here.
        </p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => cal.shiftDate(-1)}
            aria-label="Previous"
            className="h-8 w-8 rounded-lg border border-app-border bg-app-surface hover:border-app-brand text-app-text-soft hover:text-app-text inline-flex items-center justify-center transition"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={cal.goToday}
            className="h-8 px-3 rounded-lg border border-app-border bg-app-surface hover:border-app-brand text-xs font-medium text-app-text transition"
          >
            Today
          </button>
          <button
            type="button"
            onClick={() => cal.shiftDate(1)}
            aria-label="Next"
            className="h-8 w-8 rounded-lg border border-app-border bg-app-surface hover:border-app-brand text-app-text-soft hover:text-app-text inline-flex items-center justify-center transition"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
          <h2 className="ml-2 text-base font-semibold text-app-text tracking-tight">
            {cal.headingLabel}
          </h2>
        </div>

        <div className="flex items-center gap-2">
          {cal.connected && cal.writeEnabled && (
            <button
              type="button"
              onClick={() => cal.setShowCreate((s) => !s)}
              className="h-8 px-3 rounded-lg bg-app-accent hover:bg-app-accent-hover text-xs font-semibold text-app-accent-ink inline-flex items-center gap-1 transition"
            >
              <Plus className="h-3.5 w-3.5" />
              Event
            </button>
          )}
          <button
            type="button"
            onClick={cal.refresh}
            aria-label="Refresh calendar"
            className="h-8 w-8 rounded-lg border border-app-border bg-app-surface hover:border-app-brand text-app-text-soft hover:text-app-accent inline-flex items-center justify-center transition"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${cal.loading ? "animate-spin" : ""}`} />
          </button>
          <div className="inline-flex rounded-lg border border-app-border bg-app-deep p-0.5">
            {(["day", "week"] as const).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => cal.setViewMode(mode)}
                className={`rounded-md px-3 py-1 text-xs font-medium capitalize transition ${
                  cal.viewMode === mode
                    ? "bg-app-brand/40 text-app-text"
                    : "text-app-text-muted hover:text-app-text"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>
        </div>
      </div>

      {cal.showCreate && (
        <form
          onSubmit={(e) => void cal.handleCreateEvent(e)}
          className="rounded-xl border border-app-brand bg-app-surface p-4 flex flex-wrap items-center gap-2"
        >
          <input
            type="text"
            value={cal.evSummary}
            onChange={(e) => cal.setEvSummary(e.target.value)}
            placeholder="Event title (for example: Study block)"
            className="flex-1 min-w-[180px] rounded-lg border border-app-border bg-app-deep px-3 py-1.5 text-sm text-app-text placeholder:text-app-text-muted focus:outline-none focus:ring-2 focus:ring-app-accent/60"
          />
          <input
            type="time"
            value={cal.evStartTime}
            onChange={(e) => cal.setEvStartTime(e.target.value)}
            className="rounded-lg border border-app-border bg-app-deep px-2.5 py-1.5 text-xs text-app-text"
          />
          <span className="text-xs text-app-text-muted">to</span>
          <input
            type="time"
            value={cal.evEndTime}
            onChange={(e) => cal.setEvEndTime(e.target.value)}
            className="rounded-lg border border-app-border bg-app-deep px-2.5 py-1.5 text-xs text-app-text"
          />
          <button
            type="submit"
            disabled={cal.creating || !cal.evSummary.trim()}
            className="rounded-lg bg-app-accent hover:bg-app-accent-hover disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-app-accent-ink"
          >
            {cal.creating ? "Saving..." : "Confirm & save"}
          </button>
          <button
            type="button"
            onClick={() => cal.setShowCreate(false)}
            className="rounded-lg border border-app-border px-2.5 py-1.5 text-xs text-app-text-soft"
          >
            Cancel
          </button>
          {cal.evError && <div className="w-full text-xs text-red-200 pt-1">{cal.evError}</div>}
        </form>
      )}

      {!cal.loading && !cal.connected && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-app-border bg-app-surface px-4 py-3 text-xs">
          <div className="flex items-center gap-2.5 text-app-text-soft">
            <CalendarIcon className="h-4 w-4 text-app-accent shrink-0" />
            <span>
              {cal.calendarError === "calendar_unavailable"
                ? "Calendar could not load. Try again; no events were confirmed."
                : cal.calendarError === "reconnect_required"
                  ? "Google connection needs attention. Reconnect it in Tools."
                  : "Google Calendar is not connected yet. Showing an open schedule grid."}
            </span>
          </div>
          <button
            type="button"
            onClick={onOpenTools}
            className="rounded-lg bg-app-brand/35 hover:bg-app-brand/55 border border-app-brand px-3 py-1.5 text-xs font-medium text-app-text transition"
          >
            Open Tools
          </button>
        </div>
      )}

      {cal.viewMode === "day" ? (
        <div className="rounded-2xl border border-app-border bg-app-deep/70 overflow-hidden">
          {cal.allDayEvents.length > 0 && (
            <div className="border-b border-app-border px-4 py-2.5 flex items-center gap-3 bg-app-surface/50">
              <span className="w-16 text-[11px] text-app-text-muted shrink-0">All day</span>
              <div className="flex flex-wrap gap-2">
                {cal.allDayEvents.map((ev) => (
                  <span
                    key={ev.id}
                    className="rounded-md bg-app-brand/35 border border-app-brand px-2.5 py-1 text-xs text-app-text"
                  >
                    {ev.summary}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="relative flex" style={{ height: CALENDAR_HOURS.length * CALENDAR_HOUR_HEIGHT }}>
            <div className="w-20 shrink-0 border-r border-app-border">
              {CALENDAR_HOURS.map((h) => (
                <div
                  key={h}
                  className="pr-3 text-right text-[11px] tabular-nums text-app-text-muted -mt-2 first:mt-1"
                  style={{ height: CALENDAR_HOUR_HEIGHT }}
                >
                  {formatHour(h)}
                </div>
              ))}
            </div>

            <div className="relative flex-1">
              {CALENDAR_HOURS.map((h) => (
                <div
                  key={h}
                  className="border-b border-app-border"
                  style={{ height: CALENDAR_HOUR_HEIGHT }}
                />
              ))}

              {cal.selectedIso === cal.todayIso && cal.showNowLine && (
                <div
                  className="absolute inset-x-0 z-10 flex items-center pointer-events-none"
                  style={{ top: cal.nowTop }}
                >
                  <span className="h-2.5 w-2.5 rounded-full bg-app-accent -ml-1.5" />
                  <div className="flex-1 h-[1.5px] bg-app-accent" />
                </div>
              )}

              {cal.visibleEvents.map((ev) => {
                const pos = eventPosition(ev);
                if (!pos) return null;
                return (
                  <div
                    key={ev.id}
                    className="absolute left-3 right-3 rounded-lg bg-app-brand/40 border-l-[3px] border-app-accent px-3 py-1.5 overflow-hidden"
                    style={{ top: pos.top, height: pos.height }}
                  >
                    <div className="text-xs font-medium text-app-text truncate">{ev.summary}</div>
                    <div className="text-[11px] text-app-text-soft tabular-nums">
                      {formatCalendarTimeShort(ev.start)} – {formatCalendarTimeShort(ev.end)}
                    </div>
                  </div>
                );
              })}

              {!cal.loading && cal.connected && cal.visibleEvents.length === 0 && (
                <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                  <div className="rounded-xl bg-app-base/90 border border-app-border px-4 py-2 text-xs text-app-text-muted">
                    No events scheduled for this day.
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-2xl border border-app-border bg-app-deep/70 overflow-x-auto">
          <div className="min-w-[720px]">
            <div className="grid grid-cols-[64px_repeat(7,1fr)] border-b border-app-border">
              <div />
              {cal.weekDays.map((d, idx) => {
                const iso = toIsoDate(d);
                const isToday = iso === cal.todayIso;
                return (
                  <button
                    key={iso}
                    type="button"
                    onClick={() => {
                      cal.setSelectedDate(d);
                      cal.setViewMode("day");
                    }}
                    className="py-3 text-center border-l border-app-border hover:bg-app-surface/60 transition"
                  >
                    <div className="text-[11px] text-app-text-muted">{WEEKDAYS[idx]}</div>
                    <div
                      className={`mt-1 mx-auto h-7 w-7 rounded-full inline-flex items-center justify-center text-xs font-semibold tabular-nums ${
                        isToday ? "bg-app-accent text-app-accent-ink" : "text-app-text"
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
                {CALENDAR_HOURS.slice(0, 12).map((h) => (
                  <div
                    key={h}
                    className="pr-2.5 text-right text-[11px] tabular-nums text-app-text-muted pt-1"
                    style={{ height: 44 }}
                  >
                    {formatHour(h + 2)}
                  </div>
                ))}
              </div>
              {cal.weekDays.map((d) => {
                const iso = toIsoDate(d);
                const dayEvents = cal.eventsByDate[iso] ?? [];
                return (
                  <div
                    key={iso}
                    className="border-l border-app-border p-1.5 space-y-1.5 min-h-[240px]"
                  >
                    {dayEvents.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-md bg-app-brand/35 border-l-2 border-app-accent px-2 py-1 text-[11px] text-app-text"
                      >
                        <div className="font-medium truncate">{ev.summary}</div>
                        <div className="text-app-text-soft tabular-nums text-[10px]">
                          {formatCalendarTimeShort(ev.start)}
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
