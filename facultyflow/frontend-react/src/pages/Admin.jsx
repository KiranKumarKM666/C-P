import { useEffect, useState } from "react";
import { api } from "../api";
import { useCourse } from "../context/CourseContext";

const QUEUES = [
  { id: "enrollment_and_account", label: "Enrollment & Accounts" },
  { id: "corrections", label: "Corrections" },
  { id: "complaints", label: "Complaints" },
  { id: "schedule_and_delegations", label: "Schedule & Delegations" },
  { id: "messaging_alerts", label: "Messaging Alerts" },
];

export default function Admin() {
  const { offerings, refreshCourses } = useCourse();
  const [section, setSection] = useState("inbox"); // inbox | management
  const [inbox, setInbox] = useState(null);
  const [activeQueue, setActiveQueue] = useState("enrollment_and_account");
  const [complaints, setComplaints] = useState([]);
  const [replyText, setReplyText] = useState({});
  const [policies, setPolicies] = useState([]);
  const [users, setUsers] = useState([]);
  const [settings, setSettings] = useState({ attendance_critical: 75, attendance_advisory: 85, cie_low: 40, cie_drop: 20 });

  // Forms: New User, New Course, Delegation
  const [uName, setUName] = useState("");
  const [uEmail, setUEmail] = useState("");
  const [uRole, setURole] = useState("faculty");
  const [uPass, setUPass] = useState("faculty123");
  const [cName, setCName] = useState("");
  const [cCode, setCCode] = useState("");
  const [cSem, setCSem] = useState(3);
  const [cFac, setCFac] = useState("");

  const [newTokenNotice, setNewTokenNotice] = useState("");
  const [delFacultyId, setDelFacultyId] = useState("");
  const [delOfferingId, setDelOfferingId] = useState("");
  const [delReason, setDelReason] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const loadAll = async () => {
    try {
      const [ib, cmps, pols, us, st] = await Promise.all([
        api("/hod/inbox"),
        api("/complaints").catch(() => []),
        api("/policies").catch(() => []),
        api("/users").catch(() => []),
        api("/settings").catch(() => null),
      ]);
      setInbox(ib?.queues || {});
      setComplaints(cmps || []);
      setPolicies(pols || []);
      setUsers(us || []);
      if (st) setSettings(st);
      const facs = (us || []).filter((u) => u.role === "faculty");
      if (facs.length) {
        if (!delFacultyId) setDelFacultyId(String(facs[0].user_id));
        if (!cFac) setCFac(String(facs[0].user_id));
      }
      if (offerings.length && !delOfferingId) setDelOfferingId(String(offerings[0].offering_id));
    } catch (e) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    loadAll();
  }, [offerings.length]);

  const decideEnrollment = async (reqId, decision) => {
    setErr("");
    setNewTokenNotice("");
    try {
      const res = await api(`/enrollment-requests/${reqId}/decision`, { method: "POST", body: { decision } });
      if (res.activation_token) setNewTokenNotice(`Generated single-use 24h invite token: ${res.activation_token}`);
      setMsg(`Enrollment request #${reqId} ${res.status}.`);
      loadAll();
    } catch (e) { setErr(e.message); }
  };

  const decideAttCorrection = async (reqId, decision) => {
    setErr("");
    try {
      const res = await api(`/correction-requests/${reqId}/decision`, { method: "POST", body: { decision, note: `HOD ${decision}` } });
      setMsg(`Attendance correction #${reqId} ${res.status}.`);
      loadAll();
    } catch (e) { setErr(e.message); }
  };

  const decideMarkCorrection = async (reqId, action) => {
    setErr("");
    try {
      const res = await api(`/correction-requests/${reqId}/review`, { method: "POST", body: { action, review_note: `HOD ${action}` } });
      setMsg(`Mark correction #${reqId} ${res.status}.`);
      loadAll();
    } catch (e) { setErr(e.message); }
  };

  const resolvePwReset = async (reqId) => {
    setErr("");
    try {
      await api(`/auth/password-requests/${reqId}/resolve`, { method: "POST", body: { new_password: "student123" } });
      setMsg(`Password reset #${reqId} resolved.`);
      loadAll();
    } catch (e) { setErr(e.message); }
  };

  const revokeDelegation = async (delId) => {
    setErr("");
    try {
      await api(`/delegations/${delId}/revoke`, { method: "POST" });
      setMsg(`Delegation #${delId} revoked.`);
      loadAll();
    } catch (e) { setErr(e.message); }
  };

  const approveMessageDraft = async (campId) => {
    setErr("");
    try {
      const res = await api(`/messages/drafts/${campId}/approve-send`, { method: "POST" });
      setMsg(`Campaign #${campId} sent in "${res.mode}" mode.`);
      loadAll();
    } catch (e) { setErr(e.message); }
  };

  const handleReplyComplaint = async (cid) => {
    const body = (replyText[cid] || "").trim();
    if (!body) return;
    setErr("");
    try {
      await api(`/complaints/${cid}/replies`, { method: "POST", body: { body } });
      setReplyText({ ...replyText, [cid]: "" });
      setMsg(`Reply posted to complaint #${cid}.`);
      loadAll();
    } catch (e) { setErr(e.message); }
  };

  const handleGrantDelegation = async (e) => {
    e.preventDefault();
    setErr("");
    const today = new Date().toISOString().slice(0, 10);
    try {
      await api("/delegations", {
        method: "POST",
        body: { faculty_id: Number(delFacultyId), offering_id: Number(delOfferingId), date_from: today, date_to: today, hours: 24, reason: delReason },
      });
      setDelReason("");
      setMsg("Granted 24-hour scoped delegation.");
      loadAll();
    } catch (e2) { setErr(e2.message); }
  };

  const saveSettings = async (e) => {
    e.preventDefault();
    setErr("");
    try {
      await api("/settings", { method: "PUT", body: {
        attendance_critical: Number(settings.attendance_critical),
        attendance_advisory: Number(settings.attendance_advisory),
        cie_low: Number(settings.cie_low),
        cie_drop: Number(settings.cie_drop),
      } });
      setMsg("Updated department risk thresholds.");
    } catch (e2) { setErr(e2.message); }
  };

  const createUser = async (e) => {
    e.preventDefault();
    setErr("");
    try {
      await api("/users", { method: "POST", body: { name: uName, email: uEmail, role: uRole, password: uPass } });
      setUName("");
      setUEmail("");
      setMsg("User account created.");
      loadAll();
    } catch (e2) { setErr(e2.message); }
  };

  const createCourse = async (e) => {
    e.preventDefault();
    setErr("");
    try {
      await api("/courses", { method: "POST", body: { course_name: cName, course_code: cCode, semester: Number(cSem), faculty_id: Number(cFac) } });
      setCName("");
      setCCode("");
      setMsg("Created course + default offering cleanly.");
      await refreshCourses();
      loadAll();
    } catch (e2) { setErr(e2.message); }
  };

  const faculties = users.filter((u) => u.role === "faculty" || u.role === "admin");
  const currentItems = inbox?.[activeQueue]?.items || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--accent)]">
            HOD 5-Queue Inbox • Courses • Users • Threshold Policy
          </div>
          <h1 className="text-2xl font-display font-bold mt-1">HOD Governance & Administration</h1>
        </div>
        <div className="flex gap-2">
          <button type="button" onClick={() => setSection("inbox")} className={`ff-btn ${section === "inbox" ? "ff-btn-primary" : "ff-btn-outline"} !py-2 !text-xs`}>
            5-Queue Action Inbox
          </button>
          <button type="button" onClick={() => setSection("management")} className={`ff-btn ${section === "management" ? "ff-btn-primary" : "ff-btn-outline"} !py-2 !text-xs`}>
            Users, Courses & Thresholds
          </button>
        </div>
      </div>

      {err && <div className="p-3 rounded-xl bg-[var(--crimson-soft)] text-[var(--crimson)] text-xs font-medium">{err}</div>}
      {msg && <div className="p-3 rounded-xl bg-[var(--emerald-soft)] text-[var(--emerald)] text-xs font-medium">{msg}</div>}
      {newTokenNotice && <div className="p-3 rounded-xl bg-[var(--accent-soft)] text-[var(--accent)] font-mono text-xs font-bold">{newTokenNotice}</div>}

      {section === "inbox" ? (
        <>
          <div className="grid sm:grid-cols-5 gap-2.5">
            {QUEUES.map((q) => {
              const info = inbox?.[q.id] || { count: 0, oldest_waiting_at: null };
              const active = activeQueue === q.id;
              return (
                <button key={q.id} type="button" onClick={() => setActiveQueue(q.id)} className={`ff-card p-3.5 text-left ${active ? "!border-[var(--accent)] bg-[var(--accent-soft)]" : ""}`}>
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold">{q.label}</span>
                    <span className={`ff-badge ${info.count > 0 ? "ff-badge-yellow" : "ff-badge-neutral"}`}>{info.count}</span>
                  </div>
                  <div className="text-[10px] text-[var(--muted)] mt-1 truncate">
                    {info.oldest_waiting_at ? `Oldest: ${info.oldest_waiting_at.slice(0, 10)}` : "Queue clear"}
                  </div>
                </button>
              );
            })}
          </div>

          <div className="grid lg:grid-cols-3 gap-5">
            <div className="lg:col-span-2 ff-card p-5 space-y-3">
              <h2 className="font-display font-bold text-base">{QUEUES.find((q) => q.id === activeQueue)?.label} ({currentItems.length})</h2>
              {activeQueue === "complaints" ? (
                <div className="space-y-3">
                  {complaints.map((c) => (
                    <div key={c.complaint_id} className="p-3.5 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border)] space-y-2 text-xs">
                      <div className="flex justify-between">
                        <span className="font-mono font-bold">{c.reference_code} • {c.category}</span>
                        <span className="ff-badge ff-badge-blue">{c.status}</span>
                      </div>
                      <p>{c.description}</p>
                      {c.replies?.map((r) => (
                        <div key={r.reply_id} className="pl-3 border-l-2 border-[var(--accent)]"><strong>{r.sender_role}:</strong> {r.body}</div>
                      ))}
                      <div className="flex gap-2">
                        <input value={replyText[c.complaint_id] || ""} onChange={(e) => setReplyText({ ...replyText, [c.complaint_id]: e.target.value })} placeholder="Reply visible to student..." className="ff-input !py-1 flex-1" />
                        <button type="button" onClick={() => handleReplyComplaint(c.complaint_id)} className="ff-btn ff-btn-primary !py-1 !px-3">Reply</button>
                      </div>
                    </div>
                  ))}
                  {complaints.length === 0 && <div className="text-xs text-[var(--muted)]">No HOD-scoped complaints open.</div>}
                </div>
              ) : (
                <div className="space-y-2">
                  {currentItems.map((it) => (
                    <div key={`${it.kind}-${it.id}`} className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border)] flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div>
                        <span className="ff-badge ff-badge-neutral font-mono mr-2">{it.kind}</span>
                        <span className="font-medium">{it.summary}</span>
                      </div>
                      <div className="flex gap-1.5">
                        {it.kind === "enrollment" && (
                          <>
                            <button type="button" onClick={() => decideEnrollment(it.id, "approve")} className="ff-btn ff-btn-emerald !py-1 !px-2.5 !text-xs">Approve</button>
                            <button type="button" onClick={() => decideEnrollment(it.id, "reject")} className="ff-btn ff-btn-outline !py-1 !px-2.5 !text-xs">Reject</button>
                          </>
                        )}
                        {it.kind === "password_reset" && <button type="button" onClick={() => resolvePwReset(it.id)} className="ff-btn ff-btn-primary !py-1 !px-2.5 !text-xs">Reset Password</button>}
                        {it.kind === "attendance_correction" && (
                          <>
                            <button type="button" onClick={() => decideAttCorrection(it.id, "approve")} className="ff-btn ff-btn-emerald !py-1 !px-2.5 !text-xs">Approve</button>
                            <button type="button" onClick={() => decideAttCorrection(it.id, "reject")} className="ff-btn ff-btn-outline !py-1 !px-2.5 !text-xs">Reject</button>
                          </>
                        )}
                        {it.kind === "mark_correction" && (
                          <>
                            <button type="button" onClick={() => decideMarkCorrection(it.id, "approve")} className="ff-btn ff-btn-emerald !py-1 !px-2.5 !text-xs">Approve</button>
                            <button type="button" onClick={() => decideMarkCorrection(it.id, "reject")} className="ff-btn ff-btn-outline !py-1 !px-2.5 !text-xs">Reject</button>
                          </>
                        )}
                        {it.kind === "delegation" && <button type="button" onClick={() => revokeDelegation(it.id)} className="ff-btn ff-btn-outline !py-1 !px-2.5 !text-xs">Revoke</button>}
                        {it.kind === "message_draft" && <button type="button" onClick={() => approveMessageDraft(it.id)} className="ff-btn ff-btn-emerald !py-1 !px-2.5 !text-xs">Approve & Send</button>}
                      </div>
                    </div>
                  ))}
                  {currentItems.length === 0 && <div className="text-xs text-[var(--muted)] py-6 text-center">Queue clear.</div>}
                </div>
              )}
            </div>

            <div className="space-y-5">
              <form onSubmit={handleGrantDelegation} className="ff-card p-5 space-y-3 text-xs">
                <h2 className="font-display font-bold text-base">Grant Scoped Delegation (24h)</h2>
                <select value={delFacultyId} onChange={(e) => setDelFacultyId(e.target.value)} className="ff-select">
                  {faculties.map((f) => <option key={f.user_id} value={f.user_id}>{f.name} ({f.email})</option>)}
                </select>
                <select value={delOfferingId} onChange={(e) => setDelOfferingId(e.target.value)} className="ff-select">
                  {offerings.map((o) => <option key={o.offering_id} value={o.offering_id}>{o.course_code} — Sec {o.section}</option>)}
                </select>
                <input required value={delReason} onChange={(e) => setDelReason(e.target.value)} placeholder="Delegation reason" className="ff-input" />
                <button type="submit" className="ff-btn ff-btn-primary w-full">Grant 24h Permission</button>
              </form>

              <div className="ff-card p-5 space-y-2 text-xs">
                <h2 className="font-display font-bold text-base">Effective Policies</h2>
                {policies.map((p) => (
                  <div key={p.policy_id} className="p-2.5 rounded-lg bg-[var(--bg-subtle)] border border-[var(--border)]">
                    <div className="font-semibold">{p.department} • {p.version}</div>
                    <div className="text-[var(--muted)]">Min {p.min_attendance_pct}% • Late={p.late_weight} • ExcusedInDenom={String(p.excused_in_denominator)}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      ) : (
        <div className="grid lg:grid-cols-3 gap-5 text-xs">
          <form onSubmit={saveSettings} className="ff-card p-5 space-y-3">
            <h2 className="font-display font-bold text-base">Global Threshold Settings</h2>
            <label className="block">Critical Attendance Below (%)<input type="number" value={settings.attendance_critical} onChange={(e) => setSettings({ ...settings, attendance_critical: e.target.value })} className="ff-input mt-1" /></label>
            <label className="block">Advisory Up To (%)<input type="number" value={settings.attendance_advisory} onChange={(e) => setSettings({ ...settings, attendance_advisory: e.target.value })} className="ff-input mt-1" /></label>
            <label className="block">CIE Cutoff (%)<input type="number" value={settings.cie_low} onChange={(e) => setSettings({ ...settings, cie_low: e.target.value })} className="ff-input mt-1" /></label>
            <label className="block">Sudden CIE Drop Points<input type="number" value={settings.cie_drop} onChange={(e) => setSettings({ ...settings, cie_drop: e.target.value })} className="ff-input mt-1" /></label>
            <button type="submit" className="ff-btn ff-btn-primary w-full">Update Thresholds</button>
          </form>

          <form onSubmit={createCourse} className="ff-card p-5 space-y-3">
            <h2 className="font-display font-bold text-base">Create Course & Default Offering</h2>
            <input required value={cName} onChange={(e) => setCName(e.target.value)} placeholder="Course Name (e.g., Operating Systems)" className="ff-input" />
            <input required value={cCode} onChange={(e) => setCCode(e.target.value)} placeholder="Course Code (e.g., CS401)" className="ff-input font-mono" />
            <input required type="number" min={1} max={8} value={cSem} onChange={(e) => setCSem(e.target.value)} placeholder="Semester" className="ff-input" />
            <select value={cFac} onChange={(e) => setCFac(e.target.value)} className="ff-select">
              {faculties.map((f) => <option key={f.user_id} value={f.user_id}>{f.name} ({f.role})</option>)}
            </select>
            <button type="submit" className="ff-btn ff-btn-primary w-full">Create Course</button>
          </form>

          <form onSubmit={createUser} className="ff-card p-5 space-y-3">
            <h2 className="font-display font-bold text-base">Create User Account ({users.length} total)</h2>
            <input required value={uName} onChange={(e) => setUName(e.target.value)} placeholder="Full Name" className="ff-input" />
            <input required type="email" value={uEmail} onChange={(e) => setUEmail(e.target.value)} placeholder="email@college.edu" className="ff-input" />
            <select value={uRole} onChange={(e) => setURole(e.target.value)} className="ff-select">
              <option value="faculty">faculty</option>
              <option value="admin">admin (HOD)</option>
              <option value="student">student</option>
            </select>
            <input required type="password" value={uPass} onChange={(e) => setUPass(e.target.value)} placeholder="Password" className="ff-input" />
            <button type="submit" className="ff-btn ff-btn-outline w-full">Create Account</button>
          </form>
        </div>
      )}
    </div>
  );
}
