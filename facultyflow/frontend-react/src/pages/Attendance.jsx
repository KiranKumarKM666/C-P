import { useEffect, useState } from "react";
import { api, downloadBlob } from "../api";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";

const STATUSES = ["Present", "Absent", "Late", "On Duty", "Excused"];

export default function Attendance() {
  const { selectedCourseId, selectedOffering } = useCourse();
  const [mode, setMode] = useState("import"); // rollcall | import
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [period, setPeriod] = useState(2);
  const [isLab, setIsLab] = useState(false);

  const [students, setStudents] = useState([]);
  const [rollDraft, setRollDraft] = useState({});
  const [records, setRecords] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [explanations, setExplanations] = useState([]);

  // Unified Capture -> Verify -> Commit Studio
  const [rawText, setRawText] = useState("ABSENT: 001, 004");
  const [file, setFile] = useState(null);
  const [session, setSession] = useState(null);
  const [preview, setPreview] = useState(null);
  const [resolutions, setResolutions] = useState({});
  const [completeListConfirmed, setCompleteListConfirmed] = useState(false);

  // Live edit
  const [editId, setEditId] = useState(null);
  const [editStatus, setEditStatus] = useState("Present");
  const [editReason, setEditReason] = useState("");
  const [toast, setToast] = useState({ msg: "", type: "success" });

  const loadAll = async () => {
    if (!selectedCourseId) return;
    const [stus, recs, logs, exps] = await Promise.all([
      api(`/courses/${selectedCourseId}/students`).catch(() => []),
      api(`/attendance/records?course_id=${selectedCourseId}&date=${date}`).catch(() => []),
      api(`/attendance/audit-logs?course_id=${selectedCourseId}`).catch(() => []),
      api(`/absence-explanations?course_id=${selectedCourseId}`).catch(() => []),
    ]);
    setStudents(stus || []);
    setRecords(recs || []);
    setAuditLogs(logs || []);
    setExplanations(exps || []);

    const recMap = {};
    (recs || []).forEach((r) => {
      recMap[r.student_id] = { status: r.status, reason: r.reason || "" };
    });
    const draft = {};
    (stus || []).forEach((s) => {
      draft[s.student_id] = recMap[s.student_id] || { status: "Present", reason: "" };
    });
    setRollDraft(draft);
  };

  useEffect(() => {
    loadAll();
  }, [selectedCourseId, date]);

  const handleSaveRollCall = async () => {
    try {
      const payload = students.map((s) => ({
        student_id: s.student_id,
        status: rollDraft[s.student_id]?.status || "Present",
        reason: rollDraft[s.student_id]?.reason || "",
      }));
      const res = await api("/attendance", { method: "POST", body: { course_id: selectedCourseId, date, records: payload } });
      setToast({ msg: `Saved ${res.saved} roll-call records for ${res.date}.`, type: "success" });
      loadAll();
    } catch (e) {
      setToast({ msg: e.message, type: "error" });
    }
  };

  const handleLockDate = async () => {
    try {
      const res = await api(`/courses/${selectedCourseId}/attendance/lock?date=${date}`, { method: "POST" });
      setToast({ msg: `Locked ${res.locked} records for ${res.date}.`, type: "success" });
      loadAll();
    } catch (e) {
      setToast({ msg: e.message, type: "error" });
    }
  };

  const handlePreviewImport = async (e) => {
    e.preventDefault();
    if (!selectedOffering) return setToast({ msg: "Select an active course offering first.", type: "error" });
    try {
      const s =
        session ||
        (await api("/sessions", {
          method: "POST",
          body: {
            offering_id: selectedOffering.offering_id,
            date,
            period_start: Number(period),
            period_end: isLab ? Math.min(8, Number(period) + 1) : Number(period),
            is_lab: isLab,
          },
        }));
      setSession(s);

      const fd = new FormData();
      if (file) fd.append("file", file);
      else fd.append("raw_text", rawText);
      const res = await api(`/sessions/${s.session_id}/attendance-imports/preview`, { method: "POST", body: fd });
      setPreview(res);
      setResolutions({});
      setCompleteListConfirmed(false);
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const handleCommitImport = async () => {
    if (!preview) return;
    try {
      const res = await api(`/attendance-imports/${preview.preview_id}/commit`, {
        method: "POST",
        body: { complete_list_confirmed: completeListConfirmed, resolutions, idempotency_key: `ui-${preview.preview_id}-${Date.now()}` },
      });
      setToast({
        msg: `Committed ${res.committed_count} row(s): ${res.present_total} Present, ${res.absent_total} Absent, ${res.unmarked_count} Unmarked.`,
        type: "success",
      });
      loadAll();
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const submitEdit = async (attendanceId) => {
    try {
      await api(`/attendance/${attendanceId}`, { method: "PUT", body: { status: editStatus, reason: editReason } });
      setEditId(null);
      setEditReason("");
      setToast({ msg: "Attendance updated with audit reason.", type: "success" });
      loadAll();
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const reviewExp = async (id, status) => {
    try {
      await api(`/absence-explanations/${id}/review`, { method: "POST", body: { status, note: status } });
      setToast({ msg: `Marked proof #${id} as ${status}.`, type: "success" });
      loadAll();
    } catch (e2) {
      setToast({ msg: e2.message, type: "error" });
    }
  };

  const unresolvedCount = (preview?.ambiguous || []).filter((a) => !resolutions[a.source_token]).length;
  const blocked =
    !preview || preview.detected_mode === "conflict" || (preview.conflicts?.length || 0) > 0 || (preview.duplicates?.length || 0) > 0 || unresolvedCount > 0;

  return (
    <div className="space-y-6 animate-reveal">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-serif-display text-2xl sm:text-3xl font-normal">Attendance Capture & Audit</h1>
          <p className="text-xs text-[var(--muted)] mt-0.5">Verify rosters before commit; resolve ambiguity; lock records cleanly.</p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="field-input !w-auto !min-h-[36px] !py-1 text-xs" />
          <select value={period} onChange={(e) => setPeriod(Number(e.target.value))} className="field-select !w-auto !min-h-[36px] !py-1 text-xs">
            {[1, 2, 3, 4, 5, 6, 7, 8].map((p) => <option key={p} value={p}>Period {p}</option>)}
          </select>
          <button type="button" onClick={handleLockDate} className="btn-outline !min-h-[36px] !py-1 !px-3.5 !text-xs">
            Lock Date
          </button>
        </div>
      </div>

      {/* Figma Pill Switcher */}
      <div className="inline-flex gap-1.5 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs font-medium">
        <button type="button" onClick={() => setMode("import")} className={`px-4 py-1.5 rounded-full transition-colors ${mode === "import" ? "bg-[var(--ink)] text-white font-semibold" : "text-[var(--muted)]"}`}>
          Smart Import (Text / CSV / XLSX / Photo)
        </button>
        <button type="button" onClick={() => setMode("rollcall")} className={`px-4 py-1.5 rounded-full transition-colors ${mode === "rollcall" ? "bg-[var(--ink)] text-white font-semibold" : "text-[var(--muted)]"}`}>
          Manual 5-Status Roll Call
        </button>
      </div>

      {mode === "import" ? (
        <div className="grid lg:grid-cols-2 gap-5">
          {/* Claude Code Dark Monospace Terminal Input */}
          <form onSubmit={handlePreviewImport} className="editorial-card p-5 space-y-4">
            <div className="flex items-center justify-between text-xs">
              <span className="font-serif-display text-lg font-medium">Source Input (Period {period})</span>
              <div className="flex items-center gap-3">
                <label className="flex items-center gap-1.5 text-[var(--muted)]">
                  <input type="checkbox" checked={isLab} onChange={(e) => setIsLab(e.target.checked)} /> Lab Block
                </label>
                <button type="button" onClick={() => downloadBlob("/attendance/template", "attendance_template.csv")} className="text-[var(--coral)] font-semibold hover:underline">
                  Template CSV
                </button>
              </div>
            </div>

            <div className="claude-terminal p-3.5 space-y-2">
              <div className="text-[11px] text-[#a09d96] flex justify-between">
                <span>Paste roll numbers or attendance notes</span>
                <button type="button" onClick={() => { setFile(null); setRawText("ABSENT: 001, 004"); }} className="text-[var(--coral)] hover:underline">
                  Load sample
                </button>
              </div>
              <textarea
                rows={6}
                value={rawText}
                onChange={(e) => { setFile(null); setRawText(e.target.value); }}
                className="w-full bg-transparent text-[#faf9f5] outline-none text-xs leading-relaxed resize-none"
                placeholder={"ABSENT: 021, 034\nPRESENT: 001 002\n005 P / 006 A"}
              />
            </div>

            <div className="editorial-soft p-3 flex items-center justify-between gap-2 text-xs">
              <span className="text-[var(--muted)]">Or attach CSV / XLSX / UTF-8 TXT / Roll-call Photo:</span>
              <input type="file" accept=".csv,.xlsx,.txt,.png,.jpg,.jpeg" onChange={(e) => setFile(e.target.files?.[0] || null)} className="text-xs max-w-[200px]" />
            </div>

            <button type="submit" className="btn-coral w-full">Parse & Verify Against Roster</button>
          </form>

          {/* Right Pane: Ambiguity & Completeness Check */}
          <div className="editorial-card p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="font-serif-display text-lg font-medium">Verification & Reconciliation</h2>
              {preview && <span className="pill pill-lilac font-mono">{preview.detected_mode}</span>}
            </div>

            {!preview ? (
              <div className="editorial-soft p-8 text-center text-xs text-[var(--muted)]">
                Run Parse & Verify on the left to inspect matched students, resolve ambiguous suffixes, and review totals before writing to the database.
              </div>
            ) : (
              <div className="space-y-4 text-xs">
                <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 text-center">
                  {["matched", "ambiguous", "duplicate", "conflict", "unmatched", "unmarked"].map((k) => (
                    <div key={k} className="editorial-soft p-2">
                      <div className="font-bold text-sm tabular-nums">{preview.summary?.[k] ?? 0}</div>
                      <div className="text-[10px] text-[var(--muted)]">{k}</div>
                    </div>
                  ))}
                </div>

                {(preview.conflicts?.length > 0 || preview.duplicates?.length > 0) && (
                  <div className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] space-y-1">
                    <div className="font-bold">Commit Blocked — Resolve Errors:</div>
                    {[...(preview.conflicts || []), ...(preview.duplicates || [])].map((e, i) => (
                      <div key={i}>• {e.token}: {e.error}</div>
                    ))}
                  </div>
                )}

                {preview.ambiguous?.map((a) => (
                  <div key={a.source_token} className="p-3 rounded-xl bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)] flex flex-wrap items-center justify-between gap-2">
                    <span>Ambiguous token <code>{a.source_token}</code> ({a.proposed_status})</span>
                    <select
                      value={resolutions[a.source_token] || ""}
                      onChange={(e) => setResolutions({ ...resolutions, [a.source_token]: Number(e.target.value) })}
                      className="field-select !w-auto !min-h-[32px] !py-1 !text-xs"
                    >
                      <option value="">Choose exact student...</option>
                      {a.candidates.map((c) => <option key={c.student_id} value={c.student_id}>{c.usn} — {c.name}</option>)}
                    </select>
                  </div>
                ))}

                {(preview.detected_mode === "absent-list" || preview.detected_mode === "present-list") && (
                  <label className="editorial-soft p-3 flex items-start gap-2.5 cursor-pointer">
                    <input type="checkbox" checked={completeListConfirmed} onChange={(e) => setCompleteListConfirmed(e.target.checked)} className="mt-0.5" />
                    <span>
                      <strong>Complete list declaration:</strong> Unlisted enrolled students will be marked{" "}
                      <strong>{preview.detected_mode === "absent-list" ? "Present" : "Absent"}</strong> (otherwise kept Unmarked).
                    </span>
                  </label>
                )}

                <button type="button" disabled={blocked} onClick={handleCommitImport} className="btn-ink w-full">
                  Commit Session Attendance
                </button>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="editorial-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-serif-display text-lg font-medium">Quick Roll Call ({date})</h2>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => {
                  const next = {};
                  students.forEach((s) => (next[s.student_id] = { status: "Present", reason: rollDraft[s.student_id]?.reason || "" }));
                  setRollDraft(next);
                }}
                className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs"
              >
                All Present
              </button>
              <button
                type="button"
                onClick={() => {
                  const next = {};
                  students.forEach((s) => (next[s.student_id] = { status: "Absent", reason: rollDraft[s.student_id]?.reason || "" }));
                  setRollDraft(next);
                }}
                className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs"
              >
                All Absent
              </button>
              <button type="button" onClick={handleSaveRollCall} className="btn-coral !min-h-[34px] !py-1 !px-4 !text-xs">
                Save Roll Call
              </button>
            </div>
          </div>

          <div className="overflow-x-auto border border-[var(--border)] rounded-xl">
            <table className="data-table text-xs">
              <thead><tr><th>USN</th><th>Student</th><th>Status</th><th>Day Note</th></tr></thead>
              <tbody>
                {students.map((s) => (
                  <tr key={s.student_id}>
                    <td className="font-mono font-semibold">{s.usn}</td>
                    <td>{s.name}</td>
                    <td>
                      <select
                        value={rollDraft[s.student_id]?.status || "Present"}
                        onChange={(e) => setRollDraft({ ...rollDraft, [s.student_id]: { ...rollDraft[s.student_id], status: e.target.value } })}
                        className="field-select !w-32 !min-h-[32px] !py-1 !text-xs"
                      >
                        {STATUSES.map((st) => <option key={st}>{st}</option>)}
                      </select>
                    </td>
                    <td>
                      <input
                        value={rollDraft[s.student_id]?.reason || ""}
                        onChange={(e) => setRollDraft({ ...rollDraft, [s.student_id]: { ...rollDraft[s.student_id], reason: e.target.value } })}
                        placeholder="Optional reason (e.g. NSS / Medical)"
                        className="field-input !min-h-[32px] !py-1 !text-xs"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Committed Records + Absence Proofs + Audit Trail */}
      <div className="grid lg:grid-cols-3 gap-5">
        <div className="editorial-card overflow-hidden">
          <div className="px-4 py-3 border-b border-[var(--border)] font-serif-display font-medium text-base">Committed ({date})</div>
          <div className="max-h-64 overflow-y-auto">
            <table className="data-table text-xs">
              <thead><tr><th>USN</th><th>Status</th><th>Action</th></tr></thead>
              <tbody>
                {records.map((r) => (
                  <tr key={r.attendance_id}>
                    <td className="font-mono">{r.usn}</td>
                    <td><span className={`pill ${r.status === "Absent" ? "pill-red" : "pill-green"}`}>{r.status}</span></td>
                    <td>
                      {editId === r.attendance_id ? (
                        <div className="space-y-1">
                          <select value={editStatus} onChange={(e) => setEditStatus(e.target.value)} className="field-select !min-h-[28px] !py-0.5 !text-[11px]">
                            {STATUSES.map((s) => <option key={s}>{s}</option>)}
                          </select>
                          <input value={editReason} onChange={(e) => setEditReason(e.target.value)} placeholder="Mandatory reason" className="field-input !min-h-[28px] !py-0.5 !text-[11px]" />
                          <button type="button" onClick={() => submitEdit(r.attendance_id)} className="btn-ink !min-h-[26px] !py-0.5 !px-2.5 !text-[11px]">Save</button>
                        </div>
                      ) : (
                        <button type="button" disabled={r.is_locked} onClick={() => { setEditId(r.attendance_id); setEditStatus(r.status); }} className="btn-outline !min-h-[26px] !py-0.5 !px-2.5 !text-[11px]">
                          {r.is_locked ? "Locked" : "Edit"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
                {records.length === 0 && <tr><td colSpan={3} className="text-center text-[var(--muted)] py-6">No committed rows on {date}.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>

        <div className="editorial-card overflow-hidden">
          <div className="px-4 py-3 border-b border-[var(--border)] font-serif-display font-medium text-base">Student Absence Proofs</div>
          <div className="max-h-64 overflow-y-auto p-3 space-y-2 text-xs">
            {explanations.map((ex) => (
              <div key={ex.explanation_id} className="editorial-soft p-2.5 space-y-1">
                <div className="font-semibold">{ex.usn} ({ex.date} P{ex.period}) • {ex.status}</div>
                <div className="text-[var(--muted)]">{ex.reason}</div>
                <div className="flex gap-1.5 pt-1">
                  {ex.has_proof && <button type="button" onClick={() => downloadBlob(`/absence-explanations/${ex.explanation_id}/proof`, `proof_${ex.explanation_id}`)} className="btn-outline !min-h-[26px] !py-0.5 !px-2 !text-[10px]">Proof</button>}
                  <button type="button" onClick={() => reviewExp(ex.explanation_id, "Accepted")} className="btn-ink !min-h-[26px] !py-0.5 !px-2 !text-[10px]">Accept</button>
                  <button type="button" onClick={() => reviewExp(ex.explanation_id, "Declined")} className="btn-outline !min-h-[26px] !py-0.5 !px-2 !text-[10px]">Decline</button>
                </div>
              </div>
            ))}
            {explanations.length === 0 && <div className="text-[var(--muted)] text-center py-6">No student proofs submitted.</div>}
          </div>
        </div>

        <div className="editorial-card overflow-hidden">
          <div className="px-4 py-3 border-b border-[var(--border)] font-serif-display font-medium text-base">Attendance Audit Log</div>
          <div className="max-h-64 overflow-y-auto">
            <table className="data-table text-xs">
              <thead><tr><th>USN</th><th>Change</th><th>Reason</th></tr></thead>
              <tbody>
                {auditLogs.map((l) => (
                  <tr key={l.log_id}>
                    <td className="font-mono">{l.usn}</td>
                    <td>{l.old_status} → <strong>{l.new_status}</strong></td>
                    <td className="text-[var(--muted)]">{l.reason}</td>
                  </tr>
                ))}
                {auditLogs.length === 0 && <tr><td colSpan={3} className="text-center text-[var(--muted)] py-6">No audit changes yet.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
