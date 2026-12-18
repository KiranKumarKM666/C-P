import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, downloadBlob, downloadErrorsCsv, getLocalISODate } from "../api";
import {
  IconAlertTriangle,
  IconCheck,
  IconCheckCircle,
  IconChevronRight,
  IconDownload,
  IconLock,
  IconPlus,
  IconUpload,
} from "../components/Icons";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";

const STATUSES = ["Present", "Absent", "Late", "On Duty", "Excused"];

export default function Attendance() {
  const navigate = useNavigate();
  const { courses, selectedCourseId, selectedOffering, selectedCourse, refreshCourses } = useCourse();
  const [date, setDate] = useState(() => getLocalISODate());
  const [period, setPeriod] = useState(2);
  const [isLab, setIsLab] = useState(false);

  const [students, setStudents] = useState([]);
  const [summaryRows, setSummaryRows] = useState([]);
  const [rollDraft, setRollDraft] = useState({});
  const [records, setRecords] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [explanations, setExplanations] = useState([]);

  // Unified File & Text Smart Import (CSV / Excel / .txt / Photo / Paste)
  const [file, setFile] = useState(null);
  const [photoUrl, setPhotoUrl] = useState(null);
  const [rawText, setRawText] = useState("");
  const [showPaste, setShowPaste] = useState(false);
  const [session, setSession] = useState(null);
  const [preview, setPreview] = useState(null);
  const [sheetPreview, setSheetPreview] = useState(null);
  const [resolutions, setResolutions] = useState({});
  const [completeListConfirmed, setCompleteListConfirmed] = useState(false);

  // Live Edit
  const [editId, setEditId] = useState(null);
  const [editStatus, setEditStatus] = useState("Present");
  const [editReason, setEditReason] = useState("");
  const [toast, setToast] = useState({ msg: "", type: "success" });

  // Quick Present & Absent Entry (below Bulk & Smart Upload)
  const [quickPresentText, setQuickPresentText] = useState("");
  const [quickAbsentText, setQuickAbsentText] = useState("");
  const [quickCheck, setQuickCheck] = useState(null);
  const [quickSaving, setQuickSaving] = useState(false);
  const [statusOverrides, setStatusOverrides] = useState({});
  const [scanResolutions, setScanResolutions] = useState({});
  const [scanResult, setScanResult] = useState(null);
  const [scanError, setScanError] = useState("");
  const [scanLoading, setScanLoading] = useState(false);
  const [scanFileName, setScanFileName] = useState("");
  const [markRemainingPresent, setMarkRemainingPresent] = useState(false);
  const [applyQuickAllSubjects, setApplyQuickAllSubjects] = useState(false);
  const [syncAllSubjectsEnroll, setSyncAllSubjectsEnroll] = useState(true);
  const [syncingCohort, setSyncingCohort] = useState(false);
  const [allSubjPanelOpen, setAllSubjPanelOpen] = useState(false);
  const [allSubjScope, setAllSubjScope] = useState("all_students"); // all_students | roll_absent
  const [allSubjUseScheduled, setAllSubjUseScheduled] = useState(false);
  const [allSubjReason, setAllSubjReason] = useState("");
  const [savingAllSubjects, setSavingAllSubjects] = useState(false);

  const bulkFileInputRef = useRef(null);
  const quickFileInputRef = useRef(null);
  const skipNextDebounceRef = useRef(false);

  // Quick Enroll Modal right inside Attendance
  const [addOpen, setAddOpen] = useState(false);
  const [newUsn, setNewUsn] = useState("");
  const [newName, setNewName] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [savingRollCall, setSavingRollCall] = useState(false);
  const [lockingDate, setLockingDate] = useState(false);
  const [previewingSession, setPreviewingSession] = useState(false);
  const [previewingSheet, setPreviewingSheet] = useState(false);
  const [committingSession, setCommittingSession] = useState(false);
  const [committingSheet, setCommittingSheet] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [reviewingExpId, setReviewingExpId] = useState(null);
  const [loadingDemo, setLoadingDemo] = useState(false);
  const [enrolling, setEnrolling] = useState(false);
  const loadSeqRef = useRef(0);

  useEffect(() => {
    if (file && file.type?.startsWith("image/")) {
      const url = URL.createObjectURL(file);
      setPhotoUrl(url);
      return () => URL.revokeObjectURL(url);
    }
    setPhotoUrl(null);
  }, [file]);

  const loadAll = async () => {
    if (!selectedCourseId) {
      loadSeqRef.current += 1;
      setStudents([]);
      setSummaryRows([]);
      setRecords([]);
      setAuditLogs([]);
      setExplanations([]);
      setRollDraft({});
      return;
    }
    const reqId = ++loadSeqRef.current;
    const [stus, sumRows, recs, logs, exps] = await Promise.all([
      api(`/courses/${selectedCourseId}/students`).catch(() => []),
      api(`/courses/${selectedCourseId}/summary`).catch(() => []),
      api(`/attendance/records?course_id=${selectedCourseId}&date=${date}&period=${Number(period)}`).catch(() => []),
      api(`/attendance/audit-logs?course_id=${selectedCourseId}`).catch(() => []),
      api(`/absence-explanations?course_id=${selectedCourseId}`).catch(() => []),
    ]);
    if (reqId !== loadSeqRef.current) return;
    setStudents(stus || []);
    setSummaryRows(sumRows || []);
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
  }, [selectedCourseId, date, period]);

  useEffect(() => {
    setFile(null);
    setRawText("");
    setQuickPresentText("");
    setQuickAbsentText("");
    setStatusOverrides({});
    setScanResolutions({});
    setScanResult(null);
    setScanFileName("");
    if (bulkFileInputRef.current) bulkFileInputRef.current.value = "";
    if (quickFileInputRef.current) quickFileInputRef.current.value = "";
  }, [selectedCourseId]);

  useEffect(() => {
    setSession(null);
    setPreview(null);
    setSheetPreview(null);
    setResolutions({});
    setCompleteListConfirmed(false);
    setScanError("");
    setQuickCheck(null);
    setEditId(null);
    setEditReason("");
  }, [selectedCourseId, date, period, isLab]);

  useEffect(() => {
    if (skipNextDebounceRef.current) {
      skipNextDebounceRef.current = false;
      return;
    }
    if (!selectedCourseId) return;
    if (!quickPresentText.trim() && !quickAbsentText.trim()) {
      setQuickCheck(null);
      return;
    }
    const timer = setTimeout(() => {
      runQuickCheck();
    }, 350);
    return () => clearTimeout(timer);
  }, [quickPresentText, quickAbsentText, selectedCourseId, markRemainingPresent]);

  const handleSaveRollCall = async () => {
    if (!selectedCourseId) {
      setToast({ msg: "Select an active course first.", type: "error" });
      return;
    }
    setSavingRollCall(true);
    try {
      const payload = students.map((s) => ({
        student_id: s.student_id,
        status: rollDraft[s.student_id]?.status || "Present",
        reason: rollDraft[s.student_id]?.reason || "",
      }));
      const res = await api("/attendance", {
        method: "POST",
        body: { course_id: selectedCourseId, date, period: Number(period), records: payload },
      });
      setToast({ msg: `Saved ${res.saved} attendance record(s) for ${res.date}.`, type: "success" });
      loadAll();
    } catch (e) {
      setToast({ msg: e.message, type: "error" });
    } finally {
      setSavingRollCall(false);
    }
  };

  const handleLockDate = async () => {
    if (!selectedCourseId) {
      setToast({ msg: "Select an active course first.", type: "error" });
      return;
    }
    setLockingDate(true);
    try {
      const res = await api(`/courses/${selectedCourseId}/attendance/lock?date=${date}`, { method: "POST" });
      setToast({ msg: `Locked ${res.locked} records for ${res.date}.`, type: "success" });
      loadAll();
    } catch (e) {
      setToast({ msg: e.message, type: "error" });
    } finally {
      setLockingDate(false);
    }
  };

  const ensureSession = async () => {
    if (!selectedOffering) throw new Error("Select an active course offering first.");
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
    return s;
  };

  const buildCheckState = (res, currentResolutions = {}) => {
    const ambiguous = res?.ambiguous || [];
    const ambTokens = new Set(ambiguous.map((a) => a.token));
    const pruned = {};
    for (const [tok, sid] of Object.entries(currentResolutions || {})) {
      if (ambTokens.has(tok) && sid) pruned[tok] = sid;
    }
    return {
      present_list: res?.present_list || [],
      absent_list: res?.absent_list || [],
      unmatched: res?.unmatched || [],
      duplicates: res?.duplicates || [],
      conflicts: res?.conflicts || [],
      ambiguous,
      summary: res?.summary || {},
      error: "",
      prunedResolutions: pruned,
    };
  };

  const applyMatchesToRollDraft = (res, overrides = {}, fillUnlistedPresent = markRemainingPresent) => {
    const pList = res?.present_list || [];
    const aList = res?.absent_list || [];
    if (pList.length === 0 && aList.length === 0) return;
    const matchedIds = new Set();
    setRollDraft((prev) => {
      const next = { ...prev };
      pList.forEach((item) => {
        if (!item?.student_id) return;
        matchedIds.add(item.student_id);
        const effStatus = overrides[item.usn] || item.status || "Present";
        next[item.student_id] = {
          status: effStatus,
          reason: item.reason ?? prev[item.student_id]?.reason ?? "",
        };
      });
      aList.forEach((item) => {
        if (!item?.student_id) return;
        matchedIds.add(item.student_id);
        next[item.student_id] = {
          status: item.status || "Absent",
          reason: item.reason ?? prev[item.student_id]?.reason ?? "",
        };
      });
      if (fillUnlistedPresent) {
        students.forEach((s) => {
          if (!matchedIds.has(s.student_id)) {
            next[s.student_id] = { status: "Present", reason: prev[s.student_id]?.reason || "" };
          }
        });
      }
      return next;
    });
  };

  const applyScanResponse = (res) => {
    skipNextDebounceRef.current = true;
    setQuickPresentText((res?.present_tokens || []).join(", "));
    setQuickAbsentText((res?.absent_tokens || []).join(", "));
    const overrides = {};
    (res?.present_list || []).forEach((item) => {
      if (item.usn && item.status && item.status !== "Present") {
        overrides[item.usn] = item.status;
      }
    });
    setStatusOverrides(overrides);
    setScanResolutions({});
    setScanResult(res);
    setScanError("");
    setQuickCheck(buildCheckState(res, {}));
    applyMatchesToRollDraft(res, overrides, markRemainingPresent);
  };

  const runAttendanceScan = async ({ scanFile = null, scanRawText = "" }) => {
    if (!selectedCourseId) {
      const msg = "Select an active course first.";
      setScanError(msg);
      setToast({ msg, type: "error" });
      return null;
    }
    setScanLoading(true);
    setScanError("");
    try {
      const fd = new FormData();
      fd.append("course_id", String(selectedCourseId));
      if (scanFile) {
        fd.append("file", scanFile);
      } else if (scanRawText && scanRawText.trim()) {
        fd.append("raw_text", scanRawText);
      }
      const res = await api("/attendance/scan", { method: "POST", body: fd });
      applyScanResponse(res);

      const errTotal =
        (res?.unmatched?.length || 0) +
        (res?.duplicates?.length || 0) +
        (res?.conflicts?.length || 0) +
        (res?.ambiguous?.length || 0);
      if (errTotal > 0) {
        setToast({
          msg: `Scanned with ${res.unmatched?.length || 0} unmatched, ${res.duplicates?.length || 0} duplicate, ${res.conflicts?.length || 0} conflict, ${res.ambiguous?.length || 0} ambiguous item(s).`,
          type: "error",
        });
      } else {
        setToast({
          msg: `Scanned ${res?.present_list?.length || 0} Present and ${res?.absent_list?.length || 0} Absent.`,
          type: "success",
        });
      }
      return res;
    } catch (err) {
      const msg = err?.message || "Failed to scan attendance file.";
      setScanError(msg);
      setToast({ msg, type: "error" });
      return null;
    } finally {
      setScanLoading(false);
    }
  };

  const handlePreviewSessionUpload = async (e) => {
    e?.preventDefault?.();
    if (!selectedCourseId) {
      return setToast({ msg: "Select an active course first.", type: "error" });
    }
    if (!file && !rawText.trim()) {
      return setToast({ msg: "Drop a CSV, Excel, .txt, or Photo file — or paste roll numbers.", type: "error" });
    }
    if (previewingSession || scanLoading) return;
    const isImageFile = Boolean(
      file && (file.type?.startsWith("image/") || /\.(png|jpe?g|webp)$/i.test(file.name))
    );
    setPreviewingSession(true);
    try {
      if (isImageFile) {
        const s = await ensureSession();
        const fd = new FormData();
        fd.append("file", file);
        if (rawText.trim()) fd.append("raw_text", rawText);
        const res = await api(`/sessions/${s.session_id}/attendance-imports/preview`, { method: "POST", body: fd });
        setPreview(res);
        setSheetPreview(null);
        if (res.extracted_text && !rawText.trim()) setRawText(res.extracted_text);
        setResolutions({});
        setCompleteListConfirmed(false);
        if (!res.requires_transcription && Array.isArray(res.rows) && res.rows.length > 0) {
          const pTokens = [];
          const aTokens = [];
          const overrides = {};
          res.rows.forEach((r) => {
            if (r.proposed_status === "Absent") {
              aTokens.push(r.usn);
            } else {
              pTokens.push(r.usn);
              if (r.proposed_status && r.proposed_status !== "Present") {
                overrides[r.usn] = r.proposed_status;
              }
            }
          });
          setQuickPresentText(pTokens.join(", "));
          setQuickAbsentText(aTokens.join(", "));
          setStatusOverrides(overrides);
        }
        return;
      }

      setPreview(null);
      setSheetPreview(null);
      setResolutions({});
      setCompleteListConfirmed(false);
      if (file) setScanFileName(file.name);
      await runAttendanceScan({ scanFile: file, scanRawText: rawText });
    } catch (err) {
      setToast({ msg: err.message, type: "error" });
    } finally {
      setPreviewingSession(false);
    }
  };

  const handlePreviewMultiDateSheet = async () => {
    if (!selectedCourseId) {
      return setToast({ msg: "Select an active course first.", type: "error" });
    }
    if (!file) return setToast({ msg: "Select a CSV or Excel sheet with a date column first.", type: "error" });
    if (previewingSheet) return;
    setPreviewingSheet(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await api(
        `/attendance/preview?course_id=${selectedCourseId}&default_period=${Number(period)}`,
        { method: "POST", body: fd }
      );
      setSheetPreview(res);
      setPreview(null);
    } catch (err) {
      setToast({ msg: err.message, type: "error" });
    } finally {
      setPreviewingSheet(false);
    }
  };

  const handleCommitSession = async () => {
    if (!preview || committingSession) return;
    setCommittingSession(true);
    try {
      const res = await api(`/attendance-imports/${preview.preview_id}/commit`, {
        method: "POST",
        body: {
          complete_list_confirmed: completeListConfirmed,
          resolutions,
          idempotency_key: `ui-${preview.preview_id}-${Date.now()}`,
        },
      });
      setToast({
        msg: `Committed ${res.committed_count} row(s): ${res.present_total} Present, ${res.absent_total} Absent, ${res.unmarked_count} Unmarked.`,
        type: "success",
      });
      setPreview(null);
      setFile(null);
      setRawText("");
      if (bulkFileInputRef.current) bulkFileInputRef.current.value = "";
      loadAll();
    } catch (err) {
      setToast({ msg: err.message, type: "error" });
    } finally {
      setCommittingSession(false);
    }
  };

  const submitEdit = async (attendanceId) => {
    if (editReason.trim().length < 2) {
      setToast({ msg: "Enter an audit reason (at least 2 characters).", type: "error" });
      return;
    }
    if (savingEdit) return;
    setSavingEdit(true);
    try {
      await api(`/attendance/${attendanceId}`, {
        method: "PUT",
        body: { status: editStatus, reason: editReason.trim() },
      });
      setEditId(null);
      setEditReason("");
      setToast({ msg: "Attendance updated with audit reason.", type: "success" });
      loadAll();
    } catch (err) {
      setToast({ msg: err.message, type: "error" });
    } finally {
      setSavingEdit(false);
    }
  };

  const reviewExp = async (id, status) => {
    if (reviewingExpId !== null) return;
    setReviewingExpId(id);
    try {
      await api(`/absence-explanations/${id}/review`, { method: "POST", body: { status, note: status } });
      setToast({ msg: `Marked proof #${id} as ${status}.`, type: "success" });
      loadAll();
    } catch (err) {
      setToast({ msg: err.message, type: "error" });
    } finally {
      setReviewingExpId(null);
    }
  };

  const handleLoadDemoStudents = async () => {
    if (!selectedCourseId) {
      return setToast({ msg: "Select an active course first.", type: "error" });
    }
    if (loadingDemo) return;
    setLoadingDemo(true);
    try {
      const res = await api(`/courses/${selectedCourseId}/students/demo`, { method: "POST" });
      setToast({
        msg: res.added
          ? `Added ${res.added} demo students (temporary portal credentials provisioned).`
          : "Demo students are already enrolled in this course.",
        type: "success",
      });
      await refreshCourses();
      loadAll();
    } catch (err) {
      setToast({ msg: err.message, type: "error" });
    } finally {
      setLoadingDemo(false);
    }
  };

  const handleSyncCohortFromDsa = async () => {
    if (syncingCohort) return;
    setSyncingCohort(true);
    try {
      const res = await api("/courses/sync-from-anchor", { method: "POST" });
      setToast({
        msg:
          res.added > 0
            ? `Synced ${res.added} student record(s) from 1BAI305 (DSA) across ${res.courses_updated} subject(s).`
            : `All accessible subjects already include all ${res.anchor_count} student(s) from 1BAI305 (DSA).`,
        type: "success",
      });
      await refreshCourses();
      loadAll();
    } catch (err) {
      setToast({ msg: err.message || "Failed to sync DSA cohort.", type: "error" });
    } finally {
      setSyncingCohort(false);
    }
  };

  const handleMarkAllSubjectsAbsent = async (e) => {
    e?.preventDefault?.();
    if (savingAllSubjects) return;
    const rollAbsentUsns = students
      .filter((s) => (rollDraft[s.student_id]?.status || "Present") === "Absent")
      .map((s) => s.usn);
    if (allSubjScope === "roll_absent" && rollAbsentUsns.length === 0) {
      return setToast({
        msg: "Mark at least one student Absent in the roll call table first, or choose 'All Enrolled Students'.",
        type: "error",
      });
    }
    setSavingAllSubjects(true);
    try {
      const res = await api("/attendance/all-subjects", {
        method: "POST",
        body: {
          date,
          period: Number(period),
          mark_all_students_absent: allSubjScope === "all_students",
          absent_usns: allSubjScope === "roll_absent" ? rollAbsentUsns : [],
          use_scheduled_periods: allSubjUseScheduled,
          reason: allSubjReason.trim() || undefined,
        },
      });
      setToast({
        msg: `Marked ${res.absent_saved} Absent record(s) across ${res.courses_updated} subject(s): ${res.course_codes.join(", ")}.`,
        type: "success",
      });
      setAllSubjPanelOpen(false);
      setAllSubjReason("");
      loadAll();
    } catch (err) {
      setToast({ msg: err.message || "Failed to mark all subjects absent.", type: "error" });
    } finally {
      setSavingAllSubjects(false);
    }
  };

  const handleQuickEnroll = async (e) => {
    e.preventDefault();
    if (!selectedCourseId) {
      return setToast({ msg: "Select an active course first.", type: "error" });
    }
    if (enrolling) return;
    setEnrolling(true);
    try {
      const res = await api(`/courses/${selectedCourseId}/students`, {
        method: "POST",
        body: {
          usn: newUsn,
          name: newName,
          email: newEmail || undefined,
          sync_all_subjects: syncAllSubjectsEnroll,
        },
      });
      setToast({
        msg: `Enrolled ${res.usn} across ${res.synced_courses || 1} subject(s). Portal login: ${res.login_email}.`,
        type: "success",
      });
      setNewUsn("");
      setNewName("");
      setNewEmail("");
      setAddOpen(false);
      await refreshCourses();
      loadAll();
    } catch (err) {
      setToast({ msg: err.message, type: "error" });
    } finally {
      setEnrolling(false);
    }
  };

  const splitQuickTokens = (raw) =>
    String(raw || "")
      .split(/[\s,;]+/)
      .map((t) => t.trim().toUpperCase())
      .filter(Boolean);

  const runQuickCheck = async () => {
    setScanError("");
    if (!quickPresentText.trim() && !quickAbsentText.trim()) {
      const emptyResult = {
        present_list: [],
        absent_list: [],
        unmatched: [],
        duplicates: [],
        conflicts: [],
        ambiguous: [],
        summary: {},
        error: "Enter at least one USN or last 3 roll digits in Present or Absent.",
      };
      setQuickCheck(emptyResult);
      return emptyResult;
    }
    if (!selectedCourseId) {
      const noCourse = {
        present_list: [],
        absent_list: [],
        unmatched: [],
        duplicates: [],
        conflicts: [],
        ambiguous: [],
        summary: {},
        error: "Select an active course first.",
      };
      setQuickCheck(noCourse);
      return noCourse;
    }

    const presentTokens = splitQuickTokens(quickPresentText);
    const absentTokens = splitQuickTokens(quickAbsentText);
    try {
      const res = await api("/attendance/verify", {
        method: "POST",
        body: {
          course_id: selectedCourseId,
          present_tokens: presentTokens,
          absent_tokens: absentTokens,
          status_overrides: statusOverrides,
        },
      });
      const checkState = buildCheckState(res, scanResolutions);
      setScanResolutions(checkState.prunedResolutions);
      setScanResult(res);
      setQuickCheck(checkState);
      applyMatchesToRollDraft(res, statusOverrides, markRemainingPresent);
      return checkState;
    } catch (err) {
      const msg = err?.message || "Failed to verify USNs.";
      const errState = {
        present_list: [],
        absent_list: [],
        unmatched: [],
        duplicates: [],
        conflicts: [],
        ambiguous: [],
        summary: {},
        error: msg,
      };
      setScanError(msg);
      setQuickCheck(errState);
      return errState;
    }
  };

  const handleQuickFileChange = async (e) => {
    const f = e.target.files?.[0] || null;
    e.target.value = "";
    if (!f) return;
    setScanFileName(f.name);
    await runAttendanceScan({ scanFile: f });
  };

  const handleQuickUpload = async (e) => {
    e?.preventDefault?.();
    const check = await runQuickCheck();
    if (!check || check.error) {
      return setToast({ msg: check?.error || "Verification failed.", type: "error" });
    }

    const unresolvedAmbiguous = (check.ambiguous || []).filter((a) => !scanResolutions[a.token]);
    if (
      (check.unmatched?.length || 0) > 0 ||
      (check.duplicates?.length || 0) > 0 ||
      (check.conflicts?.length || 0) > 0 ||
      unresolvedAmbiguous.length > 0
    ) {
      const errMsg = "Fix the flagged USN errors, duplicates, or conflicts before uploading attendance.";
      setScanError(errMsg);
      return setToast({
        msg: errMsg,
        type: "error",
      });
    }
    if (!selectedCourseId) {
      return setToast({ msg: "Select an active course first.", type: "error" });
    }

    const presentTokens = splitQuickTokens(quickPresentText);
    const absentTokens = splitQuickTokens(quickAbsentText);
    const validResolutions = {};
    for (const a of check.ambiguous || []) {
      if (scanResolutions[a.token]) {
        validResolutions[a.token] = Number(scanResolutions[a.token]);
      }
    }

    setQuickSaving(true);
    setScanError("");
    try {
      if (applyQuickAllSubjects) {
        const res = await api("/attendance/all-subjects", {
          method: "POST",
          body: {
            date,
            period: Number(period),
            present_usns: presentTokens,
            absent_usns: absentTokens,
            mark_remaining_present: markRemainingPresent,
            resolutions: validResolutions,
            status_overrides: statusOverrides,
          },
        });
        setToast({
          msg: `Synced ${res.present_saved} Present & ${res.absent_saved} Absent across ${res.courses_updated} subject(s) (${res.date}).`,
          type: "success",
        });
      } else {
        const res = await api("/attendance/sync", {
          method: "POST",
          body: {
            course_id: selectedCourseId,
            date,
            period: Number(period),
            present_usns: presentTokens,
            absent_usns: absentTokens,
            mark_remaining_present: markRemainingPresent,
            resolutions: validResolutions,
            status_overrides: statusOverrides,
          },
        });
        setToast({
          msg: `Uploaded ${res.present_saved} Present and ${res.absent_saved} Absent (${res.total_synced} synced for ${res.date} P${res.period}).`,
          type: "success",
        });
      }
      setQuickPresentText("");
      setQuickAbsentText("");
      setQuickCheck(null);
      setStatusOverrides({});
      setScanResolutions({});
      setScanResult(null);
      setScanError("");
      setScanFileName("");
      setFile(null);
      setRawText("");
      if (bulkFileInputRef.current) bulkFileInputRef.current.value = "";
      loadAll();
    } catch (err) {
      const msg = err?.message || "Failed to upload attendance.";
      setScanError(msg);
      setToast({ msg, type: "error" });
    } finally {
      setQuickSaving(false);
    }
  };

  const presentCount = students.filter((s) =>
    ["Present", "Late", "On Duty"].includes(rollDraft[s.student_id]?.status || "Present")
  ).length;
  const sessionPct = students.length ? Math.round((presentCount / students.length) * 100) : 0;
  const unresolvedCount = (preview?.ambiguous || []).filter((a) => !resolutions[a.source_token]).length;
  const blocked =
    !preview ||
    preview.detected_mode === "conflict" ||
    (preview.conflicts?.length || 0) > 0 ||
    (preview.duplicates?.length || 0) > 0 ||
    unresolvedCount > 0 ||
    ((preview.rows?.length || 0) === 0 && (preview.ambiguous?.length || 0) === 0);

  return (
    <div className="space-y-6 animate-reveal min-w-0">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      {/* Header + Session Attendance Pill & Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl sm:text-[28px] font-semibold tracking-tight text-[var(--ink)] leading-tight">
            Attendance Recording
          </h1>
          <p className="text-xs sm:text-[13px] text-[var(--muted)] mt-1">
            {selectedCourse ? `${selectedCourse.course_code} — ${selectedCourse.course_name}` : "Course"} • Manual entry or CSV, Excel, .txt &amp; Photo upload
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="px-3.5 py-1.5 rounded-full bg-[var(--bg-surface)] border border-[var(--border)] shadow-sm text-xs font-medium text-[var(--ink-body)]">
            Session Attendance:{" "}
            <span className="font-mono font-semibold tabular-nums text-[var(--ink)]">
              {presentCount} / {students.length} ({sessionPct}%)
            </span>
          </div>
          <select
            aria-label="Session period"
            value={period}
            onChange={(e) => {
              setPeriod(Number(e.target.value));
              setSession(null);
            }}
            className="field-select !w-auto !min-h-[36px] !py-1 text-xs tabular-nums"
          >
            {[1, 2, 3, 4, 5, 6, 7, 8].map((p) => (
              <option key={p} value={p}>
                Period {p}
              </option>
            ))}
          </select>
          <label className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--ink-body)] px-2.5 py-1.5 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] cursor-pointer">
            <input
              type="checkbox"
              checked={isLab}
              onChange={(e) => {
                setIsLab(e.target.checked);
                setSession(null);
              }}
              className="accent-[var(--accent)]"
            />
            <span>Lab</span>
          </label>
          <span
            className={`pill font-mono !text-[11px] tabular-nums ${
              records.some((r) => r.is_locked)
                ? "pill-neutral"
                : records.length > 0
                ? "pill-green"
                : "pill-amber"
            }`}
          >
            {records.some((r) => r.is_locked)
              ? `P${period}: Locked`
              : records.length > 0
              ? `P${period}: ${records.length} Committed`
              : `P${period}: Unmarked`}
          </span>
          <button
            type="button"
            disabled={lockingDate}
            onClick={handleLockDate}
            className="btn-outline !min-h-[36px] !py-1 !px-3.5 !text-xs"
          >
            <IconLock className="w-3.5 h-3.5" />
            <span>{lockingDate ? "Locking..." : "Lock Date"}</span>
          </button>
        </div>
      </div>

      {/* Primary 2-Column Workspace */}
      <div className="grid lg:grid-cols-12 gap-5 items-start">
        {/* LEFT COLUMN: Direct Manual Attendance Table + Course Attendance Summary */}
        <div className="lg:col-span-7 space-y-5 min-w-0">
          <div className="editorial-card overflow-hidden min-w-0">
            <div className="p-4 border-b border-[var(--border)] flex flex-wrap items-end justify-between gap-3">
              <div>
                <label
                  htmlFor="attendance-date-input"
                  className="block text-[10.5px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1"
                >
                  Attendance Date
                </label>
                <input
                  id="attendance-date-input"
                  type="date"
                  max={getLocalISODate()}
                  value={date}
                  onChange={(e) => {
                    setDate(e.target.value);
                    setSession(null);
                  }}
                  className="field-input !w-auto !min-h-[36px] !py-1 text-xs font-mono tabular-nums"
                />
              </div>

              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => setAddOpen((v) => !v)}
                  className="btn-outline !min-h-[36px] !py-1 !px-3 !text-xs"
                >
                  <IconPlus className="w-3.5 h-3.5" />
                  <span>Add Student</span>
                </button>
                <button
                  type="button"
                  disabled={loadingDemo}
                  onClick={handleLoadDemoStudents}
                  className="btn-outline !min-h-[36px] !py-1 !px-3 !text-xs"
                >
                  <IconPlus className="w-3.5 h-3.5" />
                  <span>{loadingDemo ? "Loading..." : "Demo List (15)"}</span>
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setRollDraft((prev) => {
                      const next = {};
                      students.forEach(
                        (s) => (next[s.student_id] = { status: "Present", reason: prev[s.student_id]?.reason || "" })
                      );
                      return next;
                    })
                  }
                  className="btn-outline !min-h-[36px] !py-1 !px-3 !text-xs"
                >
                  Mark All Present
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setRollDraft((prev) => {
                      const next = {};
                      students.forEach(
                        (s) => (next[s.student_id] = { status: "Absent", reason: prev[s.student_id]?.reason || "" })
                      );
                      return next;
                    })
                  }
                  className="btn-outline !min-h-[36px] !py-1 !px-3 !text-xs"
                >
                  Mark All Absent
                </button>
                <button
                  type="button"
                  data-testid="mark-all-subjects-absent-toggle"
                  onClick={() => setAllSubjPanelOpen((v) => !v)}
                  className="btn-outline !min-h-[36px] !py-1 !px-3 !text-xs text-[var(--pink-err-ink)] border-[var(--pink-err-ink)]/30 hover:bg-[var(--pink-err-bg)]"
                >
                  All Subjects Absent
                </button>
                <button
                  type="button"
                  disabled={savingRollCall}
                  onClick={handleSaveRollCall}
                  className="btn-primary !min-h-[36px] !py-1 !px-4 !text-xs"
                >
                  <IconCheck className="w-3.5 h-3.5" />
                  <span>{savingRollCall ? "Saving..." : "Save Attendance"}</span>
                </button>
              </div>
            </div>

            {allSubjPanelOpen && (
              <form
                onSubmit={handleMarkAllSubjectsAbsent}
                data-testid="all-subjects-absent-panel"
                className="p-4 border-b border-[var(--border)] bg-[var(--pink-err-bg)]/50 space-y-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="font-semibold text-[var(--ink)]">
                      Mark Absent Across All Accessible Subjects ({courses.length || 1} course(s)) on {date}
                    </div>
                    <div className="text-[11px] text-[var(--muted)]">
                      Updates attendance across all subjects you instruct or administer without switching courses.
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setAllSubjPanelOpen(false)}
                    className="btn-outline !min-h-[30px] !py-1 !px-2.5 !text-xs"
                  >
                    Close
                  </button>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <select
                    aria-label="All subjects absent scope"
                    value={allSubjScope}
                    onChange={(e) => setAllSubjScope(e.target.value)}
                    className="field-select !min-h-[36px] !py-1 !text-xs"
                  >
                    <option value="all_students">All Enrolled Students Absent</option>
                    <option value="roll_absent">Only Roll-Call Absent Students</option>
                  </select>
                  <input
                    value={allSubjReason}
                    onChange={(e) => setAllSubjReason(e.target.value)}
                    placeholder="Reason (optional, e.g. Full-day absent)"
                    className="field-input !min-h-[36px] !py-1 !text-xs sm:col-span-2"
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="inline-flex items-center gap-2 text-[11px] text-[var(--ink-body)] cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={allSubjUseScheduled}
                      onChange={(e) => setAllSubjUseScheduled(e.target.checked)}
                      className="rounded accent-[var(--accent)]"
                    />
                    <span>Apply to each subject&apos;s scheduled timetable period(s) on {date}</span>
                  </label>
                  <button
                    type="submit"
                    data-testid="confirm-all-subjects-absent"
                    disabled={savingAllSubjects}
                    className="btn-primary !min-h-[34px] !py-1 !px-4 !text-xs"
                  >
                    {savingAllSubjects ? "Updating All Subjects..." : "Confirm Mark All Subjects Absent"}
                  </button>
                </div>
              </form>
            )}

            {addOpen && (
              <form
                onSubmit={handleQuickEnroll}
                className="p-4 border-b border-[var(--border)] bg-[var(--accent-soft)] space-y-2.5 text-xs"
              >
                <div className="flex flex-wrap justify-between items-center gap-2">
                  <span className="font-semibold text-[var(--ink)]">
                    Quick Enroll Student into {selectedCourse?.course_code || "Course"} (also creates Student Portal login)
                  </span>
                  <button
                    type="button"
                    onClick={() => navigate("/students")}
                    className="inline-flex items-center gap-1 text-[var(--accent)] font-semibold hover:underline"
                  >
                    <span>Open Full Roster</span>
                    <IconChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2">
                  <input
                    required
                    value={newUsn}
                    onChange={(e) => setNewUsn(e.target.value)}
                    placeholder="USN (e.g. 3BR25AI066)"
                    className="field-input font-mono !min-h-[36px] !py-1"
                  />
                  <input
                    required
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    placeholder="Student full name"
                    className="field-input !min-h-[36px] !py-1"
                  />
                  <input
                    type="email"
                    value={newEmail}
                    onChange={(e) => setNewEmail(e.target.value)}
                    placeholder="Email (optional)"
                    className="field-input !min-h-[36px] !py-1"
                  />
                  <div className="flex gap-1.5">
                    <button type="submit" disabled={enrolling} className="btn-primary flex-1 !min-h-[36px] !py-1 !text-xs">
                      {enrolling ? "Enrolling..." : "Enroll"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setAddOpen(false)}
                      className="btn-outline !min-h-[36px] !py-1 !px-2.5 !text-xs"
                    >
                      Close
                    </button>
                  </div>
                </div>
                <label className="inline-flex items-center gap-2 text-[11px] text-[var(--ink-body)] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={syncAllSubjectsEnroll}
                    onChange={(e) => setSyncAllSubjectsEnroll(e.target.checked)}
                    className="rounded accent-[var(--accent)]"
                  />
                  <span>Pre-enroll in all BITM subjects</span>
                </label>
              </form>
            )}

            <div className="overflow-x-auto max-h-[520px] overflow-y-auto">
              <table className="data-table text-xs">
                <thead>
                  <tr>
                    <th>USN</th>
                    <th>Student Name</th>
                    <th>Status</th>
                    <th>Absence Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {students.map((s) => {
                    const st = rollDraft[s.student_id]?.status || "Present";
                    const pillTone =
                      st === "Absent"
                        ? "!bg-[var(--pink-err-bg)] !text-[var(--pink-err-ink)] !border-[var(--pink-err-ink)]/30"
                        : st === "Present"
                        ? "!bg-[var(--mint-bg)] !text-[var(--mint-ink)] !border-[var(--mint-ink)]/30"
                        : "!bg-[var(--cream-warn-bg)] !text-[var(--cream-warn-ink)] !border-[var(--cream-warn-ink)]/30";
                    return (
                      <tr key={s.student_id}>
                        <td className="font-mono font-semibold whitespace-nowrap tabular-nums">{s.usn}</td>
                        <td className="font-medium whitespace-nowrap">{s.name}</td>
                        <td>
                          <select
                            aria-label={`Status for ${s.usn}`}
                            value={st}
                            onChange={(e) => {
                              const nextStatus = e.target.value;
                              setRollDraft((prev) => ({
                                ...prev,
                                [s.student_id]: { ...prev[s.student_id], status: nextStatus },
                              }));
                            }}
                            className={`field-select !w-32 !min-h-[32px] !py-0.5 !text-[11px] font-semibold !rounded-full ${pillTone}`}
                          >
                            {STATUSES.map((opt) => (
                              <option key={opt}>{opt}</option>
                            ))}
                          </select>
                        </td>
                        <td>
                          <input
                            aria-label={`Absence reason for ${s.usn}`}
                            value={rollDraft[s.student_id]?.reason || ""}
                            onChange={(e) => {
                              const nextReason = e.target.value;
                              setRollDraft((prev) => ({
                                ...prev,
                                [s.student_id]: { ...prev[s.student_id], reason: nextReason },
                              }));
                            }}
                            placeholder="—"
                            className="field-input !min-h-[32px] !py-0.5 !text-xs min-w-[110px]"
                          />
                        </td>
                      </tr>
                    );
                  })}
                  {students.length === 0 && (
                    <tr>
                      <td colSpan={4} className="text-center text-[var(--muted)] py-8">
                        <div className="space-y-3">
                          <div>No enrolled students in this course yet.</div>
                          <div className="flex flex-wrap justify-center gap-2">
                            <button
                              type="button"
                              disabled={syncingCohort}
                              onClick={handleSyncCohortFromDsa}
                              className="btn-primary !min-h-[34px] !py-1 !px-3.5 !text-xs"
                            >
                              <IconPlus className="w-3.5 h-3.5" />
                              <span>{syncingCohort ? "Syncing..." : "Sync DSA (1BAI305) Students"}</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setAddOpen(true)}
                              className="btn-outline !min-h-[34px] !py-1 !px-3.5 !text-xs"
                            >
                              <IconPlus className="w-3.5 h-3.5" />
                              <span>Add Student</span>
                            </button>
                            <button
                              type="button"
                              disabled={loadingDemo}
                              onClick={handleLoadDemoStudents}
                              className="btn-outline !min-h-[34px] !py-1 !px-3.5 !text-xs"
                            >
                              <IconPlus className="w-3.5 h-3.5" />
                              <span>{loadingDemo ? "Loading..." : "Load Demo List (15)"}</span>
                            </button>
                          </div>
                        </div>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* Course Attendance Summary Card */}
          <div className="editorial-card overflow-hidden">
            <div className="px-4 py-3 border-b border-[var(--border)] flex justify-between items-center gap-2">
              <span className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">
                Course Attendance Summary
              </span>
              <span className="text-[11px] font-medium text-[var(--muted)] tabular-nums">
                {summaryRows.length} students
              </span>
            </div>
            <div className="p-3 max-h-[260px] overflow-y-auto space-y-2">
              {summaryRows.map((s) => (
                <div
                  key={s.student_id}
                  className="editorial-soft px-3 py-2 flex items-center justify-between gap-2 text-xs"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-[var(--ink)] truncate">{s.name}</div>
                    <div className="font-mono text-[10.5px] text-[var(--muted)] tabular-nums">
                      {s.usn} • {s.attended}/{s.total_classes}
                      {s.consecutive_absences > 0 ? ` • ${s.consecutive_absences}d streak` : ""}
                    </div>
                  </div>
                  <span
                    className={`pill font-mono tabular-nums shrink-0 ${
                      s.attendance_status === "Critical"
                        ? "pill-red"
                        : s.attendance_status === "Safe"
                        ? "pill-green"
                        : "pill-amber"
                    }`}
                  >
                    {s.attendance_pct !== null ? `${s.attendance_pct}%` : "—"}
                  </span>
                </div>
              ))}
              {summaryRows.length === 0 && (
                <div className="text-xs text-center text-[var(--muted)] py-6">No summary stats yet.</div>
              )}
            </div>
          </div>
        </div>

        {/* RIGHT COLUMN: Multi-Format Upload + Quick Present & Absent */}
        <div className="lg:col-span-5 space-y-5 min-w-0">
          {/* Bulk & Smart Upload (CSV, Excel, .txt, Photo + Paste) */}
          <form onSubmit={handlePreviewSessionUpload} className="editorial-card p-4 space-y-3 text-xs">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <h2 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">
                  Bulk &amp; Smart Upload
                </h2>
                <p className="text-[11px] text-[var(--muted)] mt-0.5">
                  Upload CSV, Excel, .txt list, or Roll-Call Photo
                </p>
              </div>
              <button
                type="button"
                onClick={() =>
                  downloadBlob("/attendance/template", "attendance_template.csv").catch((err) =>
                    setToast({ msg: err.message || "Failed to download template.", type: "error" })
                  )
                }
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

            <label className="block border border-dashed border-[var(--border-strong)] rounded-xl p-4 text-center cursor-pointer hover:bg-[var(--bg-soft)] transition-colors">
              <input
                ref={bulkFileInputRef}
                type="file"
                accept=".csv,.xlsx,.txt,.png,.jpg,.jpeg,.webp"
                onChange={(e) => {
                  const f = e.target.files?.[0] || null;
                  setFile(f);
                  setScanError("");
                  if (f && f.name.toLowerCase().endsWith(".txt")) {
                    f.text().then((t) => setRawText(t)).catch(() => setRawText(""));
                  } else {
                    setRawText("");
                  }
                }}
                className="sr-only"
              />
              <div className="inline-flex items-center gap-1.5 font-semibold text-[var(--ink)]">
                <IconUpload className="w-3.5 h-3.5 text-[var(--accent)]" />
                <span>{file ? file.name : "Choose CSV, Excel, .txt, or Photo"}</span>
              </div>
              <div className="text-[11px] text-[var(--muted)] mt-1">
                Columns: usn, date, status, reason — or lines like &quot;ABSENT: 001, 004&quot;
              </div>
            </label>

            {photoUrl && (
              <div className="editorial-soft p-2.5 space-y-1.5">
                <div className="text-[11px] font-semibold text-[var(--ink)]">
                  Uploaded Photo Preview (Side-by-Side Verification)
                </div>
                <img
                  src={photoUrl}
                  alt="Attendance sheet"
                  className="w-full max-h-40 object-contain rounded-lg border border-[var(--border)] bg-[var(--bg-surface)]"
                />
              </div>
            )}

            <div className="flex items-center justify-between text-[11px]">
              <button
                type="button"
                onClick={() => setShowPaste((v) => !v)}
                className="text-[var(--accent)] font-semibold hover:underline"
              >
                {showPaste ? "Hide Notepad / OCR Text Box" : "+ Paste .txt / Verify Photo Transcription"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setFile(null);
                  if (bulkFileInputRef.current) bulkFileInputRef.current.value = "";
                  setRawText("ABSENT: 001, 004");
                  setShowPaste(true);
                }}
                className="text-[var(--muted)] hover:text-[var(--ink)] font-medium"
              >
                Sample TXT
              </button>
            </div>

            {(showPaste || photoUrl || rawText) && (
              <div className="claude-terminal p-3 space-y-1">
                <div className="text-[10.5px] text-[#98989D]">
                  Paste or confirm roll-call text (e.g. ABSENT: 021, 034 or 005 OD)
                </div>
                <textarea
                  rows={3}
                  value={rawText}
                  onChange={(e) => {
                    setRawText(e.target.value);
                    if (file && !file.type?.startsWith("image/") && !/\.(png|jpe?g|webp)$/i.test(file.name)) {
                      setFile(null);
                      if (bulkFileInputRef.current) bulkFileInputRef.current.value = "";
                    }
                  }}
                  className="w-full bg-transparent text-[var(--ink-code)] outline-none text-xs resize-none"
                  placeholder={"ABSENT: 021, 034\n005 P / 006 OD"}
                />
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <button
                type="submit"
                disabled={previewingSession || scanLoading}
                className="btn-primary !min-h-[38px] !py-1.5 !text-xs"
              >
                {previewingSession || scanLoading ? "Verifying..." : "Parse & Verify Session"}
              </button>
              <button
                type="button"
                disabled={previewingSheet}
                onClick={handlePreviewMultiDateSheet}
                className="btn-outline !min-h-[38px] !py-1.5 !text-xs"
              >
                {previewingSheet ? "Previewing..." : "Preview Multi-Date CSV"}
              </button>
            </div>

            {scanResult && !preview && !sheetPreview && (
              <div className="editorial-soft p-3 flex flex-wrap items-center justify-between gap-2 text-xs border border-[var(--border)]">
                <div className="min-w-0">
                  <div className="font-semibold text-[var(--ink)] tabular-nums">
                    Synced to table &amp; Quick Entry: {scanResult.present_list?.length || 0} Present,{" "}
                    {scanResult.absent_list?.length || 0} Absent
                  </div>
                  <div className="text-[11px] text-[var(--muted)]">
                    Click Commit below (or Save Attendance in the Roll-Call table) to persist for {date} P{period}.
                  </div>
                </div>
                {scanResult.summary?.can_commit && (
                  <button
                    type="button"
                    disabled={quickSaving}
                    onClick={handleQuickUpload}
                    className="btn-ink !min-h-[32px] !py-1 !px-3 !text-xs shrink-0"
                  >
                    {quickSaving ? "Saving..." : "Commit Verified Scan"}
                  </button>
                )}
              </div>
            )}
          </form>

          {/* Quick Present & Absent Entry Card */}
          <form
            onSubmit={handleQuickUpload}
            data-testid="quick-present-absent-card"
            className="editorial-card p-4 space-y-3 text-xs"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <h2 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">
                  Quick Present &amp; Absent Entry
                </h2>
                <p className="text-[11px] text-[var(--muted)] mt-0.5">
                  Upload <span className="font-mono">.txt/.csv/.xlsx</span> or enter roll digits / USNs separated by commas or spaces
                </p>
              </div>
              <label className="btn-outline !min-h-[32px] !py-1 !px-3 !text-[11px] cursor-pointer shrink-0">
                <IconUpload className="w-3.5 h-3.5" />
                <span>{scanLoading ? "Scanning..." : "Scan File (.txt/.csv/.xlsx)"}</span>
                <input
                  ref={quickFileInputRef}
                  data-testid="attendance-file-input"
                  type="file"
                  accept=".txt,.csv,.xlsx"
                  onChange={handleQuickFileChange}
                  className="sr-only"
                />
              </label>
            </div>

            {scanFileName && (
              <div className="text-[11px] text-[var(--muted)] flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg bg-[var(--bg-soft)] border border-[var(--border)]">
                <span className="truncate">
                  Scanned file: <span className="font-mono font-medium text-[var(--ink)]">{scanFileName}</span>
                </span>
                {scanResult?.source_type && (
                  <span className="pill pill-neutral font-mono !text-[10px] shrink-0">
                    {scanResult.source_type}
                  </span>
                )}
              </div>
            )}

            {scanError && (
              <div
                role="alert"
                data-testid="attendance-scan-error"
                className="p-2.5 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 font-medium flex items-center gap-2"
              >
                <IconAlertTriangle className="w-4 h-4 shrink-0" />
                <span>{scanError}</span>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="editorial-soft p-3 space-y-1.5">
                <label
                  htmlFor="quick-present-input"
                  className="block text-[10.5px] font-semibold uppercase tracking-wider text-[var(--mint-ink)]"
                >
                  Present USNs / Last 3 Digits
                </label>
                <textarea
                  id="quick-present-input"
                  data-testid="quick-present-input"
                  rows={3}
                  value={quickPresentText}
                  onChange={(e) => {
                    const nextVal = e.target.value;
                    setQuickPresentText(nextVal);
                    setQuickCheck(null);
                    setScanError("");
                    const tokSet = new Set(splitQuickTokens(nextVal));
                    setStatusOverrides((prev) => {
                      const next = {};
                      for (const [usn, st] of Object.entries(prev)) {
                        if (tokSet.has(usn.toUpperCase())) next[usn] = st;
                      }
                      return next;
                    });
                  }}
                  placeholder={"066, 067, 068\n3BR25AI070"}
                  className="field-input !min-h-[72px] font-mono !text-xs resize-y"
                />
              </div>

              <div className="editorial-soft p-3 space-y-1.5">
                <label
                  htmlFor="quick-absent-input"
                  className="block text-[10.5px] font-semibold uppercase tracking-wider text-[var(--pink-err-ink)]"
                >
                  Absent USNs / Last 3 Digits
                </label>
                <textarea
                  id="quick-absent-input"
                  data-testid="quick-absent-input"
                  rows={3}
                  value={quickAbsentText}
                  onChange={(e) => {
                    setQuickAbsentText(e.target.value);
                    setQuickCheck(null);
                    setScanError("");
                  }}
                  placeholder={"069, 071\n3BR25AI072"}
                  className="field-input !min-h-[72px] font-mono !text-xs resize-y"
                />
              </div>
            </div>

            {Object.keys(statusOverrides).length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-[var(--muted)]">
                <span>Special statuses preserved:</span>
                {Object.entries(statusOverrides).map(([usn, st]) => (
                  <span key={usn} className="pill pill-amber font-mono !text-[10px]">
                    {usn}: {st}
                  </span>
                ))}
              </div>
            )}

            <label className="flex items-center gap-2 text-[11px] text-[var(--ink-body)] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={markRemainingPresent}
                onChange={(e) => setMarkRemainingPresent(e.target.checked)}
                className="rounded accent-[var(--accent)]"
              />
              <span>Mark all remaining unlisted students Present when uploading</span>
            </label>

            {courses.length > 1 && (
              <label className="flex items-center gap-2 text-[11px] text-[var(--ink-body)] cursor-pointer select-none">
                <input
                  type="checkbox"
                  data-testid="quick-all-subjects-checkbox"
                  checked={applyQuickAllSubjects}
                  onChange={(e) => setApplyQuickAllSubjects(e.target.checked)}
                  className="rounded accent-[var(--accent)]"
                />
                <span>
                  Apply Present &amp; Absent across all {courses.length} accessible subjects on {date}
                </span>
              </label>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <button
                type="button"
                data-testid="quick-check-btn"
                onClick={runQuickCheck}
                disabled={scanLoading}
                className="btn-outline !min-h-[38px] !py-1.5 !text-xs"
              >
                <IconCheckCircle className="w-3.5 h-3.5" />
                <span>Check &amp; Verify USNs</span>
              </button>
              <button
                type="submit"
                data-testid="quick-upload-btn"
                disabled={quickSaving || scanLoading}
                className="btn-primary !min-h-[38px] !py-1.5 !text-xs"
              >
                <IconUpload className="w-3.5 h-3.5" />
                <span>{quickSaving ? "Uploading..." : "Upload Attendance"}</span>
              </button>
            </div>

            {quickCheck && (
              <div
                data-testid="quick-check-summary"
                className="editorial-soft p-3 space-y-2.5 border border-[var(--border)]"
              >
                {quickCheck.error && (
                  <div role="alert" className="text-[var(--pink-err-ink)] font-medium">
                    {quickCheck.error}
                  </div>
                )}

                {!quickCheck.error && (
                  <>
                    <div className="flex flex-wrap gap-1.5 tabular-nums">
                      <span className="pill pill-green font-mono">
                        Present: {quickCheck.present_list.length}
                      </span>
                      <span className="pill pill-red font-mono">
                        Absent: {quickCheck.absent_list.length}
                      </span>
                      {quickCheck.unmatched.length > 0 && (
                        <span className="pill pill-amber font-mono">
                          Unmatched: {quickCheck.unmatched.length}
                        </span>
                      )}
                      {quickCheck.duplicates.length > 0 && (
                        <span className="pill pill-amber font-mono">
                          Duplicates: {quickCheck.duplicates.length}
                        </span>
                      )}
                      {quickCheck.conflicts.length > 0 && (
                        <span className="pill pill-red font-mono">
                          Conflicts: {quickCheck.conflicts.length}
                        </span>
                      )}
                      {quickCheck.ambiguous.length > 0 && (
                        <span className="pill pill-amber font-mono">
                          Ambiguous: {quickCheck.ambiguous.length}
                        </span>
                      )}
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <div
                        data-testid="scan-present-list"
                        className="rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] p-2.5 space-y-1 max-h-40 overflow-y-auto"
                      >
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--mint-ink)]">
                          Matched Present ({quickCheck.present_list.length})
                        </div>
                        {quickCheck.present_list.length === 0 ? (
                          <div className="text-[11px] text-[var(--muted)]">None</div>
                        ) : (
                          quickCheck.present_list.map((item, idx) => (
                            <div
                              key={`${item.usn}-${idx}`}
                              className="flex items-center justify-between gap-1.5 text-[11px] py-0.5 border-b border-[var(--border)]/60 last:border-b-0"
                            >
                              <div className="min-w-0 truncate">
                                <span className="font-mono font-semibold text-[var(--ink)] tabular-nums">
                                  {item.usn}
                                </span>{" "}
                                <span className="text-[var(--muted)]">{item.name}</span>
                              </div>
                              <span className="pill pill-green !text-[10px] !py-0.5 shrink-0">
                                {statusOverrides[item.usn] || item.status || "Present"}
                              </span>
                            </div>
                          ))
                        )}
                      </div>

                      <div
                        data-testid="scan-absent-list"
                        className="rounded-lg border border-[var(--border)] bg-[var(--bg-surface)] p-2.5 space-y-1 max-h-40 overflow-y-auto"
                      >
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--pink-err-ink)]">
                          Matched Absent ({quickCheck.absent_list.length})
                        </div>
                        {quickCheck.absent_list.length === 0 ? (
                          <div className="text-[11px] text-[var(--muted)]">None</div>
                        ) : (
                          quickCheck.absent_list.map((item, idx) => (
                            <div
                              key={`${item.usn}-${idx}`}
                              className="flex items-center justify-between gap-1.5 text-[11px] py-0.5 border-b border-[var(--border)]/60 last:border-b-0"
                            >
                              <div className="min-w-0 truncate">
                                <span className="font-mono font-semibold text-[var(--ink)] tabular-nums">
                                  {item.usn}
                                </span>{" "}
                                <span className="text-[var(--muted)]">{item.name}</span>
                              </div>
                              <span className="pill pill-red !text-[10px] !py-0.5 shrink-0">
                                {item.status || "Absent"}
                              </span>
                            </div>
                          ))
                        )}
                      </div>
                    </div>

                    {quickCheck.unmatched.length > 0 && (
                      <div
                        role="alert"
                        className="p-2.5 rounded-lg bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 space-y-0.5"
                      >
                        <div className="font-semibold">
                          Unknown / Unmatched USNs ({quickCheck.unmatched.length}):
                        </div>
                        <div className="font-mono break-words tabular-nums">
                          {quickCheck.unmatched.map((u) => u.token).join(", ")}
                        </div>
                      </div>
                    )}

                    {quickCheck.duplicates.length > 0 && (
                      <div
                        role="alert"
                        className="p-2.5 rounded-lg bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 space-y-0.5"
                      >
                        <div className="font-semibold">
                          Duplicate USNs ({quickCheck.duplicates.length}):
                        </div>
                        {quickCheck.duplicates.map((d, i) => (
                          <div key={`${d.token}-${i}`} className="font-mono text-[11px] tabular-nums">
                            • {d.token}: {d.error}
                          </div>
                        ))}
                      </div>
                    )}

                    {quickCheck.conflicts.length > 0 && (
                      <div
                        role="alert"
                        className="p-2.5 rounded-lg bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 space-y-0.5"
                      >
                        <div className="font-semibold">
                          In both Present &amp; Absent ({quickCheck.conflicts.length}):
                        </div>
                        {quickCheck.conflicts.map((c, i) => (
                          <div key={`${c.token}-${i}`} className="font-mono text-[11px] tabular-nums">
                            • {c.token}: {c.error}
                          </div>
                        ))}
                      </div>
                    )}

                    {quickCheck.ambiguous.length > 0 && (
                      <div
                        role="alert"
                        className="p-2.5 rounded-lg bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)] border border-[var(--cream-warn-ink)]/25 space-y-1.5"
                      >
                        <div className="font-semibold">
                          Ambiguous roll digits ({quickCheck.ambiguous.length}) — choose exact student:
                        </div>
                        {quickCheck.ambiguous.map((a) => (
                          <div key={a.token} className="flex flex-wrap items-center justify-between gap-2">
                            <span className="font-mono text-[11px] tabular-nums">
                              {a.token} ({a.proposed_status})
                            </span>
                            <select
                              aria-label={`Resolve ambiguous token ${a.token}`}
                              data-testid={`resolve-ambiguous-${a.token}`}
                              value={scanResolutions[a.token] || ""}
                              onChange={(e) => {
                                const val = e.target.value ? Number(e.target.value) : "";
                                setScanResolutions((prev) => {
                                  const next = { ...prev };
                                  if (val) next[a.token] = val;
                                  else delete next[a.token];
                                  return next;
                                });
                              }}
                              className="field-select !w-full sm:!w-auto !min-h-[32px] !py-1 !text-xs"
                            >
                              <option value="">Choose exact student...</option>
                              {(a.candidates || []).map((c) => (
                                <option key={c.student_id} value={c.student_id}>
                                  {c.usn} — {c.name}
                                </option>
                              ))}
                            </select>
                          </div>
                        ))}
                      </div>
                    )}

                    {quickCheck.unmatched.length === 0 &&
                      quickCheck.duplicates.length === 0 &&
                      quickCheck.conflicts.length === 0 &&
                      quickCheck.ambiguous.every((a) => Boolean(scanResolutions[a.token])) &&
                      (quickCheck.present_list.length > 0 ||
                        quickCheck.absent_list.length > 0 ||
                        quickCheck.ambiguous.length > 0) && (
                        <div className="text-[var(--mint-ink)] font-medium tabular-nums">
                          All USNs verified cleanly. Click &ldquo;Upload Attendance&rdquo; to save for {date} (P{period}).
                        </div>
                      )}
                  </>
                )}
              </div>
            )}
          </form>
        </div>
      </div>

      {/* Verification & Reconciliation Review Panel (for CSV / Excel / .txt / Photo) */}
      {preview && (
        <div className="editorial-card p-5 space-y-4 text-xs animate-reveal">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-[18px] font-semibold tracking-tight text-[var(--ink)]">
                Review &amp; Verify Before Commit
              </h2>
              <span className="pill pill-neutral font-mono">{preview.source_type}</span>
              <span className="pill pill-lilac font-mono">{preview.detected_mode}</span>
            </div>
            <button
              type="button"
              onClick={() => setPreview(null)}
              className="text-[var(--muted)] hover:text-[var(--ink)] font-medium"
            >
              Close
            </button>
          </div>

          {preview.requires_transcription && (
            <div className="p-3 rounded-xl bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)] border border-[var(--cream-warn-ink)]/25 space-y-1">
              <div className="font-semibold">
                Photo validated via Pillow ({preview.ocr_provider}). Local Tesseract is not installed — type or confirm visible USNs in the OCR text box above and click Parse &amp; Verify again.
              </div>
            </div>
          )}

          <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 text-center">
            {["matched", "ambiguous", "duplicate", "conflict", "unmatched", "unmarked"].map((k) => (
              <div key={k} className="editorial-soft p-2.5">
                <div className="font-semibold text-sm tabular-nums text-[var(--ink)]">
                  {preview.summary?.[k] ?? 0}
                </div>
                <div className="text-[10.5px] text-[var(--muted)] capitalize">{k}</div>
              </div>
            ))}
          </div>

          {(preview.conflicts?.length > 0 || preview.duplicates?.length > 0) && (
            <div className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 space-y-1">
              <div className="font-semibold">Commit Blocked — Resolve Errors:</div>
              {[...(preview.conflicts || []), ...(preview.duplicates || [])].map((err, i) => (
                <div key={i} className="font-mono text-[11px]">
                  • {err.token}: {err.error}
                </div>
              ))}
            </div>
          )}

          {preview.ambiguous?.map((a) => (
            <div
              key={a.source_token}
              className="p-3 rounded-xl bg-[var(--cream-warn-bg)] text-[var(--cream-warn-ink)] border border-[var(--cream-warn-ink)]/25 flex flex-wrap items-center justify-between gap-2"
            >
              <span>
                Ambiguous suffix <code className="font-mono font-semibold">{a.source_token}</code> ({a.proposed_status})
              </span>
              <select
                value={resolutions[a.source_token] || ""}
                onChange={(e) => setResolutions({ ...resolutions, [a.source_token]: Number(e.target.value) })}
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

          {preview.rows?.length > 0 && (
            <div className="max-h-48 overflow-auto border border-[var(--border)] rounded-xl">
              <table className="data-table text-xs">
                <thead>
                  <tr>
                    <th>Token</th>
                    <th>USN</th>
                    <th>Name</th>
                    <th>Proposed</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.rows.map((r, idx) => (
                    <tr key={idx}>
                      <td className="font-mono tabular-nums">{r.source_token}</td>
                      <td className="font-mono font-semibold tabular-nums">{r.usn}</td>
                      <td>{r.name}</td>
                      <td>
                        <span className={`pill ${r.proposed_status === "Absent" ? "pill-red" : "pill-green"}`}>
                          {r.proposed_status}
                        </span>
                      </td>
                      <td className="text-[var(--muted)]">{r.source_location}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {(preview.detected_mode === "absent-list" || preview.detected_mode === "present-list") && (
            <label className="editorial-soft p-3 flex items-start gap-2.5 cursor-pointer">
              <input
                type="checkbox"
                checked={completeListConfirmed}
                onChange={(e) => setCompleteListConfirmed(e.target.checked)}
                className="mt-0.5 accent-[var(--accent)]"
              />
              <span>
                <strong>Complete list declaration:</strong> Everyone not listed will be marked{" "}
                <strong>{preview.detected_mode === "absent-list" ? "Present" : "Absent"}</strong> (otherwise kept Unmarked).
              </span>
            </label>
          )}

          <button
            type="button"
            disabled={blocked || committingSession}
            onClick={handleCommitSession}
            className="btn-ink"
          >
            {committingSession ? "Committing..." : "Commit Session Attendance"}
          </button>
        </div>
      )}

      {/* Multi-Date CSV / Excel Sheet Preview Panel */}
      {sheetPreview && (
        <div className="editorial-card p-5 space-y-3 text-xs animate-reveal">
          <div className="flex flex-wrap justify-between items-center gap-2">
            <h2 className="text-[18px] font-semibold tracking-tight text-[var(--ink)]">
              Multi-Date Spreadsheet Preview
            </h2>
            <div className="flex flex-wrap gap-2">
              {sheetPreview.errors?.length > 0 && (
                <button
                  type="button"
                  onClick={() => downloadErrorsCsv(sheetPreview.errors, "attendance_import_errors.csv")}
                  className="btn-outline !min-h-[32px] !py-1 !px-3"
                >
                  <IconDownload className="w-3.5 h-3.5" />
                  <span>Download Error Report</span>
                </button>
              )}
              <button
                type="button"
                disabled={!sheetPreview.valid_rows || committingSheet}
                onClick={async () => {
                  if (!selectedCourseId) {
                    return setToast({ msg: "Select an active course first.", type: "error" });
                  }
                  if (committingSheet) return;
                  setCommittingSheet(true);
                  try {
                    const importedDates = [...new Set((sheetPreview.valid_records || []).map((r) => r.date).filter(Boolean))];
                    const importedPeriods = [...new Set((sheetPreview.valid_records || []).map((r) => Number(r.period)).filter(Boolean))];
                    const res = await api(`/attendance/commit?course_id=${selectedCourseId}`, {
                      method: "POST",
                      body: sheetPreview.valid_records,
                    });
                    const lockedNote = res.skipped_locked ? ` (${res.skipped_locked} locked skipped)` : "";
                    setToast({
                      msg: `Imported ${res.imported}, updated ${res.updated}${lockedNote}.`,
                      type: "success",
                    });
                    setSheetPreview(null);
                    setFile(null);
                    setRawText("");
                    if (bulkFileInputRef.current) bulkFileInputRef.current.value = "";
                    if (importedPeriods.length === 1 && importedPeriods[0] !== Number(period)) {
                      setPeriod(importedPeriods[0]);
                    }
                    if (importedDates.length === 1 && importedDates[0] !== date) {
                      setDate(importedDates[0]);
                    } else {
                      loadAll();
                    }
                  } catch (err) {
                    setToast({ msg: err.message || "Failed to commit spreadsheet rows.", type: "error" });
                  } finally {
                    setCommittingSheet(false);
                  }
                }}
                className="btn-ink !min-h-[32px] !py-1 !px-3"
              >
                {committingSheet ? "Committing..." : `Commit ${sheetPreview.valid_rows} Valid Rows`}
              </button>
            </div>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center tabular-nums">
            <div className="editorial-soft p-2.5">
              <div className="font-semibold text-[var(--ink)]">{sheetPreview.total_rows}</div>
              <div className="text-[10.5px] text-[var(--muted)]">Total</div>
            </div>
            <div className="editorial-soft p-2.5">
              <div className="font-semibold text-[var(--mint-ink)]">{sheetPreview.valid_rows}</div>
              <div className="text-[10.5px] text-[var(--muted)]">Valid</div>
            </div>
            <div className="editorial-soft p-2.5">
              <div className="font-semibold text-[var(--pink-err-ink)]">{sheetPreview.rejected_rows}</div>
              <div className="text-[10.5px] text-[var(--muted)]">Rejected</div>
            </div>
            <div className="editorial-soft p-2.5">
              <div className="font-semibold text-[var(--ink)]">{sheetPreview.duplicate_rows}</div>
              <div className="text-[10.5px] text-[var(--muted)]">Duplicates</div>
            </div>
          </div>
          {sheetPreview.errors?.length > 0 && (
            <div className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 max-h-32 overflow-y-auto space-y-0.5">
              {sheetPreview.errors.map((err, i) => (
                <div key={i} className="font-mono text-[11px]">
                  Row {err.row} ({err.usn}): {err.error}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Bottom 3-Column Committed Records + Absence Proofs + Audit Trail */}
      <div className="grid lg:grid-cols-3 gap-5">
        {/* Preserve .editorial-card with "Committed (" heading and <table> for E2E selector */}
        <div className="editorial-card overflow-hidden min-w-0">
          <div className="px-4 py-3 border-b border-[var(--border)] flex items-center justify-between gap-2">
            <span className="text-[15px] font-semibold tracking-tight text-[var(--ink)] tabular-nums">
              Committed ({date})
            </span>
            <span className="pill pill-neutral font-mono !text-[10px] tabular-nums">P{period}</span>
          </div>
          <div className="max-h-64 overflow-auto">
            <table className="data-table text-xs">
              <thead>
                <tr>
                  <th>USN</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {records.map((r) => (
                  <tr key={r.attendance_id}>
                    <td className="font-mono tabular-nums whitespace-nowrap">{r.usn}</td>
                    <td>
                      <span
                        className={`pill ${
                          r.status === "Absent"
                            ? "pill-red"
                            : r.status === "Present"
                            ? "pill-green"
                            : "pill-amber"
                        }`}
                      >
                        {r.status}
                      </span>
                    </td>
                    <td>
                      {editId === r.attendance_id ? (
                        <div className="space-y-1.5 min-w-[140px]">
                          <select
                            aria-label={`Edit status for ${r.usn}`}
                            value={editStatus}
                            onChange={(e) => setEditStatus(e.target.value)}
                            className="field-select !min-h-[28px] !py-0.5 !text-[11px]"
                          >
                            {STATUSES.map((s) => (
                              <option key={s}>{s}</option>
                            ))}
                          </select>
                          <input
                            aria-label={`Edit reason for ${r.usn}`}
                            value={editReason}
                            onChange={(e) => setEditReason(e.target.value)}
                            placeholder="Reason (min 2 chars)"
                            className="field-input !min-h-[28px] !py-0.5 !text-[11px]"
                          />
                          <div className="flex flex-wrap gap-1.5">
                            <button
                              type="button"
                              disabled={savingEdit}
                              onClick={() => submitEdit(r.attendance_id)}
                              className="btn-ink !min-h-[28px] !py-0.5 !px-2.5 !text-[11px]"
                            >
                              {savingEdit ? "Saving..." : "Save"}
                            </button>
                            <button
                              type="button"
                              disabled={savingEdit}
                              onClick={() => {
                                setEditId(null);
                                setEditReason("");
                              }}
                              className="btn-outline !min-h-[28px] !py-0.5 !px-2.5 !text-[11px]"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      ) : (
                        <button
                          type="button"
                          disabled={r.is_locked}
                          onClick={() => {
                            setEditId(r.attendance_id);
                            setEditStatus(r.status);
                            setEditReason("");
                          }}
                          className="btn-outline !min-h-[28px] !py-0.5 !px-2.5 !text-[11px]"
                        >
                          {r.is_locked ? "Locked" : "Edit"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
                {records.length === 0 && (
                  <tr>
                    <td colSpan={3} className="text-center text-[var(--muted)] py-6">
                      No committed rows on {date}.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="editorial-card overflow-hidden min-w-0">
          <div className="px-4 py-3 border-b border-[var(--border)] text-[15px] font-semibold tracking-tight text-[var(--ink)]">
            Student Absence Proofs
          </div>
          <div className="max-h-64 overflow-y-auto p-3 space-y-2 text-xs">
            {explanations.map((ex) => (
              <div key={ex.explanation_id} className="editorial-soft p-2.5 space-y-1.5">
                <div className="font-semibold text-[var(--ink)] tabular-nums">
                  {ex.usn} ({ex.date} P{ex.period}) • {ex.status}
                </div>
                <div className="text-[var(--muted)]">{ex.reason}</div>
                <div className="flex flex-wrap gap-1.5 pt-0.5">
                  {ex.has_proof && (
                    <button
                      type="button"
                      onClick={() =>
                        downloadBlob(`/absence-explanations/${ex.explanation_id}/proof`, `proof_${ex.explanation_id}`).catch(
                          (err) => setToast({ msg: err.message || "Failed to download proof.", type: "error" })
                        )
                      }
                      className="btn-outline !min-h-[26px] !py-0.5 !px-2.5 !text-[10px]"
                    >
                      <IconDownload className="w-3 h-3" />
                      <span>Proof</span>
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={reviewingExpId === ex.explanation_id}
                    onClick={() => reviewExp(ex.explanation_id, "Accepted")}
                    className="btn-ink !min-h-[26px] !py-0.5 !px-2.5 !text-[10px]"
                  >
                    Accept
                  </button>
                  <button
                    type="button"
                    disabled={reviewingExpId === ex.explanation_id}
                    onClick={() => reviewExp(ex.explanation_id, "Declined")}
                    className="btn-outline !min-h-[26px] !py-0.5 !px-2.5 !text-[10px]"
                  >
                    Decline
                  </button>
                </div>
              </div>
            ))}
            {explanations.length === 0 && (
              <div className="text-[var(--muted)] text-center py-6">No student proofs submitted.</div>
            )}
          </div>
        </div>

        <div className="editorial-card overflow-hidden min-w-0">
          <div className="px-4 py-3 border-b border-[var(--border)] text-[15px] font-semibold tracking-tight text-[var(--ink)]">
            Attendance Audit Log
          </div>
          <div className="max-h-64 overflow-auto">
            <table className="data-table text-xs">
              <thead>
                <tr>
                  <th>USN</th>
                  <th>Change</th>
                  <th>Reason</th>
                </tr>
              </thead>
              <tbody>
                {auditLogs.map((l) => (
                  <tr key={l.log_id}>
                    <td className="font-mono tabular-nums whitespace-nowrap">{l.usn}</td>
                    <td className="whitespace-nowrap">
                      {l.old_status} → <strong>{l.new_status}</strong>
                    </td>
                    <td className="text-[var(--muted)]">{l.reason}</td>
                  </tr>
                ))}
                {auditLogs.length === 0 && (
                  <tr>
                    <td colSpan={3} className="text-center text-[var(--muted)] py-6">
                      No audit changes yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
}
