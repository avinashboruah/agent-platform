import { Calendar as CalendarIcon, ChevronLeft, ChevronRight, Plus, RefreshCw } from "lucide-react";
import { useCalendarController } from "../../shared/hooks/useCalendarController";
import {
  CALENDAR_HOUR_HEIGHT,
  CALENDAR_HOURS,
  eventPosition,
  formatCalendarTimeShort,
  formatHour,
} from "../../shared/utils/formatting";

interface MobileCalendarViewProps {
  timezone: string;
  onOpenTools: () => void;
}

export function MobileCalendarView({ timezone, onOpenTools }: MobileCalendarViewProps) {
  const cal = useCalendarController(timezone, "day");

  return (
    <div className="px-4 py-5 space-y-4">
      {cal.connected && (
        <p className="text-xs text-app-text-soft">
          Some shared or protected events may require additional Google approval and be omitted
          here.
        </p>
      )}

      <div className="space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-app-text truncate">{cal.headingLabel}</h2>
          <div className="flex items-center gap-1.5 shrink-0">
            {cal.connected && cal.writeEnabled && (
              <button
                type="button"
                onClick={() => cal.setShowCreate((s) => !s)}
                aria-label="New event"
                className="h-9 px-2.5 rounded-lg bg-app-accent text-xs font-semibold text-app-accent-ink inline-flex items-center gap-1"
              >
                <Plus className="h-3.5 w-3.5" />
                Event
              </button>
            )}
            <button
              type="button"
              onClick={cal.refresh}
              aria-label="Refresh calendar"
              className="h-9 w-9 rounded-lg border border-app-border bg-app-surface text-app-text-soft inline-flex items-center justify-center"
            >
              <RefreshCw className={`h-4 w-4 ${cal.loading ? "animate-spin" : ""}`} />
            </button>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => cal.shiftDate(-1)}
            aria-label="Previous day"
            className="h-10 w-10 rounded-lg border border-app-border bg-app-surface text-app-text-soft inline-flex items-center justify-center"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={cal.goToday}
            className="flex-1 h-10 rounded-lg border border-app-border bg-app-surface text-xs font-medium text-app-text"
          >
            Today
          </button>
          <button
            type="button"
            onClick={() => cal.shiftDate(1)}
            aria-label="Next day"
            className="h-10 w-10 rounded-lg border border-app-border bg-app-surface text-app-text-soft inline-flex items-center justify-center"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      {cal.showCreate && (
        <form
          onSubmit={(e) => void cal.handleCreateEvent(e)}
          className="rounded-xl border border-app-brand bg-app-surface p-3.5 space-y-2.5"
        >
          <input
            type="text"
            value={cal.evSummary}
            onChange={(e) => cal.setEvSummary(e.target.value)}
            placeholder="Event title"
            className="w-full h-10 rounded-lg border border-app-border bg-app-deep px-3 text-sm text-app-text placeholder:text-app-text-muted"
          />
          <div className="flex items-center gap-2">
            <input
              type="time"
              value={cal.evStartTime}
              onChange={(e) => cal.setEvStartTime(e.target.value)}
              className="flex-1 h-10 rounded-lg border border-app-border bg-app-deep px-2.5 text-xs text-app-text"
            />
            <span className="text-xs text-app-text-muted">to</span>
            <input
              type="time"
              value={cal.evEndTime}
              onChange={(e) => cal.setEvEndTime(e.target.value)}
              className="flex-1 h-10 rounded-lg border border-app-border bg-app-deep px-2.5 text-xs text-app-text"
            />
          </div>
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={cal.creating || !cal.evSummary.trim()}
              className="flex-1 h-10 rounded-lg bg-app-accent disabled:opacity-50 text-xs font-semibold text-app-accent-ink"
            >
              {cal.creating ? "Saving..." : "Confirm & save"}
            </button>
            <button
              type="button"
              onClick={() => cal.setShowCreate(false)}
              className="h-10 px-4 rounded-lg border border-app-border text-xs text-app-text-soft"
            >
              Cancel
            </button>
          </div>
          {cal.evError && <div className="text-xs text-red-200">{cal.evError}</div>}
        </form>
      )}

      {!cal.loading && !cal.connected && (
        <div className="rounded-xl border border-app-border bg-app-surface p-3.5 space-y-2.5 text-xs">
          <div className="flex items-start gap-2.5 text-app-text-soft">
            <CalendarIcon className="h-4 w-4 text-app-accent shrink-0 mt-0.5" />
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
            className="w-full h-10 rounded-lg bg-app-brand/35 border border-app-brand text-xs font-medium text-app-text"
          >
            Open Tools
          </button>
        </div>
      )}

      <div className="rounded-2xl border border-app-border bg-app-deep/70 overflow-hidden">
        {cal.allDayEvents.length > 0 && (
          <div className="border-b border-app-border px-3 py-2 space-y-1.5 bg-app-surface/50">
            <span className="text-[11px] text-app-text-muted">All day</span>
            <div className="flex flex-wrap gap-1.5">
              {cal.allDayEvents.map((ev) => (
                <span
                  key={ev.id}
                  className="rounded-md bg-app-brand/35 border border-app-brand px-2 py-1 text-xs text-app-text"
                >
                  {ev.summary}
                </span>
              ))}
            </div>
          </div>
        )}

        <div className="relative flex" style={{ height: CALENDAR_HOURS.length * CALENDAR_HOUR_HEIGHT }}>
          <div className="w-12 shrink-0 border-r border-app-border">
            {CALENDAR_HOURS.map((h) => (
              <div
                key={h}
                className="pr-1.5 text-right text-[10px] tabular-nums text-app-text-muted -mt-2 first:mt-1"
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
                  className="absolute left-2 right-2 rounded-lg bg-app-brand/40 border-l-[3px] border-app-accent px-2.5 py-1.5 overflow-hidden"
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
              <div className="absolute inset-0 flex items-center justify-center pointer-events-none px-4">
                <div className="rounded-xl bg-app-base/90 border border-app-border px-4 py-2 text-xs text-app-text-muted text-center">
                  No events scheduled for this day.
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
