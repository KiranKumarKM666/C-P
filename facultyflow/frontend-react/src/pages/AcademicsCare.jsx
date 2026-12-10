import { useEffect, useState } from "react";
import { ArcElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, LineElement, PointElement, Tooltip } from "chart.js";
import { Doughnut, Line } from "react-chartjs-2";
import { api, downloadBlob } from "../api";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";

ChartJS.register(ArcElement, CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend);

export default function AcademicsCare({ defaultTab = "marks" }) {
  const { selectedCourseId, selectedOffering, selectedCourse } = useCourse();
  const [tab, setTab] = useState(defaultTab);
  const [toast, setToast] = useState({ msg: "", type: "success" });

  // Marks & Assessments
  const [matrix, setMatrix] = useState({ assessments: [], class_average: null, rows: [] });
  const [markAudit, setMarkAudit] = useState([]);
  const [editCell, setEditCell] = useState(null);
  const [batchAssName, setBatchAssName] = useState("Quiz 2");
  const [batchMax, setBatchMax] = useState(20);
  const [batchScores, setBatchScores] = useState({});
  const [assessments, setAssessments] = useState([]);
  const [assessment, setAssessment] = useState(null);
  const [title, setTitle] = useState("CIE-2");
  const [maxMarks, setMaxMarks] = useState(50);
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [rawMarks, setRawMarks] = useState("001 44\n002 39\n003\n004 A");
  const [marksPreview, setMarksPreview] = useState(null);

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

  // Resources
  const [resources, setResources] = useState([]);
  const [resTitle, setResTitle] = useState("");
  const [resType, setResType] = useState("notes");
  const [examYear, setExamYear] = useState(2025);
  const [resFile, setResFile] = useState(null);

  useEffect(() => {
    setTab(defaultTab);
  }, [defaultTab]);

  const loadAll = async () => {
    if (!selectedCourseId) return;
    const [mtx, aud, assList, defs, sum, tr, advs, invs, resList] = await Promise.all([
      api(`/courses/${selectedCourseId}/marks`).catch(() => ({ assessments: [], class_average: null, rows: [] })),
      api(`/courses/${selectedCourseId}/marks/audit`).catch(() => []),
      selectedOffering ? api(`/assessments?offering_id=${selectedOffering.offering_id}`).catch(() => []) : Promise.resolve([]),
      api(`/deficits?course_id=${selectedCourseId}`).catch(() => []),
      api(`/courses/${selectedCourseId}/summary`).catch(() => []),
      api(`/courses/${selectedCourseId}/attendance-trend`).catch(() => ({ labels: [], values: [] })),
      api(`/advisories?course_id=${selectedCourseId}`).catch(() => []),
      api(`/courses/${selectedCourseId}/interventions`).catch(() => []),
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
    setResources(resList || []);
  };

  useEffect(() => {
    loadAll();
  }, [selectedCourseId, selectedOffering?.offering_id]);

  const handleSaveBatch = async (e) => {
    e.preventDefault();
    try {
      const recs = matrix.rows
        .filter((r) => batchScores[r.student_id] !== undefined && batchScores[r.student_id] !== "")
        .map((r) => {
          const val = String(batchScores[r.student_id]).trim().toUpperCase();
          return val === "AB" || val === "A"
            ? { student_id: r.student_id, absent: true }
            : { student_id: r.student_id, marks_obtained: Number(val), absent: false };
        });
      const res = await api("/marks", { method: "POST", body: { course_id: selectedCourseId, assessment_name: batchAssName, max_marks: Number(batchMax), records: recs } });
      setToast({ msg: `Saved ${res.saved} marks for ${batchAssName}.`, type: "success" });
      loadAll();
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

      {/* TAB 1: Marks Matrix + Draft Assessments */}
      {tab === "marks" && (
        <div className="space-y-5">
          <div className="editorial-card overflow-hidden">
            <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
              <span className="font-serif-display text-lg font-medium">Course Marks Matrix</span>
              <div className="flex flex-wrap gap-1.5">
                <button type="button" onClick={() => downloadBlob("/marks/template", "marks_template.csv")} className="btn-outline !min-h-[30px] !py-1 !px-3 !text-[11px]">Template CSV</button>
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
                  <tr><th>USN</th><th>Student</th>{matrix.assessments.map((an) => <th key={an}>{an}</th>)}<th>CIE %</th><th>Rank</th><th>Standing</th></tr>
                </thead>
                <tbody>
                  {matrix.rows.map((r) => (
                    <tr key={r.student_id}>
                      <td className="font-mono font-semibold">{r.usn}</td>
                      <td>{r.name}</td>
                      {matrix.assessments.map((an) => (
                        <td key={an}>
                          {r.mark_ids?.[an] ? (
                            <button type="button" onClick={() => setEditCell({ markId: r.mark_ids[an], usn: r.usn, assessment: an, value: "", reason: "", locked: Boolean(r.locked?.[an]) })} className="underline decoration-dotted hover:text-[var(--coral)]">
                              {r.cells?.[an] || "—"} {r.locked?.[an] ? "(Locked)" : ""}
                            </button>
                          ) : "—"}
                        </td>
                      ))}
                      <td className="font-mono font-semibold tabular-nums">{r.cie_pct !== null ? `${r.cie_pct}%` : "—"}</td>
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

          <div className="grid lg:grid-cols-2 gap-5 text-xs">
            <form onSubmit={handleSaveBatch} className="editorial-card p-5 space-y-3">
              <div className="font-serif-display text-lg font-medium">Quick Batch Entry</div>
              <div className="grid grid-cols-2 gap-2">
                <input required value={batchAssName} onChange={(e) => setBatchAssName(e.target.value)} className="field-input" placeholder="Assessment" />
                <input required type="number" min={1} value={batchMax} onChange={(e) => setBatchMax(e.target.value)} className="field-input" placeholder="Max" />
              </div>
              <div className="max-h-40 overflow-y-auto space-y-1.5">
                {matrix.rows.slice(0, 12).map((r) => (
                  <div key={r.student_id} className="flex justify-between items-center gap-2">
                    <span className="font-mono">{r.usn} — {r.name}</span>
                    <input value={batchScores[r.student_id] || ""} onChange={(e) => setBatchScores({ ...batchScores, [r.student_id]: e.target.value })} placeholder="Score/AB" className="field-input !w-24 !min-h-[32px] !py-1" />
                  </div>
                ))}
              </div>
              <button type="submit" className="btn-ink">Save Batch Marks</button>
            </form>

            <div className="editorial-card p-5 space-y-3">
              <div className="font-serif-display text-lg font-medium">Draft-First Bulk Parser (Blank ≠ Zero)</div>
              {assessments.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {assessments.map((a) => (
                    <button key={a.assessment_id} type="button" onClick={() => { setAssessment(a); setMarksPreview(null); }} className={`pill ${assessment?.assessment_id === a.assessment_id ? "pill-lilac" : "pill-neutral"}`}>
                      {a.title} ({a.is_published ? "Published" : "Draft"})
                    </button>
                  ))}
                </div>
              )}
              <form onSubmit={handleCreateAssessment} className="grid grid-cols-3 gap-2">
                <input value={title} onChange={(e) => setTitle(e.target.value)} className="field-input" required />
                <input type="number" min={1} value={maxMarks} onChange={(e) => setMaxMarks(e.target.value)} className="field-input" required />
                <button type="submit" className="btn-outline !text-xs">New Draft</button>
              </form>
              <div className="claude-terminal p-3">
                <textarea rows={3} value={rawMarks} onChange={(e) => setRawMarks(e.target.value)} className="w-full bg-transparent text-[#faf9f5] outline-none resize-none" />
              </div>
              <div className="flex gap-2">
                <button type="button" onClick={async () => {
                  if (!assessment) return;
                  const fd = new FormData(); fd.append("raw_text", rawMarks);
                  setMarksPreview(await api(`/assessments/${assessment.assessment_id}/marks-imports/preview`, { method: "POST", body: fd }).catch((e) => { setToast({ msg: e.message, type: "error" }); return null; }));
                }} className="btn-coral !min-h-[34px] !py-1 !text-xs">Preview</button>
                <button type="button" disabled={!marksPreview?.can_commit} onClick={async () => {
                  const res = await api(`/marks-imports/${marksPreview.preview_id}/commit`, { method: "POST", body: { idempotency_key: `mk-${marksPreview.preview_id}-${Date.now()}` } });
                  setToast({ msg: `Saved ${res.committed_count} mark(s). Blanks kept as Not Submitted.`, type: "success" }); loadAll();
                }} className="btn-ink !min-h-[34px] !py-1 !text-xs">Commit</button>
                {assessment && !assessment.is_published && <button type="button" onClick={handlePublish} className="btn-outline !min-h-[34px] !py-1 !text-xs">Publish</button>}
              </div>
            </div>
          </div>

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
              <thead><tr><th>Student</th><th>Standing</th><th>Rule Triggers</th><th>Action</th></tr></thead>
              <tbody>
                {flagged.map((f) => (
                  <tr key={f.student_id}>
                    <td><div className="font-mono font-semibold">{f.usn}</div><div>{f.name}</div></td>
                    <td className="font-mono tabular-nums">Att {f.attendance_pct ?? "—"}% • CIE {f.cie_pct ?? "—"}%</td>
                    <td className="space-x-1">{(f.explain || []).map((ex, i) => <span key={i} className="pill pill-neutral">{ex.rule}: {ex.value} (req {ex.threshold})</span>)}</td>
                    <td className="flex gap-1.5">
                      <button type="button" onClick={async () => {
                        const r = await api("/advisories/generate", { method: "POST", body: { student_id: f.student_id, course_id: selectedCourseId } });
                        setEditingAdv({ advisory_id: r.advisory_id, usn: f.usn, name: f.name, text: r.ai_draft }); loadAll();
                      }} className="btn-outline !min-h-[30px] !py-1 !px-2.5 !text-[11px]">Draft</button>
                      <button type="button" onClick={() => setInvTarget(f)} className="btn-ink !min-h-[30px] !py-1 !px-2.5 !text-[11px]">Intervene</button>
                    </td>
                  </tr>
                ))}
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
