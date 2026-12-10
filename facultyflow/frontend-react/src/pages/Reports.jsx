import { useState } from "react";
import { downloadBlob } from "../api";
import { useCourse } from "../context/CourseContext";

const REPORT_TYPES = [
  { kind: "attendance", title: "1. Attendance Summary Report", desc: "Student-wise attended, eligible totals, percentages, and risk statuses." },
  { kind: "cie", title: "2. CIE & Marks Report", desc: "Assessment-by-assessment scores and normalized CIE percentages." },
  { kind: "deficit", title: "3. Early-Warning Deficits Report", desc: "Priority-ranked flagged students with recovery need and reasons." },
  { kind: "flagged", title: "4. Flagged Students Report", desc: "Focused list of Red, Orange, and Yellow risk cohort members." },
  { kind: "subject_performance", title: "5. Subject Performance Report", desc: "Student performance compared against class CIE average." },
  { kind: "correction_audit", title: "6. Correction & Audit Log Report", desc: "Append-only attendance and marks edits preserving original values and approvers." },
  { kind: "intervention_followup", title: "7. Intervention Follow-Up Report", desc: "Closed-loop assigned mentor actions, due dates, and outcomes." },
];

export default function Reports() {
  const { selectedCourseId, selectedCourse } = useCourse();
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [err, setErr] = useState("");

  const buildUrl = (kind, fmt) => {
    const p = new URLSearchParams({ course_id: String(selectedCourseId || 1), format: fmt });
    if (dateFrom) p.set("date_from", dateFrom);
    if (dateTo) p.set("date_to", dateTo);
    if (statusFilter) p.set("status", statusFilter);
    return `/reports/${kind}?${p.toString()}`;
  };

  const dl = async (path, fname) => {
    setErr("");
    try {
      await downloadBlob(path, fname);
    } catch (e) {
      setErr(e.message);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--accent)]">
            PDF & Excel (.xlsx) Exports • Date & Status Filters
          </div>
          <h1 className="text-2xl font-display font-bold mt-1">Academic & Compliance Reports (7 Types)</h1>
        </div>

        <div className="flex flex-wrap gap-2 text-xs">
          <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="ff-input !w-auto !py-1.5" />
          <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="ff-input !w-auto !py-1.5" />
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="ff-select !w-auto !py-1.5">
            <option value="">All Statuses</option>
            <option value="Critical">Critical</option>
            <option value="Advisory">Advisory</option>
            <option value="Safe">Safe</option>
          </select>
        </div>
      </div>

      {err && <div className="p-3 rounded-xl bg-[var(--crimson-soft)] text-[var(--crimson)] text-xs font-medium">{err}</div>}

      <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
        {REPORT_TYPES.map((r) => (
          <div key={r.kind} className="ff-card p-5 flex flex-col justify-between gap-4">
            <div>
              <h2 className="font-display font-bold text-sm">{r.title}</h2>
              <p className="text-xs text-[var(--muted)] mt-1 leading-relaxed">{r.desc}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => dl(buildUrl(r.kind, "pdf"), `${selectedCourse?.course_code || "course"}_${r.kind}.pdf`)}
                className="ff-btn ff-btn-primary !py-1.5 !px-3 !text-xs"
              >
                PDF
              </button>
              <button
                type="button"
                onClick={() => dl(buildUrl(r.kind, "xlsx"), `${selectedCourse?.course_code || "course"}_${r.kind}.xlsx`)}
                className="ff-btn ff-btn-outline !py-1.5 !px-3 !text-xs"
              >
                Excel (.xlsx)
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Quick Raw CSV Downloads */}
      <div className="ff-card p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
        <span className="font-semibold">Quick Raw CSV Feeds:</span>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => dl(`/reports/attendance.csv?course_id=${selectedCourseId}`, "attendance.csv")} className="ff-btn ff-btn-outline !py-1.5 !text-xs">Attendance CSV</button>
          <button type="button" onClick={() => dl(`/reports/marks.csv?course_id=${selectedCourseId}`, "marks.csv")} className="ff-btn ff-btn-outline !py-1.5 !text-xs">Marks CSV</button>
          <button type="button" onClick={() => dl(`/reports/audit.csv?course_id=${selectedCourseId}`, "audit.csv")} className="ff-btn ff-btn-outline !py-1.5 !text-xs">Audit CSV</button>
        </div>
      </div>
    </div>
  );
}
