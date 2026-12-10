import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, downloadBlob, getUser } from "../api";
import ParentNotifications from "../components/ParentNotifications";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";

const REPORT_TYPES = [
  { kind: "attendance", title: "1. Attendance Summary" },
  { kind: "cie", title: "2. CIE & Marks Sheet" },
  { kind: "deficit", title: "3. Deficits Priority Report" },
  { kind: "flagged", title: "4. Flagged Students" },
  { kind: "subject_performance", title: "5. Subject Performance" },
  { kind: "correction_audit", title: "6. Correction Audit Trail" },
  { kind: "intervention_followup", title: "7. Intervention Follow-Ups" },
];

const QUEUES = [
  { id: "enrollment_and_account", label: "Enrollment & Accounts" },
  { id: "corrections", label: "Corrections" },
  { id: "complaints", label: "Complaints" },
  { id: "schedule_and_delegations", label: "Delegations & Swaps" },
  { id: "messaging_alerts", label: "Messaging Alerts" },
];

export default function Governance({ defaultTab = "roster" }) {
  const user = getUser();
  const isHod = user?.role === "admin";
  const { selectedCourseId, selectedCourse, selectedOffering, offerings, courses, selectCourse, refreshCourses } = useCourse();
  const [tab, setTab] = useState(defaultTab);
  const [toast, setToast] = useState({ msg: "", type: "success" });

  // Roster & Guardians
  const [students, setStudents] = useState([]);
  const [search, setSearch] = useState("");
  const [usn, setUsn] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [editing, setEditing] = useState(null);
  const [uploadFile, setUploadFile] = useState(null);
  const [guardianStudentId, setGuardianStudentId] = useState("");
  const [gName, setGName] = useState("");
  const [gPhone, setGPhone] = useState("+9198");
  const [optIn, setOptIn] = useState(true);
  const [allowMarks, setAllowMarks] = useState(false);

  // Reports
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  // HOD Inbox & Settings
  const [inbox, setInbox] = useState(null);
  const [activeQueue, setActiveQueue] = useState("enrollment_and_account");
  const [complaints, setComplaints] = useState([]);
  const [replyText, setReplyText] = useState({});
  const [users, setUsers] = useState([]);
  const [policies, setPolicies] = useState([]);
  const [settings, setSettings] = useState({ attendance_critical: 75, attendance_advisory: 85, cie_low: 40, cie_drop: 20 });
  const [cName, setCName] = useState("");
  const [cCode, setCCode] = useState("");
  const [cSem, setCSem] = useState(3);
  const [cFac, setCFac] = useState("");
  const [uName, setUName] = useState("");
  const [uEmail, setUEmail] = useState("");
  const [uRole, setURole] = useState("faculty");
  const [uPass, setUPass] = useState("faculty123");
  const [editingUser, setEditingUser] = useState(null);
  const [resetRequests, setResetRequests] = useState([]);
  const [delFacultyId, setDelFacultyId] = useState("");
  const [delOfferingId, setDelOfferingId] = useState("");
  const [delReason, setDelReason] = useState("");

  useEffect(() => {
    if (!isHod && (defaultTab === "inbox" || defaultTab === "settings")) setTab("roster");
    else setTab(defaultTab);
  }, [defaultTab, isHod]);

  const loadAll = async () => {
    if (selectedCourseId) {
      const stus = await api(`/courses/${selectedCourseId}/students`).catch(() => []);
      setStudents(stus || []);
      if (stus?.length && !guardianStudentId) setGuardianStudentId(String(stus[0].student_id));
    }
    if (isHod) {
      const [ib, cmps, pols, us, pwr, st] = await Promise.all([
        api("/hod/inbox").catch(() => null),
        api("/complaints").catch(() => []),
        api("/policies").catch(() => []),
        api("/users").catch(() => []),
        api("/auth/password-requests").catch(() => []),
        api("/settings").catch(() => null),
      ]);
      setInbox(ib?.queues || {});
      setComplaints(cmps || []);
      setPolicies(pols || []);
      setUsers(us || []);
      setResetRequests(pwr || []);
      if (st) setSettings(st);
      const facs = (us || []).filter((u) => u.role === "faculty");
      if (facs.length) {
        if (!delFacultyId) setDelFacultyId(String(facs[0].user_id));
        if (!cFac) setCFac(String(facs[0].user_id));
      }
      if (offerings.length && !delOfferingId) setDelOfferingId(String(offerings[0].offering_id));
    }
  };

  useEffect(() => {
    loadAll();
  }, [selectedCourseId, offerings.length, isHod]);

  const filtered = students.filter((s) => `${s.usn} ${s.name} ${s.email || ""}`.toLowerCase().includes(search.toLowerCase()));
  const currentItems = inbox?.[activeQueue]?.items || [];

  return (
    <div className="space-y-6 animate-reveal">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-serif-display text-2xl sm:text-3xl font-normal">{isHod ? "Department Governance & Reports" : "Roster, Guardians & Reports"}</h1>
          <p className="text-xs text-[var(--muted)] mt-0.5">Manage enrolled students, consent links, audit reports{isHod ? ", and separated HOD queues" : ""}.</p>
        </div>

        <div className="inline-flex flex-wrap gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs font-medium">
          {[
            { id: "roster", label: "Roster & Guardians" },
            { id: "reports", label: "Reports (PDF / XLSX)" },
            { id: "parent", label: "Parent WhatsApp" },
            ...(isHod ? [{ id: "inbox", label: "HOD Inbox (5 Queues)" }, { id: "settings", label: "Courses, Users & Policy" }] : []),
          ].map((t) => (
            <button key={t.id} type="button" onClick={() => setTab(t.id)} className={`px-3.5 py-1.5 rounded-full transition-colors ${tab === t.id ? "bg-[var(--ink)] text-white font-semibold" : "text-[var(--muted)]"}`}>
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {/* TAB 1: Enrolled Student Roster (Reference Photo 4: Left Roster Table + Right Enroll/Bulk Cards + Demo Loader) */}
      {tab === "roster" && (
        <div className="space-y-5 text-xs">
          <div className="editorial-card p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <div>
                <div className="font-serif-display text-lg font-medium">Enrolled Student Roster</div>
                <div className="text-[11px] text-[var(--muted)]">
                  {selectedCourse ? `${selectedCourse.course_code} — ${selectedCourse.course_name}` : "Active Course"} • Added students get Student Portal login (default password: <code className="font-mono">student123</code>)
                </div>
              </div>
              {courses.length > 1 && (
                <select value={selectedCourseId || ""} onChange={(e) => selectCourse(e.target.value)} className="field-select !w-auto !min-h-[34px] !py-1 !text-xs font-medium">
                  {courses.map((c) => <option key={c.course_id} value={c.course_id}>{c.course_code} — {c.course_name}</option>)}
                </select>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className="pill pill-green font-mono">{students.length} Total Enrolled</span>
              <button
                type="button"
                onClick={async () => {
                  try {
                    const res = await api(`/courses/${selectedCourseId}/students/demo`, { method: "POST" });
                    setToast({ msg: res.added ? `Added ${res.added} demo students (password: student123).` : "All 15 demo students are already enrolled in this course.", type: "success" });
                    await refreshCourses();
                    loadAll();
                  } catch (err) { setToast({ msg: err.message, type: "error" }); }
                }}
                className="btn-outline !min-h-[34px] !py-1 !px-3.5 !text-xs"
              >
                + Load Demo Students (15)
              </button>
              <Link to="/attendance" className="btn-ink !min-h-[34px] !py-1 !px-3.5 !text-xs no-underline">
                Take Attendance →
              </Link>
            </div>
          </div>

          <div className="grid lg:grid-cols-12 gap-5 items-start">
            {/* LEFT WIDE: Class Roster Table */}
            <div className="lg:col-span-7 editorial-card overflow-hidden">
              <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap justify-between items-center gap-2">
                <span className="font-serif-display text-lg font-medium">Class Roster ({filtered.length})</span>
                <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search by name, USN, or email..." className="field-input !w-60 !min-h-[34px] !py-1 text-xs" />
              </div>
              <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
                <table className="data-table">
                  <thead><tr><th>USN</th><th>Full Name</th><th>Email Address</th><th>Actions</th></tr></thead>
                  <tbody>
                    {filtered.map((s) => (
                      <tr key={s.student_id}>
                        <td className="font-mono font-semibold whitespace-nowrap">{s.usn}</td>
                        <td className="font-medium">{s.name}</td>
                        <td className="text-[var(--muted)] font-mono text-[11px]">{s.email}</td>
                        <td className="flex gap-1.5">
                          <button type="button" onClick={() => { setEditing(s); setUsn(s.usn); setName(s.name); setEmail(s.email || ""); }} className="btn-outline !min-h-[28px] !py-0.5 !px-2.5 !text-[11px]">Edit</button>
                          <button type="button" onClick={() => api(`/courses/${selectedCourseId}/students/${s.student_id}`, { method: "DELETE" }).then(() => { setToast({ msg: `Removed ${s.usn}`, type: "success" }); refreshCourses(); loadAll(); })} className="btn-outline !min-h-[28px] !py-0.5 !px-2.5 !text-[11px] text-[var(--pink-err-ink)]">Remove</button>
                        </td>
                      </tr>
                    ))}
                    {filtered.length === 0 && (
                      <tr>
                        <td colSpan={4} className="text-center text-[var(--muted)] py-8 space-y-2">
                          <div>No students matched or enrolled in this course yet.</div>
                          <button
                            type="button"
                            onClick={async () => {
                              const res = await api(`/courses/${selectedCourseId}/students/demo`, { method: "POST" });
                              setToast({ msg: `Added ${res.added} demo students.`, type: "success" });
                              await refreshCourses();
                              loadAll();
                            }}
                            className="btn-coral !min-h-[32px] !py-1 !px-4 !text-xs"
                          >
                            + Load Demo Student List (15)
                          </button>
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* RIGHT STACKED: Add Individual Student + Bulk Roster Upload + Guardian Link */}
            <div className="lg:col-span-5 space-y-5">
              <form onSubmit={async (e) => {
                e.preventDefault();
                try {
                  if (editing) {
                    await api(`/courses/${selectedCourseId}/students/${editing.student_id}`, { method: "PUT", body: { usn, name, email: email || undefined } });
                    setToast({ msg: `Updated ${usn}.`, type: "success" });
                  } else {
                    const res = await api(`/courses/${selectedCourseId}/students`, { method: "POST", body: { usn, name, email: email || undefined } });
                    setToast({ msg: `Enrolled ${res.usn}. Portal login: ${res.login_email} (pw: student123)`, type: "success" });
                  }
                  setEditing(null); setUsn(""); setName(""); setEmail("");
                  await refreshCourses();
                  loadAll();
                } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
              }} className="editorial-card p-5 space-y-3">
                <div className="flex justify-between items-center">
                  <span className="font-serif-display text-lg font-medium">{editing ? `Edit ${editing.usn}` : "Add Individual Student"}</span>
                  {editing && <button type="button" onClick={() => { setEditing(null); setUsn(""); setName(""); setEmail(""); }} className="text-[var(--muted)]">Cancel</button>}
                </div>
                <div>
                  <label className="block text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1">USN (Roll Number)</label>
                  <input required value={usn} onChange={(e) => setUsn(e.target.value)} placeholder="e.g. 3BR25AI066" className="field-input font-mono" />
                </div>
                <div>
                  <label className="block text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1">Full Name</label>
                  <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Student full name" className="field-input" />
                </div>
                <div>
                  <label className="block text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1">Email (for Student Portal)</label>
                  <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Leave blank to auto-create from USN" className="field-input" />
                </div>
                <button type="submit" className="btn-coral w-full">{editing ? "Save Student Changes" : "+ Enroll Student"}</button>
              </form>

              <form onSubmit={async (e) => {
                e.preventDefault(); if (!uploadFile) return;
                const fd = new FormData(); fd.append("file", uploadFile);
                const res = await api(`/courses/${selectedCourseId}/students/upload`, { method: "POST", body: fd }).catch((e2) => { setToast({ msg: e2.message, type: "error" }); return null; });
                if (res) { setToast({ msg: `Uploaded ${res.imported ?? res.created ?? 0} students.`, type: "success" }); setUploadFile(null); await refreshCourses(); loadAll(); }
              }} className="editorial-card p-5 space-y-3">
                <div className="flex justify-between items-center">
                  <span className="font-serif-display text-lg font-medium">Bulk Roster Upload</span>
                  <button type="button" onClick={() => downloadBlob("/templates/students", "students_template.csv")} className="text-[var(--coral)] font-semibold hover:underline">↓ CSV Template</button>
                </div>
                <p className="text-[11px] text-[var(--muted)]">Upload class list with columns: <code className="font-mono">usn, name, email</code></p>
                <input type="file" accept=".csv,.xlsx" onChange={(e) => setUploadFile(e.target.files?.[0] || null)} required className="block w-full" />
                <button type="submit" className="btn-ink w-full">Upload CSV / Excel Roster</button>
              </form>

              <form onSubmit={async (e) => {
                e.preventDefault();
                await api("/guardian-links", { method: "POST", body: { student_id: Number(guardianStudentId), guardian_name: gName, phone: gPhone, verified: true, opt_in: optIn, allow_marks: allowMarks } });
                setGName(""); setToast({ msg: "Saved verified guardian consent.", type: "success" });
              }} className="editorial-card p-5 space-y-2.5">
                <div className="font-serif-display text-lg font-medium">Guardian Opt-In Link</div>
                <select value={guardianStudentId} onChange={(e) => setGuardianStudentId(e.target.value)} className="field-select">
                  {students.map((s) => <option key={s.student_id} value={s.student_id}>{s.usn} — {s.name}</option>)}
                </select>
                <input required value={gName} onChange={(e) => setGName(e.target.value)} placeholder="Guardian Name" className="field-input" />
                <input required value={gPhone} onChange={(e) => setGPhone(e.target.value)} placeholder="+9198..." className="field-input font-mono" />
                <div className="flex gap-3">
                  <label className="flex items-center gap-1"><input type="checkbox" checked={optIn} onChange={(e) => setOptIn(e.target.checked)} /> Opt-In</label>
                  <label className="flex items-center gap-1"><input type="checkbox" checked={allowMarks} onChange={(e) => setAllowMarks(e.target.checked)} /> Marks OK</label>
                </div>
                <button type="submit" className="btn-outline w-full">Save Guardian Link</button>
              </form>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: 7 Reports Export */}
      {tab === "parent" && (
        <ParentNotifications key={selectedCourseId} courseId={selectedCourseId} students={students} isAdmin={isHod} />
      )}

      {tab === "reports" && (
        <div className="space-y-5 text-xs">
          <div className="editorial-card p-4 flex flex-wrap items-center gap-3">
            <span className="font-semibold">Filters:</span>
            <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="field-input !w-auto !min-h-[34px] !py-1" />
            <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="field-input !w-auto !min-h-[34px] !py-1" />
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="field-select !w-auto !min-h-[34px] !py-1">
              <option value="">All Statuses</option><option>Critical</option><option>Advisory</option><option>Safe</option>
            </select>
          </div>
          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
            {REPORT_TYPES.map((r) => {
              const p = new URLSearchParams({ course_id: String(selectedCourseId || 1) });
              if (dateFrom) p.set("date_from", dateFrom); if (dateTo) p.set("date_to", dateTo); if (statusFilter) p.set("status", statusFilter);
              return (
                <div key={r.kind} className="editorial-card p-5 flex flex-col justify-between gap-4">
                  <div className="font-serif-display text-base font-medium">{r.title}</div>
                  <div className="flex gap-2">
                    <button type="button" onClick={() => downloadBlob(`/reports/${r.kind}?${p.toString()}&format=pdf`, `${selectedCourse?.course_code || "c"}_${r.kind}.pdf`)} className="btn-ink !min-h-[32px] !py-1 !px-3.5">PDF</button>
                    <button type="button" onClick={() => downloadBlob(`/reports/${r.kind}?${p.toString()}&format=xlsx`, `${selectedCourse?.course_code || "c"}_${r.kind}.xlsx`)} className="btn-outline !min-h-[32px] !py-1 !px-3.5">Excel (.xlsx)</button>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="editorial-card p-4 flex flex-wrap gap-2 items-center justify-between">
            <span className="font-semibold">Quick Raw CSV Feeds:</span>
            <div className="flex gap-2">
              <button type="button" onClick={() => downloadBlob(`/reports/attendance.csv?course_id=${selectedCourseId}`, "attendance.csv")} className="btn-outline !min-h-[32px] !py-1 !px-3">Attendance CSV</button>
              <button type="button" onClick={() => downloadBlob(`/reports/marks.csv?course_id=${selectedCourseId}`, "marks.csv")} className="btn-outline !min-h-[32px] !py-1 !px-3">Marks CSV</button>
              <button type="button" onClick={() => downloadBlob(`/reports/audit.csv?course_id=${selectedCourseId}`, "audit.csv")} className="btn-outline !min-h-[32px] !py-1 !px-3">Audit CSV</button>
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: HOD 5-Queue Inbox */}
      {tab === "inbox" && isHod && (
        <div className="space-y-4 text-xs">
          <div className="grid sm:grid-cols-5 gap-2.5">
            {QUEUES.map((q) => {
              const info = inbox?.[q.id] || { count: 0, oldest_waiting_at: null };
              return (
                <button key={q.id} type="button" onClick={() => setActiveQueue(q.id)} className={`editorial-card p-3.5 text-left ${activeQueue === q.id ? "!border-[var(--coral)] bg-[var(--coral-soft)]" : ""}`}>
                  <div className="flex justify-between font-semibold"><span>{q.label}</span><span className={`pill ${info.count ? "pill-amber" : "pill-neutral"}`}>{info.count}</span></div>
                  <div className="text-[10px] text-[var(--muted)] mt-1">{info.oldest_waiting_at ? `Oldest: ${info.oldest_waiting_at.slice(0, 10)}` : "Clear"}</div>
                </button>
              );
            })}
          </div>
          <div className="editorial-card p-5 space-y-3">
            {activeQueue === "complaints" ? (
              complaints.map((c) => (
                <div key={c.complaint_id} className="editorial-soft p-3.5 space-y-2">
                  <div className="flex justify-between"><strong className="font-mono">{c.reference_code} • {c.category}</strong><span className="pill pill-lilac">{c.status}</span></div>
                  <p>{c.description}</p>
                  {c.replies?.map((r) => <div key={r.reply_id} className="pl-3 border-l-2 border-[var(--coral)]"><strong>{r.sender_role}:</strong> {r.body}</div>)}
                  <div className="flex gap-2">
                    <input value={replyText[c.complaint_id] || ""} onChange={(e) => setReplyText({ ...replyText, [c.complaint_id]: e.target.value })} placeholder="Reply visible to student..." className="field-input !min-h-[34px] !py-1" />
                    <button type="button" onClick={async () => {
                      await api(`/complaints/${c.complaint_id}/replies`, { method: "POST", body: { body: replyText[c.complaint_id] } });
                      setReplyText({ ...replyText, [c.complaint_id]: "" }); setToast({ msg: "Reply sent.", type: "success" }); loadAll();
                    }} className="btn-ink !min-h-[34px] !py-1 !px-3.5">Reply</button>
                  </div>
                </div>
              ))
            ) : currentItems.map((it) => (
              <div key={`${it.kind}-${it.id}`} className="editorial-soft p-3 flex flex-wrap justify-between items-center gap-2">
                <div><span className="pill pill-neutral font-mono mr-2">{it.kind}</span>{it.summary}</div>
                <div className="flex gap-1.5">
                  {it.kind === "enrollment" && <>
                    <button type="button" onClick={() => api(`/enrollment-requests/${it.id}/decision`, { method: "POST", body: { decision: "approve" } }).then((r) => { setToast({ msg: r.activation_token ? `Token: ${r.activation_token}` : "Approved.", type: "success" }); loadAll(); })} className="btn-coral !min-h-[30px] !py-1 !px-3">Approve</button>
                    <button type="button" onClick={() => api(`/enrollment-requests/${it.id}/decision`, { method: "POST", body: { decision: "reject" } }).then(loadAll)} className="btn-outline !min-h-[30px] !py-1 !px-3">Reject</button>
                  </>}
                  {it.kind === "attendance_correction" && <>
                    <button type="button" onClick={() => api(`/correction-requests/${it.id}/decision`, { method: "POST", body: { decision: "approve" } }).then(() => { setToast({ msg: "Approved.", type: "success" }); loadAll(); })} className="btn-coral !min-h-[30px] !py-1 !px-3">Approve</button>
                    <button type="button" onClick={() => api(`/correction-requests/${it.id}/decision`, { method: "POST", body: { decision: "reject" } }).then(loadAll)} className="btn-outline !min-h-[30px] !py-1 !px-3">Reject</button>
                  </>}
                  {it.kind === "mark_correction" && <>
                    <button type="button" onClick={() => api(`/correction-requests/${it.id}/review`, { method: "POST", body: { action: "approve" } }).then(() => { setToast({ msg: "Approved.", type: "success" }); loadAll(); })} className="btn-coral !min-h-[30px] !py-1 !px-3">Approve</button>
                    <button type="button" onClick={() => api(`/correction-requests/${it.id}/review`, { method: "POST", body: { action: "reject" } }).then(loadAll)} className="btn-outline !min-h-[30px] !py-1 !px-3">Reject</button>
                  </>}
                  {it.kind === "password_reset" && <button type="button" onClick={() => api(`/auth/password-requests/${it.id}/resolve`, { method: "POST", body: { new_password: "student123" } }).then(() => { setToast({ msg: "Reset resolved.", type: "success" }); loadAll(); })} className="btn-ink !min-h-[30px] !py-1 !px-3">Reset</button>}
                  {it.kind === "delegation" && <button type="button" onClick={() => api(`/delegations/${it.id}/revoke`, { method: "POST" }).then(loadAll)} className="btn-outline !min-h-[30px] !py-1 !px-3">Revoke</button>}
                  {it.kind === "message_draft" && <button type="button" onClick={() => api(`/messages/drafts/${it.id}/approve-send`, { method: "POST" }).then(loadAll)} className="btn-coral !min-h-[30px] !py-1 !px-3">Send</button>}
                </div>
              </div>
            ))}
            {currentItems.length === 0 && activeQueue !== "complaints" && <div className="text-center text-[var(--muted)] py-6">Queue clear.</div>}
          </div>
        </div>
      )}

      {/* TAB 4: Courses, Users, Thresholds, Delegations */}
      {tab === "settings" && isHod && (
        <div className="grid lg:grid-cols-2 gap-5 text-xs">
          <form onSubmit={async (e) => {
            e.preventDefault();
            await api("/settings", { method: "PUT", body: { attendance_critical: Number(settings.attendance_critical), attendance_advisory: Number(settings.attendance_advisory), cie_low: Number(settings.cie_low), cie_drop: Number(settings.cie_drop) } });
            setToast({ msg: "Thresholds updated.", type: "success" });
          }} className="editorial-card p-5 space-y-2.5">
            <div className="font-serif-display text-lg font-medium">Threshold Settings</div>
            <div className="grid grid-cols-2 gap-2">
              <label>Critical Below %<input type="number" value={settings.attendance_critical} onChange={(e) => setSettings({ ...settings, attendance_critical: e.target.value })} className="field-input mt-1" /></label>
              <label>Advisory Up To %<input type="number" value={settings.attendance_advisory} onChange={(e) => setSettings({ ...settings, attendance_advisory: e.target.value })} className="field-input mt-1" /></label>
              <label>CIE Cutoff %<input type="number" value={settings.cie_low} onChange={(e) => setSettings({ ...settings, cie_low: e.target.value })} className="field-input mt-1" /></label>
              <label>Drop Points<input type="number" value={settings.cie_drop} onChange={(e) => setSettings({ ...settings, cie_drop: e.target.value })} className="field-input mt-1" /></label>
            </div>
            <button type="submit" className="btn-coral">Update Thresholds</button>
          </form>

          <form onSubmit={async (e) => {
            e.preventDefault();
            await api("/delegations", { method: "POST", body: { faculty_id: Number(delFacultyId), offering_id: Number(delOfferingId), date_from: new Date().toISOString().slice(0, 10), date_to: new Date().toISOString().slice(0, 10), hours: 24, reason: delReason } });
            setDelReason(""); setToast({ msg: "Granted 24h scoped delegation.", type: "success" }); loadAll();
          }} className="editorial-card p-5 space-y-2.5">
            <div className="font-serif-display text-lg font-medium">Scoped Delegation (24h)</div>
            <select value={delFacultyId} onChange={(e) => setDelFacultyId(e.target.value)} className="field-select">{users.filter((u) => u.role === "faculty").map((f) => <option key={f.user_id} value={f.user_id}>{f.name}</option>)}</select>
            <select value={delOfferingId} onChange={(e) => setDelOfferingId(e.target.value)} className="field-select">{offerings.map((o) => <option key={o.offering_id} value={o.offering_id}>{o.course_code} Sec {o.section}</option>)}</select>
            <input required value={delReason} onChange={(e) => setDelReason(e.target.value)} placeholder="Reason" className="field-input" />
            <button type="submit" className="btn-ink">Grant Delegation</button>
          </form>

          <form onSubmit={async (e) => {
            e.preventDefault();
            await api("/courses", { method: "POST", body: { course_name: cName, course_code: cCode, semester: Number(cSem), faculty_id: Number(cFac) } });
            setCName(""); setCCode(""); setToast({ msg: "Course + default offering created.", type: "success" }); await refreshCourses(); loadAll();
          }} className="editorial-card p-5 space-y-2.5">
            <div className="font-serif-display text-lg font-medium">Create Course</div>
            <input required value={cName} onChange={(e) => setCName(e.target.value)} placeholder="Course Name" className="field-input" />
            <input required value={cCode} onChange={(e) => setCCode(e.target.value)} placeholder="Code (e.g., CS401)" className="field-input font-mono" />
            <div className="grid grid-cols-2 gap-2">
              <input required type="number" min={1} max={8} value={cSem} onChange={(e) => setCSem(e.target.value)} className="field-input" />
              <select value={cFac} onChange={(e) => setCFac(e.target.value)} className="field-select">{users.filter((u) => u.role !== "student").map((f) => <option key={f.user_id} value={f.user_id}>{f.name}</option>)}</select>
            </div>
            <button type="submit" className="btn-ink">Create Course</button>
          </form>

          <form onSubmit={async (e) => {
            e.preventDefault();
            try {
              if (editingUser) {
                const body = { name: uName, email: uEmail, role: uRole };
                if (uPass) body.password = uPass;
                await api(`/users/${editingUser.user_id}`, { method: "PUT", body });
                setToast({ msg: `Updated ${uEmail}.`, type: "success" });
              } else {
                await api("/users", { method: "POST", body: { name: uName, email: uEmail, role: uRole, password: uPass } });
                setToast({ msg: "Account created.", type: "success" });
              }
              setEditingUser(null); setUName(""); setUEmail(""); setUPass("faculty123"); loadAll();
            } catch (e2) { setToast({ msg: e2.message, type: "error" }); }
          }} className="editorial-card p-5 space-y-2.5">
            <div className="font-serif-display text-lg font-medium">{editingUser ? `Edit ${editingUser.name}` : `Create User (${users.length})`}</div>
            <input required value={uName} onChange={(e) => setUName(e.target.value)} placeholder="Name" className="field-input" />
            <input required type="email" value={uEmail} onChange={(e) => setUEmail(e.target.value)} placeholder="email@college.edu" className="field-input" />
            <div className="grid grid-cols-2 gap-2">
              <select value={uRole} onChange={(e) => setURole(e.target.value)} className="field-select"><option value="faculty">faculty</option><option value="admin">admin</option><option value="student">student</option></select>
              <input type="password" value={uPass} onChange={(e) => setUPass(e.target.value)} placeholder={editingUser ? "New password (optional)" : "Password"} className="field-input" required={!editingUser} />
            </div>
            <div className="flex gap-2">
              <button type="submit" className="btn-outline flex-1">{editingUser ? "Save User" : "Create Account"}</button>
              {editingUser && <button type="button" onClick={() => { setEditingUser(null); setUName(""); setUEmail(""); }} className="btn-outline">Cancel</button>}
            </div>
          </form>

          {/* Users Directory & Password Help Table (from past web) */}
          <div className="lg:col-span-2 editorial-card overflow-hidden">
            <div className="px-5 py-3 border-b border-[var(--border)] flex justify-between items-center">
              <span className="font-serif-display text-lg font-medium">User Directory &amp; Password Requests</span>
              <span className="pill pill-neutral">{users.length} users • {resetRequests.filter((r) => r.status === "Pending").length} pending resets</span>
            </div>
            <div className="grid lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-[var(--border)]">
              <div className="max-h-64 overflow-y-auto">
                <table className="data-table">
                  <thead><tr><th>Name</th><th>Role</th><th>Actions</th></tr></thead>
                  <tbody>
                    {users.map((u) => (
                      <tr key={u.user_id}>
                        <td><div className="font-medium">{u.name}</div><div className="text-[11px] text-[var(--muted)]">{u.email}</div></td>
                        <td><span className="pill pill-neutral font-mono">{u.role}</span></td>
                        <td className="flex gap-1.5">
                          <button type="button" onClick={() => { setEditingUser(u); setUName(u.name); setUEmail(u.email); setURole(u.role); setUPass(""); }} className="btn-outline !min-h-[26px] !py-0.5 !px-2 !text-[10px]">Edit</button>
                          <button type="button" onClick={() => api(`/users/${u.user_id}`, { method: "DELETE" }).then(() => { setToast({ msg: `Deleted ${u.email}`, type: "success" }); loadAll(); }).catch((e2) => setToast({ msg: e2.message, type: "error" }))} className="btn-outline !min-h-[26px] !py-0.5 !px-2 !text-[10px] text-[var(--pink-err-ink)]">Delete</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="p-4 space-y-2 max-h-64 overflow-y-auto">
                <div className="font-semibold text-[var(--muted)]">Password Reset Queue</div>
                {resetRequests.map((r) => (
                  <div key={r.request_id} className="editorial-soft p-2.5 flex justify-between items-center gap-2">
                    <div><div className="font-semibold">{r.email}</div><div className="text-[10px] text-[var(--muted)]">{r.reason || "No note"} • {r.status}</div></div>
                    {r.status === "Pending" && (
                      <button type="button" onClick={async () => {
                        const pw = window.prompt(`New temporary password for ${r.email}:`, "student123");
                        if (!pw) return;
                        await api(`/auth/password-requests/${r.request_id}/resolve`, { method: "POST", body: { new_password: pw } });
                        setToast({ msg: `Reset resolved for ${r.email}`, type: "success" }); loadAll();
                      }} className="btn-ink !min-h-[28px] !py-0.5 !px-2.5">Resolve</button>
                    )}
                  </div>
                ))}
                {resetRequests.length === 0 && <div className="text-[var(--muted)] py-4 text-center">No password help requests.</div>}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
