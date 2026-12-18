import { useCallback, useEffect, useMemo, useState } from "react";
import { api, getLocalISODate } from "../api";
import { IconAlertTriangle, IconArrowUpDown, IconCalendar, IconClock, IconPrinter, IconRefresh } from "./Icons";
import { CardSkeleton } from "./Skeleton";

const DAY_META = [
  { weekday: 0, short: "Mon", label: "Monday" },
  { weekday: 1, short: "Tue", label: "Tuesday" },
  { weekday: 2, short: "Wed", label: "Wednesday" },
  { weekday: 3, short: "Thu", label: "Thursday" },
  { weekday: 4, short: "Fri", label: "Friday" },
  { weekday: 5, short: "Sat", label: "Saturday" },
];

const DEFAULT_COLUMNS = [
  { kind: "period", period: 1, label: "P1", display_time: "09:00 - 09:50", start_min: 540, end_min: 590 },
  { kind: "period", period: 2, label: "P2", display_time: "09:50 - 10:40", start_min: 590, end_min: 640 },
  { kind: "break", id: "break1", label: "Short Break", display_time: "10:40 - 10:45", start_min: 640, end_min: 645 },
  { kind: "period", period: 3, label: "P3", display_time: "10:45 - 11:35", start_min: 645, end_min: 695 },
  { kind: "period", period: 4, label: "P4", display_time: "11:35 - 12:25", start_min: 695, end_min: 745 },
  { kind: "break", id: "lunch", label: "Lunch Break", display_time: "12:25 - 01:15", start_min: 745, end_min: 795 },
  { kind: "period", period: 5, label: "P5", display_time: "01:15 - 02:05", start_min: 795, end_min: 845 },
  { kind: "period", period: 6, label: "P6", display_time: "02:05 - 02:55", start_min: 845, end_min: 895 },
  { kind: "break", id: "break2", label: "Short Break", display_time: "02:55 - 03:00", start_min: 895, end_min: 900 },
  { kind: "period", period: 7, label: "P7", display_time: "03:00 - 03:50", start_min: 900, end_min: 950 },
  { kind: "period", period: 8, label: "P8", display_time: "03:50 - 04:40", start_min: 950, end_min: 1000 },
];

const BATCHES = [
  { id: "all", label: "All Batches" },
  { id: "B1", label: "B1" },
  { id: "B2", label: "B2" },
  { id: "B3", label: "B3" },
];

function getIstClock() {
  try {
    const now = new Date();
    const fmt = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Kolkata",
      weekday: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
    const parts = Object.fromEntries(fmt.formatToParts(now).map((p) => [p.type, p.value]));
    const dayMap = { Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5, Sun: 6 };
    const weekday = dayMap[parts.weekday] ?? ((now.getDay() + 6) % 7);
    const hour = Number(parts.hour ?? 0) % 24;
    const minute = Number(parts.minute ?? 0);
    return { weekday, minutes: hour * 60 + minute };
  } catch {
    const now = new Date();
    return { weekday: (now.getDay() + 6) % 7, minutes: now.getHours() * 60 + now.getMinutes() };
  }
}

function parseMinutes(hhmm) {
  if (!hhmm || typeof hhmm !== "string") return null;
  const m = hhmm.match(/^(\d{1,2}):(\d{2})$/);
  if (!m) return null;
  return Number(m[1]) * 60 + Number(m[2]);
}

function formatDisplayCode(code) {
  const clean = String(code ?? "").trim();
  return clean || "—";
}

function formatStaffDisplay(staff) {
  const clean = String(staff ?? "").trim();
  return clean || "—";
}

function categoryBadgeClass(category) {
  const c = String(category || "").toLowerCase();
  if (c === "lab") return "pill-lilac";
  if (c === "activity") return "pill-amber";
  return "pill-green";
}

