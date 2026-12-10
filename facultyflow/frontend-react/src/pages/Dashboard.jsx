import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";

export default function Dashboard() {
  const { selectedCourseId, selectedCourse, selectCourse } = useCourse();
  const [dash, setDash] = useState(null);
  const [allCoursesDash, setAllCoursesDash] = useState([]);
  const [hodDash, setHodDash] = useState(null);
  const [today, setToday] = useState({ date: "", periods: [] });
  const [search, setSearch] = useState("");
  const [swapTarget, setSwapTarget] = useState(null);
  const [swapPeriod, setSwapPeriod] = useState(2);
  const [swapReason, setSwapReason] = useState("");
  const [toast, setToast] = useState({ msg: "", type: "success" });

  const loadAll = async () => {
    try {
      const [d, allC, hd, t] = await Promise.all([
        selectedCourseId ? api(`/dashboard?course_id=${selectedCourseId}`) : Promise.resolve(null),
        api("/dashboard").catch(() => []),
        api("/hod/dashboard").catch(() => null),
        api("/me/today").catch(() => ({ date: "", periods: [] })),
      ]);
      setDash(d);
      setAllCoursesDash(Array.isArray(allC) ? allC : []);
      setHodDash(hd);
      setToday(t);
    } catch (e) {
      setToast({ msg: e.message, type: "error" });
    }
  };

  useEffect(() => {
    loadAll();
  }, [selectedCourseId]);

  const submitSwap = async (e) => {
    e.preventDefault();
    if (!swapTarget) return;
    try {
      await api("/schedule-overrides", {
        method: "POST",
        body: {
          slot_id: swapTarget.slot_id,
          date: swapTarget.date,
          actual_period: Number(swapPeriod),
          actual_offering_id: swapTarget.offering_id,
          actual_faculty_id: swapTarget.actual_faculty_id,
          reason: swapReason,
        },
      });
      setToast({ msg: `Moved ${swapTarget.course_code} to Period ${swapPeriod}. Original slot preserved.`, type: "success" });
      setSwapTarget(null);
      setSwapReason("");
      loadAll();
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const k = dash?.kpis || { total_students: 0, safe: 0, advisory: 0, critical: 0, avg_attendance: 0, avg_cie: 0 };
  const rows = (dash?.students || []).filter((s) =>
    `${s.usn} ${s.name}`.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6 animate-reveal">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-serif-display text-2xl sm:text-3xl font-normal">
            {selectedCourse ? `${selectedCourse.course_code} — ${selectedCourse.course_name}` : "Course Overview"}
          </h1>
          <p className="text-xs text-[var(--muted)] mt-0.5">
            {k.total_students} enrolled • Avg attendance {k.avg_attendance}% • Avg CIE {k.avg_cie}%
          </p>
        </div>
        <div className="flex gap-2">
          <Link to="/attendance" className="btn-coral">Mark Attendance</Link>
          <Link to="/academics" className="btn-outline">Marks & Advisories</Link>
        </div>
      </div>

      {/* 4 Clean KPI Tiles */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {[
          { label: "Total Roster", val: k.total_students, sub: `${k.safe} safe (≥85%)`, badge: "pill-green" },
          { label: "Avg Attendance", val: `${k.avg_attendance}%`, sub: `${k.advisory + k.critical} below target`, badge: "pill-amber" },
          { label: "Avg CIE Score", val: `${k.avg_cie}%`, sub: "Normalized assessments", badge: "pill-neutral" },
          {
            label: "Open Reviews",
            val: (hodDash?.pending_correction_requests || 0) + (hodDash?.pending_advisories || 0),
            sub: `${hodDash?.open_interventions || 0} open interventions`,
            badge: "pill-lilac",
          },
        ].map((card) => (
          <div key={card.label} className="editorial-card editorial-card-interactive p-4 space-y-1">
            <div className="flex items-center justify-between">
              <span className="text-xs text-[var(--muted)] font-medium">{card.label}</span>
              <span className={`pill ${card.badge} !text-[10px]`}>{card.sub}</span>
            </div>
            <div className="font-serif-display text-3xl tabular-nums pt-1">{card.val}</div>
          </div>
        ))}
      </div>

      {/* Course Breakdown Across All Assigned Courses (from past web) */}
      {allCoursesDash.length > 0 && (
        <div className="space-y-2.5">
          <h2 className="font-serif-display text-lg font-medium">Course Breakdown & Performance</h2>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3.5 text-xs">
            {allCoursesDash.map((c) => (
              <div
                key={c.course_id}
                className={`editorial-card p-4 space-y-2 ${c.course_id === selectedCourseId ? "!border-[var(--coral)]" : ""}`}
              >
                <div className="flex justify-between items-start">
                  <div>
                    <div className="font-mono text-[11px] text-[var(--muted)]">{c.course_code} • Sem {c.semester}</div>
                    <div className="font-semibold text-sm">{c.course_name}</div>
                  </div>
                  <span className="pill pill-neutral">{c.total_students} stds</span>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  <span className="pill pill-green">{c.safe} Safe</span>
                  <span className="pill pill-amber">{c.advisory} Adv</span>
                  <span className="pill pill-red">{c.critical} Crit</span>
                  <span className="pill pill-lilac">{c.low_cie} Low CIE</span>
                </div>
                <div className="flex gap-2 pt-1">
                  <button type="button" onClick={() => selectCourse(c.course_id)} className="btn-outline !min-h-[30px] !py-1 !px-2.5 !text-[11px]">
                    {c.course_id === selectedCourseId ? "Active" : "Focus"}
                  </button>
                  <Link to="/attendance" onClick={() => selectCourse(c.course_id)} className="btn-ink !min-h-[30px] !py-1 !px-2.5 !text-[11px]">Attend</Link>
                  <Link to="/academics" onClick={() => selectCourse(c.course_id)} className="btn-outline !min-h-[30px] !py-1 !px-2.5 !text-[11px]">Marks</Link>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Two-Column Core Flow: Today's Schedule (2/3) + Risk Heatmap (1/3) */}
      <div className="grid lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 editorial-card p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-serif-display text-lg font-medium">Today's 8-Period Timetable ({today.date || "Today"})</h2>
            <Link to="/attendance" className="text-xs font-semibold text-[var(--coral)] hover:underline">
              Open Attendance →
            </Link>
          </div>

          {today.periods.length === 0 ? (
            <div className="editorial-soft p-4 text-xs text-[var(--muted)]">
              No scheduled classes today. You can open an ad-hoc session directly inside Attendance.
            </div>
          ) : (
            <div className="space-y-2.5">
              {today.periods.map((p) => (
                <div key={`${p.slot_id}-${p.period}`} className="editorial-soft p-3.5 flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="pill pill-lilac font-mono">P{p.period}{p.is_lab ? `–${p.period_end} Lab` : ""}</span>
                      <span className="font-semibold text-sm">{p.course_code} — {p.course_name}</span>
                      {p.is_swapped && <span className="pill pill-amber">Swapped from P{p.original_slot?.period_start}</span>}
                    </div>
                    <div className="text-[var(--muted)] mt-1">Room {p.room} • {p.actual_faculty_name} {p.swap_reason ? `• ${p.swap_reason}` : ""}</div>
                  </div>
                  <div className="flex gap-2">
                    <Link to="/attendance" className="btn-ink !min-h-[32px] !py-1 !px-3 !text-xs">Attend</Link>
                    <button
                      type="button"
                      onClick={() => {
                        setSwapTarget(p);
                        setSwapPeriod(p.period === 1 ? 2 : 1);
                      }}
                      className="btn-outline !min-h-[32px] !py-1 !px-3 !text-xs"
                    >
                      Swap Period
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {swapTarget && (
            <form onSubmit={submitSwap} className="p-4 rounded-xl border border-[var(--coral)]/40 bg-[var(--coral-soft)] space-y-2.5 text-xs">
              <div className="font-semibold">Swap Period {swapTarget.period} ({swapTarget.course_code})</div>
              <div className="grid sm:grid-cols-3 gap-2">
                <input type="number" min={1} max={8} value={swapPeriod} onChange={(e) => setSwapPeriod(e.target.value)} className="field-input" />
                <input required value={swapReason} onChange={(e) => setSwapReason(e.target.value)} placeholder="Mandatory swap reason" className="field-input sm:col-span-2" />
              </div>
              <div className="flex gap-2">
                <button type="submit" className="btn-coral !min-h-[34px] !py-1 !text-xs">Confirm Override</button>
                <button type="button" onClick={() => setSwapTarget(null)} className="btn-outline !min-h-[34px] !py-1 !text-xs">Cancel</button>
              </div>
            </form>
          )}
        </div>

        {/* Clean 4-Tier Department Summary */}
        <div className="editorial-card p-5 space-y-3">
          <h2 className="font-serif-display text-lg font-medium">Early-Warning Risk Heatmap</h2>
          <div className="space-y-2 text-xs">
            {(hodDash?.course_heatmap || []).map((c) => (
              <div key={c.course_id} className="editorial-soft p-3 space-y-1.5">
                <div className="font-semibold">{c.course_code} — {c.course_name}</div>
                <div className="flex flex-wrap gap-1.5">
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
        </div>
      </div>

      {/* Cohort Table with Meaningful Threshold Bar (75% marker) */}
      <div className="editorial-card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-serif-display text-lg font-medium">Student Standing vs 75% Cutoff Bar</h2>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter by USN or name..."
            className="field-input !w-60 !min-h-[34px] !py-1 !text-xs"
          />
        </div>
        <div className="overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>USN</th>
                <th>Student</th>
                <th>Standing vs 75% Cutoff</th>
                <th>CIE %</th>
                <th>Risk</th>
                <th>Explainability Triggers</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((s) => {
                const pct = s.attendance_pct ?? 0;
                const barColor = pct >= 85 ? "bg-emerald-600" : pct >= 75 ? "bg-amber-500" : "bg-rose-600";
                return (
                  <tr key={s.student_id}>
                    <td className="font-mono font-semibold text-xs">{s.usn}</td>
                    <td className="font-medium">{s.name}</td>
                    <td className="w-56">
                      <div className="flex items-center gap-2">
                        <div className="relative flex-1 h-2 rounded-full bg-[var(--bg-card-tint)] overflow-hidden">
                          <div className={`h-full rounded-full ${barColor}`} style={{ width: `${Math.min(100, pct)}%` }} />
                          <div className="absolute top-0 bottom-0 w-0.5 bg-[var(--ink)]/50" style={{ left: "75%" }} title="75% threshold" />
                        </div>
                        <span className="font-mono text-xs tabular-nums w-12 text-right">{s.attendance_pct ?? "—"}%</span>
                      </div>
                    </td>
                    <td className="tabular-nums font-mono text-xs">{s.cie_pct !== null ? `${s.cie_pct}%` : "—"}</td>
                    <td>
                      <span className={`pill ${s.risk_level === "Red" || s.status === "Critical" ? "pill-red" : s.risk_level === "Green" ? "pill-green" : "pill-amber"}`}>
                        {s.risk_level || s.status}
                      </span>
                    </td>
                    <td className="text-xs text-[var(--muted)]">{(s.reasons || []).join("; ") || "On track"}</td>
                  </tr>
                );
              })}
              {rows.length === 0 && (
                <tr><td colSpan={6} className="text-center text-xs text-[var(--muted)] py-8">No matching students found.</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
