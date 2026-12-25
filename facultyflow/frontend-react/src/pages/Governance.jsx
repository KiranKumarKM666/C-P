import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api, downloadBlob, getLocalISODate, getUser } from "../api";
import {
  IconCheckCircle,
  IconChevronRight,
  IconDownload,
  IconFileText,
  IconKey,
  IconPlus,
  IconSearch,
  IconShield,
  IconUsers,
} from "../components/Icons";
import ParentNotifications from "../components/ParentNotifications";
import PasswordStrength from "../components/PasswordStrength";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";

const REPORT_TYPES = [
  { kind: "attendance", num: "01", title: "Attendance Summary" },
  { kind: "cie", num: "02", title: "CIE & Marks Sheet" },
  { kind: "deficit", num: "03", title: "Deficits Priority Report" },
  { kind: "flagged", num: "04", title: "Flagged Students" },
  { kind: "subject_performance", num: "05", title: "Subject Performance" },
  { kind: "correction_audit", num: "06", title: "Correction Audit Trail" },
  { kind: "intervention_followup", num: "07", title: "Intervention Follow-Ups" },
];

const QUEUES = [
  { id: "enrollment_and_account", label: "Enrollment & Accounts" },
  { id: "corrections", label: "Corrections" },
  { id: "complaints", label: "Complaints" },
  { id: "schedule_and_delegations", label: "Delegations & Swaps" },
  { id: "messaging_alerts", label: "Messaging Alerts" },
];