export default function TimetableView({
  todayData = null,
  selectedCourseCode = "",
  onAttendSlot = null,
  onSwapSlot = null,
  allowStaffActions = false,
}) {
  const [viewMode, setViewMode] = useState("weekly"); // weekly | today
  const [batch, setBatch] = useState("all");
  const [weekly, setWeekly] = useState(null);
  const [todayLocal, setTodayLocal] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [istNow, setIstNow] = useState(getIstClock);
  const [mobileDay, setMobileDay] = useState(() => Math.min(5, Math.max(0, getIstClock().weekday)));

  useEffect(() => {
    const id = setInterval(() => setIstNow(getIstClock()), 60000);
    return () => clearInterval(id);
  }, []);

  const loadTimetable = useCallback(async (signal) => {
    setLoading(true);
    setError("");
    try {
      const qs = batch !== "all" ? `?batch=${encodeURIComponent(batch)}` : "";
      const todayIso = getLocalISODate();
      const [w, td] = await Promise.all([
        api(`/timetable/weekly${qs}`, { signal }),
        todayData ? Promise.resolve(todayData) : api(`/me/today?target_date=${todayIso}`, { signal }).catch(() => null),
      ]);
      setWeekly(w);
      if (td) setTodayLocal(td);
    } catch (err) {
      if (err?.name === "AbortError") return;
      setError(err.message || "Could not load institutional timetable.");
    } finally {
      setLoading(false);
    }
  }, [batch, todayData]);

  useEffect(() => {
    const controller = new AbortController();
    loadTimetable(controller.signal);
    return () => controller.abort();
  }, [loadTimetable]);

  const effectiveToday = todayData || todayLocal;

  const columns = useMemo(() => {
    const apiPeriods = Array.isArray(weekly?.periods) ? weekly.periods : [];
    const apiBreaks = Array.isArray(weekly?.breaks) ? weekly.breaks : [];
    return DEFAULT_COLUMNS.map((col) => {
      if (col.kind === "period") {
        const match = apiPeriods.find((p) => Number(p.period ?? p.period_no ?? p.number) === col.period);
        if (!match) return col;
        return {
          ...col,
          display_time: match.display_time || col.display_time,
          start_min: parseMinutes(match.start_time) ?? col.start_min,
          end_min: parseMinutes(match.end_time) ?? col.end_min,
        };
      }
      const bMatch = apiBreaks.find((b) => {
        const lbl = String(b.label || b.name || "").toLowerCase();
        if (col.id === "lunch") return lbl.includes("lunch");
        if (col.id === "break1") return (b.start_time || "").startsWith("10:40");
        if (col.id === "break2") return (b.start_time || "").startsWith("14:55");
        return false;
      });
      if (!bMatch) return col;
      return {
        ...col,
        label: bMatch.label || bMatch.name || col.label,
        display_time: bMatch.display_time || col.display_time,
        start_min: parseMinutes(bMatch.start_time) ?? col.start_min,
        end_min: parseMinutes(bMatch.end_time) ?? col.end_min,
      };
    });
  }, [weekly]);

  const currentPeriodNo = useMemo(() => {
    const apiPeriod = effectiveToday?.current_period_no;
    if (apiPeriod) return Number(apiPeriod);
    if (istNow.weekday > 4) return null;
    const activeCol = columns.find(
      (c) => c.kind === "period" && istNow.minutes >= c.start_min && istNow.minutes < c.end_min
    );
    return activeCol ? activeCol.period : null;
  }, [effectiveToday, istNow, columns]);

  const daysMap = weekly?.days || {};
  const getDaySlots = (wd) => {
    const raw = daysMap[String(wd)] || daysMap[wd] || [];
    return Array.isArray(raw) ? raw : [];
  };

  const todayWeekday = Number.isInteger(effectiveToday?.weekday)
    ? effectiveToday.weekday
    : istNow.weekday;

  const todayTimelineSlots = useMemo(() => {
    const slots = Array.isArray(effectiveToday?.periods) && effectiveToday.periods.length > 0
      ? effectiveToday.periods
      : getDaySlots(todayWeekday);
    if (batch === "all") return slots;
    return slots
      .map((sl) => {
        if (Array.isArray(sl.sub_sessions) && sl.sub_sessions.length > 0) {
          const matching = sl.sub_sessions.filter((sub) => String(sub.batch || "").toUpperCase() === batch);
          if (matching.length === 0) return null;
          if (matching.length === 1) {
            const m = matching[0];
            return {
              ...sl,
              slot_id: m.slot_id || sl.slot_id,
              offering_id: m.offering_id || sl.offering_id,
              course_code: m.course_code || sl.course_code,
              display_code: m.display_code ?? m.course_code ?? sl.display_code,
              short_label: m.short_label || sl.short_label,
              staff_display: m.staff_display || sl.staff_display,
              batch: m.batch,
              is_merged_lab: false,
              sub_sessions: [],
            };
          }
          return { ...sl, sub_sessions: matching };
        }
        if (sl.batch && String(sl.batch).toUpperCase() !== batch) return null;
        return sl;
      })
      .filter(Boolean);
  }, [effectiveToday, daysMap, todayWeekday, batch]);

  const legendRows = Array.isArray(weekly?.subjects_legend) ? weekly.subjects_legend : [];
  const institution = weekly?.institution || "BALLARI INSTITUTE OF TECHNOLOGY & MANAGEMENT";
  const departmentFull =
    weekly?.department_full ||
    todayData?.department_full ||
    "DEPARTMENT OF ARTIFICIAL INTELLIGENCE & MACHINE LEARNING";
  const academicYear = weekly?.academic_year || "2026-2027 (ODD SEMESTER)";
  const section = weekly?.section || "Sem III B";
  const room = weekly?.room || "LH-3 APG-BLOCK 2nd Floor";
  const wef = weekly?.wef_display || todayData?.wef_display || "07.09.2026";

  const renderSlotContent = (slot, compact = false) => {
    const subs = Array.isArray(slot.sub_sessions) && slot.sub_sessions.length > 0 ? slot.sub_sessions : null;
    const isHighlightedCourse =
      selectedCourseCode &&
      (slot.course_code === selectedCourseCode || subs?.some((s) => s.course_code === selectedCourseCode));
    const displayLabel = slot.short_label || slot.course_name || slot.course_code;
    const dispCode = formatDisplayCode(slot.display_code ?? slot.course_code);
    const staff = formatStaffDisplay(slot.staff_display ?? slot.actual_faculty_name);

    if (subs) {
      return (
        <div className="space-y-1 text-left">
          <div className="flex flex-wrap items-center justify-between gap-1">
            <span className="pill pill-lilac !text-[10px] !py-0.5 !px-2">
              Batch Labs • {slot.display_time || "02:05 - 04:40"}
            </span>
          </div>
          <div className="space-y-1 pt-0.5">
            {subs.map((sub, idx) => (
              <div
                key={`${sub.slot_id || idx}-${sub.batch || idx}`}
                className={`rounded-lg px-2 py-1 border text-[11px] leading-tight ${
                  selectedCourseCode && sub.course_code === selectedCourseCode
                    ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                    : "border-[var(--border)] bg-[var(--bg-surface)]"
                }`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="font-semibold text-[var(--ink)]">
                    {sub.short_label || sub.course_code} ({sub.batch})
                  </span>
                  <span className="font-mono text-[10px] text-[var(--muted)]">{formatDisplayCode(sub.display_code ?? sub.course_code)}</span>
                </div>
                {!compact && (
                  <div className="text-[10px] text-[var(--muted)] truncate mt-0.5">
                    {formatStaffDisplay(sub.staff_display)}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      );
    }

    return (
      <div
        className={`space-y-0.5 text-left rounded-lg p-1.5 transition-colors ${
          isHighlightedCourse ? "bg-[var(--accent-soft)] ring-1 ring-[var(--accent)]/40" : ""
        }`}
      >
        <div className="flex items-center justify-between gap-1">
          <span className="font-semibold text-[12px] text-[var(--ink)] leading-snug">
            {displayLabel}
            {slot.batch ? ` (${slot.batch})` : ""}
          </span>
          {slot.is_swapped && (
            <span className="pill pill-amber !text-[9px] !py-0 !px-1.5">Swap</span>
          )}
        </div>
        {dispCode !== "—" && (
          <div className="font-mono text-[10px] text-[var(--muted)] tabular-nums">{dispCode}</div>
        )}
        {!compact && staff !== "—" && (
          <div className="text-[10.5px] text-[var(--muted)] truncate" title={staff}>
            {staff}
          </div>
        )}
      </div>
    );
  };

  const renderTimelineList = (slots, dayWeekday) => {
    if (dayWeekday === 5 || !slots || slots.length === 0) {
      return (
        <div className="editorial-soft p-5 text-center space-y-1 text-xs">
          <div className="font-semibold text-[var(--ink)]">No classes scheduled</div>
          <p className="text-[var(--muted)]">
            {dayWeekday === 5
              ? "Saturday is unscheduled in the Sem III B timetable."
              : "No periods scheduled for the selected batch filter."}
          </p>
        </div>
      );
    }

    const timelineItems = [];
    const sortedSlots = [...slots].sort(
      (a, b) => Number(a.period_start ?? a.period ?? 1) - Number(b.period_start ?? b.period ?? 1)
    );
    const placedBreaks = new Set();

    for (const sl of sortedSlots) {
      const pStart = Number(sl.period_start ?? sl.period ?? 1);
      const pEnd = Number(sl.period_end ?? pStart);
      if (pStart >= 3 && !placedBreaks.has("break1")) {
        placedBreaks.add("break1");
        timelineItems.push({ kind: "break", id: "break1", label: "Short Break", display_time: "10:40 - 10:45" });
      }
      if (pStart >= 5 && !placedBreaks.has("lunch")) {
        placedBreaks.add("lunch");
        timelineItems.push({ kind: "break", id: "lunch", label: "Lunch Break", display_time: "12:25 - 01:15" });
      }
      if (pStart >= 7 && !placedBreaks.has("break2")) {
        placedBreaks.add("break2");
        timelineItems.push({ kind: "break", id: "break2", label: "Short Break", display_time: "02:55 - 03:00" });
      }
      timelineItems.push({ kind: "slot", slot: sl, pStart, pEnd });
      if (pStart <= 6 && pEnd >= 8) {
        placedBreaks.add("break2");
      }
    }

    return (
      <div className="space-y-2.5">
        {timelineItems.map((item, idx) => {
          if (item.kind === "break") {
            return (
              <div
                key={`brk-${item.id}-${idx}`}
                className="px-3.5 py-2 rounded-xl border border-dashed border-[var(--border)] bg-[var(--bg-canvas)]/60 flex items-center justify-between gap-2 text-[11px] text-[var(--muted)]"
              >
                <span className="font-medium">{item.label}</span>
                <span className="font-mono tabular-nums">{item.display_time}</span>
              </div>
            );
          }

          const { slot, pStart, pEnd } = item;
          const isLive =
            dayWeekday === istNow.weekday &&
            currentPeriodNo !== null &&
            currentPeriodNo >= pStart &&
            currentPeriodNo <= pEnd;
          const pLabel = pEnd > pStart ? `P${pStart}–P${pEnd}` : `P${pStart}`;
          const colMeta = columns.find((c) => c.kind === "period" && c.period === pStart);
          const endMeta = columns.find((c) => c.kind === "period" && c.period === pEnd);
          const fallbackTime =
            colMeta && endMeta
              ? `${colMeta.display_time.split(" - ")[0]} - ${endMeta.display_time.split(" - ")[1]}`
              : colMeta?.display_time || "";
          const timeStr = slot.display_time || fallbackTime;
          const subs = Array.isArray(slot.sub_sessions) && slot.sub_sessions.length > 0 ? slot.sub_sessions : null;

          return (
            <div
              key={`${slot.slot_id || idx}-${pStart}-${pEnd}`}
              className={`editorial-soft p-3.5 space-y-2 text-xs transition-colors ${
                isLive ? "border-[var(--accent)] ring-1 ring-[var(--accent-soft)] bg-[var(--accent-soft)]/35" : ""
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="pill pill-lilac font-mono tabular-nums">
                    {pLabel}
                    {slot.is_lab ? " Lab" : ""}
                  </span>
                  <span className="inline-flex items-center gap-1 font-mono text-[11px] text-[var(--muted)] tabular-nums">
                    <IconClock className="w-3 h-3" />
                    <span>{timeStr}</span>
                  </span>
                  {isLive && (
                    <span className="pill pill-green !text-[10px] font-semibold">
                      <span className="live-dot" aria-hidden="true" />
                      <span>Now</span>
                    </span>
                  )}
                  {slot.is_swapped && (
                    <span className="pill pill-amber tabular-nums">
                      Swapped from P{slot.original_slot?.period_start}
                    </span>
                  )}
                </div>

                {allowStaffActions && (
                  <div className="flex flex-wrap gap-1.5">
                    {onAttendSlot && (
                      <button
                        type="button"
                        onClick={() => onAttendSlot(slot)}
                        className="btn-ink !min-h-[34px] !py-1 !px-3 !text-xs"
                      >
                        Attend
                      </button>
                    )}
                    {onSwapSlot && (
                      <button
                        type="button"
                        onClick={() => onSwapSlot(slot)}
                        className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs"
                      >
                        <IconArrowUpDown className="w-3.5 h-3.5" />
                        <span>Swap Period</span>
                      </button>
                    )}
                  </div>
                )}
              </div>

              {subs ? (
                <div className="grid sm:grid-cols-3 gap-2 pt-0.5">
                  {subs.map((sub, sIdx) => (
                    <div
                      key={`${sub.slot_id || sIdx}-${sub.batch || sIdx}`}
                      className="rounded-xl border border-[var(--border)] bg-[var(--bg-surface)] p-2.5 space-y-0.5"
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-semibold text-[var(--ink)]">
                          {sub.short_label || sub.course_code} ({sub.batch})
                        </span>
                        <span className="font-mono text-[10px] text-[var(--muted)]">
                          {formatDisplayCode(sub.display_code ?? sub.course_code)}
                        </span>
                      </div>
                      <div className="text-[11px] text-[var(--muted)]">
                        {formatStaffDisplay(sub.staff_display)}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div>
                  <div className="font-semibold text-sm text-[var(--ink)]">
                    {formatDisplayCode(slot.display_code ?? slot.course_code) !== "—"
                      ? `${formatDisplayCode(slot.display_code ?? slot.course_code)} — `
                      : ""}
                    {slot.course_name || slot.short_label}
                    {slot.batch ? ` (${slot.batch})` : ""}
                  </div>
                  <div className="text-[11.5px] text-[var(--muted)] mt-0.5">
                    Room {slot.room || room}
                    {formatStaffDisplay(slot.staff_display ?? slot.actual_faculty_name) !== "—"
                      ? ` • ${formatStaffDisplay(slot.staff_display ?? slot.actual_faculty_name)}`
                      : ""}
                    {slot.swap_reason ? ` • ${slot.swap_reason}` : ""}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    );
  };

  return (
    <section
      aria-label="BITM AI & ML Sem III B Timetable"
      data-testid="timetable-view"
      className="editorial-card p-4 sm:p-5 space-y-4 min-w-0"
    >
      {/* Institutional Banner */}
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 pb-3.5 border-b border-[var(--border)]">
        <div className="space-y-1 min-w-0">
          <div className="text-[11px] font-mono font-semibold uppercase tracking-wider text-[var(--accent)]">
            {institution}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[18px] sm:text-[20px] font-semibold tracking-tight text-[var(--ink)] inline-flex items-center gap-2">
              <IconCalendar className="w-4 h-4 text-[var(--accent)] shrink-0" />
              <span>{departmentFull} — {section.startsWith("Sem") ? section : `Sem ${section}`}</span>
            </h2>
            <span className="pill pill-neutral font-mono !text-[10.5px]">{academicYear}</span>
          </div>
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-[var(--muted)] tabular-nums">
            <span>Room: <strong className="font-semibold text-[var(--ink-body)]">{room}</strong></span>
            <span aria-hidden="true">•</span>
            <span>W.E.F. <strong className="font-semibold text-[var(--ink-body)]">{wef}</strong></span>
            <span aria-hidden="true">•</span>
            <span>IST (Asia/Kolkata)</span>
          </div>
        </div>

        {/* View Toggle & Batch Filter */}
        <div className="no-print flex flex-wrap items-center gap-2 shrink-0">
          <div
            role="tablist"
            aria-label="Timetable display mode"
            className="inline-flex items-center gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs font-medium"
          >
            {[
              { id: "weekly", label: "Weekly Matrix" },
              { id: "today", label: "Today's Timeline" },
            ].map((t) => {
              const active = viewMode === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setViewMode(t.id)}
                  className={`px-3 py-1.5 rounded-full whitespace-nowrap transition-all border ${
                    active
                      ? "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border)] shadow-sm font-semibold"
                      : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"
                  }`}
                >
                  {t.label}
                </button>
              );
            })}
          </div>

          <div
            role="group"
            aria-label="Batch filter"
            className="inline-flex items-center gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs font-medium"
          >
            {BATCHES.map((b) => {
              const active = batch === b.id;
              return (
                <button
                  key={b.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setBatch(b.id)}
                  className={`px-2.5 py-1.5 rounded-full whitespace-nowrap transition-all border ${
                    active
                      ? "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border)] shadow-sm font-semibold"
                      : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"
                  }`}
                >
                  {b.label}
                </button>
              );
            })}
          </div>

          <button
            type="button"
            onClick={() => window.print()}
            className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs"
            title="Print official BITM timetable sheet"
          >
            <IconPrinter className="w-3.5 h-3.5" />
            <span>Print Sheet</span>
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs font-medium flex flex-wrap items-center justify-between gap-2"
        >
          <span className="inline-flex items-center gap-2">
            <IconAlertTriangle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </span>
          <button type="button" onClick={() => loadTimetable()} className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs">
            <IconRefresh className="w-3.5 h-3.5" />
            <span>Retry</span>
          </button>
        </div>
      )}

      {loading && !weekly ? (
        <CardSkeleton lines={5} />
      ) : viewMode === "today" ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-[var(--ink)]">
              {DAY_META[todayWeekday]?.label || "Today"} ({effectiveToday?.date || getLocalISODate()})
            </span>
            {currentPeriodNo && todayWeekday <= 4 && (
              <span className="pill pill-green font-mono">
                <span className="live-dot" aria-hidden="true" />
                <span>Live Period: P{currentPeriodNo} (IST)</span>
              </span>
            )}
          </div>
          {renderTimelineList(todayTimelineSlots, todayWeekday)}
        </div>
      ) : (
        <>
          {/* Mobile 375px+ Day Selector & Card Timeline */}
          <div className="md:hidden space-y-3">
            <div className="flex items-center gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] overflow-x-auto no-scrollbar">
              {DAY_META.map((d) => {
                const active = mobileDay === d.weekday;
                const isToday = istNow.weekday === d.weekday;
                return (
                  <button
                    key={d.weekday}
                    type="button"
                    onClick={() => setMobileDay(d.weekday)}
                    className={`flex-1 min-w-[46px] min-h-[38px] px-2 py-1 rounded-full text-xs whitespace-nowrap transition-all border ${
                      active
                        ? "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border)] shadow-sm font-semibold"
                        : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"
                    }`}
                  >
                    <span>{d.short}</span>
                    {isToday && <span className="ml-1 inline-block w-1.5 h-1.5 rounded-full bg-[var(--accent)] align-middle" />}
                  </button>
                );
              })}
            </div>
            {renderTimelineList(getDaySlots(mobileDay), mobileDay)}
          </div>

          {/* Desktop / Tablet Full Mon–Sat Matrix */}
          <div className="hidden md:block overflow-x-auto rounded-xl border border-[var(--border)]">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="bg-[var(--bg-soft)] border-b border-[var(--border)] text-[var(--muted)]">
                  <th className="p-2.5 text-left font-semibold uppercase tracking-wider text-[10.5px] w-16 sticky left-0 z-10 bg-[var(--bg-soft)] border-r border-[var(--border)]">
                    Day
                  </th>
                  {columns.map((col) => {
                    const isLiveCol = col.kind === "period" && currentPeriodNo === col.period && istNow.weekday <= 4;
                    return (
                      <th
                        key={col.kind === "period" ? `p-${col.period}` : col.id}
                        className={`p-2 text-center border-r last:border-r-0 border-[var(--border)] align-top ${
                          col.kind === "break"
                            ? "w-14 bg-[var(--bg-canvas)]/70"
                            : isLiveCol
                            ? "min-w-[104px] bg-[var(--accent-soft)] text-[var(--ink)]"
                            : "min-w-[104px]"
                        }`}
                      >
                        <div className="flex items-center justify-center gap-1 font-semibold text-[11px] text-[var(--ink)]">
                          <span>{col.label}</span>
                          {isLiveCol && (
                            <span className="pill pill-green !text-[9px] !py-0 !px-1.5">
                              <span className="live-dot" aria-hidden="true" />
                              <span>Now</span>
                            </span>
                          )}
                        </div>
                        <div className="font-mono text-[10px] text-[var(--muted)] tabular-nums mt-0.5 whitespace-nowrap">
                          {col.display_time}
                        </div>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {DAY_META.map((day) => {
                  const slots = getDaySlots(day.weekday);
                  const isTodayRow = istNow.weekday === day.weekday;

                  if (day.weekday === 5 || slots.length === 0) {
                    return (
                      <tr key={day.weekday} className="border-b last:border-b-0 border-[var(--border)]">
                        <th
                          scope="row"
                          className={`p-2.5 text-left font-mono font-semibold uppercase sticky left-0 z-10 border-r border-[var(--border)] ${
                            isTodayRow ? "bg-[var(--accent-soft)] text-[var(--accent)]" : "bg-[var(--bg-surface)] text-[var(--ink)]"
                          }`}
                        >
                          {day.short}
                        </th>
                        <td colSpan={columns.length} className="p-3 text-center text-[var(--muted)] bg-[var(--bg-soft)]/50">
                          No classes scheduled
                        </td>
                      </tr>
                    );
                  }

                  const slotAt = {};
                  for (const sl of slots) {
                    const ps = Number(sl.period_start ?? sl.period ?? 1);
                    slotAt[ps] = sl;
                  }

                  const cells = [];
                  let colIdx = 0;
                  while (colIdx < columns.length) {
                    const col = columns[colIdx];
                    if (col.kind === "break") {
                      if (col.id === "break1" || col.id === "lunch") {
                        if (day.weekday === 0) {
                          cells.push(
                            <td
                              key={`brk-${col.id}`}
                              rowSpan={5}
                              className="p-1.5 text-center align-middle border-r border-[var(--border)] bg-[var(--bg-soft)]/70 text-[10px] font-semibold uppercase tracking-widest text-[var(--muted)]"
                            >
                              <div className="[writing-mode:vertical-rl] rotate-180 mx-auto whitespace-nowrap py-2">
                                {col.label}
                              </div>
                            </td>
                          );
                        }
                        colIdx += 1;
                        continue;
                      }
                      cells.push(
                        <td
                          key={`brk2-${day.weekday}`}
                          className="p-1 text-center align-middle border-r border-[var(--border)] bg-[var(--bg-soft)]/70 text-[9.5px] text-[var(--muted)]"
                        >
                          Break
                        </td>
                      );
                      colIdx += 1;
                      continue;
                    }

                    const sl = slotAt[col.period];
                    if (!sl) {
                      cells.push(
                        <td
                          key={`empty-${day.weekday}-${col.period}`}
                          className="p-2 text-center text-[var(--muted)] border-r last:border-r-0 border-[var(--border)]"
                        >
                          —
                        </td>
                      );
                      colIdx += 1;
                      continue;
                    }

                    const pStart = Number(sl.period_start ?? sl.period ?? col.period);
                    const pEnd = Number(sl.period_end ?? pStart);
                    let spanCols = 1;
                    let lookIdx = colIdx + 1;
                    while (lookIdx < columns.length) {
                      const nextCol = columns[lookIdx];
                      if (nextCol.kind === "period") {
                        if (nextCol.period <= pEnd) {
                          spanCols += 1;
                          lookIdx += 1;
                        } else {
                          break;
                        }
                      } else {
                        // Span internal Break 2 when a multi-period block crosses P6 -> P7 (e.g. Mon-Wed labs P6-P8)
                        const afterCol = columns[lookIdx + 1];
                        if (afterCol && afterCol.kind === "period" && afterCol.period <= pEnd) {
                          spanCols += 1;
                          lookIdx += 1;
                        } else {
                          break;
                        }
                      }
                    }

                    const isLiveCell =
                      isTodayRow &&
                      currentPeriodNo !== null &&
                      currentPeriodNo >= pStart &&
                      currentPeriodNo <= pEnd;

                    cells.push(
                      <td
                        key={`cell-${day.weekday}-${pStart}`}
                        colSpan={spanCols}
                        className={`p-1.5 align-top border-r last:border-r-0 border-[var(--border)] ${
                          isLiveCell ? "bg-[var(--accent-soft)]/50" : "bg-[var(--bg-surface)]"
                        }`}
                      >
                        {renderSlotContent(sl, spanCols === 1)}
                      </td>
                    );
                    colIdx += spanCols;
                  }

                  return (
                    <tr key={day.weekday} className="border-b last:border-b-0 border-[var(--border)]">
                      <th
                        scope="row"
                        className={`p-2.5 text-left font-mono font-semibold uppercase sticky left-0 z-10 border-r border-[var(--border)] align-top ${
                          isTodayRow ? "bg-[var(--accent-soft)] text-[var(--accent)]" : "bg-[var(--bg-surface)] text-[var(--ink)]"
                        }`}
                      >
                        <div>{day.short}</div>
                        {isTodayRow && (
                          <div className="text-[9px] font-sans uppercase tracking-wider mt-0.5">Today</div>
                        )}
                      </th>
                      {cells}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Subject & Staff Legend */}
      {legendRows.length > 0 && (
        <div className="pt-2 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[14px] font-semibold tracking-tight text-[var(--ink)]">
              Subject &amp; Staff Directory (Sem III B)
            </h3>
            <span className="text-[11px] text-[var(--muted)] font-mono tabular-nums">
              {legendRows.length} entries
            </span>
          </div>

          <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Subject</th>
                  <th>Label</th>
                  <th>Staff</th>
                  <th>Type</th>
                </tr>
              </thead>
              <tbody>
                {legendRows.map((item) => (
                  <tr key={item.course_code || item.short_label || item.course_name}>
                    <td className="font-mono text-xs font-semibold tabular-nums whitespace-nowrap">
                      {formatDisplayCode(item.display_code)}
                    </td>
                    <td className="font-medium text-[var(--ink)]">{item.course_name}</td>
                    <td className="font-mono text-xs text-[var(--muted)] whitespace-nowrap">
                      {item.short_label || "—"}
                    </td>
                    <td className="text-xs text-[var(--ink-body)]">
                      {formatStaffDisplay(item.staff_display)}
                    </td>
                    <td>
                      <span className={`pill ${categoryBadgeClass(item.category)}`}>
                        {item.category || "Theory"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Official College Print Signatory Strip (Print Only) */}
      <div className="hidden print:grid grid-cols-4 gap-6 pt-8 mt-6 border-t border-gray-300 text-center text-[11px] font-semibold uppercase tracking-wide text-gray-800">
        <div className="pt-6 border-t border-gray-400">Time Table Incharge</div>
        <div className="pt-6 border-t border-gray-400">HOD (AI &amp; ML)</div>
        <div className="pt-6 border-t border-gray-400">Principal</div>
        <div className="pt-6 border-t border-gray-400">Director</div>
      </div>
    </section>
  );
}
