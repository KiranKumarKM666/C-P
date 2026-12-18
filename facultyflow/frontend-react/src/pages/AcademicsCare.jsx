import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import {
  ArcElement,
  CategoryScale,
  Chart as ChartJS,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from "chart.js";
import { Doughnut, Line } from "react-chartjs-2";
import { api, downloadBlob, downloadErrorsCsv, getLocalISODate } from "../api";
import {
  IconCheck,
  IconDownload,
  IconFileText,
  IconLock,
  IconSend,
  IconSparkles,
  IconUpload,
} from "../components/Icons";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";
import { useTheme } from "../context/ThemeContext";

ChartJS.register(ArcElement, CategoryScale, LinearScale, PointElement, LineElement, Filler, Tooltip, Legend);

function calcClassesNeeded(attended, total, target = 75) {
  if (!total) return null;
  const pct = (attended / total) * 100;
  if (pct >= target) {
    const canMiss = Math.floor((attended - (target / 100) * total) / (target / 100));
    return { status: "safe", canMiss: Math.max(0, canMiss) };
  }
  const needed = Math.ceil(((target / 100) * total - attended) / (1 - target / 100));
  return { status: "need", needed: Math.max(1, needed) };
}

export default function AcademicsCare({ defaultTab = "marks" }) {
  const location = useLocation();
  const { selectedCourseId, selectedOffering, selectedCourse } = useCourse();
  const { resolvedTheme, getChartColors } = useTheme();
  const [tab, setTab] = useState(defaultTab);
  const [toast, setToast] = useState({ msg: "", type: "success" });

  // Marks & Assessments
  const [matrix, setMatrix] = useState({ assessments: [], class_average: null, rows: [] });
  const [markAudit, setMarkAudit] = useState([]);
  const [editCell, setEditCell] = useState(null);
  const [batchAssName, setBatchAssName] = useState("Test 1");
  const [batchMax, setBatchMax] = useState(25);
  const [batchScores, setBatchScores] = useState({});
  const [batchAbsent, setBatchAbsent] = useState({});
  const [assessments, setAssessments] = useState([]);
  const [assessment, setAssessment] = useState(null);
  const [title, setTitle] = useState("CIE-2");
  const [maxMarks, setMaxMarks] = useState(50);
  const [date] = useState(() => getLocalISODate());
  const [marksFile, setMarksFile] = useState(null);
  const [marksPhotoUrl, setMarksPhotoUrl] = useState(null);
  const [rawMarks, setRawMarks] = useState("");
  const [showMarksPaste, setShowMarksPaste] = useState(false);
  const [marksPreview, setMarksPreview] = useState(null);
  const [marksResolutions, setMarksResolutions] = useState({});
  const [marksSheetPreview, setMarksSheetPreview] = useState(null);

  // Advisories, Interventions & Charts
  const [flagged, setFlagged] = useState([]);
  const [summary, setSummary] = useState([]);
  const [trend, setTrend] = useState({ labels: [], values: [] });
  const [advisories, setAdvisories] = useState([]);
  const [interventions, setInterventions] = useState([]);
  const [editingAdv, setEditingAdv] = useState(null);
  const [invTarget, setInvTarget] = useState(null);
  const [invAction, setInvAction] = useState("Mentor meeting + remedial revision");
  const [invAssignee, setInvAssignee] = useState("Class Mentor");
  const [invDue, setInvDue] = useState(() => getLocalISODate());

  // Outreach
  const [selectedIds, setSelectedIds] = useState([]);
  const [channel, setChannel] = useState("whatsapp");
  const [purpose, setPurpose] = useState("attendance");
  const [recipientType, setRecipientType] = useState("guardian");
  const [customMsg, setCustomMsg] = useState("");
  const [draft, setDraft] = useState(null);
  const [sendResult, setSendResult] = useState(null);
  const [waQueue, setWaQueue] = useState([]);
  const [waStudentId, setWaStudentId] = useState("");

  // Resources
  const [resources, setResources] = useState([]);
  const [resTitle, setResTitle] = useState("");
  const [resType, setResType] = useState("notes");
  const [examYear, setExamYear] = useState(2025);
  const [resFile, setResFile] = useState(null);

  const loadSeqRef = useRef(0);
  const marksFileInputRef = useRef(null);
  const resFileInputRef = useRef(null);

  useEffect(() => {
    setTab(defaultTab);
  }, [defaultTab, location.pathname, location.key]);

  useEffect(() => {
    setAssessment(null);
    setWaStudentId("");
    setMarksPreview(null);
    setMarksSheetPreview(null);
    setMarksResolutions({});
    setEditCell(null);
    setEditingAdv(null);
    setInvTarget(null);
    setSelectedIds([]);
    setDraft(null);
    setSendResult(null);
    setBatchScores({});
    setBatchAbsent({});
  }, [selectedCourseId]);

  useEffect(() => {
    if (marksFile && marksFile.type?.startsWith("image/")) {
      const url = URL.createObjectURL(marksFile);
      setMarksPhotoUrl(url);
      return () => URL.revokeObjectURL(url);
    }
    setMarksPhotoUrl(null);
  }, [marksFile]);

  const loadAll = async () => {
    if (!selectedCourseId) return;
    const seq = ++loadSeqRef.current;
    const [mtx, aud, assList, defs, sum, tr, advs, invs, waList, resList] = await Promise.all([
      api(`/courses/${selectedCourseId}/marks`).catch(() => ({ assessments: [], class_average: null, rows: [] })),
      api(`/courses/${selectedCourseId}/marks/audit`).catch(() => []),
      selectedOffering ? api(`/assessments?offering_id=${selectedOffering.offering_id}`).catch(() => []) : Promise.resolve([]),
      api(`/deficits?course_id=${selectedCourseId}`).catch(() => []),
      api(`/courses/${selectedCourseId}/summary`).catch(() => []),
      api(`/courses/${selectedCourseId}/attendance-trend`).catch(() => ({ labels: [], values: [] })),
      api(`/advisories?course_id=${selectedCourseId}`).catch(() => []),
      api(`/courses/${selectedCourseId}/interventions`).catch(() => []),
      api(`/courses/${selectedCourseId}/whatsapp`).catch(() => []),
      api("/resources").catch(() => []),
    ]);
    if (seq !== loadSeqRef.current) return;
    setMatrix(mtx || { assessments: [], class_average: null, rows: [] });
    setMarkAudit(aud || []);
    setAssessments(assList || []);
    setAssessment((prev) =>
      prev && (assList || []).some((a) => a.assessment_id === prev.assessment_id) ? prev : assList?.[0] || null
    );
    setFlagged(defs || []);
    setSummary(sum || []);
    setTrend(tr || { labels: [], values: [] });
    setAdvisories(advs || []);
    setInterventions(invs || []);
    setWaQueue(waList || []);
    setWaStudentId((prev) =>
      prev && (defs || []).some((d) => String(d.student_id) === prev)
        ? prev
        : defs?.length
        ? String(defs[0].student_id)
        : ""
    );
    setResources(resList || []);
  };

  useEffect(() => {
    loadAll();
  }, [selectedCourseId, selectedOffering?.offering_id]);

  const handleSaveBatch = async (e) => {
    e.preventDefault();
    if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
    try {
      const recs = matrix.rows
        .filter((r) => batchAbsent[r.student_id] || (batchScores[r.student_id] !== undefined && batchScores[r.student_id] !== ""))
        .map((r) => {
          if (batchAbsent[r.student_id]) return { student_id: r.student_id, absent: true };
          const val = String(batchScores[r.student_id]).trim().toUpperCase();
          return val === "AB" || val === "A"
            ? { student_id: r.student_id, absent: true }
            : { student_id: r.student_id, marks_obtained: Number(val), absent: false };
        });
      if (!recs.length) return setToast({ msg: "Enter at least one score or mark AB first.", type: "error" });
      const res = await api("/marks", {
        method: "POST",
        body: { course_id: selectedCourseId, assessment_name: batchAssName, max_marks: Number(batchMax), records: recs },
      });
      setToast({ msg: `Saved ${res.saved} mark(s) for ${batchAssName}.`, type: "success" });
      setBatchScores({});
      setBatchAbsent({});
      loadAll();
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const handlePreviewDraftMarks = async () => {
    if (!marksFile && !rawMarks.trim()) {
      return setToast({ msg: "Drop a CSV, Excel, .txt, or Photo file — or paste student marks first.", type: "error" });
    }
    try {
      let target = assessment;
      if (!target) {
        if (!selectedOffering) return setToast({ msg: "No active course offering available.", type: "error" });
        target = await api("/assessments", {
          method: "POST",
          body: {
            offering_id: selectedOffering.offering_id,
            title: title || batchAssName,
            date,
            assessment_type: "CIE",
            max_marks: Number(maxMarks || batchMax),
            weight: 1.0,
          },
        });
        setAssessment(target);
        setAssessments((prev) => [...prev, target]);
      }
      const fd = new FormData();
      if (marksFile) fd.append("file", marksFile);
      if (rawMarks.trim()) fd.append("raw_text", rawMarks);
      const prev = await api(`/assessments/${target.assessment_id}/marks-imports/preview`, { method: "POST", body: fd });
      setMarksPreview(prev);
      setMarksSheetPreview(null);
      setMarksResolutions({});
      if (prev.extracted_text && !rawMarks.trim()) setRawMarks(prev.extracted_text);
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const submitCellChange = async (e) => {
    e.preventDefault();
    if (!editCell) return;
    const reason = String(editCell.reason || "").trim();
    if (reason.length < 2) {
      return setToast({ msg: "Reason must be at least 2 characters.", type: "error" });
    }
    const rawVal = String(editCell.value ?? "").trim();
    try {
      if (editCell.locked) {
        const numericVal = Number(rawVal);
        if (!rawVal || !Number.isFinite(numericVal) || numericVal < 0) {
          return setToast({
            msg: "Enter a valid non-negative numeric mark for a locked correction request.",
            type: "error",
          });
        }
        await api(`/marks/${editCell.markId}/correction-request`, {
          method: "POST",
          body: { requested_marks: numericVal, reason },
        });
        setToast({ msg: `Correction request submitted to HOD for ${editCell.usn}.`, type: "success" });
      } else {
        const isAb = rawVal.toUpperCase() === "AB";
        const numericVal = Number(rawVal);
        if (!isAb && (!rawVal || !Number.isFinite(numericVal) || numericVal < 0)) {
          return setToast({ msg: "Enter a valid non-negative score or AB.", type: "error" });
        }
        await api(`/marks/${editCell.markId}`, {
          method: "PATCH",
          body: { marks_obtained: isAb ? null : numericVal, is_absent: isAb, reason },
        });
        setToast({ msg: `Updated mark for ${editCell.usn}.`, type: "success" });
      }
      setEditCell(null);
      loadAll();
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const handleCreateAssessment = async (e) => {
    e.preventDefault();
    if (!selectedOffering) return;
    try {
      const a = await api("/assessments", {
        method: "POST",
        body: {
          offering_id: selectedOffering.offering_id,
          title,
          date,
          assessment_type: "CIE",
          max_marks: Number(maxMarks),
          weight: 1.0,
        },
      });
      setAssessment(a);
      setAssessments((prev) => [...prev, a]);
      setToast({ msg: `Created Draft "${a.title}" (hidden from students until published).`, type: "success" });
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const handlePublish = async () => {
    if (!assessment) return;
    try {
      await api(`/assessments/${assessment.assessment_id}/publish`, { method: "POST" });
      setAssessment({ ...assessment, is_published: true });
      setToast({ msg: `Published "${assessment.title}" to Student Portal.`, type: "success" });
      loadAll();
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const tierCounts = ["Safe", "Advisory", "Critical"].map(
    (st) => summary.filter((s) => s.attendance_status === st).length
  );
  const chartColors = getChartColors();

  return (
    <div className="space-y-6 animate-reveal min-w-0">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      {/* Header + Segmented Tab Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl sm:text-[28px] font-semibold tracking-tight text-[var(--ink)] leading-tight">
            Marks, Advisories &amp; Student Care
          </h1>
          <p className="text-xs sm:text-[13px] text-[var(--muted)] mt-1 tabular-nums">
            Class CIE Avg: {matrix.class_average !== null ? `${matrix.class_average}%` : "N/A"} • Flagged: {flagged.length}
          </p>
        </div>

        <div className="max-w-full overflow-x-auto no-scrollbar">
          <div
            role="tablist"
            aria-label="Academics and student care sections"
            className="inline-flex items-center gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs font-medium"
          >
            {[
              { id: "marks", label: "Marks & Assessments" },
              { id: "advisories", label: "Advisories & Interventions" },
              { id: "outreach", label: "Parent Outreach" },
              { id: "resources", label: "Notes & PYQs" },
            ].map((t) => (
              <button
                key={t.id}
                id={`academics-tab-${t.id}`}
                type="button"
                role="tab"
                aria-selected={tab === t.id}
                aria-controls={`academics-panel-${t.id}`}
                onClick={() => setTab(t.id)}
                className={`px-3.5 py-2 sm:py-1.5 rounded-full whitespace-nowrap transition-all border ${
                  tab === t.id
                    ? "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border)] shadow-sm font-semibold"
                    : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* TAB 1: Internal Marks & CIE Management */}
      {tab === "marks" && (
        <div
          id="academics-panel-marks"
          role="tabpanel"
          aria-labelledby="academics-tab-marks"
          className="space-y-6"
        >
          <div className="grid lg:grid-cols-12 gap-5 items-start">
            {/* LEFT: Record Assessment Marks */}
            <form onSubmit={handleSaveBatch} className="lg:col-span-7 editorial-card overflow-hidden min-w-0">
              <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
                <span className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">
                  Record Assessment Marks
                </span>
                <span className="text-xs text-[var(--muted)] font-mono tabular-nums">
                  {matrix.rows.length} students enrolled
                </span>
              </div>

              <div className="p-4 border-b border-[var(--border)] bg-[var(--bg-soft)] grid sm:grid-cols-12 gap-3 items-end">
                <div className="sm:col-span-5">
                  <label
                    htmlFor="batch-assessment-name"
                    className="block text-[10.5px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1"
                  >
                    Assessment Name
                  </label>
                  <input
                    id="batch-assessment-name"
                    required
                    value={batchAssName}
                    onChange={(e) => setBatchAssName(e.target.value)}
                    className="field-input !min-h-[36px] !py-1 text-xs"
                    placeholder="Test 1 / CIE-1"
                  />
                </div>
                <div className="sm:col-span-4">
                  <label
                    htmlFor="batch-max-marks"
                    className="block text-[10.5px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1"
                  >
                    Max Marks
                  </label>
                  <input
                    id="batch-max-marks"
                    required
                    type="number"
                    min={1}
                    step="0.5"
                    value={batchMax}
                    onChange={(e) => setBatchMax(e.target.value)}
                    className="field-input !min-h-[36px] !py-1 text-xs font-mono tabular-nums"
                  />
                </div>
                <div className="sm:col-span-3">
                  <button type="submit" className="btn-primary w-full !min-h-[36px] !py-1 !text-xs">
                    <IconCheck className="w-3.5 h-3.5" />
                    <span>Save Marks</span>
                  </button>
                </div>
              </div>

              <div className="overflow-x-auto max-h-[420px] overflow-y-auto">
                <table className="data-table text-xs">
                  <thead>
                    <tr>
                      <th>USN</th>
                      <th>Student Name</th>
                      <th className="w-28">Score</th>
                      <th className="w-24 text-center">Absent (AB)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {matrix.rows.map((r) => {
                      const isAb = Boolean(batchAbsent[r.student_id]);
                      return (
                        <tr key={r.student_id}>
                          <td className="font-mono font-semibold whitespace-nowrap tabular-nums">{r.usn}</td>
                          <td className="font-medium whitespace-nowrap">{r.name}</td>
                          <td>
                            <input
                              type="number"
                              aria-label={`Score for ${r.usn}`}
                              min={0}
                              max={Number(batchMax) || undefined}
                              step="0.5"
                              disabled={isAb}
                              value={isAb ? "" : batchScores[r.student_id] ?? ""}
                              onChange={(e) => setBatchScores({ ...batchScores, [r.student_id]: e.target.value })}
                              placeholder={isAb ? "AB" : "0"}
                              className="field-input !w-24 !min-h-[32px] !py-0.5 text-xs font-mono tabular-nums disabled:opacity-50"
                            />
                          </td>
                          <td className="text-center">
                            <input
                              type="checkbox"
                              aria-label={`Mark ${r.usn} absent`}
                              checked={isAb}
                              onChange={(e) => setBatchAbsent({ ...batchAbsent, [r.student_id]: e.target.checked })}
                              className="w-4 h-4 accent-[var(--accent)] cursor-pointer"
                            />
                          </td>
                        </tr>
                      );
                    })}
                    {matrix.rows.length === 0 && (
                      <tr>
                        <td colSpan={4} className="text-center text-[var(--muted)] py-8">
                          No enrolled students in this course yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </form>

            {/* RIGHT: Bulk & Smart Marks Upload */}
            <div className="lg:col-span-5 editorial-card p-5 space-y-3.5 text-xs min-w-0">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="text-[16px] font-semibold tracking-tight text-[var(--ink)]">
                    Bulk &amp; Smart Marks Upload
                  </h2>
                  <p className="text-[11px] text-[var(--muted)] mt-0.5">
                    CSV, Excel (.xlsx), .txt, Photo OCR, or paste — blanks never zeroed
                  </p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      await downloadBlob("/marks/template", "marks_template.csv");
                    } catch (err) {
                      setToast({ msg: err.message || "Failed to download template.", type: "error" });
                    }
                  }}
                  className="inline-flex items-center gap-1 text-[var(--accent)] font-semibold hover:underline shrink-0"
                >
                  <IconDownload className="w-3.5 h-3.5" />
                  <span>CSV Template</span>
                </button>
              </div>

              <div className="flex flex-wrap gap-1.5 text-[10px]">
                {["CSV", "Excel (.xlsx)", ".txt List", "Photo (PNG/JPG)"].map((fmt) => (
                  <span key={fmt} className="pill pill-neutral">
                    {fmt}
                  </span>
                ))}
              </div>

              {/* Draft-First Assessment Target Controls */}
              <div className="editorial-soft p-3 space-y-2">
                <div className="text-[11px] font-semibold text-[var(--muted)]">
                  Draft Assessment Target (for .txt / Photo / Draft CSV)
                </div>
                {assessments.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {assessments.map((a) => (
                      <button
                        key={a.assessment_id}
                        type="button"
                        onClick={() => {
                          setAssessment(a);
                          setMarksPreview(null);
                        }}
                        className={`pill ${assessment?.assessment_id === a.assessment_id ? "pill-lilac" : "pill-neutral"}`}
                      >
                        {a.title} ({a.is_published ? "Published" : "Draft"})
                      </button>
                    ))}
                  </div>
                )}
                <form onSubmit={handleCreateAssessment} className="grid grid-cols-1 sm:grid-cols-12 gap-1.5">
                  <input
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    className="field-input sm:col-span-5 !min-h-[34px] !py-1 text-xs"
                    placeholder="CIE-2"
                    required
                  />
                  <input
                    type="number"
                    min={1}
                    value={maxMarks}
                    onChange={(e) => setMaxMarks(e.target.value)}
                    className="field-input sm:col-span-3 !min-h-[34px] !py-1 text-xs font-mono tabular-nums"
                    placeholder="Max"
                    required
                  />
                  <button type="submit" className="btn-outline sm:col-span-4 !min-h-[34px] !py-1 !text-[11px]">
                    New Draft
                  </button>
                </form>
              </div>

              <label className="block border border-dashed border-[var(--border-strong)] rounded-xl p-4 text-center cursor-pointer hover:bg-[var(--bg-soft)] transition-colors">
                <input
                  ref={marksFileInputRef}
                  type="file"
                  accept=".csv,.xlsx,.txt,.png,.jpg,.jpeg,.webp"
                  onChange={(e) => {
                    const f = e.target.files?.[0] || null;
                    setMarksFile(f);
                    if (f && f.name.toLowerCase().endsWith(".txt")) {
                      f.text().then((t) => setRawMarks(t)).catch(() => {});
                    }
                  }}
                  className="sr-only"
                />
                <div className="inline-flex items-center gap-1.5 font-semibold text-[var(--ink)]">
                  <IconUpload className="w-3.5 h-3.5 text-[var(--accent)]" />
                  <span>{marksFile ? marksFile.name : "Upload Marks Sheet or Photo"}</span>
                </div>
                <div className="text-[11px] text-[var(--muted)] mt-1">
                  Columns: usn, assessment, max_marks, marks — or lines like &quot;021 18&quot; / &quot;034 AB&quot;
                </div>
              </label>

              {marksPhotoUrl && (
                <div className="editorial-soft p-2.5 space-y-1.5">
                  <div className="text-[11px] font-semibold text-[var(--ink)]">Uploaded Marks Photo Preview</div>
                  <img
                    src={marksPhotoUrl}
                    alt="Marks sheet"
                    className="w-full max-h-36 object-contain rounded-lg border border-[var(--border)] bg-[var(--bg-surface)]"
                  />
                </div>
              )}

              <div className="flex items-center justify-between text-[11px]">
                <button
                  type="button"
                  onClick={() => setShowMarksPaste((v) => !v)}
                  className="text-[var(--accent)] font-semibold hover:underline"
                >
                  {showMarksPaste ? "Hide Notepad / OCR Text Box" : "+ Paste .txt / Verify Photo Transcription"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setMarksFile(null);
                    if (marksFileInputRef.current) marksFileInputRef.current.value = "";
                    setRawMarks("001 44\n002 39\n003\n004 A");
                    setShowMarksPaste(true);
                  }}
                  className="text-[var(--muted)] hover:text-[var(--ink)] font-medium"
                >
                  Sample TXT
                </button>
              </div>

              {(showMarksPaste || marksPhotoUrl || rawMarks) && (
                <div className="claude-terminal p-3 space-y-1">
                  <div className="text-[10.5px] text-[#98989D]">
                    USN Score lines (blank stays Not Submitted; A/AB = Absent)
                  </div>
                  <textarea
                    rows={3}
                    value={rawMarks}
                    onChange={(e) => setRawMarks(e.target.value)}
                    className="w-full bg-transparent text-[var(--ink-code)] outline-none resize-none text-xs"
                    placeholder={"001 44\n002 39\n003\n004 A"}
                  />
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <button type="button" onClick={handlePreviewDraftMarks} className="btn-primary !min-h-[38px] !py-1.5 !text-xs">
                  Parse &amp; Verify Draft
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
                    if (!marksFile) return setToast({ msg: "Select a CSV or Excel sheet with assessment column first.", type: "error" });
                    const fd = new FormData();
                    fd.append("file", marksFile);
                    const prev = await api(`/marks/preview?course_id=${selectedCourseId}`, {
                      method: "POST",
                      body: fd,
                    }).catch((e) => {
                      setToast({ msg: e.message, type: "error" });
                      return null;
                    });
                    if (prev) {
                      setMarksSheetPreview(prev);
                      setMarksPreview(null);
                    }
                  }}
                  className="btn-outline !min-h-[38px] !py-1.5 !text-xs"
                >
                  Preview Matrix Sheet
                </button>
              </div>

              {assessment && !assessment.is_published && (
                <button type="button" onClick={handlePublish} className="btn-outline w-full !min-h-[36px] !py-1 !text-xs">
                  Publish &quot;{assessment.title}&quot; to Course Matrix &amp; Students
                </button>
              )}
            </div>
          </div>

          {/* Draft / Multi-Format Marks Preview & Ambiguity Resolver */}
          {marksPreview && (
            <div className="editorial-card p-5 space-y-3 text-xs animate-reveal">
              <div className="flex flex-wrap justify-between items-center gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-[16px] font-semibold tracking-tight text-[var(--ink)]">
                    Review Parsed Marks ({assessment?.title})
                  </h3>
                  <span className="pill pill-neutral font-mono">{marksPreview.source_type || "txt"}</span>
                  <span className="pill pill-lilac font-mono tabular-nums">Max: {marksPreview.max_marks}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setMarksPreview(null)}
                  className="text-[var(--muted)] hover:text-[var(--ink)] font-medium"
                >
                  Close
                </button>
              </div>

              {marksPreview.requires_transcription && (
                <div className="p-3 rounded-xl bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)] border border-[var(--cream-warn-ink)]/25">
                  Photo validated via Pillow ({marksPreview.ocr_provider}). Local Tesseract is not installed — type or confirm visible marks above and click Parse &amp; Verify Draft again.
                </div>
              )}

              {(marksPreview.errors?.length > 0 || marksPreview.duplicates?.length > 0) && (
                <div className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 space-y-1">
                  <div className="font-semibold">Commit Blocked — Validation Errors:</div>
                  {[...(marksPreview.errors || []), ...(marksPreview.duplicates || [])].map((err, i) => (
                    <div key={i} className="font-mono text-[11px]">
                      • Line {err.line} ({err.token || "Row"}): {err.error}
                    </div>
                  ))}
                </div>
              )}

              {marksPreview.ambiguous?.map((a) => (
                <div
                  key={a.source_token}
                  className="p-3 rounded-xl bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)] border border-[var(--cream-warn-ink)]/25 flex flex-wrap justify-between items-center gap-2"
                >
                  <span>
                    Ambiguous suffix <code className="font-mono font-semibold">{a.source_token}</code> (score:{" "}
                    {a.score ?? a.proposed_status})
                  </span>
                  <select
                    value={marksResolutions[a.source_token] || ""}
                    onChange={(e) => setMarksResolutions({ ...marksResolutions, [a.source_token]: Number(e.target.value) })}
                    className="field-select !w-auto !min-h-[32px] !py-1 !text-xs"
                  >
                    <option value="">Choose exact student...</option>
                    {a.candidates.map((c) => (
                      <option key={c.student_id} value={c.student_id}>
                        {c.usn} — {c.name}
                      </option>
                    ))}
                  </select>
                </div>
              ))}

              {marksPreview.rows?.length > 0 && (
                <div className="max-h-44 overflow-auto border border-[var(--border)] rounded-xl">
                  <table className="data-table text-xs">
                    <thead>
                      <tr>
                        <th>USN</th>
                        <th>Name</th>
                        <th>Score</th>
                        <th>Status (Blank ≠ 0)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {marksPreview.rows.map((r, i) => (
                        <tr key={i}>
                          <td className="font-mono font-semibold tabular-nums">{r.usn}</td>
                          <td>{r.name}</td>
                          <td className="font-mono tabular-nums">{r.score ?? "—"}</td>
                          <td>
                            <span
                              className={`pill ${
                                r.status === "Not Submitted"
                                  ? "pill-amber"
                                  : r.status === "Absent"
                                  ? "pill-red"
                                  : "pill-green"
                              }`}
                            >
                              {r.status}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <button
                type="button"
                disabled={
                  (marksPreview.errors?.length || 0) > 0 ||
                  (marksPreview.duplicates?.length || 0) > 0 ||
                  (marksPreview.ambiguous || []).some((a) => !marksResolutions[a.source_token]) ||
                  ((marksPreview.rows?.length || 0) === 0 && (marksPreview.ambiguous?.length || 0) === 0)
                }
                onClick={async () => {
                  try {
                    const res = await api(`/marks-imports/${marksPreview.preview_id}/commit`, {
                      method: "POST",
                      body: { resolutions: marksResolutions, idempotency_key: `mk-${marksPreview.preview_id}-${Date.now()}` },
                    });
                    setToast({
                      msg: `Committed ${res.committed_count} mark(s). Blanks preserved as Not Submitted.`,
                      type: "success",
                    });
                    setMarksPreview(null);
                    setMarksFile(null);
                    if (marksFileInputRef.current) marksFileInputRef.current.value = "";
                    setRawMarks("");
                    loadAll();
                  } catch (e2) {
                    setToast({ msg: e2.message, type: "error" });
                  }
                }}
                className="btn-ink"
              >
                Commit Marks Draft
              </button>
            </div>
          )}

          {/* Direct Multi-Assessment CSV / Excel Sheet Preview */}
          {marksSheetPreview && (
            <div className="editorial-card p-5 space-y-3 text-xs animate-reveal">
              <div className="flex flex-wrap justify-between items-center gap-2">
                <h3 className="text-[16px] font-semibold tracking-tight text-[var(--ink)]">
                  Multi-Assessment Sheet Preview
                </h3>
                <div className="flex flex-wrap gap-2">
                  {marksSheetPreview.errors?.length > 0 && (
                    <button
                      type="button"
                      onClick={() => downloadErrorsCsv(marksSheetPreview.errors, "marks_import_errors.csv")}
                      className="btn-outline !min-h-[32px] !py-1 !px-3"
                    >
                      <IconDownload className="w-3.5 h-3.5" />
                      <span>Download Error Report</span>
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={!marksSheetPreview.valid_rows}
                    onClick={async () => {
                      if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
                      try {
                        const res = await api(`/marks/commit?course_id=${selectedCourseId}`, {
                          method: "POST",
                          body: marksSheetPreview.valid_records,
                        });
                        setToast({ msg: `Committed ${res.imported} new, ${res.updated} updated marks.`, type: "success" });
                        setMarksSheetPreview(null);
                        setMarksFile(null);
                        if (marksFileInputRef.current) marksFileInputRef.current.value = "";
                        loadAll();
                      } catch (e2) {
                        setToast({ msg: e2.message || "Failed to commit marks sheet.", type: "error" });
                      }
                    }}
                    className="btn-ink !min-h-[32px] !py-1 !px-3"
                  >
                    Commit {marksSheetPreview.valid_rows} Valid Rows
                  </button>
                </div>
              </div>
              <div className="text-[var(--muted)] tabular-nums">
                Valid: {marksSheetPreview.valid_rows} / {marksSheetPreview.total_rows} (Rejected:{" "}
                {marksSheetPreview.rejected_rows}, Duplicates: {marksSheetPreview.duplicate_rows})
              </div>
              {marksSheetPreview.errors?.length > 0 && (
                <div className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 max-h-28 overflow-y-auto">
                  {marksSheetPreview.errors.map((err, i) => (
                    <div key={i} className="font-mono text-[11px]">
                      Row {err.row} ({err.usn}): {err.error}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Course Marks Matrix & CIE Overview */}
          <div className="editorial-card overflow-hidden min-w-0">
            <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">
                  Course Marks Matrix &amp; CIE Overview
                </h2>
                <p className="text-[11px] text-[var(--muted)] mt-0.5">
                  Aggregated assessment scores and continuous internal evaluation (CIE) • Click any score to edit or appeal
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="pill pill-neutral font-mono tabular-nums">
                  {matrix.assessments.length} Assessments
                </span>
                {matrix.assessments.map((an) => (
                  <button
                    key={an}
                    type="button"
                    onClick={() =>
                      api(`/courses/${selectedCourseId}/marks/lock?assessment_name=${encodeURIComponent(an)}`, {
                        method: "POST",
                      })
                        .then(() => {
                          setToast({ msg: `Locked ${an}`, type: "success" });
                          loadAll();
                        })
                        .catch((e) => setToast({ msg: e.message, type: "error" }))
                    }
                    className="btn-outline !min-h-[30px] !py-1 !px-3 !text-[11px]"
                  >
                    <IconLock className="w-3 h-3" />
                    <span>Lock {an}</span>
                  </button>
                ))}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="data-table text-xs">
                <thead>
                  <tr>
                    <th>USN</th>
                    <th>Student Name</th>
                    {matrix.assessments.map((an) => (
                      <th key={an}>{an}</th>
                    ))}
                    <th className="w-36">CIE %</th>
                    <th>Rank</th>
                    <th>Standing</th>
                  </tr>
                </thead>
                <tbody>
                  {matrix.rows.map((r) => (
                    <tr key={r.student_id}>
                      <td className="font-mono font-semibold whitespace-nowrap tabular-nums">{r.usn}</td>
                      <td className="font-medium whitespace-nowrap">{r.name}</td>
                      {matrix.assessments.map((an) => {
                        const cell = r.cells?.[an];
                        const isAb = cell === "AB";
                        const isLocked = Boolean(r.locked?.[an]);
                        return (
                          <td key={an} className="whitespace-nowrap">
                            {r.mark_ids?.[an] ? (
                              <button
                                type="button"
                                onClick={() =>
                                  setEditCell({
                                    markId: r.mark_ids[an],
                                    usn: r.usn,
                                    assessment: an,
                                    value: "",
                                    reason: "",
                                    locked: isLocked,
                                  })
                                }
                                className={`inline-flex items-center gap-1 hover:text-[var(--accent)] transition-colors ${
                                  isAb
                                    ? "pill pill-red"
                                    : "font-mono font-medium tabular-nums underline decoration-dotted underline-offset-4"
                                }`}
                              >
                                <span>{cell || "—"}</span>
                                {isLocked && (
                                  <span className="inline-flex items-center gap-0.5 text-[10px] text-[var(--muted)]">
                                    <IconLock className="w-3 h-3" />
                                    <span>(Locked)</span>
                                  </span>
                                )}
                              </button>
                            ) : (
                              "—"
                            )}
                          </td>
                        );
                      })}
                      <td>
                        {r.cie_pct !== null ? (
                          <div className="space-y-1">
                            <div className="font-mono font-semibold tabular-nums">{r.cie_pct}%</div>
                            <div className="h-1.5 w-24 rounded-full bg-[var(--bg-card-tint)] overflow-hidden">
                              <div
                                className={`h-full rounded-full ${
                                  r.low_cie ? "bg-[var(--pink-err-ink)]" : "bg-[var(--mint-ink)]"
                                }`}
                                style={{ width: `${Math.min(100, r.cie_pct)}%` }}
                              />
                            </div>
                          </div>
                        ) : (
                          <span className="text-[var(--muted)]">No Scored Tests</span>
                        )}
                      </td>
                      <td className="font-mono tabular-nums">#{r.rank || "—"}</td>
                      <td>
                        {r.low_cie ? (
                          <span className="pill pill-red">Low CIE</span>
                        ) : (
                          <span className="pill pill-green">On Track</span>
                        )}
                      </td>
                    </tr>
                  ))}
                  {matrix.rows.length === 0 && (
                    <tr>
                      <td colSpan={matrix.assessments.length + 5} className="text-center text-[var(--muted)] py-8">
                        No marks data recorded yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {editCell && (
            <form
              onSubmit={submitCellChange}
              className="editorial-card p-4 border-[var(--accent)]/35 bg-[var(--accent-soft)] space-y-3 text-xs"
            >
              <div className="font-semibold text-[var(--ink)]">
                {editCell.locked ? "Submit HOD Correction Request" : "Edit Unlocked Mark"} — {editCell.usn} ({editCell.assessment})
              </div>
              <div className="grid sm:grid-cols-3 gap-2">
                <input
                  required
                  value={editCell.value}
                  onChange={(e) => setEditCell({ ...editCell, value: e.target.value })}
                  placeholder={editCell.locked ? "Requested marks" : "Score or AB"}
                  className="field-input tabular-nums"
                />
                <input
                  required
                  value={editCell.reason}
                  onChange={(e) => setEditCell({ ...editCell, reason: e.target.value })}
                  placeholder="Mandatory reason"
                  className="field-input sm:col-span-2"
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <button type="submit" className="btn-primary !min-h-[34px] !py-1 !text-xs">
                  Save Change
                </button>
                <button
                  type="button"
                  onClick={() => setEditCell(null)}
                  className="btn-outline !min-h-[34px] !py-1 !text-xs"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          <div className="editorial-card overflow-hidden min-w-0">
            <div className="px-5 py-3.5 border-b border-[var(--border)] text-[15px] font-semibold tracking-tight text-[var(--ink)]">
              Marks Audit Trail
            </div>
            <div className="overflow-x-auto">
              <table className="data-table text-xs">
                <thead>
                  <tr>
                    <th>USN</th>
                    <th>Assessment</th>
                    <th>Old → New</th>
                    <th>Original Preserved</th>
                    <th>Approved By</th>
                  </tr>
                </thead>
                <tbody>
                  {markAudit.map((l) => (
                    <tr key={l.log_id}>
                      <td className="font-mono tabular-nums whitespace-nowrap">{l.usn}</td>
                      <td>{l.assessment_name}</td>
                      <td className="font-mono tabular-nums whitespace-nowrap">
                        {l.old_marks ?? "AB"} → <strong>{l.new_marks ?? "AB"}</strong>
                      </td>
                      <td className="font-mono tabular-nums">{l.original_marks ?? "—"}</td>
                      <td>{l.approved_by || l.editor_name}</td>
                    </tr>
                  ))}
                  {markAudit.length === 0 && (
                    <tr>
                      <td colSpan={5} className="text-center text-[var(--muted)] py-6">
                        No mark corrections recorded.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Advisories & Closed-Loop Interventions */}
      {tab === "advisories" && (
        <div
          id="academics-panel-advisories"
          role="tabpanel"
          aria-labelledby="academics-tab-advisories"
          className="space-y-5"
        >
          <div className="grid lg:grid-cols-2 gap-5">
            <div className="editorial-card p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="text-xs space-y-2 min-w-0">
                <div className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">
                  Cohort Distribution
                </div>
                <div className="text-[var(--muted)]">Safe / Advisory / Critical tiers</div>
                <div className="flex flex-wrap gap-1.5 pt-1 tabular-nums">
                  <span className="pill pill-green">{tierCounts[0]} Safe</span>
                  <span className="pill pill-amber">{tierCounts[1]} Advisory</span>
                  <span className="pill pill-red">{tierCounts[2]} Critical</span>
                </div>
              </div>
              <div className="w-36 h-36 shrink-0">
                <Doughnut
                  key={`doughnut-${resolvedTheme}`}
                  data={{
                    labels: ["Safe", "Advisory", "Critical"],
                    datasets: [
                      {
                        data: tierCounts,
                        backgroundColor: [chartColors.safe, chartColors.advisory, chartColors.critical],
                        borderColor: chartColors.surface,
                        borderWidth: 2,
                      },
                    ],
                  }}
                  options={{
                    maintainAspectRatio: false,
                    plugins: {
                      legend: { display: false },
                      tooltip: {
                        backgroundColor: chartColors.tooltipBg,
                        titleColor: chartColors.tooltipInk,
                        bodyColor: chartColors.tooltipInk,
                        borderColor: chartColors.border,
                        borderWidth: 1,
                      },
                    },
                  }}
                />
              </div>
            </div>

            <div className="editorial-card p-5">
              <div className="text-[17px] font-semibold tracking-tight text-[var(--ink)] mb-3">
                Attendance Trend
              </div>
              <div className="h-36">
                <Line
                  key={`line-${resolvedTheme}`}
                  data={{
                    labels: trend.labels || [],
                    datasets: [
                      {
                        label: "Attendance %",
                        data: trend.values || [],
                        borderColor: chartColors.accent,
                        backgroundColor: chartColors.accentFill,
                        fill: true,
                        pointBackgroundColor: chartColors.accent,
                        pointBorderColor: chartColors.surface,
                        pointBorderWidth: 1.5,
                        tension: 0.3,
                      },
                    ],
                  }}
                  options={{
                    maintainAspectRatio: false,
                    plugins: {
                      legend: { display: false },
                      tooltip: {
                        backgroundColor: chartColors.tooltipBg,
                        titleColor: chartColors.tooltipInk,
                        bodyColor: chartColors.tooltipInk,
                        borderColor: chartColors.border,
                        borderWidth: 1,
                      },
                    },
                    scales: {
                      x: {
                        ticks: { color: chartColors.muted, font: { size: 11 } },
                        grid: { color: chartColors.grid },
                      },
                      y: {
                        min: 0,
                        max: 100,
                        ticks: { color: chartColors.muted, font: { size: 11 } },
                        grid: { color: chartColors.grid },
                      },
                    },
                  }}
                />
              </div>
            </div>
          </div>

          {editingAdv && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!String(editingAdv.text || "").trim()) {
                  return setToast({ msg: "Advisory message cannot be empty.", type: "error" });
                }
                try {
                  await api(`/advisories/${editingAdv.advisory_id}/approve`, {
                    method: "POST",
                    body: { final_message: editingAdv.text },
                  });
                  setToast({ msg: `Approved advisory for ${editingAdv.usn}. Visible to student.`, type: "success" });
                  setEditingAdv(null);
                  loadAll();
                } catch (err) {
                  setToast({ msg: err.message || "Failed to approve advisory.", type: "error" });
                }
              }}
              className="editorial-card p-5 border-[var(--accent)]/35 bg-[var(--accent-soft)] space-y-3 text-xs"
            >
              <div className="font-semibold text-[15px] text-[var(--ink)]">
                Edit &amp; Explicitly Approve Advisory — {editingAdv.name}
              </div>
              <textarea
                rows={6}
                value={editingAdv.text}
                onChange={(e) => setEditingAdv({ ...editingAdv, text: e.target.value })}
                className="field-textarea font-mono"
              />
              <div className="flex flex-wrap gap-2">
                <button type="submit" className="btn-primary">
                  Approve &amp; Publish
                </button>
                <button type="button" onClick={() => setEditingAdv(null)} className="btn-outline">
                  Close
                </button>
              </div>
            </form>
          )}

          {invTarget && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
                try {
                  await api("/interventions", {
                    method: "POST",
                    body: {
                      student_id: invTarget.student_id,
                      course_id: selectedCourseId,
                      issue: (invTarget.reasons || ["Risk"]).join("; ").slice(0, 200),
                      risk_level: invTarget.risk_level || "Yellow",
                      action: invAction,
                      assigned_to: invAssignee,
                      due_date: invDue,
                    },
                  });
                  setToast({ msg: `Assigned mentor follow-up for ${invTarget.usn}.`, type: "success" });
                  setInvTarget(null);
                  loadAll();
                } catch (err) {
                  setToast({ msg: err.message || "Failed to create intervention.", type: "error" });
                }
              }}
              className="editorial-card p-5 bg-[var(--bg-soft)] space-y-3 text-xs"
            >
              <div className="font-semibold text-[var(--ink)]">
                Assign Actionable Follow-Up — {invTarget.name}
              </div>
              <div className="grid sm:grid-cols-3 gap-2">
                <input required value={invAction} onChange={(e) => setInvAction(e.target.value)} className="field-input" />
                <input required value={invAssignee} onChange={(e) => setInvAssignee(e.target.value)} className="field-input" />
                <input required type="date" value={invDue} onChange={(e) => setInvDue(e.target.value)} className="field-input tabular-nums" />
              </div>
              <div className="flex flex-wrap gap-2">
                <button type="submit" className="btn-ink">
                  Create Task
                </button>
                <button type="button" onClick={() => setInvTarget(null)} className="btn-outline">
                  Cancel
                </button>
              </div>
            </form>
          )}

          <div className="editorial-card overflow-hidden min-w-0">
            <div className="px-5 py-3.5 border-b border-[var(--border)] text-[17px] font-semibold tracking-tight text-[var(--ink)]">
              Explainable Flagged Students
            </div>
            <div className="overflow-x-auto">
              <table className="data-table text-xs">
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Standing &amp; 75% Math</th>
                    <th>Rule Triggers</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {flagged.map((f) => {
                    const calc = calcClassesNeeded(f.attended || 0, f.total_classes || 0, 75);
                    return (
                      <tr key={f.student_id}>
                        <td className="whitespace-nowrap">
                          <div className="font-mono font-semibold tabular-nums">{f.usn}</div>
                          <div>{f.name}</div>
                        </td>
                        <td className="font-mono tabular-nums space-y-0.5 whitespace-nowrap">
                          <div>
                            Att {f.attendance_pct ?? "—"}% • CIE {f.cie_pct ?? "—"}%
                          </div>
                          {calc && (
                            <div className="text-[11px] text-[var(--accent)]">
                              {calc.status === "need"
                                ? `Needs ${calc.needed} consecutive classes`
                                : `Buffer: can miss ${calc.canMiss}`}
                            </div>
                          )}
                        </td>
                        <td>
                          <div className="flex flex-wrap gap-1">
                            {(f.explain || []).map((ex, i) => (
                              <span key={i} className="pill pill-neutral tabular-nums">
                                {ex.rule}: {ex.value} (req {ex.threshold})
                              </span>
                            ))}
                          </div>
                        </td>
                        <td>
                          <div className="flex flex-wrap gap-1.5">
                            <button
                              type="button"
                              onClick={async () => {
                                if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
                                try {
                                  const r = await api("/advisories/generate", {
                                    method: "POST",
                                    body: { student_id: f.student_id, course_id: selectedCourseId },
                                  });
                                  setEditingAdv({
                                    advisory_id: r.advisory_id,
                                    usn: f.usn,
                                    name: f.name,
                                    text: r.ai_draft,
                                  });
                                  loadAll();
                                } catch (err) {
                                  setToast({ msg: err.message || "Failed to generate advisory draft.", type: "error" });
                                }
                              }}
                              className="btn-outline !min-h-[30px] !py-1 !px-2.5 !text-[11px]"
                            >
                              <IconSparkles className="w-3 h-3" />
                              <span>Draft</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setInvTarget(f)}
                              className="btn-ink !min-h-[30px] !py-1 !px-2.5 !text-[11px]"
                            >
                              Intervene
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                  {flagged.length === 0 && (
                    <tr>
                      <td colSpan={4} className="text-center text-[var(--muted)] py-6">
                        No flagged students.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className="grid lg:grid-cols-2 gap-5 text-xs">
            <div className="editorial-card p-5 space-y-3 min-w-0">
              <div className="text-[17px] font-semibold tracking-tight text-[var(--ink)] tabular-nums">
                Intervention Tracker ({interventions.length})
              </div>
              {interventions.map((inv) => (
                <div key={inv.intervention_id} className="editorial-soft p-3 space-y-2">
                  <div className="flex flex-wrap justify-between gap-2 font-semibold text-[var(--ink)] tabular-nums">
                    <span>
                      {inv.usn} — {inv.action}
                    </span>
                    <span className="text-[var(--muted)]">Due {inv.due_date || "—"}</span>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <select
                      aria-label={`Intervention status for ${inv.usn}`}
                      value={inv.status}
                      onChange={async (e) => {
                        try {
                          await api(`/interventions/${inv.intervention_id}`, {
                            method: "PATCH",
                            body: { status: e.target.value },
                          });
                          loadAll();
                        } catch (err) {
                          setToast({ msg: err.message || "Failed to update status.", type: "error" });
                        }
                      }}
                      className="field-select !min-h-[34px] !py-1"
                    >
                      {["Pending", "In Progress", "Completed"].map((s) => (
                        <option key={s}>{s}</option>
                      ))}
                    </select>
                    <select
                      aria-label={`Intervention outcome for ${inv.usn}`}
                      value={inv.outcome || "Pending"}
                      onChange={async (e) => {
                        try {
                          await api(`/interventions/${inv.intervention_id}`, {
                            method: "PATCH",
                            body: { outcome: e.target.value },
                          });
                          loadAll();
                        } catch (err) {
                          setToast({ msg: err.message || "Failed to update outcome.", type: "error" });
                        }
                      }}
                      className="field-select !min-h-[34px] !py-1"
                    >
                      {["Pending", "Attendance improved", "No improvement", "Escalated"].map((o) => (
                        <option key={o}>{o}</option>
                      ))}
                    </select>
                  </div>
                </div>
              ))}
              {interventions.length === 0 && (
                <div className="text-[var(--muted)]">No interventions assigned.</div>
              )}
            </div>

            <div className="editorial-card p-5 space-y-3 min-w-0">
              <div className="text-[17px] font-semibold tracking-tight text-[var(--ink)] tabular-nums">
                Advisories ({advisories.length})
              </div>
              {advisories.map((a) => (
                <div key={a.advisory_id} className="editorial-soft p-3 space-y-1.5">
                  <div className="flex flex-wrap justify-between items-center gap-2">
                    <span className="font-semibold text-[var(--ink)] tabular-nums">
                      {a.student_name} ({a.usn})
                    </span>
                    <span className={`pill ${a.faculty_approved ? "pill-green" : "pill-amber"}`}>
                      {a.faculty_approved ? "Approved" : "Draft"}
                    </span>
                  </div>
                  <div className="whitespace-pre-wrap text-[var(--ink-body)] leading-relaxed">
                    {a.final_message || a.ai_draft}
                  </div>
                </div>
              ))}
              {advisories.length === 0 && (
                <div className="text-[var(--muted)]">No advisories generated yet.</div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: Opt-In Parent / Student Outreach */}
      {tab === "outreach" && (
        <div
          id="academics-panel-outreach"
          role="tabpanel"
          aria-labelledby="academics-tab-outreach"
          className="grid lg:grid-cols-2 gap-5 text-xs"
        >
          <div className="editorial-card p-5 space-y-3 min-w-0">
            <div className="text-[17px] font-semibold tracking-tight text-[var(--ink)] tabular-nums">
              Select Flagged Recipients ({selectedIds.length})
            </div>
            <div className="max-h-72 overflow-y-auto space-y-1.5">
              {flagged.map((f) => (
                <label
                  key={f.student_id}
                  className="editorial-soft p-2.5 flex items-center justify-between gap-2 cursor-pointer"
                >
                  <span className="tabular-nums">
                    <strong className="font-mono">{f.usn}</strong> — {f.name} ({f.attendance_pct ?? "—"}%)
                  </span>
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(f.student_id)}
                    onChange={() =>
                      setSelectedIds((p) =>
                        p.includes(f.student_id) ? p.filter((x) => x !== f.student_id) : [...p, f.student_id]
                      )
                    }
                    className="w-4 h-4 accent-[var(--accent)] cursor-pointer shrink-0"
                  />
                </label>
              ))}
              {flagged.length === 0 && (
                <div className="text-[var(--muted)] py-4">No flagged students in this course.</div>
              )}
            </div>
          </div>

          <div className="editorial-card p-5 space-y-3 min-w-0">
            <div className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">
              Per-Recipient Verified Composer
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <select
                aria-label="Outreach channel"
                value={channel}
                onChange={(e) => setChannel(e.target.value)}
                className="field-select"
              >
                <option value="whatsapp">WhatsApp API</option>
                <option value="click_to_chat">Click-to-Chat</option>
                <option value="in_app">In-App</option>
              </select>
              <select
                aria-label="Recipient type"
                value={recipientType}
                onChange={(e) => setRecipientType(e.target.value)}
                className="field-select"
              >
                <option value="guardian">Verified Guardian</option>
                <option value="student">Student</option>
              </select>
              <select
                aria-label="Outreach purpose"
                value={purpose}
                onChange={(e) => setPurpose(e.target.value)}
                className="field-select"
              >
                <option value="attendance">Attendance</option>
                <option value="marks">Marks (Opt-in)</option>
                <option value="general">Check-In</option>
              </select>
            </div>
            <textarea
              rows={3}
              value={customMsg}
              onChange={(e) => setCustomMsg(e.target.value)}
              placeholder="Optional message text (non-sensitive defaults used if blank)"
              className="field-textarea"
            />
            <button
              type="button"
              onClick={async () => {
                if (!selectedIds.length) return setToast({ msg: "Select students on the left first.", type: "error" });
                setSendResult(null);
                setDraft(
                  await api("/messages/drafts", {
                    method: "POST",
                    body: {
                      channel,
                      purpose,
                      recipient_type: recipientType,
                      student_ids: selectedIds,
                      message_text: customMsg.trim() || undefined,
                    },
                  }).catch((e) => {
                    setToast({ msg: e.message, type: "error" });
                    return null;
                  })
                );
              }}
              className="btn-primary"
            >
              <IconSend className="w-3.5 h-3.5" />
              <span>Preview Individual Messages</span>
            </button>

            {draft && (
              <div className="space-y-2 pt-2 border-t border-[var(--border)]">
                {draft.omitted?.length > 0 && (
                  <div className="p-2.5 rounded-lg bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)] border border-[var(--cream-warn-ink)]/25">
                    Omitted: {draft.omitted.map((o) => `${o.usn || o.student_id} (${o.reason})`).join("; ")}
                  </div>
                )}
                {draft.previews?.map((p) => (
                  <div key={p.delivery_id} className="editorial-soft p-2.5 space-y-1">
                    <div className="font-semibold text-[var(--ink)]">{p.recipient_label}</div>
                    <div className="text-[var(--ink-body)]">{p.rendered_text}</div>
                    {p.click_to_chat_url && (
                      <a
                        href={p.click_to_chat_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-[var(--accent)] font-semibold hover:underline inline-block"
                      >
                        Open Click-to-Chat
                      </a>
                    )}
                  </div>
                ))}
                <button
                  type="button"
                  disabled={!draft.previews?.length}
                  onClick={async () => {
                    try {
                      const res = await api(`/messages/drafts/${draft.campaign_id}/approve-send`, { method: "POST" });
                      setSendResult(res);
                      setToast({ msg: `Dispatched (${res.mode})`, type: "success" });
                    } catch (err) {
                      setToast({ msg: err.message || "Failed to send campaign.", type: "error" });
                    }
                  }}
                  className="btn-ink w-full"
                >
                  {draft.button_label}
                </button>
              </div>
            )}

            {sendResult && (
              <div className="space-y-1.5 pt-2 border-t border-[var(--border)]">
                {sendResult.deliveries.map((d) => (
                  <div key={d.delivery_id} className="flex justify-between items-center editorial-soft p-2">
                    <span className="pill pill-lilac">{d.status}</span>
                    <button
                      type="button"
                      onClick={async () => {
                        try {
                          const r = await api(`/messages/deliveries/${d.delivery_id}/retry`, { method: "POST" });
                          setToast({
                            msg: r.retried ? `Retried #${d.delivery_id}` : `Already ${r.status}`,
                            type: "success",
                          });
                        } catch (err) {
                          setToast({ msg: err.message || "Retry failed.", type: "error" });
                        }
                      }}
                      className="btn-outline !min-h-[28px] !py-0.5 !px-2.5 !text-[10px]"
                    >
                      Safe Retry
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* Course WhatsApp Queue */}
            <div className="pt-4 border-t border-[var(--border)] space-y-2.5">
              <div className="flex flex-wrap justify-between items-center gap-2">
                <span className="font-semibold text-[var(--ink)] tabular-nums">
                  Simulated Course WhatsApp Queue ({waQueue.length})
                </span>
                <button
                  type="button"
                  onClick={async () => {
                    if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
                    const sid = Number(waStudentId || flagged[0]?.student_id);
                    if (!sid) return setToast({ msg: "Select or have a flagged student first.", type: "error" });
                    try {
                      await api("/whatsapp/draft", {
                        method: "POST",
                        body: { student_id: sid, course_id: selectedCourseId },
                      });
                      setToast({ msg: "Queued simulated WhatsApp draft.", type: "success" });
                      loadAll();
                    } catch (err) {
                      setToast({ msg: err.message || "Failed to queue WhatsApp draft.", type: "error" });
                    }
                  }}
                  className="btn-outline !min-h-[30px] !py-0.5 !px-3"
                >
                  Queue Draft
                </button>
              </div>
              <div className="space-y-1.5 max-h-48 overflow-y-auto">
                {waQueue.map((w) => (
                  <div key={w.message_id} className="editorial-soft p-2.5 space-y-1.5">
                    <div className="flex flex-wrap justify-between items-center gap-2">
                      <span className="font-semibold text-[var(--ink)] tabular-nums">
                        {w.usn} — {w.student_name}
                      </span>
                      <span className="pill pill-neutral">
                        {w.status} {w.parent_opt_in ? "" : "(Opt-Out)"}
                      </span>
                    </div>
                    <div className="flex gap-1.5 flex-wrap">
                      {w.status === "Draft" && (
                        <button
                          type="button"
                          onClick={() =>
                            api(`/whatsapp/${w.message_id}/approve`, { method: "POST" })
                              .then(loadAll)
                              .catch((e) => setToast({ msg: e.message || "Failed to approve.", type: "error" }))
                          }
                          className="btn-ink !min-h-[26px] !py-0.5 !px-2.5 !text-[10px]"
                        >
                          Approve
                        </button>
                      )}
                      {w.status === "Approved" && (
                        <button
                          type="button"
                          onClick={() =>
                            api(`/whatsapp/${w.message_id}/send`, { method: "POST" })
                              .then(loadAll)
                              .catch((e) => setToast({ msg: e.message, type: "error" }))
                          }
                          className="btn-primary !min-h-[26px] !py-0.5 !px-2.5 !text-[10px]"
                        >
                          Send
                        </button>
                      )}
                      {w.parent_opt_in && (
                        <button
                          type="button"
                          onClick={() =>
                            api(`/whatsapp/${w.message_id}/opt-out`, { method: "POST" })
                              .then(loadAll)
                              .catch((e) => setToast({ msg: e.message || "Failed to opt-out.", type: "error" }))
                          }
                          className="btn-outline !min-h-[26px] !py-0.5 !px-2.5 !text-[10px]"
                        >
                          Opt-Out
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: Private Notes & PYQs */}
      {tab === "resources" && (
        <div
          id="academics-panel-resources"
          role="tabpanel"
          aria-labelledby="academics-tab-resources"
          className="grid lg:grid-cols-2 gap-5 text-xs"
        >
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!selectedCourseId && !selectedOffering) {
                return setToast({ msg: "Select a course first.", type: "error" });
              }
              if (!resTitle.trim()) {
                return setToast({ msg: "Enter a resource title first.", type: "error" });
              }
              if (!resFile) {
                return setToast({ msg: "Choose a resource file to upload.", type: "error" });
              }
              const fd = new FormData();
              if (selectedOffering?.offering_id) fd.append("offering_id", String(selectedOffering.offering_id));
              if (selectedCourseId) fd.append("course_id", String(selectedCourseId));
              fd.append("semester", String(selectedCourse?.semester || 3));
              fd.append("subject_code", selectedCourse?.course_code || "1BAI305");
              fd.append("resource_type", resType);
              fd.append("title", resTitle.trim());
              if (resType === "question_paper") fd.append("exam_year", String(examYear));
              fd.append("file", resFile);
              try {
                await api("/resources", { method: "POST", body: fd });
                setResTitle("");
                setResFile(null);
                if (resFileInputRef.current) resFileInputRef.current.value = "";
                setToast({ msg: "Resource published.", type: "success" });
                loadAll();
              } catch (err) {
                setToast({ msg: err.message || "Failed to publish resource.", type: "error" });
              }
            }}
            className="editorial-card p-5 space-y-3 min-w-0"
          >
            <div className="text-[17px] font-semibold tracking-tight text-[var(--ink)] flex items-center gap-2">
              <IconFileText className="w-4 h-4 text-[var(--accent)]" />
              <span>Upload Notes / PYQ</span>
            </div>
            <input
              required
              aria-label="Resource title"
              value={resTitle}
              onChange={(e) => setResTitle(e.target.value)}
              placeholder="Title"
              className="field-input"
            />
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <select
                aria-label="Resource type"
                value={resType}
                onChange={(e) => setResType(e.target.value)}
                className="field-select"
              >
                <option value="notes">Notes</option>
                <option value="slides">Slides</option>
                <option value="question_paper">Question Paper</option>
                <option value="syllabus">Syllabus</option>
              </select>
              {resType === "question_paper" && (
                <input
                  type="number"
                  aria-label="Exam year"
                  value={examYear}
                  onChange={(e) => setExamYear(e.target.value)}
                  className="field-input tabular-nums"
                  required
                />
              )}
            </div>
            <input
              ref={resFileInputRef}
              type="file"
              accept=".pdf,.txt,.md,.csv,.doc,.docx,.ppt,.pptx,.xlsx,.png,.jpg,.jpeg,.webp"
              onChange={(e) => setResFile(e.target.files?.[0] || null)}
              required
              className="block w-full text-xs text-[var(--ink-body)] file:mr-2.5 file:py-1.5 file:px-3 file:rounded-full file:border file:border-[var(--border-strong)] file:text-xs file:font-medium file:bg-[var(--bg-surface)] file:text-[var(--ink)] hover:file:bg-[var(--bg-soft)] cursor-pointer"
            />
            <button type="submit" className="btn-primary">
              <IconUpload className="w-3.5 h-3.5" />
              <span>Upload Resource</span>
            </button>
          </form>

          <div className="editorial-card p-5 space-y-3 min-w-0">
            <div className="text-[17px] font-semibold tracking-tight text-[var(--ink)] tabular-nums">
              Course Repository ({resources.length})
            </div>
            <div className="space-y-2">
              {resources.map((r) => (
                <div key={r.resource_id} className="editorial-soft p-3 flex flex-wrap justify-between items-center gap-2">
                  <div className="min-w-0">
                    <div className="font-semibold text-[var(--ink)] truncate">{r.title}</div>
                    <div className="text-[var(--muted)]">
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
                    <IconDownload className="w-3.5 h-3.5" />
                    <span>Download</span>
                  </button>
                </div>
              ))}
              {resources.length === 0 && (
                <div className="text-[var(--muted)] py-4">No resources uploaded yet.</div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