export default function Governance({ defaultTab = "roster" }) {
  const location = useLocation();
  const user = getUser();
  const role = (user?.role || "").trim().toLowerCase();
  const isHod = role === "admin" || role === "hod";
  const isPrincipal = role === "principal";
  const canViewComplaints = isHod || isPrincipal;
  const { selectedCourseId, selectedCourse, offerings, courses, selectCourse, refreshCourses } = useCourse();
  const [tab, setTab] = useState(isPrincipal ? "inbox" : defaultTab);
  const [toast, setToast] = useState({ msg: "", type: "success" });

  // Roster & Guardians
  const [students, setStudents] = useState([]);
  const [search, setSearch] = useState("");
  const [rosterSortBy, setRosterSortBy] = useState("usn");
  const [rosterSortDir, setRosterSortDir] = useState("asc");
  const [confirmRemoveId, setConfirmRemoveId] = useState(null);
  const [removingId, setRemovingId] = useState(null);
  const [downloadingReport, setDownloadingReport] = useState("");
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
  const [activeQueue, setActiveQueue] = useState(isPrincipal ? "complaints" : "enrollment_and_account");
  const [complaints, setComplaints] = useState([]);
  const [replyText, setReplyText] = useState({});
  const [users, setUsers] = useState([]);
  const [settings, setSettings] = useState({ attendance_critical: 75, attendance_advisory: 85, cie_low: 40, cie_drop: 20 });
  const [cName, setCName] = useState("");
  const [cCode, setCCode] = useState("");
  const [cSem, setCSem] = useState(3);
  const [cFac, setCFac] = useState("");
  const [uName, setUName] = useState("");
  const [uEmail, setUEmail] = useState("");
  const [uRole, setURole] = useState("faculty");
  const [uPass, setUPass] = useState("");
  const [editingUser, setEditingUser] = useState(null);
  const [confirmDeleteUserId, setConfirmDeleteUserId] = useState(null);
  const [deletingUserId, setDeletingUserId] = useState(null);
  const [resetRequests, setResetRequests] = useState([]);
  const [resettingReqId, setResettingReqId] = useState(null);
  const [resetPassword, setResetPassword] = useState("student123");
  const [resolvingResetId, setResolvingResetId] = useState(null);
  const [delFacultyId, setDelFacultyId] = useState("");
  const [delOfferingId, setDelOfferingId] = useState("");
  const [delReason, setDelReason] = useState("");

  const loadSeqRef = useRef(0);
  const rosterFileInputRef = useRef(null);

  useEffect(() => {
    if (isPrincipal) {
      setTab("inbox");
      setActiveQueue("complaints");
    } else if (!isHod && (defaultTab === "inbox" || defaultTab === "settings")) {
      setTab("roster");
    } else {
      setTab(defaultTab);
    }
  }, [defaultTab, isHod, isPrincipal, location.pathname, location.key]);

  useEffect(() => {
    setGuardianStudentId("");
    setEditing(null);
    setConfirmRemoveId(null);
    setUsn("");
    setName("");
    setEmail("");
  }, [selectedCourseId]);

  const loadAll = async () => {
    const seq = ++loadSeqRef.current;
    if (selectedCourseId) {
      const stus = await api(`/courses/${selectedCourseId}/students`).catch(() => []);
      if (seq !== loadSeqRef.current) return;
      setStudents(stus || []);
      setGuardianStudentId((prev) =>
        prev && (stus || []).some((s) => String(s.student_id) === prev)
          ? prev
          : stus?.length
          ? String(stus[0].student_id)
          : ""
      );
    } else {
      setStudents([]);
      setGuardianStudentId("");
    }
    if (isPrincipal) {
      const cmps = await api("/complaints").catch(() => []);
      if (seq !== loadSeqRef.current) return;
      setComplaints(cmps || []);
      return;
    }
    if (isHod) {
      const [ib, cmps, us, pwr, st] = await Promise.all([
        api("/hod/inbox").catch(() => null),
        api("/complaints").catch(() => []),
        api("/users").catch(() => []),
        api("/auth/password-requests").catch(() => []),
        api("/settings").catch(() => null),
      ]);
      if (seq !== loadSeqRef.current) return;
      setInbox(ib?.queues || {});
      setComplaints(cmps || []);
      const allUsers = us || [];
      setUsers(allUsers);
      setResetRequests(pwr || []);
      if (st) setSettings(st);
      const facs = allUsers.filter((u) => u.role === "faculty");
      const nonStudents = allUsers.filter((u) => u.role !== "student" && u.role !== "principal");
      if (facs.length) {
        setDelFacultyId((prev) =>
          prev && facs.some((f) => String(f.user_id) === prev) ? prev : String(facs[0].user_id)
        );
      }
      const fallbackCourseFac = facs[0] || nonStudents[0] || null;
      if (fallbackCourseFac) {
        setCFac((prev) =>
          prev && nonStudents.some((f) => String(f.user_id) === prev)
            ? prev
            : String(fallbackCourseFac.user_id)
        );
      }
      if (offerings.length) {
        setDelOfferingId((prev) =>
          prev && offerings.some((o) => String(o.offering_id) === prev)
            ? prev
            : String(offerings[0].offering_id)
        );
      }
    }
  };

  useEffect(() => {
    loadAll();
  }, [selectedCourseId, offerings.length, isHod, isPrincipal]);

  const filtered = students
    .filter((s) => `${s.usn} ${s.name} ${s.email || ""}`.toLowerCase().includes(search.toLowerCase()))
    .slice()
    .sort((a, b) => {
      const dir = rosterSortDir === "asc" ? 1 : -1;
      const valA = rosterSortBy === "name" ? String(a.name || "") : String(a.usn || "");
      const valB = rosterSortBy === "name" ? String(b.name || "") : String(b.usn || "");
      return valA.localeCompare(valB) * dir;
    });

  const toggleRosterSort = (col) => {
    if (rosterSortBy === col) setRosterSortDir((d) => (d === "asc" ? "desc" : "asc"));
    else {
      setRosterSortBy(col);
      setRosterSortDir("asc");
    }
  };

  const handleDownloadReport = async (key, url, filename) => {
    if (!selectedCourseId) {
      setToast({ msg: "Select a course first.", type: "error" });
      return;
    }
    if (dateFrom && dateTo && dateFrom > dateTo) {
      setToast({ msg: "Start date cannot be after end date.", type: "error" });
      return;
    }
    setDownloadingReport(key);
    try {
      await downloadBlob(url, filename);
    } catch (err) {
      setToast({ msg: err.message || "Failed to download report.", type: "error" });
    } finally {
      setDownloadingReport("");
    }
  };
  const currentItems = inbox?.[activeQueue]?.items || [];

  const tabs = isPrincipal
    ? [{ id: "inbox", label: "Complaints Grievance Desk" }]
    : [
        { id: "roster", label: "Roster & Guardians" },
        { id: "reports", label: "Reports (PDF / XLSX)" },
        { id: "parent", label: "Parent WhatsApp" },
        ...(isHod
          ? [
              { id: "inbox", label: "HOD Inbox (5 Queues)" },
              { id: "settings", label: "Courses, Users & Policy" },
            ]
          : []),
      ];

  return (
    <div className="space-y-6 animate-reveal min-w-0">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[24px] sm:text-[28px] font-semibold tracking-[-0.025em] leading-[1.15] text-[var(--ink)]">
            {isPrincipal
              ? "Principal Grievance Desk"
              : isHod
              ? "Department Governance & Reports"
              : "Roster, Guardians & Reports"}
          </h1>
          <p className="text-xs text-[var(--muted)] mt-1 text-pretty">
            {isPrincipal
              ? "Review escalated student grievances privately and update resolution status."
              : `Manage enrolled students, consent links, audit reports${isHod ? ", and separated HOD queues" : ""}.`}
          </p>
        </div>

        <div className="max-w-full overflow-x-auto no-scrollbar">
          <div
            role="tablist"
            aria-label="Governance sections"
            className="inline-flex items-center gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs font-medium"
          >
            {tabs.map((t) => {
              const active = tab === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setTab(t.id)}
                  className={`px-3.5 py-1.5 rounded-full whitespace-nowrap transition-all border ${
                    active
                      ? "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border)] shadow-sm font-semibold"
                      : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"
                  }`}
                >
                  {t.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* TAB 1: Enrolled Student Roster */}
      {tab === "roster" && (
        <div className="space-y-5 text-xs">
          <div className="editorial-card p-4 sm:p-5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3 min-w-0">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <IconUsers className="w-4 h-4 text-[var(--accent)]" />
                  <h2 className="text-[18px] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                    Enrolled Student Roster
                  </h2>
                </div>
                <div className="text-[12px] text-[var(--muted)] mt-0.5">
                  {selectedCourse ? `${selectedCourse.course_code} — ${selectedCourse.course_name}` : "Active Course"} • Added students receive Student Portal login with generated temporary credentials.
                </div>
              </div>
              {courses.length > 1 && (
                <select
                  aria-label="Course for roster"
                  value={selectedCourseId || ""}
                  onChange={(e) => selectCourse(e.target.value)}
                  className="field-select !w-auto !min-h-[36px] !py-1 !text-xs font-medium"
                >
                  {courses.map((c) => (
                    <option key={c.course_id} value={c.course_id}>
                      {c.course_code} — {c.course_name}
                    </option>
                  ))}
                </select>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <span className="pill pill-green font-mono tabular-nums">{students.length} Total Enrolled</span>
              <button
                type="button"
                onClick={async () => {
                  if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
                  try {
                    const res = await api(`/courses/${selectedCourseId}/students/demo`, { method: "POST" });
                    setToast({
                      msg: res.added
                        ? `Added ${res.added} demo students (temporary portal credentials provisioned).`
                        : "All 15 demo students are already enrolled in this course.",
                      type: "success",
                    });
                    await refreshCourses();
                    loadAll();
                  } catch (err) {
                    setToast({ msg: err.message, type: "error" });
                  }
                }}
                className="btn-outline !min-h-[36px] !py-1 !px-3.5 !text-xs"
              >
                <IconPlus className="w-3.5 h-3.5" />
                <span>Load Demo Students (15)</span>
              </button>
              <Link to="/attendance" className="btn-ink !min-h-[36px] !py-1 !px-3.5 !text-xs no-underline">
                <span>Take Attendance</span>
                <IconChevronRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          </div>

          <div className="grid lg:grid-cols-12 gap-5 items-start">
            {/* LEFT WIDE: Class Roster Table */}
            <div className="lg:col-span-7 editorial-card overflow-hidden min-w-0">
              <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap justify-between items-center gap-2.5">
                <span className="text-[16px] font-semibold tracking-tight text-[var(--ink)] tabular-nums">
                  Class Roster ({filtered.length})
                </span>
                <div className="relative w-full sm:w-64">
                  <IconSearch className="w-3.5 h-3.5 text-[var(--muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    placeholder="Search by name, USN, or email..."
                    aria-label="Search class roster"
                    className="field-input !pl-8 !min-h-[36px] !py-1 text-xs"
                  />
                </div>
              </div>
              <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>
                        <button type="button" onClick={() => toggleRosterSort("usn")} className="font-semibold uppercase tracking-wider hover:text-[var(--ink)]">
                          USN {rosterSortBy === "usn" ? (rosterSortDir === "asc" ? "↑" : "↓") : ""}
                        </button>
                      </th>
                      <th>
                        <button type="button" onClick={() => toggleRosterSort("name")} className="font-semibold uppercase tracking-wider hover:text-[var(--ink)]">
                          Full Name {rosterSortBy === "name" ? (rosterSortDir === "asc" ? "↑" : "↓") : ""}
                        </button>
                      </th>
                      <th>Email Address</th>
                      <th className="text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((s) => {
                      const isConfirming = confirmRemoveId === s.student_id;
                      const isRemoving = removingId === s.student_id;
                      return (
                      <tr key={s.student_id}>
                        <td className="font-mono font-semibold tabular-nums whitespace-nowrap">{s.usn}</td>
                        <td className="font-medium text-[var(--ink)]">{s.name}</td>
                        <td className="text-[var(--muted)] font-mono text-[11px]">{s.email}</td>
                        <td className="text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setEditing(s);
                                setUsn(s.usn);
                                setName(s.name);
                                setEmail(s.email || "");
                              }}
                              className="btn-outline !min-h-[36px] !py-1 !px-3 !text-[11px]"
                            >
                              Edit
                            </button>
                            {isConfirming ? (
                              <>
                                <button
                                  type="button"
                                  disabled={isRemoving}
                                  onClick={async () => {
                                    setRemovingId(s.student_id);
                                    try {
                                      await api(`/courses/${selectedCourseId}/students/${s.student_id}`, { method: "DELETE" });
                                      setToast({ msg: `Removed ${s.usn}`, type: "success" });
                                      setConfirmRemoveId(null);
                                      refreshCourses();
                                      loadAll();
                                    } catch (err) {
                                      setToast({ msg: err.message || `Failed to remove ${s.usn}`, type: "error" });
                                    } finally {
                                      setRemovingId(null);
                                    }
                                  }}
                                  className="btn-outline !min-h-[36px] !py-1 !px-3 !text-[11px] !bg-[var(--pink-err-bg)] !text-[var(--pink-err-ink)]"
                                >
                                  {isRemoving ? "Removing..." : "Confirm"}
                                </button>
                                <button
                                  type="button"
                                  disabled={isRemoving}
                                  onClick={() => setConfirmRemoveId(null)}
                                  className="btn-outline !min-h-[36px] !py-1 !px-2.5 !text-[11px]"
                                >
                                  Cancel
                                </button>
                              </>
                            ) : (
                              <button
                                type="button"
                                onClick={() => setConfirmRemoveId(s.student_id)}
                                className="btn-outline !min-h-[36px] !py-1 !px-3 !text-[11px] !text-[var(--pink-err-ink)]"
                              >
                                Remove
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                      );
                    })}
                    {filtered.length === 0 && (
                      <tr>
                        <td colSpan={4} className="text-center text-[var(--muted)] py-8">
                          <div className="space-y-2.5">
                            <div>No students matched or enrolled in this course yet.</div>
                            <button
                              type="button"
                              onClick={async () => {
                                if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
                                try {
                                  const res = await api(`/courses/${selectedCourseId}/students/demo`, { method: "POST" });
                                  setToast({
                                    msg: res.added
                                      ? `Added ${res.added} demo students.`
                                      : "All 15 demo students are already enrolled in this course.",
                                    type: "success",
                                  });
                                  await refreshCourses();
                                  loadAll();
                                } catch (err) {
                                  setToast({ msg: err.message || "Failed to load demo students.", type: "error" });
                                }
                              }}
                              className="btn-primary !min-h-[34px] !py-1 !px-4 !text-xs"
                            >
                              <IconPlus className="w-3.5 h-3.5" />
                              <span>Load Demo Student List (15)</span>
                            </button>
                          </div>
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* RIGHT STACKED: Add Individual Student + Bulk Roster Upload + Guardian Link */}
            <div className="lg:col-span-5 space-y-5 min-w-0">
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
                  try {
                    if (editing) {
                      await api(`/courses/${selectedCourseId}/students/${editing.student_id}`, {
                        method: "PUT",
                        body: { usn, name, email: email || undefined },
                      });
                      setToast({ msg: `Updated ${usn}.`, type: "success" });
                    } else {
                      const res = await api(`/courses/${selectedCourseId}/students`, {
                        method: "POST",
                        body: { usn, name, email: email || undefined },
                      });
                      setToast({
                        msg: `Enrolled ${res.usn}. Portal login: ${res.login_email} (temporary credential provisioned).`,
                        type: "success",
                      });
                    }
                    setEditing(null);
                    setUsn("");
                    setName("");
                    setEmail("");
                    await refreshCourses();
                    loadAll();
                  } catch (e2) {
                    setToast({ msg: e2.message, type: "error" });
                  }
                }}
                className="editorial-card p-5 space-y-3"
              >
                <div className="flex justify-between items-center gap-2">
                  <h3 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">
                    {editing ? `Edit ${editing.usn}` : "Add Individual Student"}
                  </h3>
                  {editing && (
                    <button
                      type="button"
                      onClick={() => {
                        setEditing(null);
                        setUsn("");
                        setName("");
                        setEmail("");
                      }}
                      className="text-xs font-medium text-[var(--muted)] hover:text-[var(--ink)]"
                    >
                      Cancel
                    </button>
                  )}
                </div>
                <div>
                  <label htmlFor="gov-usn" className="block text-[11px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1">
                    USN (Roll Number)
                  </label>
                  <input
                    id="gov-usn"
                    required
                    value={usn}
                    onChange={(e) => setUsn(e.target.value)}
                    placeholder="e.g. 3BR25AI066"
                    className="field-input font-mono tabular-nums"
                  />
                </div>
                <div>
                  <label htmlFor="gov-name" className="block text-[11px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1">
                    Full Name
                  </label>
                  <input
                    id="gov-name"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Student full name"
                    className="field-input"
                  />
                </div>
                <div>
                  <label htmlFor="gov-email" className="block text-[11px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1">
                    Email (for Student Portal)
                  </label>
                  <input
                    id="gov-email"
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="Leave blank to auto-create from USN"
                    className="field-input"
                  />
                </div>
                <button type="submit" className="btn-primary w-full">
                  {editing ? "Save Student Changes" : "Enroll Student"}
                </button>
              </form>

              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!selectedCourseId) return setToast({ msg: "Select a course first.", type: "error" });
                  if (!uploadFile) return;
                  const fd = new FormData();
                  fd.append("file", uploadFile);
                  const res = await api(`/courses/${selectedCourseId}/students/upload`, {
                    method: "POST",
                    body: fd,
                  }).catch((e2) => {
                    setToast({ msg: e2.message, type: "error" });
                    return null;
                  });
                  if (res) {
                    setToast({ msg: `Uploaded ${res.imported ?? res.created ?? 0} students.`, type: "success" });
                    setUploadFile(null);
                    if (rosterFileInputRef.current) rosterFileInputRef.current.value = "";
                    await refreshCourses();
                    loadAll();
                  }
                }}
                className="editorial-card p-5 space-y-3"
              >
                <div className="flex justify-between items-center gap-2">
                  <h3 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">Bulk Roster Upload</h3>
                  <button
                    type="button"
                    onClick={async () => {
                      try {
                        await downloadBlob("/templates/students", "students_template.csv");
                      } catch (err) {
                        setToast({ msg: err.message || "Failed to download template.", type: "error" });
                      }
                    }}
                    className="inline-flex items-center gap-1 text-[var(--accent)] font-semibold hover:underline"
                  >
                    <IconDownload className="w-3.5 h-3.5" />
                    <span>CSV Template</span>
                  </button>
                </div>
                <p className="text-[12px] text-[var(--muted)]">
                  Upload class list with columns: <code className="font-mono text-[var(--ink-body)]">usn, name, email</code>
                </p>
                <input
                  ref={rosterFileInputRef}
                  type="file"
                  accept=".csv,.xlsx"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                  required
                  className="block w-full text-xs text-[var(--ink-body)] file:mr-2.5 file:py-1.5 file:px-3 file:rounded-full file:border file:border-[var(--border-strong)] file:text-xs file:font-medium file:bg-[var(--bg-surface)] file:text-[var(--ink)] hover:file:bg-[var(--bg-soft)] cursor-pointer"
                />
                <button type="submit" className="btn-ink w-full">
                  Upload CSV / Excel Roster
                </button>
              </form>

              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  if (!guardianStudentId) {
                    return setToast({ msg: "Select an enrolled student first.", type: "error" });
                  }
                  try {
                    await api("/guardian-links", {
                      method: "POST",
                      body: {
                        student_id: Number(guardianStudentId),
                        guardian_name: gName,
                        phone: gPhone,
                        verified: true,
                        opt_in: optIn,
                        allow_marks: allowMarks,
                      },
                    });
                    setGName("");
                    setToast({ msg: "Saved verified guardian consent.", type: "success" });
                  } catch (err) {
                    setToast({ msg: err.message || "Failed to save guardian consent.", type: "error" });
                  }
                }}
                className="editorial-card p-5 space-y-3"
              >
                <h3 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">Guardian Opt-In Link</h3>
                <select
                  aria-label="Student for guardian link"
                  value={guardianStudentId}
                  onChange={(e) => setGuardianStudentId(e.target.value)}
                  className="field-select"
                >
                  {students.map((s) => (
                    <option key={s.student_id} value={s.student_id}>
                      {s.usn} — {s.name}
                    </option>
                  ))}
                </select>
                <input
                  required
                  value={gName}
                  onChange={(e) => setGName(e.target.value)}
                  placeholder="Guardian Name"
                  className="field-input"
                />
                <input
                  required
                  value={gPhone}
                  onChange={(e) => setGPhone(e.target.value)}
                  placeholder="+9198..."
                  className="field-input font-mono tabular-nums"
                />
                <div className="flex flex-wrap gap-4 pt-0.5">
                  <label className="flex items-center gap-1.5 text-[var(--ink-body)] cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={optIn}
                      onChange={(e) => setOptIn(e.target.checked)}
                      className="rounded accent-[var(--accent)]"
                    />
                    <span>Opt-In</span>
                  </label>
                  <label className="flex items-center gap-1.5 text-[var(--ink-body)] cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={allowMarks}
                      onChange={(e) => setAllowMarks(e.target.checked)}
                      className="rounded accent-[var(--accent)]"
                    />
                    <span>Marks OK</span>
                  </label>
                </div>
                <button type="submit" className="btn-outline w-full">
                  Save Guardian Link
                </button>
              </form>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Parent WhatsApp */}
      {tab === "parent" && (
        <ParentNotifications key={selectedCourseId} courseId={selectedCourseId} students={students} isAdmin={isHod} />
      )}

      {/* TAB 3: 7 Reports Export */}
      {tab === "reports" && (
        <div className="space-y-5 text-xs">
          <div className="editorial-card p-4 flex flex-wrap items-center gap-3">
            <span className="font-semibold text-[var(--ink)]">Filters:</span>
            <input
              type="date"
              aria-label="Report start date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="field-input !w-auto !min-h-[36px] !py-1 tabular-nums"
            />
            <input
              type="date"
              aria-label="Report end date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="field-input !w-auto !min-h-[36px] !py-1 tabular-nums"
            />
            <select
              aria-label="Report status filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="field-select !w-auto !min-h-[36px] !py-1"
            >
              <option value="">All Statuses</option>
              <option>Critical</option>
              <option>Advisory</option>
              <option>Safe</option>
            </select>
          </div>
          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
            {REPORT_TYPES.map((r) => {
              const p = new URLSearchParams({ course_id: String(selectedCourseId || 1) });
              if (dateFrom) p.set("date_from", dateFrom);
              if (dateTo) p.set("date_to", dateTo);
              if (statusFilter) p.set("status", statusFilter);
              return (
                <div key={r.kind} className="editorial-card p-5 flex flex-col justify-between gap-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="space-y-1">
                      <span className="font-mono text-[11px] font-semibold text-[var(--muted)] tabular-nums">
                        REPORT {r.num}
                      </span>
                      <div className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">{r.title}</div>
                    </div>
                    <span className="w-8 h-8 rounded-xl bg-[var(--bg-soft)] border border-[var(--border)] flex items-center justify-center text-[var(--accent)] shrink-0">
                      <IconFileText className="w-4 h-4" />
                    </span>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={downloadingReport === `${r.kind}-pdf`}
                      onClick={() =>
                        handleDownloadReport(
                          `${r.kind}-pdf`,
                          `/reports/${r.kind}?${p.toString()}&format=pdf`,
                          `${selectedCourse?.course_code || "c"}_${r.kind}.pdf`
                        )
                      }
                      className="btn-ink !min-h-[34px] !py-1 !px-3.5"
                    >
                      <IconDownload className="w-3.5 h-3.5" />
                      <span>{downloadingReport === `${r.kind}-pdf` ? "Downloading..." : "PDF"}</span>
                    </button>
                    <button
                      type="button"
                      disabled={downloadingReport === `${r.kind}-xlsx`}
                      onClick={() =>
                        handleDownloadReport(
                          `${r.kind}-xlsx`,
                          `/reports/${r.kind}?${p.toString()}&format=xlsx`,
                          `${selectedCourse?.course_code || "c"}_${r.kind}.xlsx`
                        )
                      }
                      className="btn-outline !min-h-[34px] !py-1 !px-3.5"
                    >
                      <IconDownload className="w-3.5 h-3.5" />
                      <span>{downloadingReport === `${r.kind}-xlsx` ? "Downloading..." : "Excel (.xlsx)"}</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
          <div className="editorial-card p-4 flex flex-wrap gap-3 items-center justify-between">
            <span className="font-semibold text-[var(--ink)]">Quick Raw CSV Feeds:</span>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={downloadingReport === "csv-attendance"}
                onClick={() =>
                  handleDownloadReport("csv-attendance", `/reports/attendance.csv?course_id=${selectedCourseId}`, "attendance.csv")
                }
                className="btn-outline !min-h-[34px] !py-1 !px-3"
              >
                <IconDownload className="w-3.5 h-3.5" />
                <span>{downloadingReport === "csv-attendance" ? "Downloading..." : "Attendance CSV"}</span>
              </button>
              <button
                type="button"
                disabled={downloadingReport === "csv-marks"}
                onClick={() =>
                  handleDownloadReport("csv-marks", `/reports/marks.csv?course_id=${selectedCourseId}`, "marks.csv")
                }
                className="btn-outline !min-h-[34px] !py-1 !px-3"
              >
                <IconDownload className="w-3.5 h-3.5" />
                <span>{downloadingReport === "csv-marks" ? "Downloading..." : "Marks CSV"}</span>
              </button>
              <button
                type="button"
                disabled={downloadingReport === "csv-audit"}
                onClick={() =>
                  handleDownloadReport("csv-audit", `/reports/audit.csv?course_id=${selectedCourseId}`, "audit.csv")
                }
                className="btn-outline !min-h-[34px] !py-1 !px-3"
              >
                <IconDownload className="w-3.5 h-3.5" />
                <span>{downloadingReport === "csv-audit" ? "Downloading..." : "Audit CSV"}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* TAB 4: HOD 5-Queue Inbox & Principal Grievance Desk */}
      {tab === "inbox" && canViewComplaints && (
        <div className="space-y-4 text-xs">
          {isHod && (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
              {QUEUES.map((q) => {
                const info = inbox?.[q.id] || { count: 0, oldest_waiting_at: null };
                const badgeCount = q.id === "complaints" ? Math.max(info.count || 0, complaints.filter((c) => ["Open", "In Review"].includes(c.status)).length) : info.count;
                const isSelected = activeQueue === q.id;
                return (
                  <button
                    key={q.id}
                    type="button"
                    onClick={() => setActiveQueue(q.id)}
                    className={`editorial-card p-3.5 text-left transition-all ${
                      isSelected ? "!border-[var(--accent)] bg-[var(--accent-soft)]" : "hover:border-[var(--border-strong)]"
                    }`}
                  >
                    <div className="flex justify-between items-center gap-2 font-semibold text-[var(--ink)]">
                      <span className="truncate">{q.label}</span>
                      <span className={`pill tabular-nums shrink-0 ${badgeCount ? "pill-amber" : "pill-neutral"}`}>
                        {badgeCount}
                      </span>
                    </div>
                    <div className="text-[11px] text-[var(--muted)] mt-1 tabular-nums">
                      {info.oldest_waiting_at ? `Oldest: ${info.oldest_waiting_at.slice(0, 10)}` : "Clear"}
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          <div className="editorial-card p-5 space-y-3">
            {activeQueue === "complaints" || isPrincipal ? (
              complaints.length > 0 ? (
                complaints.map((c) => (
                  <div key={c.complaint_id} className="editorial-soft p-3.5 space-y-2.5">
                    <div className="flex flex-wrap justify-between items-center gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <strong className="font-mono tabular-nums text-[var(--ink)]">
                          {c.reference_code} • {c.category}
                        </strong>
                        {(c.student_name || c.student_usn) && (
                          <span className="pill pill-neutral font-mono">
                            {c.student_usn ? `${c.student_usn} — ` : ""}
                            {c.student_name || "Student"}
                          </span>
                        )}
                        <span className={`pill ${c.escalated_to === "Principal" ? "pill-amber" : "pill-neutral"}`}>
                          {c.routed_via_fallback ? "Principal (HOD Fallback)" : c.escalated_to}
                        </span>
                        {c.against_faculty_name && (
                          <span className="pill pill-red">Against: {c.against_faculty_name}</span>
                        )}
                      </div>
                      <select
                        aria-label={`Status for ${c.reference_code}`}
                        value={c.status}
                        onChange={async (e) => {
                          const nextStatus = e.target.value;
                          try {
                            await api(`/complaints/${c.complaint_id}/status`, {
                              method: "PATCH",
                              body: { status: nextStatus },
                            });
                            setToast({ msg: `Updated ${c.reference_code} to ${nextStatus}.`, type: "success" });
                            loadAll();
                          } catch (err) {
                            setToast({ msg: err.message || "Failed to update complaint status.", type: "error" });
                          }
                        }}
                        className="field-select !w-auto !min-h-[30px] !py-0.5 !text-[11px] font-medium"
                      >
                        {["Open", "In Review", "Resolved", "Closed"].map((st) => (
                          <option key={st} value={st}>
                            {st}
                          </option>
                        ))}
                      </select>
                    </div>
                    <p className="text-[var(--ink-body)] leading-relaxed">{c.description}</p>
                    {c.replies?.map((r) => (
                      <div key={r.reply_id} className="pl-3 border-l-2 border-[var(--accent)] text-[var(--ink-body)]">
                        <strong className="text-[var(--ink)]">{r.sender_role}:</strong> {r.body}
                      </div>
                    ))}
                    <div className="flex flex-wrap sm:flex-nowrap gap-2 pt-1">
                      <input
                        value={replyText[c.complaint_id] || ""}
                        onChange={(e) => setReplyText({ ...replyText, [c.complaint_id]: e.target.value })}
                        placeholder="Reply visible to student..."
                        className="field-input !min-h-[36px] !py-1 flex-1 min-w-0"
                      />
                      <button
                        type="button"
                        onClick={async () => {
                          const body = (replyText[c.complaint_id] || "").trim();
                          if (!body) {
                            return setToast({ msg: "Enter a reply message first.", type: "error" });
                          }
                          try {
                            await api(`/complaints/${c.complaint_id}/replies`, {
                              method: "POST",
                              body: { body },
                            });
                            setReplyText({ ...replyText, [c.complaint_id]: "" });
                            setToast({ msg: "Reply sent.", type: "success" });
                            loadAll();
                          } catch (err) {
                            setToast({ msg: err.message || "Failed to send reply.", type: "error" });
                          }
                        }}
                        className="btn-ink !min-h-[36px] !py-1 !px-3.5 shrink-0"
                      >
                        Reply
                      </button>
                    </div>
                  </div>
                ))
              ) : (
                <div className="text-center text-[var(--muted)] py-6">No complaints in queue.</div>
              )
            ) : currentItems.length > 0 ? (
              currentItems.map((it) => (
                <div
                  key={`${it.kind}-${it.id}`}
                  className="editorial-soft p-3.5 flex flex-wrap justify-between items-center gap-2.5"
                >
                  <div className="min-w-0 flex-1">
                    <span className="pill pill-neutral font-mono mr-2">{it.kind}</span>
                    <span className="text-[var(--ink)]">{it.summary}</span>
                  </div>
                  <div className="flex flex-wrap gap-1.5 shrink-0">
                    {it.kind === "enrollment" && (
                      <>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              const r = await api(`/enrollment-requests/${it.id}/decision`, {
                                method: "POST",
                                body: { decision: "approve" },
                              });
                              setToast({
                                msg: r.activation_token ? `Token: ${r.activation_token}` : "Approved.",
                                type: "success",
                              });
                              loadAll();
                            } catch (err) {
                              setToast({ msg: err.message || "Failed to approve enrollment.", type: "error" });
                            }
                          }}
                          className="btn-primary !min-h-[32px] !py-1 !px-3"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              await api(`/enrollment-requests/${it.id}/decision`, {
                                method: "POST",
                                body: { decision: "reject" },
                              });
                              setToast({ msg: "Enrollment rejected.", type: "success" });
                              loadAll();
                            } catch (err) {
                              setToast({ msg: err.message || "Failed to reject enrollment.", type: "error" });
                            }
                          }}
                          className="btn-outline !min-h-[32px] !py-1 !px-3"
                        >
                          Reject
                        </button>
                      </>
                    )}
                    {it.kind === "attendance_correction" && (
                      <>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              await api(`/correction-requests/${it.id}/decision`, {
                                method: "POST",
                                body: { decision: "approve" },
                              });
                              setToast({ msg: "Approved.", type: "success" });
                              loadAll();
                            } catch (err) {
                              setToast({ msg: err.message || "Failed to approve correction.", type: "error" });
                            }
                          }}
                          className="btn-primary !min-h-[32px] !py-1 !px-3"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              await api(`/correction-requests/${it.id}/decision`, {
                                method: "POST",
                                body: { decision: "reject" },
                              });
                              setToast({ msg: "Correction rejected.", type: "success" });
                              loadAll();
                            } catch (err) {
                              setToast({ msg: err.message || "Failed to reject correction.", type: "error" });
                            }
                          }}
                          className="btn-outline !min-h-[32px] !py-1 !px-3"
                        >
                          Reject
                        </button>
                      </>
                    )}
                    {it.kind === "mark_correction" && (
                      <>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              await api(`/correction-requests/${it.id}/review`, {
                                method: "POST",
                                body: { action: "approve" },
                              });
                              setToast({ msg: "Approved.", type: "success" });
                              loadAll();
                            } catch (err) {
                              setToast({ msg: err.message || "Failed to approve mark correction.", type: "error" });
                            }
                          }}
                          className="btn-primary !min-h-[32px] !py-1 !px-3"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              await api(`/correction-requests/${it.id}/review`, {
                                method: "POST",
                                body: { action: "reject" },
                              });
                              setToast({ msg: "Mark correction rejected.", type: "success" });
                              loadAll();
                            } catch (err) {
                              setToast({ msg: err.message || "Failed to reject mark correction.", type: "error" });
                            }
                          }}
                          className="btn-outline !min-h-[32px] !py-1 !px-3"
                        >
                          Reject
                        </button>
                      </>
                    )}
                    {it.kind === "password_reset" && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await api(`/auth/password-requests/${it.id}/resolve`, {
                              method: "POST",
                              body: { new_password: "student123" },
                            });
                            setToast({ msg: "Reset resolved.", type: "success" });
                            loadAll();
                          } catch (err) {
                            setToast({ msg: err.message || "Failed to resolve password reset.", type: "error" });
                          }
                        }}
                        className="btn-ink !min-h-[32px] !py-1 !px-3"
                      >
                        Reset
                      </button>
                    )}
                    {it.kind === "delegation" && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await api(`/delegations/${it.id}/revoke`, { method: "POST" });
                            setToast({ msg: "Delegation revoked.", type: "success" });
                            loadAll();
                          } catch (err) {
                            setToast({ msg: err.message || "Failed to revoke delegation.", type: "error" });
                          }
                        }}
                        className="btn-outline !min-h-[32px] !py-1 !px-3"
                      >
                        Revoke
                      </button>
                    )}
                    {it.kind === "message_draft" && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            await api(`/messages/drafts/${it.id}/approve-send`, { method: "POST" });
                            setToast({ msg: "Message draft approved and sent.", type: "success" });
                            loadAll();
                          } catch (err) {
                            setToast({ msg: err.message || "Failed to send message draft.", type: "error" });
                          }
                        }}
                        className="btn-primary !min-h-[32px] !py-1 !px-3"
                      >
                        Send
                      </button>
                    )}
                  </div>
                </div>
              ))
            ) : (
              <div className="text-center text-[var(--muted)] py-6 flex flex-col items-center gap-1.5">
                <IconCheckCircle className="w-5 h-5 text-[var(--mint-ink)]" />
                <span>Queue clear.</span>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 5: Courses, Users, Thresholds, Delegations */}
      {tab === "settings" && isHod && (
        <div className="grid lg:grid-cols-2 gap-5 text-xs">
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const attCrit = Number(settings.attendance_critical);
              const attAdv = Number(settings.attendance_advisory);
              const cieLow = Number(settings.cie_low);
              const cieDrop = Number(settings.cie_drop);
              if (
                ![attCrit, attAdv, cieLow, cieDrop].every((n) => Number.isFinite(n) && n >= 0 && n <= 100)
              ) {
                return setToast({ msg: "All threshold percentages must be between 0 and 100.", type: "error" });
              }
              if (attCrit > attAdv) {
                return setToast({
                  msg: "Critical threshold cannot be higher than the advisory threshold.",
                  type: "error",
                });
              }
              try {
                await api("/settings", {
                  method: "PUT",
                  body: {
                    attendance_critical: attCrit,
                    attendance_advisory: attAdv,
                    cie_low: cieLow,
                    cie_drop: cieDrop,
                  },
                });
                setToast({ msg: "Thresholds updated.", type: "success" });
              } catch (err) {
                setToast({ msg: err.message || "Failed to update thresholds.", type: "error" });
              }
            }}
            className="editorial-card p-5 space-y-3 min-w-0"
          >
            <div className="flex items-center gap-2">
              <IconShield className="w-4 h-4 text-[var(--accent)]" />
              <h3 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">Threshold Settings</h3>
            </div>
            <div className="grid grid-cols-2 gap-2.5">
              <label className="text-[var(--ink-body)] font-medium">
                Critical Below %
                <input
                  type="number"
                  min={0}
                  max={100}
                  step="any"
                  value={settings.attendance_critical}
                  onChange={(e) => setSettings({ ...settings, attendance_critical: e.target.value })}
                  className="field-input mt-1 tabular-nums"
                />
              </label>
              <label className="text-[var(--ink-body)] font-medium">
                Advisory Up To %
                <input
                  type="number"
                  min={0}
                  max={100}
                  step="any"
                  value={settings.attendance_advisory}
                  onChange={(e) => setSettings({ ...settings, attendance_advisory: e.target.value })}
                  className="field-input mt-1 tabular-nums"
                />
              </label>
              <label className="text-[var(--ink-body)] font-medium">
                CIE Cutoff %
                <input
                  type="number"
                  min={0}
                  max={100}
                  step="any"
                  value={settings.cie_low}
                  onChange={(e) => setSettings({ ...settings, cie_low: e.target.value })}
                  className="field-input mt-1 tabular-nums"
                />
              </label>
              <label className="text-[var(--ink-body)] font-medium">
                Drop Points
                <input
                  type="number"
                  min={0}
                  max={100}
                  step="any"
                  value={settings.cie_drop}
                  onChange={(e) => setSettings({ ...settings, cie_drop: e.target.value })}
                  className="field-input mt-1 tabular-nums"
                />
              </label>
            </div>
            <button type="submit" className="btn-primary">
              Update Thresholds
            </button>
          </form>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!delFacultyId || !delOfferingId) {
                return setToast({ msg: "Select both faculty and course offering.", type: "error" });
              }
              const todayIso = getLocalISODate();
              try {
                await api("/delegations", {
                  method: "POST",
                  body: {
                    faculty_id: Number(delFacultyId),
                    offering_id: Number(delOfferingId),
                    date_from: todayIso,
                    date_to: todayIso,
                    hours: 24,
                    reason: delReason,
                  },
                });
                setDelReason("");
                setToast({ msg: "Granted 24h scoped delegation.", type: "success" });
                loadAll();
              } catch (err) {
                setToast({ msg: err.message || "Failed to grant delegation.", type: "error" });
              }
            }}
            className="editorial-card p-5 space-y-3 min-w-0"
          >
            <h3 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">Scoped Delegation (24h)</h3>
            <select
              aria-label="Faculty for delegation"
              value={delFacultyId}
              onChange={(e) => setDelFacultyId(e.target.value)}
              className="field-select"
            >
              {users
                .filter((u) => u.role === "faculty")
                .map((f) => (
                  <option key={f.user_id} value={f.user_id}>
                    {f.name}
                  </option>
                ))}
            </select>
            <select
              aria-label="Offering for delegation"
              value={delOfferingId}
              onChange={(e) => setDelOfferingId(e.target.value)}
              className="field-select"
            >
              {offerings.map((o) => (
                <option key={o.offering_id} value={o.offering_id}>
                  {o.course_code} Sec {o.section}
                </option>
              ))}
            </select>
            <input
              required
              value={delReason}
              onChange={(e) => setDelReason(e.target.value)}
              placeholder="Reason"
              className="field-input"
            />
            <button type="submit" className="btn-ink">
              Grant Delegation
            </button>
          </form>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!cFac) {
                return setToast({ msg: "Select a faculty or staff member for this course.", type: "error" });
              }
              try {
                await api("/courses", {
                  method: "POST",
                  body: { course_name: cName, course_code: cCode, semester: Number(cSem), faculty_id: Number(cFac) },
                });
                setCName("");
                setCCode("");
                setToast({ msg: "Course + default offering created.", type: "success" });
                await refreshCourses();
                loadAll();
              } catch (err) {
                setToast({ msg: err.message || "Failed to create course.", type: "error" });
              }
            }}
            className="editorial-card p-5 space-y-3 min-w-0"
          >
            <h3 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">Create Course</h3>
            <input
              required
              value={cName}
              onChange={(e) => setCName(e.target.value)}
              placeholder="Course Name"
              className="field-input"
            />
            <input
              required
              value={cCode}
              onChange={(e) => setCCode(e.target.value)}
              placeholder="Code (e.g., 1BAI305)"
              className="field-input font-mono"
            />
            <div className="grid grid-cols-2 gap-2.5">
              <input
                required
                type="number"
                min={1}
                max={8}
                value={cSem}
                onChange={(e) => setCSem(e.target.value)}
                aria-label="Semester"
                className="field-input tabular-nums"
              />
              <select aria-label="Course faculty" value={cFac} onChange={(e) => setCFac(e.target.value)} className="field-select">
                {users
                  .filter((u) => u.role !== "student" && u.role !== "principal")
                  .map((f) => (
                    <option key={f.user_id} value={f.user_id}>
                      {f.name}
                    </option>
                  ))}
              </select>
            </div>
            <button type="submit" className="btn-ink">
              Create Course
            </button>
          </form>

          <form
            onSubmit={async (e) => {
              e.preventDefault();
              const cleanName = uName.trim();
              const cleanEmail = uEmail.trim().toLowerCase();
              try {
                if (editingUser) {
                  const body = { name: cleanName, email: cleanEmail, role: uRole };
                  if (uPass) body.password = uPass;
                  await api(`/users/${editingUser.user_id}`, { method: "PUT", body });
                  setToast({ msg: `Updated ${cleanEmail}.`, type: "success" });
                } else {
                  await api("/users", { method: "POST", body: { name: cleanName, email: cleanEmail, role: uRole, password: uPass } });
                  setToast({ msg: "Account created.", type: "success" });
                }
                setEditingUser(null);
                setUName("");
                setUEmail("");
                setUPass("");
                loadAll();
              } catch (e2) {
                setToast({ msg: e2.message, type: "error" });
              }
            }}
            className="editorial-card p-5 space-y-3 min-w-0"
          >
            <h3 className="text-[15px] font-semibold tracking-tight text-[var(--ink)] tabular-nums">
              {editingUser ? `Edit ${editingUser.name}` : `Create User (${users.length})`}
            </h3>
            <input
              required
              value={uName}
              onChange={(e) => setUName(e.target.value)}
              placeholder="Name"
              className="field-input"
            />
            <input
              required
              type="email"
              value={uEmail}
              onChange={(e) => setUEmail(e.target.value)}
              placeholder="faculty@bitm.edu"
              className="field-input"
            />
            <div className="grid grid-cols-2 gap-2.5">
              <select aria-label="User role" value={uRole} onChange={(e) => setURole(e.target.value)} className="field-select">
                <option value="faculty">faculty</option>
                <option value="hod">hod</option>
                <option value="admin">admin</option>
                <option value="principal">principal</option>
                <option value="student">student</option>
              </select>
              <input
                type="password"
                value={uPass}
                onChange={(e) => setUPass(e.target.value)}
                placeholder={editingUser ? "New password (optional)" : "Strong password (8+ chars)"}
                className="field-input"
                required={!editingUser}
              />
            </div>
            {uPass && <PasswordStrength password={uPass} email={uEmail} />}
            <div className="flex gap-2">
              <button type="submit" className="btn-outline flex-1">
                {editingUser ? "Save User" : "Create Account"}
              </button>
              {editingUser && (
                <button
                  type="button"
                  onClick={() => {
                    setEditingUser(null);
                    setUName("");
                    setUEmail("");
                  }}
                  className="btn-outline"
                >
                  Cancel
                </button>
              )}
            </div>
          </form>

          {/* Users Directory & Password Help Table */}
          <div className="lg:col-span-2 editorial-card overflow-hidden min-w-0">
            <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap justify-between items-center gap-2">
              <h3 className="text-[16px] font-semibold tracking-tight text-[var(--ink)]">
                User Directory &amp; Password Requests
              </h3>
              <span className="pill pill-neutral tabular-nums">
                {users.length} users • {resetRequests.filter((r) => r.status === "Pending").length} pending resets
              </span>
            </div>
            <div className="grid lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-[var(--border)]">
              <div className="overflow-x-auto max-h-64 overflow-y-auto min-w-0">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Name</th>
                      <th>Role</th>
                      <th className="text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u) => {
                      const isConfirmingDelete = confirmDeleteUserId === u.user_id;
                      const isDeleting = deletingUserId === u.user_id;
                      return (
                        <tr key={u.user_id}>
                          <td>
                            <div className="font-medium text-[var(--ink)]">{u.name}</div>
                            <div className="text-[11px] text-[var(--muted)]">{u.email}</div>
                          </td>
                          <td>
                            <span className="pill pill-neutral font-mono">{u.role}</span>
                          </td>
                          <td className="text-right whitespace-nowrap">
                            <div className="inline-flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingUser(u);
                                  setUName(u.name);
                                  setUEmail(u.email);
                                  setURole(u.role);
                                  setUPass("");
                                }}
                                className="btn-outline !min-h-[28px] !py-0.5 !px-2.5 !text-[11px]"
                              >
                                Edit
                              </button>
                              {isConfirmingDelete ? (
                                <>
                                  <button
                                    type="button"
                                    disabled={isDeleting}
                                    onClick={async () => {
                                      setDeletingUserId(u.user_id);
                                      try {
                                        await api(`/users/${u.user_id}`, { method: "DELETE" });
                                        setToast({ msg: `Deleted ${u.email}`, type: "success" });
                                        setConfirmDeleteUserId(null);
                                        loadAll();
                                      } catch (e2) {
                                        setToast({ msg: e2.message || "Failed to delete user.", type: "error" });
                                      } finally {
                                        setDeletingUserId(null);
                                      }
                                    }}
                                    className="btn-outline !min-h-[28px] !py-0.5 !px-2.5 !text-[11px] !bg-[var(--pink-err-bg)] !text-[var(--pink-err-ink)]"
                                  >
                                    {isDeleting ? "Deleting..." : "Confirm"}
                                  </button>
                                  <button
                                    type="button"
                                    disabled={isDeleting}
                                    onClick={() => setConfirmDeleteUserId(null)}
                                    className="btn-outline !min-h-[28px] !py-0.5 !px-2 !text-[11px]"
                                  >
                                    Cancel
                                  </button>
                                </>
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => setConfirmDeleteUserId(u.user_id)}
                                  className="btn-outline !min-h-[28px] !py-0.5 !px-2.5 !text-[11px] !text-[var(--pink-err-ink)]"
                                >
                                  Delete
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <div className="p-4 space-y-2.5 max-h-64 overflow-y-auto min-w-0">
                <div className="flex items-center gap-1.5 font-semibold text-[var(--muted)]">
                  <IconKey className="w-3.5 h-3.5" />
                  <span>Password Reset Queue</span>
                </div>
                {resetRequests.map((r) => {
                  const isResetting = resettingReqId === r.request_id;
                  const isResolving = resolvingResetId === r.request_id;
                  return (
                    <div key={r.request_id} className="editorial-soft p-3 space-y-2">
                      <div className="flex flex-wrap justify-between items-center gap-2">
                        <div className="min-w-0">
                          <div className="font-semibold text-[var(--ink)] truncate">{r.email}</div>
                          <div className="text-[11px] text-[var(--muted)]">
                            {r.reason || "No note"} • {r.status}
                          </div>
                        </div>
                        {r.status === "Pending" && !isResetting && (
                          <button
                            type="button"
                            onClick={() => {
                              setResettingReqId(r.request_id);
                              setResetPassword("student123");
                            }}
                            className="btn-ink !min-h-[30px] !py-0.5 !px-3"
                          >
                            Resolve
                          </button>
                        )}
                      </div>
                      {r.status === "Pending" && isResetting && (
                        <form
                          onSubmit={async (e) => {
                            e.preventDefault();
                            if (resetPassword.length < 6) {
                              return setToast({
                                msg: "Temporary password must be at least 6 characters.",
                                type: "error",
                              });
                            }
                            setResolvingResetId(r.request_id);
                            try {
                              await api(`/auth/password-requests/${r.request_id}/resolve`, {
                                method: "POST",
                                body: { new_password: resetPassword },
                              });
                              setToast({ msg: `Reset resolved for ${r.email}`, type: "success" });
                              setResettingReqId(null);
                              setResetPassword("student123");
                              loadAll();
                            } catch (err) {
                              setToast({ msg: err.message || "Failed to resolve password reset.", type: "error" });
                            } finally {
                              setResolvingResetId(null);
                            }
                          }}
                          className="flex flex-wrap items-center gap-2 pt-1"
                        >
                          <input
                            type="password"
                            required
                            minLength={6}
                            aria-label={`New temporary password for ${r.email}`}
                            value={resetPassword}
                            onChange={(e) => setResetPassword(e.target.value)}
                            placeholder="New temp password (min 6 chars)"
                            className="field-input !min-h-[32px] !py-1 text-xs flex-1 min-w-[140px]"
                          />
                          <button
                            type="submit"
                            disabled={isResolving}
                            className="btn-primary !min-h-[32px] !py-0.5 !px-3 !text-[11px]"
                          >
                            {isResolving ? "Saving..." : "Confirm"}
                          </button>
                          <button
                            type="button"
                            disabled={isResolving}
                            onClick={() => setResettingReqId(null)}
                            className="btn-outline !min-h-[32px] !py-0.5 !px-2.5 !text-[11px]"
                          >
                            Cancel
                          </button>
                        </form>
                      )}
                    </div>
                  );
                })}
                {resetRequests.length === 0 && (
                  <div className="text-[var(--muted)] py-4 text-center">No password help requests.</div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
