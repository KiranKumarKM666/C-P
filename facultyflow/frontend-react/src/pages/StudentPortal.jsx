import { useEffect, useState } from "react";
import { BarElement, CategoryScale, Chart as ChartJS, LinearScale, Tooltip } from "chart.js";
import { Bar } from "react-chartjs-2";
import { api, downloadBlob } from "../api";
import { Toast } from "../components/Toast";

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
  const [expSessId, setExpSessId] = useState("1");
  const [expReason, setExpReason] = useState("");
  const [expFile, setExpFile] = useState(null);
  const [cmpCategory, setCmpCategory] = useState("studies");
  const [cmpEscalate, setCmpEscalate] = useState(false);
  const [cmpDesc, setCmpDesc] = useState("");
  const [toast, setToast] = useState({ msg: "", type: "success" });

  const loadAll = async () => {
    const [mc, sme, td, rs, cmps, leg] = await Promise.all([
      api("/me/courses").catch(() => ({ courses: [] })),
      api("/student/me").catch(() => ({ courses: [] })),
      api("/me/today").catch(() => ({ date: "", periods: [] })),
      api("/resources").catch(() => []),
      api("/complaints").catch(() => []),
      api("/student-portal").catch(() => null),
    ]);
    setCourses(mc?.courses || []);
    setStudentMe(sme || { courses: [] });
    setToday(td || { date: "", periods: [] });
    setResources(rs || []);
    setComplaints(cmps || []);
    setLegacyData(leg);
  };

  useEffect(() => {
    loadAll();
  }, []);

  const cieScores = studentMe.courses?.[0]?.cie_scores || [];
  const displayCourses = courses.length > 0 ? courses : (studentMe.courses || []).map((sc) => ({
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
      return { explanation: c.status === "need" ? `Attend next ${c.needed} consecutive classes to reach 75%.` : `Safe buffer: you can miss up to ${c.canMiss} classes and stay >=75%.` };
    })(),
  }));

  return (
    <div className="space-y-6 animate-reveal">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      <div>
        <h1 className="font-serif-display text-2xl sm:text-3xl font-normal">My Courses, Recovery Math & Support</h1>
        <p className="text-xs text-[var(--muted)] mt-0.5">Read-only verified standing under active institutional rules.</p>
      </div>

      {/* Course Cards First */}
      <div className="grid md:grid-cols-2 gap-4">
        {displayCourses.map((c) => {
          const pct = c.attendance_pct ?? 0;
          const legacyCourse = studentMe.courses?.find((sc) => sc.course_id === c.course_id);
          return (
            <div key={c.offering_id} className="editorial-card p-5 space-y-3">
              <div className="flex justify-between items-start gap-2">
                <div>
                  <span className="font-mono text-xs text-[var(--muted)]">{c.course_code} • Section {c.section}</span>
                  <h2 className="font-serif-display text-xl font-medium">{c.course_name}</h2>
                </div>
                <span className={`pill ${c.risk_level === "Red" ? "pill-red" : c.risk_level === "Green" ? "pill-green" : "pill-amber"}`}>
                  {c.risk_level}
                </span>
              </div>

              {/* Threshold rail */}
              <div className="space-y-1.5">
                <div className="relative h-2.5 rounded-full bg-[var(--bg-card-tint)] overflow-hidden">
                  <div className={`h-full rounded-full ${pct >= 75 ? "bg-emerald-600" : "bg-rose-600"}`} style={{ width: `${Math.min(100, pct)}%` }} />
                  <div className="absolute top-0 bottom-0 w-0.5 bg-[var(--ink)]/50" style={{ left: "75%" }} />
                </div>
                <div className="text-xs font-medium">{c.plain_language}</div>
                <div className="text-xs text-[var(--muted)]">
                  Target ({c.policy?.min_attendance_pct}%): <strong>{c.recovery?.explanation}</strong>
                </div>
              </div>

              {c.reasons?.length > 0 && <div className="text-xs text-[var(--cream-warn-ink)]">Flags: {c.reasons.join(" • ")}</div>}

              {legacyCourse?.advisories?.length > 0 && (
                <div className="space-y-1.5 pt-2 border-t border-[var(--border)]">
                  <div className="text-xs font-semibold text-[var(--mint-ink)]">Faculty-Approved Advisories:</div>
                  {legacyCourse.advisories.map((ad) => (
                    <div key={ad.advisory_id} className="p-2.5 rounded-xl bg-[var(--mint-bg)] text-xs whitespace-pre-wrap">{ad.final_message}</div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* CIE Scores Chart */}
      {cieScores.length > 0 && (
        <div className="editorial-card p-5">
          <div className="font-serif-display text-lg font-medium mb-3">Published CIE Assessment Breakdown (%)</div>
          <div className="h-44">
            <Bar
              data={{
                labels: cieScores.map((s) => s.assessment_name),
                datasets: [{ label: "Score %", data: cieScores.map((s) => s.pct), backgroundColor: "#cc785c", borderRadius: 6 }],
              }}
              options={{ maintainAspectRatio: false, scales: { y: { min: 0, max: 100 } }, plugins: { legend: { display: false } } }}
            />
          </div>
        </div>
      )}

      {/* Support & Resource Cards */}
      <div className="grid lg:grid-cols-3 gap-5 text-xs">
        <div className="editorial-card p-5 space-y-3">
          <div className="font-serif-display text-lg font-medium">Request Correction & Proof</div>
          <form onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api("/student/correction-request", { method: "POST", body: { mark_id: Number(markAppealId), requested_marks: Number(markAppealVal), reason: markAppealReason } });
              setMarkAppealId(""); setMarkAppealVal(""); setMarkAppealReason("");
              setToast({ msg: "Submitted mark correction appeal to HOD queue.", type: "success" });
            } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
          }} className="pt-2 border-t border-[var(--border)] space-y-2">
            <div className="font-semibold">Appeal a CIE Mark</div>
            <select required value={markAppealId} onChange={(e) => setMarkAppealId(e.target.value)} className="field-select">
              <option value="">Select CIE assessment...</option>
              {cieScores.filter((s) => s.mark_id).map((s) => (
                <option key={s.mark_id} value={s.mark_id}>{s.assessment_name} ({s.marks_obtained}/{s.max_marks})</option>
              ))}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <input required type="number" step="0.5" min={0} value={markAppealVal} onChange={(e) => setMarkAppealVal(e.target.value)} placeholder="Expected marks" className="field-input" />
              <input required value={markAppealReason} onChange={(e) => setMarkAppealReason(e.target.value)} placeholder="Reason" className="field-input" />
            </div>
            <button type="submit" className="btn-outline w-full">Submit Mark Appeal</button>
          </form>

          <form onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api(`/attendance/${corrId}/correction-requests`, { method: "POST", body: { requested_status: corrStatus, reason: corrReason } });
              setCorrId(""); setCorrReason(""); setToast({ msg: "Submitted to HOD Inbox.", type: "success" });
            } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
          }} className="space-y-2">
            <input required value={corrId} onChange={(e) => setCorrId(e.target.value)} placeholder="Attendance Record ID" className="field-input font-mono" />
            <select value={corrStatus} onChange={(e) => setCorrStatus(e.target.value)} className="field-select">
              {["Present", "On Duty", "Excused", "Late"].map((s) => <option key={s}>{s}</option>)}
            </select>
            <input required value={corrReason} onChange={(e) => setCorrReason(e.target.value)} placeholder="Reason" className="field-input" />
            <button type="submit" className="btn-coral w-full">Request Correction</button>
          </form>

          {legacyData?.recent_attendance?.length > 0 && (
            <div className="pt-2 border-t border-[var(--border)] max-h-32 overflow-y-auto space-y-1">
              {legacyData.recent_attendance.slice(0, 6).map((a) => (
                <div key={a.attendance_id} className="editorial-soft px-2.5 py-1.5 flex justify-between">
                  <span className="font-mono">#{a.attendance_id} • {a.date}</span>
                  <button type="button" onClick={() => setCorrId(String(a.attendance_id))} className="text-[var(--coral)] underline">{a.status} (Select)</button>
                </div>
              ))}
            </div>
          )}

          <form onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api("/student/correction-request", { method: "POST", body: { mark_id: Number(markAppealId), requested_marks: Number(markAppealVal), reason: markAppealReason } });
              setMarkAppealId(""); setMarkAppealVal(""); setMarkAppealReason("");
              setToast({ msg: "Submitted mark correction appeal to HOD queue.", type: "success" });
            } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
          }} className="pt-2 border-t border-[var(--border)] space-y-2">
            <div className="font-semibold">Appeal a CIE Mark</div>
            <select required value={markAppealId} onChange={(e) => setMarkAppealId(e.target.value)} className="field-select">
              <option value="">Select CIE assessment...</option>
              {cieScores.filter((s) => s.mark_id).map((s) => (
                <option key={s.mark_id} value={s.mark_id}>{s.assessment_name} ({s.marks_obtained}/{s.max_marks})</option>
              ))}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <input required type="number" step="0.5" min={0} value={markAppealVal} onChange={(e) => setMarkAppealVal(e.target.value)} placeholder="Expected marks" className="field-input" />
              <input required value={markAppealReason} onChange={(e) => setMarkAppealReason(e.target.value)} placeholder="Reason" className="field-input" />
            </div>
            <button type="submit" className="btn-outline w-full">Submit Mark Appeal</button>
          </form>

          <form onSubmit={async (e) => {
            e.preventDefault();
            const fd = new FormData(); fd.append("session_id", expSessId); fd.append("reason", expReason); if (expFile) fd.append("file", expFile);
            await api("/absence-explanations", { method: "POST", body: fd }).then(() => { setExpReason(""); setExpFile(null); setToast({ msg: "Proof submitted.", type: "success" }); }).catch((e2) => setToast({ msg: e2.message, type: "error" }));
          }} className="pt-2 border-t border-[var(--border)] space-y-2">
            <div className="font-semibold">Upload Absence Proof</div>
            <input required type="number" min={1} value={expSessId} onChange={(e) => setExpSessId(e.target.value)} className="field-input font-mono" placeholder="Session ID" />
            <input required value={expReason} onChange={(e) => setExpReason(e.target.value)} className="field-input" placeholder="Absence reason" />
            <input type="file" accept=".pdf,.png,.jpg,.jpeg,.txt" onChange={(e) => setExpFile(e.target.files?.[0] || null)} className="block w-full" />
            <button type="submit" className="btn-outline w-full">Submit Proof</button>
          </form>
        </div>

        <div className="editorial-card p-5 space-y-3">
          <div className="font-serif-display text-lg font-medium">Notes & PYQs ({resources.length})</div>
          {resources.map((r) => (
            <div key={r.resource_id} className="editorial-soft p-3 flex justify-between items-center">
              <div><strong>{r.title}</strong><div className="text-[var(--muted)]">{r.subject_code} • {r.resource_type}</div></div>
              <button type="button" onClick={() => downloadBlob(`/resources/${r.resource_id}/download`, `${r.title}.pdf`)} className="btn-outline !min-h-[30px] !py-1 !px-3">Get</button>
            </div>
          ))}
          {resources.length === 0 && <div className="text-[var(--muted)]">No course materials posted yet.</div>}
          {today.periods?.length > 0 && (
            <div className="pt-2 border-t border-[var(--border)] space-y-1">
              <div className="font-semibold">Today's Classes:</div>
              {today.periods.map((p) => <div key={p.slot_id} className="text-[var(--muted)]">P{p.period}: {p.course_code} ({p.room})</div>)}
            </div>
          )}
        </div>

        <div className="editorial-card p-5 space-y-3">
          <div className="font-serif-display text-lg font-medium">Private Grievances</div>
          <p className="text-[var(--muted)]">Strictly isolated from faculty; handled by HOD or escalated to Principal.</p>
          <form onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api("/student/correction-request", { method: "POST", body: { mark_id: Number(markAppealId), requested_marks: Number(markAppealVal), reason: markAppealReason } });
              setMarkAppealId(""); setMarkAppealVal(""); setMarkAppealReason("");
              setToast({ msg: "Submitted mark correction appeal to HOD queue.", type: "success" });
            } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
          }} className="pt-2 border-t border-[var(--border)] space-y-2">
            <div className="font-semibold">Appeal a CIE Mark</div>
            <select required value={markAppealId} onChange={(e) => setMarkAppealId(e.target.value)} className="field-select">
              <option value="">Select CIE assessment...</option>
              {cieScores.filter((s) => s.mark_id).map((s) => (
                <option key={s.mark_id} value={s.mark_id}>{s.assessment_name} ({s.marks_obtained}/{s.max_marks})</option>
              ))}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <input required type="number" step="0.5" min={0} value={markAppealVal} onChange={(e) => setMarkAppealVal(e.target.value)} placeholder="Expected marks" className="field-input" />
              <input required value={markAppealReason} onChange={(e) => setMarkAppealReason(e.target.value)} placeholder="Reason" className="field-input" />
            </div>
            <button type="submit" className="btn-outline w-full">Submit Mark Appeal</button>
          </form>

          <form onSubmit={async (e) => {
            e.preventDefault();
            const res = await api("/complaints", { method: "POST", body: { category: cmpCategory, escalate_to_principal: cmpEscalate, description: cmpDesc } }).catch((e2) => { setToast({ msg: e2.message, type: "error" }); return null; });
            if (res) { setCmpDesc(""); setToast({ msg: `Filed ${res.reference_code} → ${res.escalated_to}`, type: "success" }); loadAll(); }
          }} className="space-y-2">
            <select value={cmpCategory} onChange={(e) => setCmpCategory(e.target.value)} className="field-select">
              <option value="studies">Academic / Grading</option><option value="timetable">Timetable</option><option value="facilities">Facilities</option><option value="other">Other</option>
            </select>
            <textarea required rows={2} value={cmpDesc} onChange={(e) => setCmpDesc(e.target.value)} placeholder="Describe concern privately..." className="field-textarea" />
            <label className="flex items-center gap-1.5"><input type="checkbox" checked={cmpEscalate} onChange={(e) => setCmpEscalate(e.target.checked)} /> Escalate above HOD (Principal)</label>
            <button type="submit" className="btn-outline w-full">Submit Private Complaint</button>
          </form>
          <div className="space-y-2 max-h-40 overflow-y-auto pt-2 border-t border-[var(--border)]">
            {complaints.map((c) => (
              <div key={c.complaint_id} className="editorial-soft p-2.5 space-y-1">
                <div className="font-mono font-semibold">{c.reference_code} • {c.status}</div>
                <div>{c.description}</div>
                {c.replies?.map((r) => <div key={r.reply_id} className="text-[var(--coral)]">↳ {r.sender_role}: {r.body}</div>)}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
