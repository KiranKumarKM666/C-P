import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, getLocalISODate } from "../api";
import {
  IconAlertTriangle,
  IconArrowUpDown,
  IconCalendar,
  IconChartBar,
  IconCheckCircle,
  IconChevronRight,
  IconSearch,
  IconUsers,
} from "../components/Icons";
import { TableSkeleton } from "../components/Skeleton";
import TimetableView from "../components/TimetableView";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";

export default function Dashboard() {
  const navigate = useNavigate();
  const { courses, offerings, selectedCourseId, selectedCourse, selectCourse } = useCourse();
  const [dash, setDash] = useState(null);
  const [allCoursesDash, setAllCoursesDash] = useState([]);
  const [hodDash, setHodDash] = useState(null);
  const [today, setToday] = useState({ date: "", periods: [] });
  const [todayRecords, setTodayRecords] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [riskFilter, setRiskFilter] = useState("all");
  const [sortBy, setSortBy] = useState("risk");
  const [sortDir, setSortDir] = useState("desc");
  const [swapTarget, setSwapTarget] = useState(null);
  const [swapPeriod, setSwapPeriod] = useState(2);
  const [swapReason, setSwapReason] = useState("");
  const [swapping, setSwapping] = useState(false);
  const [toast, setToast] = useState({ msg: "", type: "success" });
  const loadSeqRef = useRef(0);

  const loadAll = async () => {
    const reqId = ++loadSeqRef.current;
    setLoading(true);
    try {
      const todayIso = getLocalISODate();
      const [d, allC, hd, t, recs] = await Promise.all([
        selectedCourseId ? api(`/dashboard?course_id=${selectedCourseId}`) : Promise.resolve(null),
        api("/dashboard").catch(() => []),
        api("/hod/dashboard").catch(() => null),
        api(`/me/today?target_date=${todayIso}`).catch(() => ({ date: todayIso, periods: [] })),
        selectedCourseId ? api(`/attendance/records?course_id=${selectedCourseId}&date=${todayIso}`).catch(() => []) : Promise.resolve([]),
      ]);
      if (reqId !== loadSeqRef.current) return;
      setDash(d);
      setAllCoursesDash(Array.isArray(allC) ? allC : []);
      setHodDash(hd);
      setToday(t || { date: todayIso, periods: [] });
      setTodayRecords(Array.isArray(recs) ? recs : []);
    } catch (e) {
      if (reqId !== loadSeqRef.current) return;
      setToast({ msg: e.message, type: "error" });
    } finally {
      if (reqId === loadSeqRef.current) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    loadAll();
  }, [selectedCourseId]);

  const submitSwap = async (e) => {
    e.preventDefault();
    if (!swapTarget || swapping) return;
    if (!swapReason.trim()) {
      setToast({ msg: "Enter a reason for the period swap.", type: "error" });
      return;
    }
    setSwapping(true);
    try {
      await api("/schedule-overrides", {
        method: "POST",
        body: {
          slot_id: swapTarget.slot_id,
          date: swapTarget.date || getLocalISODate(),
          actual_period: Number(swapPeriod),
          actual_offering_id: swapTarget.offering_id,
          actual_faculty_id: swapTarget.actual_faculty_id,
          reason: swapReason.trim(),
        },
      });
      setToast({ msg: `Moved ${swapTarget.course_code} to Period ${swapPeriod}. Original slot preserved.`, type: "success" });
      setSwapTarget(null);
      setSwapReason("");
      loadAll();
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    } finally {
      setSwapping(false);
    }
  };

  const k = dash?.kpis || { total_students: 0, safe: 0, advisory: 0, critical: 0, avg_attendance: 0, avg_cie: 0 };
  const riskRank = (s) => {
    const lvl = s.risk_level || s.status || "";
    if (lvl === "Red" || lvl === "Critical") return 3;
    if (lvl === "Orange" || lvl === "Yellow" || lvl === "Advisory") return 2;
    return 1;
  };
  const rows = (dash?.students || [])
    .filter((s) => `${s.usn} ${s.name}`.toLowerCase().includes(search.toLowerCase()))
    .filter((s) => {
      if (riskFilter === "all") return true;
      const r = riskRank(s);
      if (riskFilter === "red") return r === 3;
      if (riskFilter === "watch") return r === 2;
      if (riskFilter === "green") return r === 1;
      return true;
    })
    .slice()
    .sort((a, b) => {
      const dir = sortDir === "asc" ? 1 : -1;
      if (sortBy === "risk") {
        const diff = (riskRank(a) - riskRank(b)) * dir;
        if (diff !== 0) return diff;
        return (a.attendance_pct ?? 100) - (b.attendance_pct ?? 100);
      }
      if (sortBy === "attendance") return ((a.attendance_pct ?? -1) - (b.attendance_pct ?? -1)) * dir;
      if (sortBy === "cie") return ((a.cie_pct ?? -1) - (b.cie_pct ?? -1)) * dir;
      return String(a.usn || "").localeCompare(String(b.usn || "")) * dir;
    });

  const toggleSort = (col) => {
    if (sortBy === col) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setSortBy(col);
      setSortDir(col === "usn" ? "asc" : "desc");
    }
  };

  const kpiTiles = [
    {
      label: "Enrolled Students",
      val: loading && !dash ? "…" : k.total_students,
      sub: `${k.safe} safe (≥85%)`,
      badge: "pill-green",
      Icon: IconUsers,
      to: "/students",
    },
    {
      label: "Avg Attendance",
      val: loading && !dash ? "…" : `${k.avg_attendance}%`,
      sub: `${k.advisory + k.critical} below target`,
      badge: "pill-amber",
      Icon: IconCheckCircle,
      to: "/attendance",
    },
    {
      label: "Avg CIE Score",
      val: loading && !dash ? "…" : `${k.avg_cie}%`,
      sub: "Term Aggregate",
      badge: "pill-neutral",
      Icon: IconChartBar,
      to: "/academics",
    },
    {
      label: "Pending Approvals",
      val: loading && !hodDash ? "…" : (hodDash?.pending_correction_requests || 0) + (hodDash?.pending_advisories || 0),
      sub: `${hodDash?.open_interventions || 0} interventions`,
      badge: "pill-lilac",
      Icon: IconAlertTriangle,
      to: "/deficits",
    },
  ];

  return (
    <div className="space-y-6 animate-reveal min-w-0">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      {/* Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <div className="text-[11px] font-mono font-semibold uppercase tracking-wider text-[var(--accent)] mb-1">
            BITM · Dept. of AI &amp; ML · Sem III B (AY 2026–27 Odd)
          </div>
          <h1 className="text-2xl sm:text-[28px] font-semibold tracking-tight text-[var(--ink)] leading-tight">
            {selectedCourse ? `${selectedCourse.course_code} — ${selectedCourse.course_name}` : "Course Overview"}
          </h1>
          <p className="text-xs sm:text-[13px] text-[var(--muted)] mt-1 tabular-nums">
            {selectedCourse?.faculty_label ? `${selectedCourse.faculty_label} • ` : ""}
            {k.total_students} enrolled • Avg attendance {k.avg_attendance}% • Avg CIE {k.avg_cie}%
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link to="/attendance" className="btn-primary">
            <IconCheckCircle className="w-4 h-4" />
            <span>Mark Attendance</span>
          </Link>
          <Link to="/academics" className="btn-outline">
            <IconChartBar className="w-4 h-4" />
            <span>Marks &amp; Advisories</span>
          </Link>
        </div>
      </div>

      {/* 4 Apple KPI Tiles */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {kpiTiles.map(({ label, val, sub, badge, Icon, to }) => (
          <Link
            key={label}
            to={to}
            className="editorial-card editorial-card-interactive p-4 flex flex-col justify-between gap-2.5 min-w-0 h-full no-underline"
          >
            <div className="inline-flex items-center gap-1.5 text-xs text-[var(--muted)] font-medium min-w-0">
              <Icon className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate">{label}</span>
            </div>
            <div className="space-y-1.5">
              <div className="text-2xl sm:text-[28px] font-semibold tracking-tight tabular-nums text-[var(--ink)] leading-none">
                {val}
              </div>
              <div>
                <span className={`pill ${badge} !text-[10px] tabular-nums max-w-full truncate !inline-block`}>
                  {sub}
                </span>
              </div>
            </div>
          </Link>
        ))}
      </div>

      {/* Authoritative Weekly & Today BITM AI & ML Sem III B Timetable */}
      <TimetableView
        todayData={today}
        selectedCourseCode={selectedCourse?.course_code || ""}
        allowStaffActions
        onAttendSlot={(slot) => {
          const matchedOff = offerings.find((o) => o.offering_id === slot.offering_id);
          const cid =
            slot.course_id ??
            matchedOff?.course_id ??
            courses.find((c) => c.course_code === slot.course_code)?.course_id;
          if (cid) selectCourse(cid);
          navigate("/attendance");
        }}
        onSwapSlot={(slot) => {
          setSwapTarget(slot);
          setSwapPeriod((slot.period || slot.period_start) === 1 ? 2 : 1);
          setSwapReason("");
        }}
      />

      {/* Course Breakdown Across All Assigned Courses */}
      {allCoursesDash.length > 0 && (
        <section className="space-y-3 min-w-0">
          <h2 className="text-[18px] font-semibold tracking-tight text-[var(--ink)]">
            Course Breakdown &amp; Performance
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5 text-xs">
            {allCoursesDash.map((c) => {
              const isActive = c.course_id === selectedCourseId;
              return (
                <div
                  key={c.course_id}
                  className={`editorial-card p-4 h-full flex flex-col justify-between gap-3 min-w-0 ${
                    isActive ? "border-[var(--accent)] ring-2 ring-[var(--accent-soft)]" : ""
                  }`}
                >
                  <div className="space-y-3 min-w-0">
                    <div className="flex justify-between items-start gap-2">
                      <div className="min-w-0">
                        <div className="font-mono text-[11px] text-[var(--muted)] tabular-nums">
                          {c.course_code} • Sem {c.semester}
                        </div>
                        <div className="font-semibold text-[15px] tracking-tight text-[var(--ink)] truncate mt-0.5">
                          {c.course_name}
                        </div>
                      </div>
                      <span className="pill pill-neutral tabular-nums shrink-0">{c.total_students} stds</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5 tabular-nums">
                      <span className="pill pill-green">{c.safe} Safe</span>
                      <span className="pill pill-amber">{c.advisory} Adv</span>
                      <span className="pill pill-red">{c.critical} Crit</span>
                      <span className="pill pill-lilac">{c.low_cie} Low CIE</span>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2 pt-0.5">
                    <button
                      type="button"
                      onClick={() => selectCourse(c.course_id)}
                      className={`${
                        isActive ? "btn-primary" : "btn-outline"
                      } !min-h-[32px] !py-1 !px-3 !text-xs`}
                    >
                      {isActive ? "Active" : "Focus"}
                    </button>
                    <Link
                      to="/attendance"
                      onClick={() => selectCourse(c.course_id)}
                      className="btn-ink !min-h-[32px] !py-1 !px-3 !text-xs"
                    >
                      Attend
                    </Link>
                    <Link
                      to="/academics"
                      onClick={() => selectCourse(c.course_id)}
                      className="btn-outline !min-h-[32px] !py-1 !px-3 !text-xs"
                    >
                      Marks
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Two-Column Core Flow: Today's Schedule (2/3) + Risk Heatmap (1/3) */}
      <div className="grid lg:grid-cols-3 gap-5">
        <section className="lg:col-span-2 editorial-card p-5 space-y-4 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[18px] font-semibold tracking-tight text-[var(--ink)] inline-flex items-center gap-2">
              <IconCalendar className="w-4 h-4 text-[var(--accent)]" />
              <span className="tabular-nums">Today&apos;s 8-Period Timetable ({today.date || "Today"})</span>
            </h2>
            <Link
              to="/attendance"
              className="inline-flex items-center gap-1 text-xs font-semibold text-[var(--accent)] hover:underline"
            >
              <span>Open Attendance</span>
              <IconChevronRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          {today.periods.length === 0 ? (
            <div className="editorial-soft p-4 text-xs text-[var(--muted)]">
              No scheduled classes today. You can open an ad-hoc session directly inside Attendance.
            </div>
          ) : (
            <div className="space-y-2.5">
              {today.periods.map((p) => {
                const matchedOffering = offerings.find((o) => o.offering_id === p.offering_id);
                const periodCourseId =
                  matchedOffering?.course_id ??
                  courses.find((c) => c.course_code === p.course_code)?.course_id ??
                  null;
                const isActiveCourseSlot =
                  (periodCourseId != null && periodCourseId === selectedCourseId) ||
                  Boolean(selectedCourse?.course_code && p.course_code === selectedCourse.course_code);
                const periodMarked = isActiveCourseSlot && todayRecords.some((r) => Number(r.period) === Number(p.period));
                const periodLocked = isActiveCourseSlot && todayRecords.some((r) => Number(r.period) === Number(p.period) && r.is_locked);
                return (
                <div
                  key={`${p.slot_id}-${p.period}`}
                  className="editorial-soft p-3.5 flex flex-wrap items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="pill pill-lilac font-mono tabular-nums">
                        P{p.period}{p.is_lab ? `–${p.period_end} Lab` : ""}
                      </span>
                      {isActiveCourseSlot && (
                        <span className={`pill ${periodLocked ? "pill-neutral" : periodMarked ? "pill-green" : "pill-amber"}`}>
                          {periodLocked ? "Locked" : periodMarked ? "Marked" : "Pending"}
                        </span>
                      )}
                      <span className="font-semibold text-sm text-[var(--ink)]">
                        {p.display_code ? `${p.display_code} — ${p.course_name}` : p.course_name}
                      </span>
                      {p.is_swapped && (
                        <span className="pill pill-amber tabular-nums">
                          Swapped from P{p.original_slot?.period_start}
                        </span>
                      )}
                    </div>
                    <div className="text-[var(--muted)] mt-1">
                      Room {p.room} • {p.staff_display || "—"} {p.swap_reason ? `• ${p.swap_reason}` : ""}
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2 shrink-0">
                    <Link
                      to="/attendance"
                      onClick={() => {
                        if (periodCourseId) selectCourse(periodCourseId);
                      }}
                      className="btn-ink !min-h-[34px] !py-1 !px-3 !text-xs"
                    >
                      Attend
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setSwapTarget(p);
                        setSwapPeriod(p.period === 1 ? 2 : 1);
                        setSwapReason("");
                      }}
                      className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs"
                    >
                      <IconArrowUpDown className="w-3.5 h-3.5" />
                      <span>Swap Period</span>
                    </button>
                  </div>
                </div>
                );
              })}
            </div>
          )}

          {swapTarget && (
            <form
              onSubmit={submitSwap}
              className="p-4 rounded-xl border border-[var(--accent)]/35 bg-[var(--accent-soft)] space-y-3 text-xs"
            >
              <div className="font-semibold text-[var(--ink)]">
                Swap Period {swapTarget.period} ({swapTarget.course_code})
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <div>
                  <label
                    htmlFor="swap-period-input"
                    className="block text-[10.5px] font-semibold uppercase tracking-wider text-[var(--ink-body)] mb-1"
                  >
                    Target Period (1–8)
                  </label>
                  <input
                    id="swap-period-input"
                    type="number"
                    aria-label="Target period number"
                    title="Target period number (1-8)"
                    min={1}
                    max={8}
                    value={swapPeriod}
                    onChange={(e) => setSwapPeriod(e.target.value)}
                    className="field-input tabular-nums"
                  />
                </div>
                <div className="sm:col-span-2">
                  <label
                    htmlFor="swap-reason-input"
                    className="block text-[10.5px] font-semibold uppercase tracking-wider text-[var(--ink-body)] mb-1"
                  >
                    Swap Reason
                  </label>
                  <input
                    id="swap-reason-input"
                    required
                    aria-label="Swap reason"
                    value={swapReason}
                    onChange={(e) => setSwapReason(e.target.value)}
                    placeholder="Mandatory swap reason"
                    className="field-input"
                  />
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <button type="submit" disabled={swapping} className="btn-primary !min-h-[36px] !py-1 !text-xs">
                  {swapping ? "Saving..." : "Confirm Override"}
                </button>
                <button
                  type="button"
                  disabled={swapping}
                  onClick={() => {
                    setSwapTarget(null);
                    setSwapReason("");
                  }}
                  className="btn-outline !min-h-[36px] !py-1 !text-xs"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}
        </section>

        {/* Early-Warning Risk Heatmap */}
        <section className="editorial-card p-5 space-y-3.5 min-w-0">
          <h2 className="text-[18px] font-semibold tracking-tight text-[var(--ink)]">
            Early-Warning Risk Heatmap
          </h2>
          <div className="space-y-2.5 text-xs">
            {(hodDash?.course_heatmap || []).map((c) => (
              <div key={c.course_id} className="editorial-soft p-3 space-y-2">
                <div className="font-semibold text-[var(--ink)]">
                  {c.course_code} — {c.course_name}
                </div>
                <div className="flex flex-wrap gap-1.5 tabular-nums">
                  <span className="pill pill-green">{c.Green} Green</span>
                  <span className="pill pill-amber">{c.Yellow + c.Orange} Watch</span>
                  <span className="pill pill-red">{c.Red} Red</span>
                </div>
              </div>
            ))}
            {(!hodDash?.course_heatmap || !hodDash.course_heatmap.length) && (
              <div className="text-[var(--muted)]">No course distribution yet.</div>
            )}
          </div>
        </section>
      </div>

      {/* Student Standing vs 75% Cutoff Bar Table */}
      <section className="editorial-card overflow-hidden min-w-0">
        <div className="px-5 py-4 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-[18px] font-semibold tracking-tight text-[var(--ink)]">
              Student Standing vs 75% Cutoff Bar
            </h2>
            <div className="flex flex-wrap gap-1 text-xs">
              {[
                { id: "all", label: "All" },
                { id: "red", label: "Critical" },
                { id: "watch", label: "Watch" },
                { id: "green", label: "Safe" },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setRiskFilter(opt.id)}
                  className={`px-2.5 py-1 rounded-full font-medium transition-colors ${
                    riskFilter === opt.id
                      ? "bg-[var(--ink)] text-[var(--ink-inverse)]"
                      : "bg-[var(--bg-soft)] text-[var(--muted)] hover:text-[var(--ink)]"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
          <div className="relative w-full sm:w-64">
            <IconSearch className="w-3.5 h-3.5 text-[var(--muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              aria-label="Filter by USN or name"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter by USN or name..."
              className="field-input !pl-8 !min-h-[36px] !py-1 !text-xs"
            />
          </div>
        </div>
        {loading && !dash ? (
          <div className="p-5">
            <TableSkeleton rows={5} />
          </div>
        ) : (
        <div className="overflow-x-auto max-h-[480px] overflow-y-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>
                  <button type="button" onClick={() => toggleSort("usn")} className="font-semibold uppercase tracking-wider hover:text-[var(--ink)]">
                    USN {sortBy === "usn" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>Student</th>
                <th>
                  <button type="button" onClick={() => toggleSort("attendance")} className="font-semibold uppercase tracking-wider hover:text-[var(--ink)]">
                    Standing vs 75% Cutoff {sortBy === "attendance" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>
                  <button type="button" onClick={() => toggleSort("cie")} className="font-semibold uppercase tracking-wider hover:text-[var(--ink)]">
                    CIE % {sortBy === "cie" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>
                  <button type="button" onClick={() => toggleSort("risk")} className="font-semibold uppercase tracking-wider hover:text-[var(--ink)]">
                    Risk {sortBy === "risk" ? (sortDir === "asc" ? "↑" : "↓") : ""}
                  </button>
                </th>
                <th>Explainability Triggers</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => {
                const pct = s.attendance_pct ?? 0;
                const barColor =
                  pct >= 85
                    ? "bg-[var(--mint-ink)]"
                    : pct >= 75
                    ? "bg-[var(--cream-warn-ink)]"
                    : "bg-[var(--pink-err-ink)]";
                return (
                  <tr key={s.student_id}>
                    <td className="font-mono font-semibold text-xs tabular-nums whitespace-nowrap">{s.usn}</td>
                    <td className="font-medium whitespace-nowrap">{s.name}</td>
                    <td className="min-w-[200px]">
                      <div className="flex items-center gap-2.5">
                        <div className="relative flex-1 h-2 rounded-full bg-[var(--bg-card-tint)] overflow-hidden">
                          <div className={`h-full rounded-full ${barColor}`} style={{ width: `${Math.min(100, pct)}%` }} />
                          <div
                            className="absolute top-0 bottom-0 w-0.5 bg-[var(--ink)]/55"
                            style={{ left: "75%" }}
                            title="75% threshold"
                          />
                        </div>
                        <span className="font-mono text-xs tabular-nums w-12 text-right">
                          {s.attendance_pct !== null && s.attendance_pct !== undefined ? `${s.attendance_pct}%` : "—"}
                        </span>
                      </div>
                    </td>
                    <td className="tabular-nums font-mono text-xs whitespace-nowrap">
                      {s.cie_pct !== null ? `${s.cie_pct}%` : "—"}
                    </td>
                    <td>
                      <span
                        className={`pill ${
                          s.risk_level === "Red" || s.status === "Critical"
                            ? "pill-red"
                            : s.risk_level === "Green"
                            ? "pill-green"
                            : "pill-amber"
                        }`}
                      >
                        {s.risk_level || s.status}
                      </span>
                    </td>
                    <td className="text-xs text-[var(--muted)]">{(s.reasons || []).join("; ") || "On track"}</td>
                  </tr>
                );
              })}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={6} className="text-center text-xs text-[var(--muted)] py-8">
                    No matching students found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        )}
      </section>
    </div>
  );
}
