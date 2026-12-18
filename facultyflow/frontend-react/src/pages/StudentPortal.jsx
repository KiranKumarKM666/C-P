import { useEffect, useRef, useState } from "react";
import { BarElement, CategoryScale, Chart as ChartJS, LinearScale, Tooltip } from "chart.js";
import { Bar } from "react-chartjs-2";
import { api, downloadBlob, getUser } from "../api";
import { IconAlertTriangle, IconChartBar, IconCheckCircle, IconChevronRight, IconDownload, IconFileText, IconShield, IconUpload } from "../components/Icons";
import { CardSkeleton } from "../components/Skeleton";
import TimetableView from "../components/TimetableView";
import { Toast } from "../components/Toast";
import { useTheme } from "../context/ThemeContext";

ChartJS.register(BarElement, CategoryScale, LinearScale, Tooltip);

function calcClassesNeeded(attended, total, target = 75) {
  if (!total) return null;
  const pctNow = (attended / total) * 100;
  if (pctNow >= target) {
    const canMiss = Math.floor((attended - (target / 100) * total) / (target / 100));
    return { status: "safe", canMiss: Math.max(0, canMiss) };
  }
  const needed = Math.ceil(((target / 100) * total - attended) / (1 - target / 100));
  return { status: "need", needed: Math.max(1, needed) };
}

