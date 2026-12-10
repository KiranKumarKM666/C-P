import { useEffect, useState } from "react";
import { api, downloadBlob } from "../api";
import { useCourse } from "../context/CourseContext";

export default function Students() {
  const { selectedCourseId, selectedOffering } = useCourse();
  const [students, setStudents] = useState([]);
  const [search, setSearch] = useState("");
  const [usn, setUsn] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [editing, setEditing] = useState(null);
  const [uploadFile, setUploadFile] = useState(null);

  // Enrollment Request & Guardian Link
  const [reqUsn, setReqUsn] = useState("");
  const [reqName, setReqName] = useState("");
  const [reqEmail, setReqEmail] = useState("");
  const [guardianStudentId, setGuardianStudentId] = useState("");
  const [gName, setGName] = useState("");
  const [gPhone, setGPhone] = useState("+9198");
  const [optIn, setOptIn] = useState(true);
  const [allowMarks, setAllowMarks] = useState(false);

  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const loadRoster = async () => {
    if (!selectedCourseId) return;
    try {
      const rows = await api(`/courses/${selectedCourseId}/students`);
      setStudents(rows || []);
      if (rows?.length && !guardianStudentId) setGuardianStudentId(String(rows[0].student_id));
    } catch (e) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    loadRoster();
  }, [selectedCourseId]);

  const handleSaveStudent = async (e) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    try {
      if (editing) {
        await api(`/courses/${selectedCourseId}/students/${editing.student_id}`, {
          method: "PUT",
          body: { usn, name, email: email || undefined },
        });
        setMsg(`Updated ${usn}.`);
      } else {
        const res = await api(`/courses/${selectedCourseId}/students`, {
          method: "POST",
          body: { usn, name, email: email || undefined },
        });
        setMsg(`Enrolled ${res.usn} (${res.name}). Student portal account ready for ${res.login_email}.`);
      }
      setEditing(null);
      setUsn("");
      setName("");
      setEmail("");
      loadRoster();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleDeleteStudent = async (sid, stUsn) => {
    setErr("");
    setMsg("");
    try {
      await api(`/courses/${selectedCourseId}/students/${sid}`, { method: "DELETE" });
      setMsg(`Removed ${stUsn} from this course.`);
      loadRoster();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleBulkUpload = async (e) => {
    e.preventDefault();
    if (!uploadFile) return;
    setErr("");
    setMsg("");
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      const res = await api(`/courses/${selectedCourseId}/students/upload`, { method: "POST", body: fd });
      setMsg(`Uploaded students: inserted ${res.inserted ?? res.created ?? 0}, skipped/errors: ${res.errors?.length || 0}.`);
      setUploadFile(null);
      loadRoster();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleEnrollmentRequest = async (e) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    if (!selectedOffering) return setErr("Select a course offering first.");
    try {
      const res = await api(`/course-offerings/${selectedOffering.offering_id}/enrollment-requests`, {
        method: "POST",
        body: { usn: reqUsn, name: reqName, email: reqEmail },
      });
      setReqUsn("");
      setReqName("");
      setReqEmail("");
      setMsg(
        `Submitted enrollment request #${res.request_id} to HOD Inbox. ${
          res.account_invitation_needed ? "Single-use invite will be created on approval." : "Existing account linked cleanly."
        }`
      );
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleAddGuardian = async (e) => {
    e.preventDefault();
    setErr("");
    setMsg("");
    try {
      await api("/guardian-links", {
        method: "POST",
        body: {
          student_id: Number(guardianStudentId),
          guardian_name: gName,
          relationship_type: "Parent",
          phone: gPhone,
          verified: true,
          opt_in: optIn,
          allow_marks: allowMarks,
        },
      });
      setGName("");
      setMsg("Saved verified guardian contact & opt-in preferences.");
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const filtered = students.filter((s) =>
    `${s.usn} ${s.name} ${s.email || ""}`.toLowerCase().includes(search.toLowerCase())
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--accent)]">
            Course Roster • Enrollment • Guardian Consent
          </div>
          <h1 className="text-2xl font-display font-bold mt-1">Manage Student Roster & Guardians</h1>
        </div>
        <button
          type="button"
          onClick={() => downloadBlob("/templates/students", "students_template.csv")}
          className="ff-btn ff-btn-outline !text-xs"
        >
          Download Student CSV Template
        </button>
      </div>

      {err && <div className="p-3 rounded-xl bg-[var(--crimson-soft)] text-[var(--crimson)] text-xs font-medium">{err}</div>}
      {msg && <div className="p-3 rounded-xl bg-[var(--emerald-soft)] text-[var(--emerald)] text-xs font-medium">{msg}</div>}

      <div className="grid lg:grid-cols-3 gap-5">
        {/* Direct Add / Edit */}
        <form onSubmit={handleSaveStudent} className="ff-card p-5 space-y-3 text-xs">
          <h2 className="font-display font-bold text-base">{editing ? `Edit ${editing.usn}` : "Add Student to Course"}</h2>
          <input required value={usn} onChange={(e) => setUsn(e.target.value)} placeholder="USN (e.g. 1XX23CS045)" className="ff-input font-mono" />
          <input required value={name} onChange={(e) => setName(e.target.value)} placeholder="Full Name" className="ff-input" />
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="student@college.edu" className="ff-input" />
          <div className="flex gap-2">
            <button type="submit" className="ff-btn ff-btn-primary flex-1">{editing ? "Update Student" : "Add Student"}</button>
            {editing && (
              <button
                type="button"
                onClick={() => {
                  setEditing(null);
                  setUsn("");
                  setName("");
                  setEmail("");
                }}
                className="ff-btn ff-btn-outline"
              >
                Cancel
              </button>
            )}
          </div>
        </form>

        {/* Bulk CSV / Excel Upload */}
        <form onSubmit={handleBulkUpload} className="ff-card p-5 space-y-3 text-xs">
          <h2 className="font-display font-bold text-base">Bulk Roster Upload (CSV / XLSX)</h2>
          <p className="text-[var(--muted)]">Imports up to 5,000 rows and auto-provisions course-scoped student portal logins.</p>
          <input type="file" accept=".csv,.xlsx" onChange={(e) => setUploadFile(e.target.files?.[0] || null)} className="text-xs block w-full" required />
          <button type="submit" className="ff-btn ff-btn-outline w-full">Upload Roster File</button>
        </form>

        {/* Guardian Consent */}
        <form onSubmit={handleAddGuardian} className="ff-card p-5 space-y-2.5 text-xs">
          <h2 className="font-display font-bold text-base">Verified Guardian Opt-In</h2>
          <select value={guardianStudentId} onChange={(e) => setGuardianStudentId(e.target.value)} className="ff-select">
            {students.map((s) => <option key={s.student_id} value={s.student_id}>{s.usn} — {s.name}</option>)}
          </select>
          <input required value={gName} onChange={(e) => setGName(e.target.value)} placeholder="Guardian Name" className="ff-input" />
          <input required value={gPhone} onChange={(e) => setGPhone(e.target.value)} placeholder="+919800000001" className="ff-input font-mono" />
          <div className="flex gap-3">
            <label className="flex items-center gap-1"><input type="checkbox" checked={optIn} onChange={(e) => setOptIn(e.target.checked)} /> Opt-In</label>
            <label className="flex items-center gap-1"><input type="checkbox" checked={allowMarks} onChange={(e) => setAllowMarks(e.target.checked)} /> Allow Marks</label>
          </div>
          <button type="submit" className="ff-btn ff-btn-outline w-full">Save Guardian Link</button>
        </form>
      </div>

      {/* HOD-Approved Offering Enrollment Request */}
      <form onSubmit={handleEnrollmentRequest} className="ff-card p-4 flex flex-wrap items-center gap-2 text-xs">
        <span className="font-bold mr-2">HOD Enrollment Request:</span>
        <input required value={reqUsn} onChange={(e) => setReqUsn(e.target.value)} placeholder="USN" className="ff-input !w-36 font-mono" />
        <input required value={reqName} onChange={(e) => setReqName(e.target.value)} placeholder="Student Name" className="ff-input !w-44" />
        <input required type="email" value={reqEmail} onChange={(e) => setReqEmail(e.target.value)} placeholder="Email" className="ff-input !w-48" />
        <button type="submit" className="ff-btn ff-btn-primary !py-2">Submit Request to HOD</button>
      </form>

      {/* Searchable Roster Table */}
      <div className="ff-card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
          <div className="font-display font-bold text-sm">Enrolled Students ({filtered.length})</div>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by USN, name, or email..."
            className="ff-input !w-64 !py-1.5 !text-xs"
          />
        </div>
        <div className="overflow-x-auto">
          <table className="ff-table text-xs">
            <thead>
              <tr><th>ID</th><th>USN</th><th>Name</th><th>Email</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {filtered.map((s) => (
                <tr key={s.student_id}>
                  <td className="font-mono text-[var(--muted)]">#{s.student_id}</td>
                  <td className="font-mono font-semibold">{s.usn}</td>
                  <td className="font-medium">{s.name}</td>
                  <td className="text-[var(--muted)]">{s.email}</td>
                  <td className="flex gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setEditing(s);
                        setUsn(s.usn);
                        setName(s.name);
                        setEmail(s.email || "");
                      }}
                      className="ff-btn ff-btn-outline !py-1 !px-2 !text-[11px]"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteStudent(s.student_id, s.usn)}
                      className="ff-btn ff-btn-outline !py-1 !px-2 !text-[11px] !text-[var(--crimson)]"
                    >
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
              {filtered.length === 0 && <tr><td colSpan={5} className="text-center text-[var(--muted)] py-6">No matching students.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
