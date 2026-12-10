import { useEffect, useState } from "react";
import { ArcElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, LineElement, PointElement, Tooltip } from "chart.js";
import { Doughnut, Line } from "react-chartjs-2";
import { api, downloadBlob, downloadErrorsCsv } from "../api";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";

ChartJS.register(ArcElement, CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend);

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
  const { selectedCourseId, selectedOffering, selectedCourse } = useCourse();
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
  const [date] = useState(() => new Date().toISOString().slice(0, 10));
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
  const [invDue, setInvDue] = useState(() => new Date().toISOString().slice(0, 10));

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

  useEffect(() => {
    setTab(defaultTab);
  }, [defaultTab]);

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
    setMatrix(mtx || { assessments: [], class_average: null, rows: [] });
    setMarkAudit(aud || []);
    setAssessments(assList || []);
    if (assList?.length && !assessment) setAssessment(assList[0]);
    setFlagged(defs || []);
    setSummary(sum || []);
    setTrend(tr || { labels: [], values: [] });
    setAdvisories(advs || []);
    setInterventions(invs || []);
    setWaQueue(waList || []);
    if (defs?.length && !waStudentId) setWaStudentId(String(defs[0].student_id));
    setResources(resList || []);
  };

  useEffect(() => {
    loadAll();
  }, [selectedCourseId, selectedOffering?.offering_id]);

  const handleSaveBatch = async (e) => {
    e.preventDefault();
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
      const res = await api("/marks", { method: "POST", body: { course_id: selectedCourseId, assessment_name: batchAssName, max_marks: Number(batchMax), records: recs } });
      setToast({ msg: `Saved ${res.saved} mark(s) for ${batchAssName}.`, type: "success" });
      setBatchScores({});
      setBatchAbsent({});
      loadAll();
    } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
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
          body: { offering_id: selectedOffering.offering_id, title: title || batchAssName, date, assessment_type: "CIE", max_marks: Number(maxMarks || batchMax), weight: 1.0 },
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
    } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
  };

  const submitCellChange = async (e) => {
    e.preventDefault();
    if (!editCell) return;
    try {
      if (editCell.locked) {
        await api(`/marks/${editCell.markId}/correction-request`, { method: "POST", body: { requested_marks: Number(editCell.value), reason: editCell.reason } });
        setToast({ msg: `Correction request submitted to HOD for ${editCell.usn}.`, type: "success" });
      } else {
        const isAb = String(editCell.value).trim().toUpperCase() === "AB";
        await api(`/marks/${editCell.markId}`, { method: "PATCH", body: { marks_obtained: isAb ? null : Number(editCell.value), is_absent: isAb, reason: editCell.reason } });
        setToast({ msg: `Updated mark for ${editCell.usn}.`, type: "success" });
      }
      setEditCell(null);
      loadAll();
    } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
  };

  const handleCreateAssessment = async (e) => {
    e.preventDefault();
    if (!selectedOffering) return;
    try {
      const a = await api("/assessments", { method: "POST", body: { offering_id: selectedOffering.offering_id, title, date, assessment_type: "CIE", max_marks: Number(maxMarks), weight: 1.0 } });
      setAssessment(a);
      setAssessments((prev) => [...prev, a]);
      setToast({ msg: `Created Draft "${a.title}" (hidden from students until published).`, type: "success" });
    } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
  };

  const handlePublish = async () => {
    if (!assessment) return;
    try {
      await api(`/assessments/${assessment.assessment_id}/publish`, { method: "POST" });
      setAssessment({ ...assessment, is_published: true });
      setToast({ msg: `Published "${assessment.title}" to Student Portal.`, type: "success" });
      loadAll();
    } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
  };

  const tierCounts = ["Safe", "Advisory", "Critical"].map((st) => summary.filter((s) => s.attendance_status === st).length);

  return (
    <div className="space-y-6 animate-reveal">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-serif-display text-2xl sm:text-3xl font-normal">Marks, Advisories & Student Care</h1>
          <p className="text-xs text-[var(--muted)] mt-0.5">
            Class CIE Avg: {matrix.class_average !== null ? `${matrix.class_average}%` : "N/A"} • Flagged: {flagged.length}
          </p>
        </div>

        <div className="inline-flex flex-wrap gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs font-medium">
          {[
            { id: "marks", label: "Marks & Assessments" },
            { id: "advisories", label: "Advisories & Interventions" },
            { id: "outreach", label: "Parent Outreach" },
            { id: "resources", label: "Notes & PYQs" },
          ].map((t) => (
            <button key={t.id} type="button" onClick={() => setTab(t.id)} className={`px-3.5 py-1.5 rounded-full transition-colors ${tab === t.id ? "bg-[var(--ink)] text-white font-semibold" : "text-[var(--muted)]"}`}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* TAB 1: Internal Marks & CIE Management (Reference Photos 1 & 5 + 4-Format Upload) */}
      {tab === "marks" && (
        <div className="space-y-6">
          {/* Top Simple 2-Column Layout: Left = Manual Score + AB Entry, Right = Bulk/Smart Upload (CSV/Excel/.txt/Photo) */}
          <div className="grid lg:grid-cols-12 gap-5 items-start">
            {/* LEFT: Record Assessment Marks */}
            <form onSubmit={handleSaveBatch} className="lg:col-span-7 editorial-card overflow-hidden">
              <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-2">
                <span className="font-serif-display text-lg font-medium">Record Assessment Marks</span>
                <span className="text-xs text-[var(--muted)] font-mono">{matrix.rows.length} students enrolled</span>
              </div>

              <div className="p-4 border-b border-[var(--border)] bg-[var(--bg-soft)]/50 grid sm:grid-cols-12 gap-3 items-end">
                <div className="sm:col-span-5">
                  <label className="block text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1">Assessment Name</label>
                  <input required value={batchAssName} onChange={(e) => setBatchAssName(e.target.value)} className="field-input !min-h-[36px] !py-1 text-xs" placeholder="Test 1 / CIE-1" />
                </div>
                <div className="sm:col-span-4">
                  <label className="block text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1">Max Marks</label>
                  <input required type="number" min={1} step="0.5" value={batchMax} onChange={(e) => setBatchMax(e.target.value)} className="field-input !min-h-[36px] !py-1 text-xs font-mono" />
                </div>
                <div className="sm:col-span-3">
                  <button type="submit" className="btn-coral w-full !min-h-[36px] !py-1 !text-xs">Save Marks</button>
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
                          <td className="font-mono font-semibold whitespace-nowrap">{r.usn}</td>
                          <td className="font-medium">{r.name}</td>
                          <td>
                            <input
                              type="number"
                              min={0}
                              max={Number(batchMax) || undefined}
                              step="0.5"
                              disabled={isAb}
                              value={isAb ? "" : (batchScores[r.student_id] ?? "")}
                              onChange={(e) => setBatchScores({ ...batchScores, [r.student_id]: e.target.value })}
                              placeholder={isAb ? "AB" : "0"}
                              className="field-input !w-24 !min-h-[30px] !py-0.5 text-xs font-mono disabled:opacity-50"
                            />
                          </td>
                          <td className="text-center">
                            <input
                              type="checkbox"
                              aria-label={`Mark ${r.usn} absent`}
                              checked={isAb}
                              onChange={(e) => setBatchAbsent({ ...batchAbsent, [r.student_id]: e.target.checked })}
                              className="w-4 h-4 accent-[var(--coral)] cursor-pointer"
                            />
                          </td>
                        </tr>
                      );
                    })}
                    {matrix.rows.length === 0 && (
                      <tr><td colSpan={4} className="text-center text-[var(--muted)] py-8">No enrolled students in this course yet.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </form>

            {/* RIGHT: Bulk & Smart Marks Upload (CSV, Excel, .txt, Photo) */}
            <div className="lg:col-span-5 editorial-card p-5 space-y-3.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="font-serif-display text-lg font-medium">Bulk &amp; Smart Marks Upload</h2>
                  <p className="text-[11px] text-[var(--muted)]">CSV, Excel (.xlsx), .txt, Photo OCR, or paste — blanks never zeroed</p>
                </div>
                <button type="button" onClick={() => downloadBlob("/marks/template", "marks_template.csv")} className="text-[var(--coral)] font-semibold hover:underline shrink-0">
                  ↓ CSV Template
                </button>
              </div>

              <div className="flex flex-wrap gap-1.5 text-[10px]">
                {["CSV", "Excel (.xlsx)", ".txt List", "Photo (PNG/JPG)"].map((fmt) => (
                  <span key={fmt} className="pill pill-neutral">{fmt}</span>
                ))}
              </div>

              {/* Draft-First Assessment Target Controls */}
              <div className="editorial-soft p-3 space-y-2">
                <div className="text-[11px] font-semibold text-[var(--muted)]">Draft Assessment Target (for .txt / Photo / Draft CSV)</div>
                {assessments.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {assessments.map((a) => (
                      <button key={a.assessment_id} type="button" onClick={() => { setAssessment(a); setMarksPreview(null); }} className={`pill ${assessment?.assessment_id === a.assessment_id ? "pill-lilac" : "pill-neutral"}`}>
                        {a.title} ({a.is_published ? "Published" : "Draft"})
                      </button>
                    ))}
                  </div>
                )}
                <form onSubmit={handleCreateAssessment} className="grid grid-cols-12 gap-1.5">
                  <input value={title} onChange={(e) => setTitle(e.target.value)} className="field-input col-span-5 !min-h-[32px] !py-1 text-xs" placeholder="CIE-2" required />
                  <input type="number" min={1} value={maxMarks} onChange={(e) => setMaxMarks(e.target.value)} className="field-input col-span-3 !min-h-[32px] !py-1 text-xs font-mono" placeholder="Max" required />
                  <button type="submit" className="btn-outline col-span-4 !min-h-[32px] !py-1 !text-[11px]">New Draft</button>
                </form>
              </div>

              <label className="block border-2 border-dashed border-[var(--border-strong)] rounded-xl p-4 text-center cursor-pointer hover:bg-[var(--bg-soft)] transition-colors">
                <input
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
                <div className="font-semibold text-[var(--ink)]">{marksFile ? marksFile.name : "Upload Marks Sheet or Photo"}</div>
                <div className="text-[11px] text-[var(--muted)] mt-0.5">Columns: usn, assessment, max_marks, marks — or lines like &quot;021 18&quot; / &quot;034 AB&quot;</div>
              </label>

              {marksPhotoUrl && (
                <div className="editorial-soft p-2.5 space-y-1.5">
                  <div className="text-[11px] font-semibold">Uploaded Marks Photo Preview</div>
                  <img src={marksPhotoUrl} alt="Marks sheet" className="w-full max-h-36 object-contain rounded-lg border border-[var(--border)] bg-white" />
                </div>
              )}

              <div className="flex items-center justify-between text-[11px]">
                <button type="button" onClick={() => setShowMarksPaste((v) => !v)} className="text-[var(--coral)] font-semibold hover:underline">
                  {showMarksPaste ? "Hide Notepad / OCR Text Box" : "+ Paste .txt / Verify Photo Transcription"}
                </button>
                <button type="button" onClick={() => { setMarksFile(null); setRawMarks("001 44\n002 39\n003\n004 A"); setShowMarksPaste(true); }} className="text-[var(--muted)] hover:text-[var(--ink)]">
                  Sample TXT
                </button>
              </div>

              {(showMarksPaste || marksPhotoUrl || rawMarks) && (
                <div className="claude-terminal p-3 space-y-1">
                  <div className="text-[10px] text-[#a09d96]">USN Score lines (blank stays Not Submitted; A/AB = Absent)</div>
                  <textarea rows={3} value={rawMarks} onChange={(e) => setRawMarks(e.target.value)} className="w-full bg-transparent text-[#faf9f5] outline-none resize-none" placeholder={"001 44\n002 39\n003\n004 A"} />
                </div>
              )}

              <div className="grid grid-cols-2 gap-2">
                <button type="button" onClick={handlePreviewDraftMarks} className="btn-coral !min-h-[36px] !py-1.5 !text-xs">
                  Parse &amp; Verify Draft
                </button>
                <button
                  type="button"
                  onClick={async () => {
                    if (!marksFile) return setToast({ msg: "Select a CSV or Excel sheet with assessment column first.", type: "error" });
                    const fd = new FormData();
                    fd.append("file", marksFile);
                    const prev = await api(`/marks/preview?course_id=${selectedCourseId}`, { method: "POST", body: fd }).catch((e) => { setToast({ msg: e.message, type: "error" }); return null; });
                    if (prev) { setMarksSheetPreview(prev); setMarksPreview(null); }
                  }}
                  className="btn-outline !min-h-[36px] !py-1.5 !text-xs"
                >
                  Preview Matrix Sheet
                </button>
              </div>

              {assessment && !assessment.is_published && (
                <button type="button" onClick={handlePublish} className="btn-outline w-full !min-h-[32px] !py-1 !text-xs">
                  Publish &quot;{assessment.title}&quot; to Course Matrix &amp; Students
                </button>
              )}
            </div>
          </div>

          {/* Draft / Multi-Format Marks Preview & Ambiguity Resolver */}
          {marksPreview && (
            <div className="editorial-card p-5 space-y-3 text-xs animate-reveal">
              <div className="flex flex-wrap justify-between items-center gap-2">
                <div className="flex items-center gap-2">
                  <h3 className="font-serif-display text-lg font-medium">Review Parsed Marks ({assessment?.title})</h3>
                  <span className="pill pill-neutral font-mono">{marksPreview.source_type || "txt"}</span>
                  <span className="pill pill-lilac font-mono">Max: {marksPreview.max_marks}</span>
                </div>
                <button type="button" onClick={() => setMarksPreview(null)} className="text-[var(--muted)]">Close</button>
              </div>

              {marksPreview.requires_transcription && (
                <div className="p-3 rounded-xl bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)]">
                  Photo validated via Pillow ({marksPreview.ocr_provider}). Local Tesseract is not installed — type or confirm visible marks above and click Parse &amp; Verify Draft again.
                </div>
              )}

              {(marksPreview.errors?.length > 0 || marksPreview.duplicates?.length > 0) && (
                <div className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] space-y-1">
                  <div className="font-bold">Commit Blocked — Validation Errors:</div>
                  {[...(marksPreview.errors || []), ...(marksPreview.duplicates || [])].map((err, i) => (
                    <div key={i}>• Line {err.line} ({err.token || "Row"}): {err.error}</div>
                  ))}
                </div>
              )}

              {marksPreview.ambiguous?.map((a) => (
                <div key={a.source_token} className="p-3 rounded-xl bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)] flex flex-wrap justify-between items-center gap-2">
                  <span>Ambiguous suffix <code>{a.source_token}</code> (score: {a.score ?? a.proposed_status})</span>
                  <select
                    value={marksResolutions[a.source_token] || ""}
                    onChange={(e) => setMarksResolutions({ ...marksResolutions, [a.source_token]: Number(e.target.value) })}
                    className="field-select !w-auto !min-h-[32px] !py-1 !text-xs"
                  >
                    <option value="">Choose exact student...</option>
                    {a.candidates.map((c) => <option key={c.student_id} value={c.student_id}>{c.usn} — {c.name}</option>)}
                  </select>
                </div>
              ))}

              {marksPreview.rows?.length > 0 && (
                <div className="max-h-44 overflow-y-auto border border-[var(--border)] rounded-xl">
                  <table className="data-table text-xs">
                    <thead><tr><th>USN</th><th>Name</th><th>Score</th><th>Status (Blank ≠ 0)</th></tr></thead>
                    <tbody>
                      {marksPreview.rows.map((r, i) => (
                        <tr key={i}>
                          <td className="font-mono font-semibold">{r.usn}</td>
                          <td>{r.name}</td>
                          <td className="font-mono">{r.score ?? "—"}</td>
                          <td><span className={`pill ${r.status === "Not Submitted" ? "pill-amber" : r.status === "Absent" ? "pill-red" : "pill-green"}`}>{r.status}</span></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <button
                type="button"
                disabled={(marksPreview.errors?.length || 0) > 0 || (marksPreview.duplicates?.length || 0) > 0 || (marksPreview.ambiguous || []).some((a) => !marksResolutions[a.source_token]) || ((marksPreview.rows?.length || 0) === 0 && (marksPreview.ambiguous?.length || 0) === 0)}
                onClick={async () => {
                  try {
                    const res = await api(`/marks-imports/${marksPreview.preview_id}/commit`, {
                      method: "POST",
                      body: { resolutions: marksResolutions, idempotency_key: `mk-${marksPreview.preview_id}-${Date.now()}` },
                    });
                    setToast({ msg: `Committed ${res.committed_count} mark(s). Blanks preserved as Not Submitted.`, type: "success" });
                    setMarksPreview(null);
                    setMarksFile(null);
                    setRawMarks("");
                    loadAll();
                  } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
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
                <h3 className="font-serif-display text-lg font-medium">Multi-Assessment Sheet Preview</h3>
                <div className="flex gap-2">
                  {marksSheetPreview.errors?.length > 0 && (
                    <button type="button" onClick={() => downloadErrorsCsv(marksSheetPreview.errors, "marks_import_errors.csv")} className="btn-outline !min-h-[30px] !py-1 !px-3">
                      Download Error Report
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={!marksSheetPreview.valid_rows}
                    onClick={async () => {
                      const res = await api(`/marks/commit?course_id=${selectedCourseId}`, { method: "POST", body: marksSheetPreview.valid_records });
                      setToast({ msg: `Committed ${res.imported} new, ${res.updated} updated marks.`, type: "success" });
                      setMarksSheetPreview(null);
                      loadAll();
                    }}
                    className="btn-ink !min-h-[30px] !py-1 !px-3"
                  >
                    Commit {marksSheetPreview.valid_rows} Valid Rows
                  </button>
                </div>
              </div>
              <div className="text-[var(--muted)]">Valid: {marksSheetPreview.valid_rows} / {marksSheetPreview.total_rows} (Rejected: {marksSheetPreview.rejected_rows}, Duplicates: {marksSheetPreview.duplicate_rows})</div>
              {marksSheetPreview.errors?.length > 0 && (
                <div className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] max-h-28 overflow-y-auto">
                  {marksSheetPreview.errors.map((err, i) => <div key={i}>Row {err.row} ({err.usn}): {err.error}</div>)}
                </div>
              )}
            </div>
          )}

          {/* BOTTOM FULL-WIDTH: Course Marks Matrix & CIE Overview (Reference Photo 5) */}
          <div className="editorial-card overflow-hidden">
            <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
              <div>
                <span className="font-serif-display text-lg font-medium">Course Marks Matrix &amp; CIE Overview</span>
                <p className="text-[11px] text-[var(--muted)]">Aggregated assessment scores and continuous internal evaluation (CIE) • Click any score to edit or appeal</p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="pill pill-neutral font-mono">{matrix.assessments.length} Assessments</span>
                {matrix.assessments.map((an) => (
                  <button key={an} type="button" onClick={() => api(`/courses/${selectedCourseId}/marks/lock?assessment_name=${encodeURIComponent(an)}`, { method: "POST" }).then(() => { setToast({ msg: `Locked ${an}`, type: "success" }); loadAll(); }).catch((e) => setToast({ msg: e.message, type: "error" }))} className="btn-outline !min-h-[30px] !py-1 !px-3 !text-[11px]">
                    Lock {an}
                  </button>
                ))}
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="data-table text-xs">
                <thead>
                  <tr><th>USN</th><th>Student Name</th>{matrix.assessments.map((an) => <th key={an}>{an}</th>)}<th className="w-36">CIE %</th><th>Rank</th><th>Standing</th></tr>
                </thead>
                <tbody>
                  {matrix.rows.map((r) => (
                    <tr key={r.student_id}>
                      <td className="font-mono font-semibold whitespace-nowrap">{r.usn}</td>
                      <td className="font-medium">{r.name}</td>
                      {matrix.assessments.map((an) => {
                        const cell = r.cells?.[an];
                        const isAb = cell === "AB";
                        return (
                          <td key={an}>
                            {r.mark_ids?.[an] ? (
                              <button
                                type="button"
                                onClick={() => setEditCell({ markId: r.mark_ids[an], usn: r.usn, assessment: an, value: "", reason: "", locked: Boolean(r.locked?.[an]) })}
                                className={`hover:text-[var(--coral)] ${isAb ? "pill pill-red" : "font-mono font-medium underline decoration-dotted"}`}
                              >
                                {cell || "—"} {r.locked?.[an] ? "(Locked)" : "✎"}
                              </button>
                            ) : "—"}
                          </td>
                        );
                      })}
                      <td>
                        {r.cie_pct !== null ? (
                          <div className="space-y-1">
                            <div className="font-mono font-semibold tabular-nums">{r.cie_pct}%</div>
                            <div className="h-1.5 w-24 rounded-full bg-[var(--bg-soft)] overflow-hidden">
                              <div className={`h-full rounded-full ${r.low_cie ? "bg-[var(--pink-err-ink)]" : "bg-[var(--mint-ink)]"}`} style={{ width: `${Math.min(100, r.cie_pct)}%` }} />
                            </div>
                          </div>
                        ) : <span className="text-[var(--muted)]">No Scored Tests</span>}
                      </td>
                      <td className="font-mono">#{r.rank || "—"}</td>
                      <td>{r.low_cie ? <span className="pill pill-red">Low CIE</span> : <span className="pill pill-green">On Track</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {editCell && (
            <form onSubmit={submitCellChange} className="editorial-card p-4 border-[var(--coral)]/40 bg-[var(--coral-soft)] space-y-2 text-xs">
              <div className="font-semibold">{editCell.locked ? "Submit HOD Correction Request" : "Edit Unlocked Mark"} — {editCell.usn} ({editCell.assessment})</div>
              <div className="grid sm:grid-cols-3 gap-2">
                <input required value={editCell.value} onChange={(e) => setEditCell({ ...editCell, value: e.target.value })} placeholder={editCell.locked ? "Requested marks" : "Score or AB"} className="field-input" />
                <input required value={editCell.reason} onChange={(e) => setEditCell({ ...editCell, reason: e.target.value })} placeholder="Mandatory reason" className="field-input sm:col-span-2" />
              </div>
              <div className="flex gap-2">
                <button type="submit" className="btn-coral !min-h-[34px] !py-1 !text-xs">Save Change</button>
                <button type="button" onClick={() => setEditCell(null)} className="btn-outline !min-h-[34px] !py-1 !text-xs">Cancel</button>
              </div>
            </form>
          )}

          <div className="editorial-card overflow-hidden">
            <div className="px-5 py-3 border-b border-[var(--border)] font-serif-display text-base font-medium">Marks Audit Trail</div>
            <table className="data-table text-xs">
              <thead><tr><th>USN</th><th>Assessment</th><th>Old → New</th><th>Original Preserved</th><th>Approved By</th></tr></thead>
              <tbody>
                {markAudit.map((l) => (
                  <tr key={l.log_id}><td className="font-mono">{l.usn}</td><td>{l.assessment_name}</td><td>{l.old_marks ?? "AB"} → <strong>{l.new_marks ?? "AB"}</strong></td><td>{l.original_marks ?? "—"}</td><td>{l.approved_by || l.editor_name}</td></tr>
                ))}
                {markAudit.length === 0 && <tr><td colSpan={5} className="text-center text-[var(--muted)] py-5">No mark corrections recorded.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 2: Advisories & Closed-Loop Interventions */}
      {tab === "advisories" && (
        <div className="space-y-5">
          <div className="grid lg:grid-cols-2 gap-5">
            <div className="editorial-card p-4 flex items-center justify-around">
              <div className="text-xs space-y-1">
                <div className="font-serif-display text-lg font-medium">Cohort Distribution</div>
                <div className="text-[var(--muted)]">Safe / Advisory / Critical tiers</div>
              </div>
              <div className="w-36 h-36">
                <Doughnut data={{ labels: ["Safe", "Advisory", "Critical"], datasets: [{ data: tierCounts, backgroundColor: ["#166534", "#d97706", "#b91c1c"], borderWidth: 0 }] }} options={{ maintainAspectRatio: false, plugins: { legend: { display: false } } }} />
              </div>
            </div>
            <div className="editorial-card p-4">
              <div className="font-serif-display text-lg font-medium mb-2">Attendance Trend</div>
              <div className="h-32">
                <Line data={{ labels: trend.labels || [], datasets: [{ label: "Attendance %", data: trend.values || [], borderColor: "#cc785c", tension: 0.3 }] }} options={{ maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { min: 0, max: 100 } } }} />
              </div>
            </div>
          </div>

          {editingAdv && (
            <form onSubmit={async (e) => {
              e.preventDefault();
              await api(`/advisories/${editingAdv.advisory_id}/approve`, { method: "POST", body: { final_message: editingAdv.text } });
              setToast({ msg: `Approved advisory for ${editingAdv.usn}. Visible to student.`, type: "success" });
              setEditingAdv(null); loadAll();
            }} className="editorial-card p-5 border-[var(--coral)]/40 bg-[var(--coral-soft)] space-y-3 text-xs">
              <div className="font-serif-display font-medium text-base">Edit & Explicitly Approve Advisory — {editingAdv.name}</div>
              <textarea rows={6} value={editingAdv.text} onChange={(e) => setEditingAdv({ ...editingAdv, text: e.target.value })} className="field-textarea font-mono" />
              <div className="flex gap-2">
                <button type="submit" className="btn-coral">Approve & Publish</button>
                <button type="button" onClick={() => setEditingAdv(null)} className="btn-outline">Close</button>
              </div>
            </form>
          )}

          {invTarget && (
            <form onSubmit={async (e) => {
              e.preventDefault();
              await api("/interventions", { method: "POST", body: { student_id: invTarget.student_id, course_id: selectedCourseId, issue: (invTarget.reasons || ["Risk"]).join("; ").slice(0, 200), risk_level: invTarget.risk_level || "Yellow", action: invAction, assigned_to: invAssignee, due_date: invDue } });
              setToast({ msg: `Assigned mentor follow-up for ${invTarget.usn}.`, type: "success" });
              setInvTarget(null); loadAll();
            }} className="editorial-card p-5 bg-[var(--bg-soft)] space-y-3 text-xs">
              <div className="font-semibold">Assign Actionable Follow-Up — {invTarget.name}</div>
              <div className="grid sm:grid-cols-3 gap-2">
                <input required value={invAction} onChange={(e) => setInvAction(e.target.value)} className="field-input" />
                <input required value={invAssignee} onChange={(e) => setInvAssignee(e.target.value)} className="field-input" />
                <input required type="date" value={invDue} onChange={(e) => setInvDue(e.target.value)} className="field-input" />
              </div>
              <div className="flex gap-2">
                <button type="submit" className="btn-ink">Create Task</button>
                <button type="button" onClick={() => setInvTarget(null)} className="btn-outline">Cancel</button>
              </div>
            </form>
          )}

          <div className="editorial-card overflow-hidden">
            <div className="px-5 py-3 border-b border-[var(--border)] font-serif-display text-lg font-medium">Explainable Flagged Students</div>
            <table className="data-table text-xs">
              <thead><tr><th>Student</th><th>Standing &amp; 75% Math</th><th>Rule Triggers</th><th>Action</th></tr></thead>
              <tbody>
                {flagged.map((f) => {
                  const calc = calcClassesNeeded(f.attended || 0, f.total_classes || 0, 75);
                  return (
                  <tr key={f.student_id}>
                    <td><div className="font-mono font-semibold">{f.usn}</div><div>{f.name}</div></td>
                    <td className="font-mono tabular-nums space-y-0.5">
                      <div>Att {f.attendance_pct ?? "—"}% • CIE {f.cie_pct ?? "—"}%</div>
                      {calc && <div className="text-[11px] text-[var(--coral)]">{calc.status === "need" ? `Needs ${calc.needed} consecutive classes` : `Buffer: can miss ${calc.canMiss}`}</div>}
                    </td>
                    <td className="space-x-1">{(f.explain || []).map((ex, i) => <span key={i} className="pill pill-neutral">{ex.rule}: {ex.value} (req {ex.threshold})</span>)}</td>
                    <td className="flex gap-1.5">
                      <button type="button" onClick={async () => {
                        const r = await api("/advisories/generate", { method: "POST", body: { student_id: f.student_id, course_id: selectedCourseId } });
                        setEditingAdv({ advisory_id: r.advisory_id, usn: f.usn, name: f.name, text: r.ai_draft }); loadAll();
                      }} className="btn-outline !min-h-[30px] !py-1 !px-2.5 !text-[11px]">Draft</button>
                      <button type="button" onClick={() => setInvTarget(f)} className="btn-ink !min-h-[30px] !py-1 !px-2.5 !text-[11px]">Intervene</button>
                    </td>
                  </tr>
                  );
                })}
                {flagged.length === 0 && <tr><td colSpan={4} className="text-center text-[var(--muted)] py-6">No flagged students.</td></tr>}
              </tbody>
            </table>
          </div>

          <div className="grid lg:grid-cols-2 gap-5 text-xs">
            <div className="editorial-card p-5 space-y-2.5">
              <div className="font-serif-display text-lg font-medium">Intervention Tracker ({interventions.length})</div>
              {interventions.map((inv) => (
                <div key={inv.intervention_id} className="editorial-soft p-3 space-y-2">
                  <div className="flex justify-between font-semibold"><span>{inv.usn} — {inv.action}</span><span>Due {inv.due_date || "—"}</span></div>
                  <div className="flex gap-2">
                    <select value={inv.status} onChange={(e) => api(`/interventions/${inv.intervention_id}`, { method: "PATCH", body: { status: e.target.value } }).then(loadAll)} className="field-select !min-h-[32px] !py-1">
                      {["Pending", "In Progress", "Completed"].map((s) => <option key={s}>{s}</option>)}
                    </select>
                    <select value={inv.outcome || "Pending"} onChange={(e) => api(`/interventions/${inv.intervention_id}`, { method: "PATCH", body: { outcome: e.target.value } }).then(loadAll)} className="field-select !min-h-[32px] !py-1">
                      {["Pending", "Attendance improved", "No improvement", "Escalated"].map((o) => <option key={o}>{o}</option>)}
                    </select>
                  </div>
                </div>
              ))}
              {interventions.length === 0 && <div className="text-[var(--muted)]">No interventions assigned.</div>}
            </div>

            <div className="editorial-card p-5 space-y-2.5">
              <div className="font-serif-display text-lg font-medium">Advisories ({advisories.length})</div>
              {advisories.map((a) => (
                <div key={a.advisory_id} className="editorial-soft p-3 space-y-1">
                  <div className="flex justify-between">
                    <span className="font-semibold">{a.student_name} ({a.usn})</span>
                    <span className={`pill ${a.faculty_approved ? "pill-green" : "pill-amber"}`}>{a.faculty_approved ? "Approved" : "Draft"}</span>
                  </div>
                  <div className="whitespace-pre-wrap text-[var(--ink-body)]">{a.final_message || a.ai_draft}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: Opt-In Parent / Student Outreach */}
      {tab === "outreach" && (
        <div className="grid lg:grid-cols-2 gap-5 text-xs">
          <div className="editorial-card p-5 space-y-3">
            <div className="font-serif-display text-lg font-medium">Select Flagged Recipients ({selectedIds.length})</div>
            <div className="max-h-72 overflow-y-auto space-y-1.5">
              {flagged.map((f) => (
                <label key={f.student_id} className="editorial-soft p-2.5 flex items-center justify-between cursor-pointer">
                  <span><strong className="font-mono">{f.usn}</strong> — {f.name} ({f.attendance_pct ?? "—"}%)</span>
                  <input type="checkbox" checked={selectedIds.includes(f.student_id)} onChange={() => setSelectedIds((p) => (p.includes(f.student_id) ? p.filter((x) => x !== f.student_id) : [...p, f.student_id]))} />
                </label>
              ))}
            </div>
          </div>

          <div className="editorial-card p-5 space-y-3">
            <div className="font-serif-display text-lg font-medium">Per-Recipient Verified Composer</div>
            <div className="grid grid-cols-3 gap-2">
              <select value={channel} onChange={(e) => setChannel(e.target.value)} className="field-select">
                <option value="whatsapp">WhatsApp API</option>
                <option value="click_to_chat">Click-to-Chat</option>
                <option value="in_app">In-App</option>
              </select>
              <select value={recipientType} onChange={(e) => setRecipientType(e.target.value)} className="field-select">
                <option value="guardian">Verified Guardian</option>
                <option value="student">Student</option>
              </select>
              <select value={purpose} onChange={(e) => setPurpose(e.target.value)} className="field-select">
                <option value="attendance">Attendance</option>
                <option value="marks">Marks (Opt-in)</option>
                <option value="general">Check-In</option>
              </select>
            </div>
            <textarea rows={3} value={customMsg} onChange={(e) => setCustomMsg(e.target.value)} placeholder="Optional message text (non-sensitive defaults used if blank)" className="field-textarea" />
            <button type="button" onClick={async () => {
              if (!selectedIds.length) return setToast({ msg: "Select students on the left first.", type: "error" });
              setSendResult(null);
              setDraft(await api("/messages/drafts", { method: "POST", body: { channel, purpose, recipient_type: recipientType, student_ids: selectedIds, message_text: customMsg.trim() || undefined } }).catch((e) => { setToast({ msg: e.message, type: "error" }); return null; }));
            }} className="btn-coral">Preview Individual Messages</button>

            {draft && (
              <div className="space-y-2 pt-2 border-t border-[var(--border)]">
                {draft.omitted?.length > 0 && <div className="p-2.5 rounded-lg bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)]">Omitted: {draft.omitted.map((o) => `${o.usn || o.student_id} (${o.reason})`).join("; ")}</div>}
                {draft.previews?.map((p) => (
                  <div key={p.delivery_id} className="editorial-soft p-2.5">
                    <div className="font-semibold">{p.recipient_label}</div>
                    <div>{p.rendered_text}</div>
                    {p.click_to_chat_url && <a href={p.click_to_chat_url} target="_blank" rel="noreferrer" className="text-[var(--coral)] underline">Open Click-to-Chat</a>}
                  </div>
                ))}
                <button type="button" disabled={!draft.previews?.length} onClick={async () => {
                  const res = await api(`/messages/drafts/${draft.campaign_id}/approve-send`, { method: "POST" });
                  setSendResult(res);
                  setToast({ msg: `Dispatched (${res.mode})`, type: "success" });
                }} className="btn-ink w-full">{draft.button_label}</button>
              </div>
            )}

            {sendResult && (
              <div className="space-y-1.5 pt-2 border-t border-[var(--border)]">
                {sendResult.deliveries.map((d) => (
                  <div key={d.delivery_id} className="flex justify-between items-center editorial-soft p-2">
                    <span className="pill pill-lilac">{d.status}</span>
                    <button type="button" onClick={async () => {
                      const r = await api(`/messages/deliveries/${d.delivery_id}/retry`, { method: "POST" });
                      setToast({ msg: r.retried ? `Retried #${d.delivery_id}` : `Already ${r.status}`, type: "success" });
                    }} className="btn-outline !min-h-[26px] !py-0.5 !px-2 !text-[10px]">Safe Retry</button>
                  </div>
                ))}
              </div>
            )}

            {/* Legacy Course WhatsApp Queue (from past web) */}
            <div className="pt-4 border-t border-[var(--border)] space-y-2.5">
              <div className="flex justify-between items-center">
                <span className="font-semibold">Simulated Course WhatsApp Queue ({waQueue.length})</span>
                <button type="button" onClick={async () => {
                  const sid = Number(waStudentId || flagged[0]?.student_id);
                  if (!sid) return setToast({ msg: "Select or have a flagged student first.", type: "error" });
                  await api("/whatsapp/draft", { method: "POST", body: { student_id: sid, course_id: selectedCourseId } });
                  setToast({ msg: "Queued simulated WhatsApp draft.", type: "success" }); loadAll();
                }} className="btn-outline !min-h-[28px] !py-0.5 !px-2.5">Queue Draft</button>
              </div>
              <div className="space-y-1.5 max-h-48 overflow-y-auto">
                {waQueue.map((w) => (
                  <div key={w.message_id} className="editorial-soft p-2.5 space-y-1">
                    <div className="flex justify-between items-center">
                      <span className="font-semibold">{w.usn} — {w.student_name}</span>
                      <span className="pill pill-neutral">{w.status} {w.parent_opt_in ? "" : "(Opt-Out)"}</span>
                    </div>
                    <div className="flex gap-1.5 flex-wrap">
                      {w.status === "Draft" && <button type="button" onClick={() => api(`/whatsapp/${w.message_id}/approve`, { method: "POST" }).then(loadAll)} className="btn-ink !min-h-[24px] !py-0.5 !px-2 !text-[10px]">Approve</button>}
                      {w.status === "Approved" && <button type="button" onClick={() => api(`/whatsapp/${w.message_id}/send`, { method: "POST" }).then(loadAll).catch((e) => setToast({ msg: e.message, type: "error" }))} className="btn-coral !min-h-[24px] !py-0.5 !px-2 !text-[10px]">Send</button>}
                      {w.parent_opt_in && <button type="button" onClick={() => api(`/whatsapp/${w.message_id}/opt-out`, { method: "POST" }).then(loadAll)} className="btn-outline !min-h-[24px] !py-0.5 !px-2 !text-[10px]">Opt-Out</button>}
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
        <div className="grid lg:grid-cols-2 gap-5 text-xs">
          <form onSubmit={async (e) => {
            e.preventDefault();
            if (!selectedOffering || !resFile) return;
            const fd = new FormData();
            fd.append("offering_id", String(selectedOffering.offering_id));
            fd.append("semester", String(selectedCourse?.semester || 3));
            fd.append("subject_code", selectedCourse?.course_code || "CS301");
            fd.append("resource_type", resType);
            fd.append("title", resTitle);
            if (resType === "question_paper") fd.append("exam_year", String(examYear));
            fd.append("file", resFile);
            await api("/resources", { method: "POST", body: fd });
            setResTitle(""); setResFile(null); setToast({ msg: "Resource published.", type: "success" }); loadAll();
          }} className="editorial-card p-5 space-y-3">
            <div className="font-serif-display text-lg font-medium">Upload Notes / PYQ</div>
            <input required value={resTitle} onChange={(e) => setResTitle(e.target.value)} placeholder="Title" className="field-input" />
            <div className="grid grid-cols-2 gap-2">
              <select value={resType} onChange={(e) => setResType(e.target.value)} className="field-select">
                <option value="notes">Notes</option>
                <option value="slides">Slides</option>
                <option value="question_paper">Question Paper</option>
                <option value="syllabus">Syllabus</option>
              </select>
              {resType === "question_paper" && <input type="number" value={examYear} onChange={(e) => setExamYear(e.target.value)} className="field-input" required />}
            </div>
            <input type="file" accept=".pdf,.txt,.md,.csv" onChange={(e) => setResFile(e.target.files?.[0] || null)} required className="block w-full" />
            <button type="submit" className="btn-coral">Upload Resource</button>
          </form>

          <div className="editorial-card p-5 space-y-2">
            <div className="font-serif-display text-lg font-medium">Course Repository ({resources.length})</div>
            {resources.map((r) => (
              <div key={r.resource_id} className="editorial-soft p-3 flex justify-between items-center">
                <div><strong>{r.title}</strong><div className="text-[var(--muted)]">{r.subject_code} • {r.resource_type}</div></div>
                <button type="button" onClick={() => downloadBlob(`/resources/${r.resource_id}/download`, `${r.title}.pdf`)} className="btn-outline !min-h-[30px] !py-1 !px-3">Download</button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