export default function StudentPortal() {
  const { resolvedTheme, getChartColors } = useTheme();
  const chartColors = getChartColors();

  const [courses, setCourses] = useState([]);
  const [studentMe, setStudentMe] = useState({ courses: [] });
  const [today, setToday] = useState({ date: "", periods: [] });
  const [resources, setResources] = useState([]);
  const [complaints, setComplaints] = useState([]);
  const [legacyData, setLegacyData] = useState(null);

  const [corrId, setCorrId] = useState("");
  const [corrStatus, setCorrStatus] = useState("Present");
  const [corrReason, setCorrReason] = useState("");
  const [markAppealId, setMarkAppealId] = useState("");
  const [markAppealVal, setMarkAppealVal] = useState("");
  const [markAppealReason, setMarkAppealReason] = useState("");
  const [expSessId, setExpSessId] = useState("");
  const [expReason, setExpReason] = useState("");
  const [expFile, setExpFile] = useState(null);
  const [cmpCategory, setCmpCategory] = useState("studies");
  const [cmpAgainstFacId, setCmpAgainstFacId] = useState("");
  const [cmpEscalate, setCmpEscalate] = useState(false);
  const [cmpDesc, setCmpDesc] = useState("");
  const [cieCourseFilter, setCieCourseFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [toast, setToast] = useState({ msg: "", type: "success" });
  const expFileInputRef = useRef(null);

  const loadAll = async () => {
    setLoading(true);
    setLoadError("");
    const errors = [];
    const safeFetch = (path, fallback) =>
      api(path).catch((err) => {
        if (err?.message) errors.push(err.message);
        return fallback;
      });
    const [mc, sme, td, rs, cmps, leg] = await Promise.all([
      safeFetch("/me/courses", { courses: [] }),
      safeFetch("/student/me", { courses: [] }),
      safeFetch("/me/today", { date: "", periods: [] }),
      safeFetch("/resources", []),
      safeFetch("/complaints", []),
      safeFetch("/student-portal", null),
    ]);
    setCourses(mc?.courses || []);
    setStudentMe(sme || { courses: [] });
    setToday(td || { date: "", periods: [] });
    setResources(rs || []);
    setComplaints(cmps || []);
    setLegacyData(leg);
    setLoading(false);
    if (errors.length > 0) {
      setLoadError(errors[0]);
      setToast({ msg: errors[0], type: "error" });
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const studentCourses = studentMe.courses || [];
  const courseFaculties = Array.from(
    new Map(
      studentCourses
        .filter((sc) => sc.faculty_id)
        .map((sc) => [
          sc.faculty_id,
          { faculty_id: sc.faculty_id, faculty_name: sc.faculty_name || "Instructor", course_code: sc.course_code },
        ])
    ).values()
  );
  const hasMultipleCourses = studentCourses.length > 1;
  const cieScores = studentCourses.flatMap((course) =>
    (course.cie_scores || []).map((score) => ({
      ...score,
      course_id: course.course_id,
      course_code: course.course_code,
      display_label: hasMultipleCourses ? `${course.course_code}: ${score.assessment_name}` : score.assessment_name,
    }))
  );
  const filteredCieScores =
    cieCourseFilter === "all"
      ? cieScores
      : cieScores.filter((s) => String(s.course_id) === String(cieCourseFilter));
  const displayCourses =
    courses.length > 0
      ? courses
      : (studentMe.courses || []).map((sc) => ({
          offering_id: sc.course_id,
          course_id: sc.course_id,
          course_code: sc.course_code,
          course_name: sc.course_name,
          section: `Sem ${sc.semester}`,
          attendance_pct: sc.attendance_pct,
          risk_level: sc.attendance_status === "Critical" ? "Red" : sc.attendance_status === "Safe" ? "Green" : "Yellow",
          plain_language: `${sc.attended} attended / ${sc.total_classes} classes conducted (${sc.attendance_pct ?? 0}%)`,
          policy: { min_attendance_pct: 75 },
          recovery: (() => {
            const c = calcClassesNeeded(sc.attended || 0, sc.total_classes || 0, 75);
            if (!c) return { explanation: "No classes held yet." };
            return {
              explanation:
                c.status === "need"
                  ? `Attend next ${c.needed} consecutive classes to reach 75%.`
                  : `Safe buffer: you can miss up to ${c.canMiss} classes and stay >=75%.`,
            };
          })(),
        }));

  const currentUser = getUser();
  const avgAttendance =
    displayCourses.length > 0
      ? Number(
          (
            displayCourses.reduce((acc, c) => acc + Number(c.attendance_pct ?? 0), 0) /
            displayCourses.length
          ).toFixed(1)
        )
      : null;

  return (
    <div className="space-y-6 animate-reveal min-w-0">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="text-[11px] font-mono font-semibold uppercase tracking-wider text-[var(--accent)] mb-1">
            BITM · Dept. of AI &amp; ML · Sem III B (AY 2026–27 Odd)
          </div>
          <h1 className="text-[24px] sm:text-[28px] font-semibold tracking-[-0.025em] leading-[1.15] text-[var(--ink)]">
            Student Academic Portal
          </h1>
          <p className="text-xs text-[var(--muted)] mt-1">
            Verified attendance standing, recovery calculator, CIE marks, and department notices.
          </p>
        </div>

        {(currentUser || avgAttendance !== null) && (
          <div className="editorial-card px-4 py-3 flex flex-wrap items-center gap-3 text-xs shrink-0">
            <div className="min-w-0">
              <div className="font-semibold text-[var(--ink)] truncate">
                {currentUser?.name || "Student"}
              </div>
              <div className="font-mono text-[11px] text-[var(--muted)] truncate">
                {legacyData?.student?.usn || currentUser?.email || "Sem III B"}
              </div>
            </div>
            {avgAttendance !== null && (
              <span className={`pill tabular-nums ${avgAttendance >= 75 ? "pill-green" : "pill-red"}`}>
                {avgAttendance}% Avg · {avgAttendance >= 75 ? "Exam Eligible" : "Shortage Risk"}
              </span>
            )}
          </div>
        )}
      </div>

      {loadError && (
        <div
          role="alert"
          className="p-3.5 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs font-medium flex flex-wrap items-center justify-between gap-2"
        >
          <span>{loadError}</span>
          <button type="button" onClick={loadAll} className="btn-outline !min-h-[30px] !py-1 !px-3 !text-xs">
            Retry
          </button>
        </div>
      )}

      {/* Course Cards First */}
      {loading && displayCourses.length === 0 ? (
        <div className="grid md:grid-cols-2 gap-4">
          <CardSkeleton lines={4} />
          <CardSkeleton lines={4} />
        </div>
      ) : displayCourses.length === 0 ? (
        <div className="editorial-card p-6 text-center space-y-1.5 text-xs">
          <div className="text-sm font-semibold text-[var(--ink)]">No enrolled courses yet</div>
          <p className="text-[var(--muted)]">
            Once your instructor enrolls you in a course, your attendance standing and recovery math will appear here.
          </p>
        </div>
      ) : (
      <div className="grid md:grid-cols-2 gap-4">
        {displayCourses.map((c) => {
          const pct = Number(c.attendance_pct ?? 0);
          const targetPct = Number(c.policy?.min_attendance_pct ?? 75);
          const isSafe = pct >= targetPct;
          const legacyCourse = studentMe.courses?.find((sc) => sc.course_id === c.course_id);
          return (
            <div key={c.offering_id} className="editorial-card p-5 space-y-3.5 min-w-0">
              <div className="flex justify-between items-start gap-3">
                <div className="min-w-0">
                  <span className="font-mono text-xs text-[var(--muted)] tabular-nums">
                    {c.course_code} • Section {c.section}
                  </span>
                  <h2 className="text-[18px] font-semibold tracking-[-0.015em] text-[var(--ink)] mt-0.5">
                    {c.course_name}
                  </h2>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="font-mono text-sm font-semibold text-[var(--ink)] tabular-nums">
                    {pct.toFixed ? `${Number(pct.toFixed(1))}%` : `${pct}%`}
                  </span>
                  <span
                    className={`pill ${
                      c.risk_level === "Red" ? "pill-red" : c.risk_level === "Green" ? "pill-green" : "pill-amber"
                    }`}
                  >
                    {c.risk_level}
                  </span>
                </div>
              </div>

              {/* 75% Threshold Rail */}
              <div className="space-y-2">
                <div
                  className="relative h-2.5 rounded-full bg-[var(--bg-card-tint)] overflow-hidden"
                  role="progressbar"
                  aria-valuenow={Math.min(100, Math.max(0, pct))}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label={`${c.course_code} attendance ${pct}%`}
                >
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${
                      isSafe ? "bg-[var(--mint-ink)]" : "bg-[var(--pink-err-ink)]"
                    }`}
                    style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                  />
                  <div
                    className="absolute top-0 bottom-0 w-0.5 bg-[var(--ink)]/60"
                    style={{ left: `${targetPct}%` }}
                    title={`${targetPct}% threshold`}
                  />
                </div>
                <div className="flex items-center justify-between gap-2 text-xs">
                  <span className="font-medium text-[var(--ink)] tabular-nums">{c.plain_language}</span>
                  <span className="text-[11px] font-mono text-[var(--muted)] tabular-nums shrink-0">
                    Min {targetPct}%
                  </span>
                </div>
                <div
                  className={`editorial-soft px-3 py-2.5 text-xs flex items-start gap-2 ${
                    isSafe
                      ? "border-[var(--mint-ink)]/20 text-[var(--ink-body)]"
                      : "border-[var(--pink-err-ink)]/25 text-[var(--ink)]"
                  }`}
                >
                  {isSafe ? (
                    <IconCheckCircle className="w-4 h-4 text-[var(--mint-ink)] shrink-0 mt-0.5" />
                  ) : (
                    <IconAlertTriangle className="w-4 h-4 text-[var(--pink-err-ink)] shrink-0 mt-0.5" />
                  )}
                  <div className="tabular-nums">
                    <span className="text-[var(--muted)]">Target ({targetPct}%): </span>
                    <strong className="font-semibold text-[var(--ink)]">{c.recovery?.explanation}</strong>
                  </div>
                </div>
              </div>

              {c.reasons?.length > 0 && (
                <div className="text-xs text-[var(--cream-warn-ink)] font-medium">
                  Flags: {c.reasons.join(" • ")}
                </div>
              )}

              {legacyCourse?.advisories?.length > 0 && (
                <div className="space-y-1.5 pt-2.5 border-t border-[var(--border)]">
                  <div className="text-xs font-semibold text-[var(--mint-ink)]">Faculty-Approved Advisories:</div>
                  {legacyCourse.advisories.map((ad) => (
                    <div
                      key={ad.advisory_id}
                      className="p-2.5 rounded-xl bg-[var(--mint-bg)] border border-[var(--mint-ink)]/20 text-[var(--ink)] text-xs whitespace-pre-wrap leading-relaxed"
                    >
                      {ad.final_message}
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
      )}

      {/* CIE Scores Chart */}
      {cieScores.length > 0 && (
        <div className="editorial-card p-5 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div className="flex items-center gap-2">
              <IconChartBar className="w-4 h-4 text-[var(--accent)]" />
              <h2 className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">
                Published CIE Assessment Breakdown (%)
              </h2>
            </div>
            {hasMultipleCourses && (
              <select
                aria-label="Filter CIE chart by course"
                value={cieCourseFilter}
                onChange={(e) => setCieCourseFilter(e.target.value)}
                className="field-select !w-auto !min-h-[32px] !py-1 text-xs"
              >
                <option value="all">All Courses ({cieScores.length})</option>
                {studentCourses.map((c) => (
                  <option key={c.course_id} value={String(c.course_id)}>
                    {c.course_code}
                  </option>
                ))}
              </select>
            )}
          </div>
          <div className="h-52">
            <Bar
              key={`${resolvedTheme}-${cieCourseFilter}`}
              data={{
                labels: filteredCieScores.map((s) => s.display_label),
                datasets: [
                  {
                    label: "Score %",
                    data: filteredCieScores.map((s) => s.pct),
                    backgroundColor: chartColors.accent,
                    borderRadius: 6,
                    maxBarThickness: 44,
                  },
                ],
              }}
              options={{
                maintainAspectRatio: false,
                scales: {
                  x: {
                    ticks: {
                      color: chartColors.muted,
                      font: { size: 10 },
                      maxRotation: 40,
                      minRotation: 0,
                      autoSkip: false,
                      callback(val) {
                        const raw = this.getLabelForValue(val);
                        return raw && raw.length > 13 ? `${raw.slice(0, 12)}…` : raw;
                      },
                    },
                    grid: { display: false },
                    border: { color: chartColors.border },
                  },
                  y: {
                    min: 0,
                    max: 100,
                    ticks: { color: chartColors.muted, font: { size: 11 } },
                    grid: { color: chartColors.grid },
                    border: { display: false },
                  },
                },
                plugins: {
                  legend: { display: false },
                  tooltip: {
                    backgroundColor: chartColors.tooltipBg,
                    titleColor: chartColors.tooltipInk,
                    bodyColor: chartColors.tooltipInk,
                    padding: 10,
                    cornerRadius: 8,
                    callbacks: {
                      title(items) {
                        return items?.[0]?.label || "";
                      },
                    },
                  },
                },
              }}
            />
          </div>
        </div>
      )}

      {/* Authoritative Sem III B Timetable */}
      <TimetableView todayData={today} />

      {/* Support & Resource Cards */}
      <div className="grid lg:grid-cols-3 gap-5 text-xs">
        {/* Card 1: Request Correction & Proof */}
        <div className="editorial-card p-5 space-y-4 min-w-0">
          <h2 className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">
            Request Correction &amp; Proof
          </h2>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (corrReason.trim().length < 3) {
                return setToast({ msg: "Correction reason must be at least 3 characters.", type: "error" });
              }
              try {
                await api(`/attendance/${corrId}/correction-requests`, {
                  method: "POST",
                  body: { requested_status: corrStatus, reason: corrReason.trim() },
                });
                setCorrId("");
                setCorrReason("");
                setToast({ msg: "Submitted to HOD Inbox.", type: "success" });
              } catch (e2) {
                setToast({ msg: e2.message, type: "error" });
              }
            }}
            className="space-y-2"
          >
            <div className="font-semibold text-[var(--ink-body)]">Attendance Correction</div>
            <input
              required
              value={corrId}
              onChange={(e) => setCorrId(e.target.value)}
              placeholder="Attendance Record ID"
              className="field-input font-mono tabular-nums"
            />
            <select
              aria-label="Requested attendance status"
              value={corrStatus}
              onChange={(e) => setCorrStatus(e.target.value)}
              className="field-select"
            >
              {["Present", "On Duty", "Excused", "Late"].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
            <input
              required
              minLength={3}
              value={corrReason}
              onChange={(e) => setCorrReason(e.target.value)}
              placeholder="Reason (min 3 characters)"
              className="field-input"
            />
            <button type="submit" className="btn-primary w-full">
              Request Correction
            </button>
          </form>

          {legacyData?.recent_attendance?.length > 0 && (
            <div className="pt-2.5 border-t border-[var(--border)] max-h-36 overflow-y-auto space-y-1.5">
              {legacyData.recent_attendance.slice(0, 6).map((a) => (
                <div
                  key={a.attendance_id}
                  className="editorial-soft px-2.5 py-1.5 flex justify-between items-center gap-2"
                >
                  <span className="font-mono tabular-nums text-[var(--ink-body)]">
                    #{a.attendance_id} • {a.date}
                  </span>
                  <button
                    type="button"
                    onClick={() => setCorrId(String(a.attendance_id))}
                    className="text-[var(--accent)] font-medium hover:underline shrink-0"
                  >
                    {a.status} (Select)
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* Single deduplicated Appeal a CIE Mark form */}
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (markAppealReason.trim().length < 3) {
                return setToast({ msg: "Appeal reason must be at least 3 characters.", type: "error" });
              }
              try {
                await api("/student/correction-request", {
                  method: "POST",
                  body: {
                    mark_id: Number(markAppealId),
                    requested_marks: Number(markAppealVal),
                    reason: markAppealReason.trim(),
                  },
                });
                setMarkAppealId("");
                setMarkAppealVal("");
                setMarkAppealReason("");
                setToast({ msg: "Submitted mark correction appeal to HOD queue.", type: "success" });
              } catch (e2) {
                setToast({ msg: e2.message, type: "error" });
              }
            }}
            className="pt-3 border-t border-[var(--border)] space-y-2"
          >
            <div className="font-semibold text-[var(--ink-body)]">Appeal a CIE Mark</div>
            <select
              required
              aria-label="CIE assessment to appeal"
              value={markAppealId}
              onChange={(e) => setMarkAppealId(e.target.value)}
              className="field-select"
            >
              <option value="">Select CIE assessment...</option>
              {cieScores
                .filter((s) => s.mark_id)
                .map((s) => (
                  <option key={s.mark_id} value={s.mark_id}>
                    {s.display_label} ({s.marks_obtained}/{s.max_marks})
                  </option>
                ))}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <input
                required
                type="number"
                step="0.5"
                min={0}
                value={markAppealVal}
                onChange={(e) => setMarkAppealVal(e.target.value)}
                placeholder="Expected marks"
                className="field-input tabular-nums"
              />
              <input
                required
                minLength={3}
                value={markAppealReason}
                onChange={(e) => setMarkAppealReason(e.target.value)}
                placeholder="Reason (min 3 chars)"
                className="field-input"
              />
            </div>
            <button type="submit" className="btn-outline w-full">
              Submit Mark Appeal
            </button>
          </form>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!expSessId) {
                return setToast({ msg: "Enter the Class Session ID first.", type: "error" });
              }
              const fd = new FormData();
              fd.append("session_id", expSessId);
              fd.append("reason", expReason.trim());
              if (expFile) fd.append("file", expFile);
              try {
                await api("/absence-explanations", { method: "POST", body: fd });
                setExpSessId("");
                setExpReason("");
                setExpFile(null);
                if (expFileInputRef.current) expFileInputRef.current.value = "";
                setToast({ msg: "Proof submitted.", type: "success" });
              } catch (e2) {
                setToast({ msg: e2.message || "Failed to submit proof.", type: "error" });
              }
            }}
            className="pt-3 border-t border-[var(--border)] space-y-2"
          >
            <div className="font-semibold text-[var(--ink-body)]">Upload Absence Proof</div>
            <input
              required
              type="number"
              min={1}
              value={expSessId}
              onChange={(e) => setExpSessId(e.target.value)}
              className="field-input font-mono tabular-nums"
              placeholder="Class Session ID (e.g. 12)"
            />
            <p className="text-[11px] text-[var(--muted)]">
              Enter the numeric Class Session ID for the missed session.
            </p>
            <input
              required
              value={expReason}
              onChange={(e) => setExpReason(e.target.value)}
              className="field-input"
              placeholder="Absence reason"
            />
            <input
              ref={expFileInputRef}
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.txt"
              onChange={(e) => setExpFile(e.target.files?.[0] || null)}
              className="block w-full text-xs text-[var(--ink-body)] file:mr-2.5 file:py-1.5 file:px-3 file:rounded-full file:border file:border-[var(--border-strong)] file:text-xs file:font-medium file:bg-[var(--bg-surface)] file:text-[var(--ink)] hover:file:bg-[var(--bg-soft)] cursor-pointer"
            />
            <button type="submit" className="btn-outline w-full">
              <IconUpload className="w-3.5 h-3.5" />
              <span>Submit Proof</span>
            </button>
          </form>
        </div>

        {/* Card 2: Notes & PYQs */}
        <div className="editorial-card p-5 space-y-3.5 min-w-0">
          <div className="flex items-center gap-2">
            <IconFileText className="w-4 h-4 text-[var(--accent)]" />
            <h2 className="text-[17px] font-semibold tracking-tight text-[var(--ink)] tabular-nums">
              Notes &amp; PYQs ({resources.length})
            </h2>
          </div>

          <div className="space-y-2">
            {resources.map((r) => (
              <div key={r.resource_id} className="editorial-soft p-3 flex justify-between items-center gap-2">
                <div className="min-w-0">
                  <div className="font-semibold text-[var(--ink)] truncate">{r.title}</div>
                  <div className="text-[11px] text-[var(--muted)] font-mono">
                    {r.subject_code} • {r.resource_type}
                    {r.file_ext ? ` (${r.file_ext})` : ""}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      await downloadBlob(`/resources/${r.resource_id}/download`, `${r.title}${r.file_ext || ".pdf"}`);
                    } catch (err) {
                      setToast({ msg: err.message || "Failed to download resource.", type: "error" });
                    }
                  }}
                  className="btn-outline !min-h-[32px] !py-1 !px-3 shrink-0"
                >
                  <IconDownload className="w-3 h-3" />
                  <span>Get</span>
                </button>
              </div>
            ))}
            {resources.length === 0 && (
              <div className="text-[var(--muted)] py-3">No course materials posted yet.</div>
            )}
          </div>
        </div>

        {/* Card 3: Private Grievances */}
        <div className="editorial-card p-5 space-y-3.5 min-w-0">
          <div className="flex items-center gap-2">
            <IconShield className="w-4 h-4 text-[var(--accent)]" />
            <h2 className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">Private Grievances</h2>
          </div>
          <p className="text-[var(--muted)] leading-relaxed">
            Strictly isolated from faculty; handled by HOD or escalated to Principal.
          </p>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (cmpDesc.trim().length < 5) {
                return setToast({ msg: "Please describe your concern in at least 5 characters.", type: "error" });
              }
              const res = await api("/complaints", {
                method: "POST",
                body: {
                  category: cmpCategory,
                  against_faculty_id: cmpAgainstFacId ? Number(cmpAgainstFacId) : null,
                  escalate_to_principal: cmpEscalate,
                  description: cmpDesc.trim(),
                },
              }).catch((e2) => {
                setToast({ msg: e2.message, type: "error" });
                return null;
              });
              if (res) {
                setCmpDesc("");
                setCmpAgainstFacId("");
                setToast({ msg: `Filed ${res.reference_code} -> ${res.escalated_to}`, type: "success" });
                loadAll();
              }
            }}
            className="space-y-2.5"
          >
            <select
              aria-label="Grievance category"
              value={cmpCategory}
              onChange={(e) => setCmpCategory(e.target.value)}
              className="field-select"
            >
              <option value="studies">Academic / Grading</option>
              <option value="timetable">Timetable</option>
              <option value="facilities">Facilities</option>
              <option value="other">Other</option>
            </select>
            {courseFaculties.length > 0 && (
              <select
                aria-label="Regarding faculty (optional)"
                value={cmpAgainstFacId}
                onChange={(e) => setCmpAgainstFacId(e.target.value)}
                className="field-select"
              >
                <option value="">General / Department (no specific faculty)</option>
                {courseFaculties.map((f) => (
                  <option key={f.faculty_id} value={f.faculty_id}>
                    Regarding {f.faculty_name} ({f.course_code}) — kept private from them
                  </option>
                ))}
              </select>
            )}
            <textarea
              required
              minLength={5}
              rows={2}
              value={cmpDesc}
              onChange={(e) => setCmpDesc(e.target.value)}
              placeholder="Describe concern privately (min 5 characters)..."
              className="field-textarea"
            />
            <label className="flex items-center gap-2 text-[var(--ink-body)] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={cmpEscalate}
                onChange={(e) => setCmpEscalate(e.target.checked)}
                className="rounded accent-[var(--accent)]"
              />
              <span>Escalate above HOD (Principal)</span>
            </label>
            <button type="submit" className="btn-outline w-full">
              Submit Private Complaint
            </button>
          </form>

          <div className="space-y-2 max-h-48 overflow-y-auto pt-2.5 border-t border-[var(--border)]">
            {complaints.length === 0 ? (
              <div className="editorial-soft p-3 text-center text-[var(--muted)]">
                No private grievances submitted yet.
              </div>
            ) : (
              complaints.map((c) => (
                <div key={c.complaint_id} className="editorial-soft p-3 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span className="font-mono font-semibold text-[var(--ink)] tabular-nums">{c.reference_code}</span>
                      <span className="pill pill-neutral !text-[10px]">{c.escalated_to}</span>
                    </div>
                    <span className="pill pill-lilac">{c.status}</span>
                  </div>
                  <div className="text-[var(--ink-body)] leading-relaxed">{c.description}</div>
                  {c.replies?.map((r) => (
                    <div
                      key={r.reply_id}
                      className="flex items-start gap-1 text-[var(--accent)] pt-0.5 border-l-2 border-[var(--accent)] pl-2"
                    >
                      <IconChevronRight className="w-3 h-3 shrink-0 mt-0.5" />
                      <span>
                        <strong>{r.sender_role}:</strong> {r.body}
                      </span>
                    </div>
                  ))}
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
