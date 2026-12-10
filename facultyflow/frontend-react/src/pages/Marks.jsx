import { useEffect, useState } from "react";
import { api, downloadBlob } from "../api";
import ThreeDataPrism from "../components/ThreeDataPrism";
import { useCourse } from "../context/CourseContext";

export default function Marks() {
  const { selectedCourseId, selectedOffering, selectedCourse } = useCourse();
  const [tab, setTab] = useState("matrix"); // matrix | import_drafts | resources

  // Legacy Matrix & Locks
  const [matrix, setMatrix] = useState({ assessments: [], class_average: null, rows: [] });
  const [markAudit, setMarkAudit] = useState([]);
  const [editCell, setEditCell] = useState(null); // { markId, usn, assessment, value, reason, locked }
  const [batchAssName, setBatchAssName] = useState("Quiz 2");
  const [batchMax, setBatchMax] = useState(20);
  const [batchScores, setBatchScores] = useState({});
  const [sheetFile, setSheetFile] = useState(null);
  const [sheetPreview, setSheetPreview] = useState(null);

  // Phase 3 Assessments (Blank != Zero)
  const [title, setTitle] = useState("CIE-2");
  const [maxMarks, setMaxMarks] = useState(50);
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [assessment, setAssessment] = useState(null);
  const [assessments, setAssessments] = useState([]);
  const [rawMarks, setRawMarks] = useState("001 44\n002 39\n003\n004 A");
  const [preview, setPreview] = useState(null);

  // Private Resources
  const [resources, setResources] = useState([]);
  const [resTitle, setResTitle] = useState("");
  const [resType, setResType] = useState("notes");
  const [examYear, setExamYear] = useState(2025);
  const [resFile, setResFile] = useState(null);

  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const loadAll = async () => {
    if (!selectedCourseId) return;
    try {
      const [mtx, aud, resList, assList] = await Promise.all([
        api(`/courses/${selectedCourseId}/marks`).catch(() => ({ assessments: [], class_average: null, rows: [] })),
        api(`/courses/${selectedCourseId}/marks/audit`).catch(() => []),
        api("/resources").catch(() => []),
        selectedOffering ? api(`/assessments?offering_id=${selectedOffering.offering_id}`).catch(() => []) : Promise.resolve([]),
      ]);
      setMatrix(mtx || { assessments: [], class_average: null, rows: [] });
      setMarkAudit(aud || []);
      setResources(resList || []);
      setAssessments(assList || []);
      if (assList?.length && !assessment) setAssessment(assList[0]);
    } catch {}
  };

  useEffect(() => {
    loadAll();
  }, [selectedCourseId, selectedOffering?.offering_id]);

  const handleSaveBatch = async (e) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    try {
      const recs = matrix.rows
        .filter((r) => batchScores[r.student_id] !== undefined && batchScores[r.student_id] !== "")
        .map((r) => {
          const val = String(batchScores[r.student_id]).trim().toUpperCase();
          return val === "AB" || val === "A"
            ? { student_id: r.student_id, absent: true }
            : { student_id: r.student_id, marks_obtained: Number(val), absent: false };
        });
      const res = await api("/marks", {
        method: "POST",
        body: { course_id: selectedCourseId, assessment_name: batchAssName, max_marks: Number(batchMax), records: recs },
      });
      setMsg(`Saved ${res.saved} mark(s) for ${batchAssName}. Recalculated Class Avg & Ranks.`);
      loadAll();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleLockAssessment = async (assName) => {
    setErr("");
    try {
      await api(`/courses/${selectedCourseId}/marks/lock?assessment_name=${encodeURIComponent(assName)}`, { method: "POST" });
      setMsg(`Locked "${assName}". Post-lock edits require HOD Correction Request approval.`);
      loadAll();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const submitCellChange = async (e) => {
    e.preventDefault();
    if (!editCell) return;
    setErr("");
    try {
      if (editCell.locked) {
        await api(`/marks/${editCell.markId}/correction-request`, {
          method: "POST",
          body: { requested_marks: Number(editCell.value), reason: editCell.reason },
        });
        setMsg(`Submitted HOD Correction Request for ${editCell.usn} (${editCell.assessment}).`);
      } else {
        const isAb = String(editCell.value).trim().toUpperCase() === "AB";
        await api(`/marks/${editCell.markId}`, {
          method: "PATCH",
          body: { marks_obtained: isAb ? null : Number(editCell.value), is_absent: isAb, reason: editCell.reason },
        });
        setMsg(`Updated mark for ${editCell.usn} with audit reason.`);
      }
      setEditCell(null);
      loadAll();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleCreateAssessment = async (e) => {
    e.preventDefault();
    setErr("");
    if (!selectedOffering) return setErr("Select a course with an active offering.");
    try {
      const a = await api("/assessments", {
        method: "POST",
        body: { offering_id: selectedOffering.offering_id, title, date, assessment_type: "CIE", max_marks: Number(maxMarks), weight: 1.0 },
      });
      setAssessment(a);
      setAssessments((prev) => [...prev, a]);
      setMsg(`Created Draft Assessment "${a.title}" (hidden from Student Portal until Published).`);
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handlePreviewMarks = async () => {
    if (!assessment) return setErr("Create or select an assessment first.");
    setErr("");
    try {
      const fd = new FormData();
      fd.append("raw_text", rawMarks);
      setPreview(await api(`/assessments/${assessment.assessment_id}/marks-imports/preview`, { method: "POST", body: fd }));
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleCommitMarks = async () => {
    if (!preview) return;
    setErr("");
    try {
      const res = await api(`/marks-imports/${preview.preview_id}/commit`, {
        method: "POST",
        body: { idempotency_key: `mk-${preview.preview_id}-${Date.now()}` },
      });
      setMsg(`Saved ${res.committed_count} mark record(s). Blanks kept as "Not Submitted".`);
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handlePublish = async () => {
    if (!assessment) return;
    setErr("");
    try {
      await api(`/assessments/${assessment.assessment_id}/publish`, { method: "POST" });
      setAssessment({ ...assessment, is_published: true });
      setAssessments((prev) => prev.map((x) => (x.assessment_id === assessment.assessment_id ? { ...x, is_published: true } : x)));
      setMsg(`Published "${assessment.title}" to Student Portal.`);
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleUploadResource = async (e) => {
    e.preventDefault();
    if (!selectedOffering || !resFile) return;
    setErr("");
    try {
      const fd = new FormData();
      fd.append("offering_id", String(selectedOffering.offering_id));
      fd.append("semester", String(selectedCourse?.semester || 3));
      fd.append("subject_code", selectedCourse?.course_code || "CS301");
      fd.append("resource_type", resType);
      fd.append("title", resTitle);
      if (resType === "question_paper") fd.append("exam_year", String(examYear));
      fd.append("file", resFile);
      await api("/resources", { method: "POST", body: fd });
      setResTitle("");
      setResFile(null);
      setMsg("Resource uploaded to private store.");
      loadAll();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const cieBars = matrix.rows.map((r) => ({ label: r.usn, value: r.cie_pct ?? 0 }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--accent)]">
            CIE Matrix • Ranks • Locked Correction Flow • Private PYQs
          </div>
          <h1 className="text-2xl font-display font-bold mt-1">Marks, Assessments & Course Resources</h1>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => downloadBlob("/marks/template", "marks_template.csv")} className="ff-btn ff-btn-outline !text-xs">
            Marks CSV Template
          </button>
        </div>
      </div>

      {/* 3D CIE Stage */}
      <div className="ff-card p-4">
        <div className="flex justify-between text-xs font-semibold text-[var(--muted)] mb-1">
          <span>Course CIE % Standing vs 40% Passing Plane</span>
          <span>Class Avg: {matrix.class_average !== null ? `${matrix.class_average}%` : "N/A"}</span>
        </div>
        <ThreeDataPrism mode="bars" items={cieBars} threshold={40} height={175} />
      </div>

      {err && <div className="p-3 rounded-xl bg-[var(--crimson-soft)] text-[var(--crimson)] text-xs font-medium">{err}</div>}
      {msg && <div className="p-3 rounded-xl bg-[var(--emerald-soft)] text-[var(--emerald)] text-xs font-medium">{msg}</div>}

      <div className="flex flex-wrap gap-2 text-xs font-semibold">
        {[
          { id: "matrix", label: "1. CIE Matrix, Locks & Batch Entry" },
          { id: "import_drafts", label: "2. Draft Assessments (Blank != Zero)" },
          { id: "resources", label: "3. Notes, Slides & PYQs" },
        ].map((t) => (
          <button key={t.id} type="button" onClick={() => setTab(t.id)} className={`ff-btn ${tab === t.id ? "ff-btn-primary" : "ff-btn-outline"} !py-2 !text-xs`}>
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: Course Marks Matrix + Lock + Pre/Post Lock Edits + Spreadsheet */}
      {tab === "matrix" && (
        <div className="space-y-5">
          <div className="ff-card overflow-hidden">
            <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-display font-bold text-base">Course Marks Matrix</h2>
              <div className="flex flex-wrap gap-1.5">
                {matrix.assessments.map((an) => (
                  <button key={an} type="button" onClick={() => handleLockAssessment(an)} className="ff-btn ff-btn-outline !py-1 !px-2.5 !text-[11px]">
                    Lock {an}
                  </button>
                ))}
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="ff-table text-xs">
                <thead>
                  <tr>
                    <th>USN</th>
                    <th>Student</th>
                    {matrix.assessments.map((an) => <th key={an}>{an}</th>)}
                    <th>CIE %</th>
                    <th>Rank</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {matrix.rows.map((r) => (
                    <tr key={r.student_id}>
                      <td className="font-mono font-semibold">{r.usn}</td>
                      <td>{r.name}</td>
                      {matrix.assessments.map((an) => (
                        <td key={an}>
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
                                  locked: Boolean(r.locked?.[an]),
                                })
                              }
                              className="underline decoration-dotted hover:text-[var(--accent)]"
                              title={r.locked?.[an] ? "Locked — submit HOD Correction Request" : "Edit mark before lock"}
                            >
                              {r.cells?.[an] || "—"} {r.locked?.[an] ? "(Locked)" : ""}
                            </button>
                          ) : (
                            "—"
                          )}
                        </td>
                      ))}
                      <td className="font-semibold tabular-nums">{r.cie_pct !== null ? `${r.cie_pct}%` : "—"}</td>
                      <td className="font-mono">#{r.rank || "—"}</td>
                      <td>{r.low_cie ? <span className="ff-badge ff-badge-red">Low CIE</span> : <span className="ff-badge ff-badge-green">OK</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {editCell && (
            <form onSubmit={submitCellChange} className="ff-card p-4 border-[var(--accent)]/40 bg-[var(--accent-soft)] space-y-2 text-xs">
              <div className="font-bold">
                {editCell.locked ? "Submit HOD Correction Request" : "Edit Unlocked Mark"} — {editCell.usn} ({editCell.assessment})
              </div>
              <div className="grid sm:grid-cols-3 gap-2">
                <input required value={editCell.value} onChange={(e) => setEditCell({ ...editCell, value: e.target.value })} placeholder={editCell.locked ? "Requested marks" : "Score or AB"} className="ff-input" />
                <input required value={editCell.reason} onChange={(e) => setEditCell({ ...editCell, reason: e.target.value })} placeholder="Mandatory reason (e.g., Re-totaling)" className="ff-input sm:col-span-2" />
              </div>
              <div className="flex gap-2">
                <button type="submit" className="ff-btn ff-btn-primary !py-1 !text-xs">Submit</button>
                <button type="button" onClick={() => setEditCell(null)} className="ff-btn ff-btn-outline !py-1 !text-xs">Cancel</button>
              </div>
            </form>
          )}

          {/* Quick Batch Entry + CSV Preview */}
          <div className="grid lg:grid-cols-2 gap-5 text-xs">
            <form onSubmit={handleSaveBatch} className="ff-card p-5 space-y-3">
              <h2 className="font-display font-bold text-base">Quick Batch Score Entry</h2>
              <div className="grid grid-cols-2 gap-2">
                <input required value={batchAssName} onChange={(e) => setBatchAssName(e.target.value)} placeholder="Assessment Name" className="ff-input" />
                <input required type="number" min={1} value={batchMax} onChange={(e) => setBatchMax(e.target.value)} placeholder="Max Marks" className="ff-input" />
              </div>
              <div className="max-h-40 overflow-y-auto space-y-1.5">
                {matrix.rows.slice(0, 12).map((r) => (
                  <div key={r.student_id} className="flex items-center justify-between gap-2">
                    <span className="font-mono">{r.usn} — {r.name}</span>
                    <input
                      value={batchScores[r.student_id] || ""}
                      onChange={(e) => setBatchScores({ ...batchScores, [r.student_id]: e.target.value })}
                      placeholder="Score / AB"
                      className="ff-input !w-24 !py-1"
                    />
                  </div>
                ))}
              </div>
              <button type="submit" className="ff-btn ff-btn-primary">Save Batch Marks</button>
            </form>

            <div className="ff-card p-5 space-y-3">
              <h2 className="font-display font-bold text-base">Marks Audit Trail</h2>
              <div className="max-h-52 overflow-y-auto">
                <table className="ff-table text-xs">
                  <thead><tr><th>USN</th><th>Assessment</th><th>Old → New</th><th>Original</th><th>Approved By</th></tr></thead>
                  <tbody>
                    {markAudit.map((l) => (
                      <tr key={l.log_id}>
                        <td className="font-mono">{l.usn}</td>
                        <td>{l.assessment_name}</td>
                        <td>{l.old_marks ?? "AB"} → <strong>{l.new_marks ?? "AB"}</strong></td>
                        <td>{l.original_marks ?? "—"}</td>
                        <td>{l.approved_by || l.editor_name}</td>
                      </tr>
                    ))}
                    {markAudit.length === 0 && <tr><td colSpan={5} className="text-center text-[var(--muted)] py-6">No mark edits logged yet.</td></tr>}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Phase 3 Draft Assessments (Blank != Zero) */}
      {tab === "import_drafts" && (
        <div className="ff-card p-5 space-y-4 text-xs">
          <h2 className="font-display font-bold text-base">Draft-First Assessments & Bulk Token Parser</h2>
          {assessments.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {assessments.map((a) => (
                <button
                  key={a.assessment_id}
                  type="button"
                  onClick={() => { setAssessment(a); setPreview(null); }}
                  className={`px-2.5 py-1 rounded-lg border ${assessment?.assessment_id === a.assessment_id ? "bg-[var(--accent-soft)] border-[var(--accent)] font-bold" : "bg-[var(--bg-subtle)] border-[var(--border)]"}`}
                >
                  {a.title} ({a.is_published ? "Published" : "Draft"})
                </button>
              ))}
            </div>
          )}
          <form onSubmit={handleCreateAssessment} className="grid sm:grid-cols-4 gap-2">
            <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title" className="ff-input" required />
            <input type="number" min={1} value={maxMarks} onChange={(e) => setMaxMarks(e.target.value)} placeholder="Max Marks" className="ff-input" required />
            <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="ff-input" required />
            <button type="submit" className="ff-btn ff-btn-outline">Create Draft Assessment</button>
          </form>
          <textarea rows={4} value={rawMarks} onChange={(e) => setRawMarks(e.target.value)} className="ff-textarea font-mono" />
          <div className="flex gap-2">
            <button type="button" onClick={handlePreviewMarks} className="ff-btn ff-btn-primary">Preview Marks</button>
            <button type="button" disabled={!preview?.can_commit} onClick={handleCommitMarks} className="ff-btn ff-btn-emerald">Commit Marks</button>
            {assessment && !assessment.is_published && <button type="button" onClick={handlePublish} className="ff-btn ff-btn-outline">Publish to Students</button>}
          </div>
          {preview && (
            <div className="max-h-40 overflow-y-auto border border-[var(--border)] rounded-lg">
              <table className="ff-table text-xs">
                <thead><tr><th>USN</th><th>Status</th><th>Score</th></tr></thead>
                <tbody>
                  {preview.rows.map((r, i) => (
                    <tr key={i}><td className="font-mono">{r.usn}</td><td>{r.status}</td><td>{r.score === null ? "—" : r.score}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* TAB 3: Private Resources & PYQs */}
      {tab === "resources" && (
        <div className="grid lg:grid-cols-2 gap-5 text-xs">
          <form onSubmit={handleUploadResource} className="ff-card p-5 space-y-3">
            <h2 className="font-display font-bold text-base">Upload Notes / Question Paper</h2>
            <input value={resTitle} onChange={(e) => setResTitle(e.target.value)} placeholder="Title" className="ff-input" required />
            <div className="grid grid-cols-2 gap-2">
              <select value={resType} onChange={(e) => setResType(e.target.value)} className="ff-select">
                <option value="notes">Notes</option>
                <option value="slides">Slides</option>
                <option value="question_paper">Question Paper (PYQ)</option>
                <option value="syllabus">Syllabus</option>
              </select>
              {resType === "question_paper" && (
                <input type="number" min={2000} max={2030} value={examYear} onChange={(e) => setExamYear(e.target.value)} className="ff-input" required />
              )}
            </div>
            <input type="file" accept=".pdf,.txt,.md,.csv" onChange={(e) => setResFile(e.target.files?.[0] || null)} className="block w-full" required />
            <button type="submit" className="ff-btn ff-btn-primary">Upload Resource</button>
          </form>

          <div className="ff-card p-5 space-y-2">
            <h2 className="font-display font-bold text-base">Published Course Resources ({resources.length})</h2>
            {resources.map((r) => (
              <div key={r.resource_id} className="p-2.5 rounded-lg bg-[var(--bg-subtle)] border border-[var(--border)] flex justify-between items-center">
                <div>
                  <div className="font-semibold">{r.title}</div>
                  <div className="text-[var(--muted)]">{r.subject_code} • Sem {r.semester} • {r.resource_type}</div>
                </div>
                <button type="button" onClick={() => downloadBlob(`/resources/${r.resource_id}/download`, `${r.title}.pdf`)} className="ff-btn ff-btn-outline !py-1 !px-2">Download</button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
