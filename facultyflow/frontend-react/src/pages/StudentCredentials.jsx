import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, downloadBlob, getUser } from "../api";
import {
  IconArrowUpDown,
  IconChevronLeft,
  IconChevronRight,
  IconDownload,
  IconEye,
  IconFolderLock,
  IconRefresh,
  IconSearch,
  IconTrash,
  IconUpload,
  IconUser,
  IconX,
} from "../components/Icons";
import { Toast } from "../components/Toast";

const ALLOWED_ROLES = new Set(["admin", "hod", "faculty"]);
const MAX_FILE_BYTES = 5 * 1024 * 1024; // 5 MB

const BLOCKED_EXTENSIONS = new Set([
  ".exe", ".dll", ".bat", ".cmd", ".sh", ".bash", ".ps1", ".msi",
  ".vbs", ".vbe", ".js", ".jse", ".mjs", ".cjs", ".jar", ".py", ".pyc",
  ".php", ".phtml", ".rb", ".pl", ".cgi", ".scr", ".com", ".hta",
  ".html", ".htm", ".svg", ".lnk", ".reg", ".sys", ".drv", ".apk",
  ".dmg", ".iso", ".bin", ".elf", ".so", ".dylib",
]);

const SECTIONS = [
  {
    key: "aadhaar",
    title: "Aadhaar Card",
    hint: "Accepted: JPG, PNG, WEBP, PDF • Max 5 MB",
    accept: ".jpg,.jpeg,.png,.webp,.pdf",
    allowedExts: new Set([".jpg", ".jpeg", ".png", ".webp", ".pdf"]),
    badgeClass: "pill-lilac",
  },
  {
    key: "photos",
    title: "Photos",
    hint: "Accepted: JPG, PNG, WEBP • Max 5 MB",
    accept: ".jpg,.jpeg,.png,.webp",
    allowedExts: new Set([".jpg", ".jpeg", ".png", ".webp"]),
    badgeClass: "pill-green",
  },
  {
    key: "documents",
    title: "Documents",
    hint: "Accepted: Images, PDF, Office, TXT, CSV • Max 5 MB",
    accept: ".jpg,.jpeg,.png,.webp,.pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.txt,.csv",
    allowedExts: new Set([
      ".jpg", ".jpeg", ".png", ".webp", ".pdf",
      ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv",
    ]),
    badgeClass: "pill-amber",
  },
];

const FILTERS = [
  { id: "all", label: "All" },
  { id: "with_files", label: "With Files" },
  { id: "missing_aadhaar", label: "Missing Aadhaar" },
  { id: "missing_photo", label: "Missing Photo" },
  { id: "with_photo", label: "With Photo" },
];

const PHOTO_SECTION = SECTIONS.find((s) => s.key === "photos");

export function isCredentialAuthorized(user) {
  return ALLOWED_ROLES.has((user?.role || "").trim().toLowerCase());
}

export function toApiPath(url) {
  return String(url || "").replace(/^\/api(?=\/)/, "");
}

function getFileExtension(filename) {
  const name = String(filename || "").trim();
  const idx = name.lastIndexOf(".");
  if (idx <= 0 || idx === name.length - 1) return "";
  return name.slice(idx).toLowerCase();
}

function validateFileForSection(file, section) {
  if (!file) return "Please select a file first.";
  const rawName = String(file.name || "");
  if (rawName.includes("..") || rawName.includes("/") || rawName.includes("\\") || rawName.includes("\0")) {
    return "Invalid filename: path traversal characters are not allowed.";
  }
  const ext = getFileExtension(rawName);
  if (!ext) return "File must have a valid extension.";
  if (BLOCKED_EXTENSIONS.has(ext)) {
    return `Blocked file type (${ext}). Executable and script files are not allowed.`;
  }
  if (section && !section.allowedExts.has(ext)) {
    return `File type ${ext} is not accepted for ${section.title}. ${section.hint}`;
  }
  if (file.size === 0) {
    return "File is empty (0 bytes).";
  }
  if (file.size > MAX_FILE_BYTES) {
    return `File exceeds the 5 MB limit (${formatBytes(file.size)}).`;
  }
  return null;
}

function formatBytes(bytes) {
  const num = Number(bytes || 0);
  if (num < 1024) return `${num} B`;
  if (num < 1024 * 1024) return `${(num / 1024).toFixed(1)} KB`;
  return `${(num / (1024 * 1024)).toFixed(2)} MB`;
}

function formatTimestamp(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return String(iso).slice(0, 16);
  }
}

function getInitials(name, usn) {
  const parts = String(name || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
  }
  if (parts.length === 1 && parts[0].length >= 2) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  const cleanUsn = String(usn || "").trim();
  return cleanUsn ? cleanUsn.slice(-3) : "ID";
}

function StudentPhotoThumb({
  usn,
  name,
  hasPhoto,
  photoUrl,
  photoCredentialId,
  photoUpdatedAt,
  sizeClass = "w-12 h-12",
  photoTestId,
  placeholderTestId,
}) {
  const [blobUrl, setBlobUrl] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!hasPhoto || !photoUrl) {
      setBlobUrl(null);
      setFailed(false);
      return;
    }

    let cancelled = false;
    let objectUrl = null;
    const controller = new AbortController();

    setBlobUrl(null);
    setFailed(false);
    api(toApiPath(photoUrl), {
      rawResponse: true,
      cache: "no-store",
      signal: controller.signal,
    })
      .then((res) => res.blob())
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setBlobUrl(objectUrl);
      })
      .catch((err) => {
        if (cancelled || err?.name === "AbortError") return;
        setBlobUrl(null);
        setFailed(true);
      });

    return () => {
      cancelled = true;
      controller.abort();
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [hasPhoto, photoUrl, photoCredentialId, photoUpdatedAt]);

  const resolvedPhotoTestId = photoTestId || `student-photo-${usn}`;
  const resolvedPlaceholderTestId = placeholderTestId || `photo-placeholder-${usn}`;

  if (hasPhoto && photoUrl && blobUrl && !failed) {
    return (
      <img
        src={blobUrl}
        alt={name ? `${name} (${usn})` : usn}
        data-testid={resolvedPhotoTestId}
        onError={() => setFailed(true)}
        className={`${sizeClass} rounded-xl object-cover shrink-0 border border-[var(--border)] editorial-photo bg-[var(--bg-soft)]`}
      />
    );
  }

  return (
    <div
      data-testid={resolvedPlaceholderTestId}
      aria-label={`No photo for ${usn}`}
      className={`${sizeClass} rounded-xl shrink-0 border border-[var(--border)] bg-[var(--bg-soft)] text-[var(--muted)] flex items-center justify-center font-mono font-semibold text-[11px] tabular-nums select-none`}
    >
      {name ? <span>{getInitials(name, usn)}</span> : <IconUser className="w-4 h-4" />}
    </div>
  );
}

export default function StudentCredentials() {
  const user = getUser();
  const authorized = isCredentialAuthorized(user);
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [folders, setFolders] = useState([]);
  const [prefix, setPrefix] = useState("3BR25AI");
  const [loadingFolders, setLoadingFolders] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("all");
  const [sortBy, setSortBy] = useState("usn");
  const [sortDir, setSortDir] = useState("asc");

  const [studentsData, setStudentsData] = useState({
    total_students: 0,
    with_photo: 0,
    missing_photo: 0,
    students: [],
  });
  const [loadingStudents, setLoadingStudents] = useState(false);
  const [studentsError, setStudentsError] = useState("");
  const [studentPhotoBusy, setStudentPhotoBusy] = useState({});
  const [studentPhotoErrors, setStudentPhotoErrors] = useState({});
  const studentPhotoInputRefs = useRef({});
  const studentFetchSeqRef = useRef(0);

  const [activeUsn, setActiveUsn] = useState(null);
  const [folderDetail, setFolderDetail] = useState(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [selectedFiles, setSelectedFiles] = useState({ aadhaar: null, photos: null, documents: null });
  const [labels, setLabels] = useState({ aadhaar: "", photos: "", documents: "" });
  const [uploading, setUploading] = useState({ aadhaar: false, photos: false, documents: false });
  const [sectionErrors, setSectionErrors] = useState({ aadhaar: "", photos: "", documents: "" });
  const [busyItemId, setBusyItemId] = useState(null);

  const [preview, setPreview] = useState(null); // { url, filename, mimeType, textContent }
  const previewUrlRef = useRef(null);
  const fileInputRefs = useRef({});
  const replaceInputRefs = useRef({});

  const [toast, setToast] = useState({ msg: "", type: "success" });
  const folderSeqRef = useRef(0);

  const revokePreviewUrl = useCallback(() => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
  }, []);

  const closePreview = useCallback(() => {
    revokePreviewUrl();
    setPreview(null);
  }, [revokePreviewUrl]);

  useEffect(() => {
    return () => {
      revokePreviewUrl();
    };
  }, [revokePreviewUrl]);

  useEffect(() => {
    if (!preview) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e) => {
      if (e.key === "Escape") closePreview();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [preview, closePreview]);

  const fetchFolders = useCallback(async () => {
    if (!authorized) return;
    setLoadingFolders(true);
    setLoadError("");
    try {
      const data = await api("/student-credentials/folders");
      setFolders(Array.isArray(data?.folders) ? data.folders : []);
      if (data?.prefix) setPrefix(data.prefix);
    } catch (err) {
      setLoadError(err.message || "Failed to load student credential folders.");
    } finally {
      setLoadingFolders(false);
    }
  }, [authorized]);

  const fetchStudents = useCallback(async () => {
    if (!authorized) return;
    const seq = ++studentFetchSeqRef.current;
    setLoadingStudents(true);
    setStudentsError("");
    try {
      const params = new URLSearchParams();
      if (search.trim()) params.set("search", search.trim());
      if (filter && filter !== "all") params.set("filter", filter);
      params.set("sort_by", sortBy);
      params.set("sort_dir", sortDir);
      const data = await api(`/student-credentials/students?${params.toString()}`);
      if (seq !== studentFetchSeqRef.current) return;
      setStudentsData({
        total_students: Number(data?.total_students || 0),
        with_photo: Number(data?.with_photo || 0),
        missing_photo: Number(data?.missing_photo || 0),
        students: Array.isArray(data?.students) ? data.students : [],
      });
    } catch (err) {
      if (seq !== studentFetchSeqRef.current) return;
      setStudentsError(err.message || "Failed to load enrolled student directory.");
    } finally {
      if (seq === studentFetchSeqRef.current) {
        setLoadingStudents(false);
      }
    }
  }, [authorized, search, filter, sortBy, sortDir]);

  useEffect(() => {
    if (!authorized) return;
    fetchFolders();
  }, [authorized, fetchFolders]);

  useEffect(() => {
    if (!authorized) return;
    fetchStudents();
  }, [authorized, fetchStudents]);

  const openFolder = useCallback(
    async (usn) => {
      if (!authorized || !usn) return;
      const seq = ++folderSeqRef.current;
      setActiveUsn(usn);
      setLoadingDetail(true);
      setSectionErrors({ aadhaar: "", photos: "", documents: "" });
      try {
        const detail = await api(`/student-credentials/folders/${encodeURIComponent(usn)}`);
        if (seq !== folderSeqRef.current) return;
        setFolderDetail(detail);
      } catch (err) {
        if (seq !== folderSeqRef.current) return;
        setToast({ msg: err.message || `Could not open folder ${usn}`, type: "error" });
        setFolderDetail(null);
      } finally {
        if (seq === folderSeqRef.current) {
          setLoadingDetail(false);
        }
      }
    },
    [authorized]
  );

  useEffect(() => {
    if (!authorized) return;
    const paramUsn = searchParams.get("usn");
    if (paramUsn && paramUsn !== activeUsn) {
      openFolder(paramUsn);
    }
  }, [authorized, searchParams, activeUsn, openFolder]);

  const refreshActiveAndFolders = useCallback(
    async (usn) => {
      await Promise.all([
        fetchFolders(),
        fetchStudents(),
        usn
          ? api(`/student-credentials/folders/${encodeURIComponent(usn)}`)
              .then((detail) => setFolderDetail(detail))
              .catch(() => {})
          : Promise.resolve(),
      ]);
    },
    [fetchFolders, fetchStudents]
  );

  const handleStudentPhotoUpload = async (usn, file) => {
    if (!authorized || !usn || !file) return;
    const validationErr = validateFileForSection(file, PHOTO_SECTION);
    if (validationErr) {
      setStudentPhotoErrors((prev) => ({ ...prev, [usn]: validationErr }));
      setToast({ msg: validationErr, type: "error" });
      return;
    }

    setStudentPhotoErrors((prev) => ({ ...prev, [usn]: "" }));
    setStudentPhotoBusy((prev) => ({ ...prev, [usn]: true }));
    try {
      const fd = new FormData();
      fd.append("file", file);
      await api(`/student-credentials/students/${encodeURIComponent(usn)}/photo`, {
        method: "POST",
        body: fd,
      });
      setToast({ msg: `Saved photo for ${usn}.`, type: "success" });
      await refreshActiveAndFolders(activeUsn === usn ? usn : null);
    } catch (err) {
      const msg = err.message || "Photo upload failed.";
      setStudentPhotoErrors((prev) => ({ ...prev, [usn]: msg }));
      setToast({ msg, type: "error" });
    } finally {
      setStudentPhotoBusy((prev) => ({ ...prev, [usn]: false }));
    }
  };

  const handleStudentPhotoDelete = async (usn) => {
    if (!authorized || !usn) return;
    setStudentPhotoErrors((prev) => ({ ...prev, [usn]: "" }));
    setStudentPhotoBusy((prev) => ({ ...prev, [usn]: true }));
    try {
      await api(`/student-credentials/students/${encodeURIComponent(usn)}/photo`, {
        method: "DELETE",
      });
      setToast({ msg: `Removed photo for ${usn}.`, type: "success" });
      await refreshActiveAndFolders(activeUsn === usn ? usn : null);
    } catch (err) {
      const msg = err.message || "Could not remove photo.";
      setStudentPhotoErrors((prev) => ({ ...prev, [usn]: msg }));
      setToast({ msg, type: "error" });
    } finally {
      setStudentPhotoBusy((prev) => ({ ...prev, [usn]: false }));
    }
  };

  const filteredFolders = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = folders.filter((f) => {
      const counts = f.counts || { aadhaar: 0, photos: 0, documents: 0, total: 0 };
      if (filter === "with_files" && !(counts.total > 0)) return false;
      if (filter === "missing_aadhaar" && counts.aadhaar > 0) return false;
      if (filter === "missing_photo" && counts.photos > 0) return false;
      if (filter === "with_photo" && !(counts.photos > 0)) return false;
      if (!q) return true;
      return `${f.usn || ""} ${f.roll_number || ""} ${f.student_name || ""}`.toLowerCase().includes(q);
    });

    const dir = sortDir === "desc" ? -1 : 1;
    return [...list].sort((a, b) => {
      if (sortBy === "name") {
        const na = (a.student_name || a.usn || "").toLowerCase();
        const nb = (b.student_name || b.usn || "").toLowerCase();
        const cmp = na.localeCompare(nb);
        if (cmp !== 0) return cmp * dir;
      }
      return String(a.usn || "").localeCompare(String(b.usn || "")) * dir;
    });
  }, [folders, search, filter, sortBy, sortDir]);

  const summary = useMemo(() => {
    let totalFiles = 0;
    let withAadhaar = 0;
    let withPhotos = 0;
    for (const f of folders) {
      const c = f.counts || {};
      totalFiles += Number(c.total || 0);
      if (Number(c.aadhaar || 0) > 0) withAadhaar += 1;
      if (Number(c.photos || 0) > 0) withPhotos += 1;
    }
    return {
      totalFolders: folders.length,
      totalFiles,
      withAadhaar,
      withPhotos,
    };
  }, [folders]);

  const handleUpload = async (e, section) => {
    e.preventDefault();
    if (!activeUsn || !authorized) return;

    const file = selectedFiles[section.key];
    const validationErr = validateFileForSection(file, section);
    if (validationErr) {
      setSectionErrors((prev) => ({ ...prev, [section.key]: validationErr }));
      setToast({ msg: validationErr, type: "error" });
      return;
    }

    setSectionErrors((prev) => ({ ...prev, [section.key]: "" }));
    setUploading((prev) => ({ ...prev, [section.key]: true }));

    try {
      const fd = new FormData();
      fd.append("file", file);
      const labelVal = (labels[section.key] || "").trim();
      if (labelVal) fd.append("label", labelVal);

      await api(`/student-credentials/folders/${encodeURIComponent(activeUsn)}/${section.key}`, {
        method: "POST",
        body: fd,
      });

      setSelectedFiles((prev) => ({ ...prev, [section.key]: null }));
      setLabels((prev) => ({ ...prev, [section.key]: "" }));
      if (fileInputRefs.current[section.key]) {
        fileInputRefs.current[section.key].value = "";
      }

      setToast({ msg: `Uploaded ${file.name} to ${activeUsn}/${section.key}/`, type: "success" });
      await refreshActiveAndFolders(activeUsn);
    } catch (err) {
      const msg = err.message || "Upload failed.";
      setSectionErrors((prev) => ({ ...prev, [section.key]: msg }));
      setToast({ msg, type: "error" });
    } finally {
      setUploading((prev) => ({ ...prev, [section.key]: false }));
    }
  };

  const handleReplace = async (item, file, section) => {
    if (!file || !authorized) return;
    const validationErr = validateFileForSection(file, section);
    if (validationErr) {
      setSectionErrors((prev) => ({ ...prev, [section.key]: validationErr }));
      setToast({ msg: validationErr, type: "error" });
      return;
    }

    setSectionErrors((prev) => ({ ...prev, [section.key]: "" }));
    setBusyItemId(item.credential_id);
    try {
      const fd = new FormData();
      fd.append("file", file);
      await api(`/student-credentials/files/${item.credential_id}`, {
        method: "PUT",
        body: fd,
      });
      setToast({ msg: `Replaced ${item.original_filename} with ${file.name}.`, type: "success" });
      await refreshActiveAndFolders(activeUsn);
    } catch (err) {
      const msg = err.message || "Replace failed.";
      setSectionErrors((prev) => ({ ...prev, [section.key]: msg }));
      setToast({ msg, type: "error" });
    } finally {
      setBusyItemId(null);
      if (replaceInputRefs.current[item.credential_id]) {
        replaceInputRefs.current[item.credential_id].value = "";
      }
    }
  };

  const handleDelete = async (item, section) => {
    if (!authorized) return;
    setSectionErrors((prev) => ({ ...prev, [section.key]: "" }));
    setBusyItemId(item.credential_id);
    try {
      await api(`/student-credentials/files/${item.credential_id}`, { method: "DELETE" });
      setToast({ msg: `Deleted ${item.original_filename}.`, type: "success" });
      await refreshActiveAndFolders(activeUsn);
    } catch (err) {
      const msg = err.message || "Delete failed.";
      setSectionErrors((prev) => ({ ...prev, [section.key]: msg }));
      setToast({ msg, type: "error" });
    } finally {
      setBusyItemId(null);
    }
  };

  const handleView = async (item) => {
    if (!authorized) return;
    setBusyItemId(item.credential_id);
    try {
      const res = await api(toApiPath(item.view_url), { rawResponse: true });
      const blob = await res.blob();
      const mimeType = item.file_type || blob.type || "application/octet-stream";

      revokePreviewUrl();
      const objectUrl = URL.createObjectURL(blob);
      previewUrlRef.current = objectUrl;

      let textContent = null;
      if (mimeType.startsWith("text/")) {
        textContent = await blob.text();
      }

      setPreview({
        url: objectUrl,
        filename: item.original_filename,
        mimeType,
        textContent,
        downloadUrl: item.download_url,
      });
    } catch (err) {
      setToast({ msg: err.message || "Could not preview file.", type: "error" });
    } finally {
      setBusyItemId(null);
    }
  };

  const handleDownload = async (item) => {
    if (!authorized) return;
    try {
      await downloadBlob(toApiPath(item.download_url), item.original_filename);
    } catch (err) {
      setToast({ msg: err.message || "Download failed.", type: "error" });
    }
  };

  if (!authorized) {
    return (
      <div className="editorial-card p-6 max-w-lg mx-auto space-y-3" data-testid="credentials-restricted">
        <span className="pill pill-red">Restricted</span>
        <h1 className="text-[24px] font-semibold tracking-tight text-[var(--ink)]">Student Credentials</h1>
        <p className="text-xs text-[var(--muted)] leading-relaxed">
          Access to Student Credentials is disabled for your account role. Only HOD, Admin, and Faculty users may view or manage student credential folders.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6 animate-reveal min-w-0">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      {/* Top Header & Summary Pills */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[24px] sm:text-[28px] font-semibold tracking-[-0.025em] leading-[1.15] text-[var(--ink)]">
            Student Credentials
          </h1>
          <p className="text-xs text-[var(--muted)] mt-1 tabular-nums">
            Per-student credential folders • USNs {prefix}066–{prefix}137 (Aadhaar, Photos, Documents)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="pill pill-neutral font-mono tabular-nums" data-testid="summary-folders">
            {summary.totalFolders || 72} Folders
          </span>
          <span className="pill pill-lilac font-mono tabular-nums" data-testid="summary-files">
            {summary.totalFiles} Files
          </span>
          <span className="pill pill-green font-mono tabular-nums">
            {summary.withAadhaar}/{summary.totalFolders || 72} Aadhaar
          </span>
          <span className="pill pill-amber font-mono tabular-nums">
            {summary.withPhotos}/{summary.totalFolders || 72} Photos
          </span>
          <button
            type="button"
            onClick={() => navigate("/document-registry")}
            className="btn-outline !min-h-[34px] !py-1 !px-3.5 !text-xs"
          >
            <span>Document Registry</span>
            <IconChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {loadError && (
        <div
          role="alert"
          className="p-3.5 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs font-medium flex flex-wrap items-center justify-between gap-2"
        >
          <span>{loadError}</span>
          <button type="button" onClick={fetchFolders} className="btn-outline !min-h-[30px] !py-1 !px-3 !text-xs">
            Retry
          </button>
        </div>
      )}

      {/* Folder Detail Workspace OR Compact Folder Grid */}
      {activeUsn ? (
        <div className="space-y-5 min-w-0" data-testid="folder-workspace">
          <div className="editorial-card p-4 sm:p-5 flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-2 min-w-0">
              <button
                type="button"
                data-testid="back-to-folders"
                onClick={() => {
                  folderSeqRef.current += 1;
                  setActiveUsn(null);
                  setFolderDetail(null);
                  if (searchParams.has("usn")) {
                    searchParams.delete("usn");
                    setSearchParams(searchParams, { replace: true });
                  }
                }}
                className="btn-outline !min-h-[36px] !py-1 !px-3.5 !text-xs"
              >
                <IconChevronLeft className="w-3.5 h-3.5" />
                <span>Back to All Folders (066–137)</span>
              </button>
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <StudentPhotoThumb
                  usn={folderDetail?.usn || activeUsn}
                  name={folderDetail?.student_name}
                  hasPhoto={Boolean(folderDetail?.photo_url || (folderDetail?.sections?.photos?.length || 0) > 0)}
                  photoUrl={
                    folderDetail?.photo_url ||
                    folderDetail?.sections?.photos?.[0]?.view_url ||
                    null
                  }
                  photoCredentialId={
                    folderDetail?.photo_credential_id ||
                    folderDetail?.sections?.photos?.[0]?.credential_id
                  }
                  photoUpdatedAt={
                    folderDetail?.photo_updated_at ||
                    folderDetail?.sections?.photos?.[0]?.updated_at ||
                    folderDetail?.sections?.photos?.[0]?.uploaded_at
                  }
                  sizeClass="w-12 h-12"
                  photoTestId={`workspace-photo-${folderDetail?.usn || activeUsn}`}
                  placeholderTestId={`workspace-photo-placeholder-${folderDetail?.usn || activeUsn}`}
                />
                <span
                  className="font-mono text-base sm:text-lg font-semibold text-[var(--ink)] tabular-nums"
                  data-testid="active-folder-usn"
                >
                  {folderDetail?.usn || activeUsn}
                </span>
                <span className="pill pill-neutral font-mono tabular-nums">
                  Roll {folderDetail?.roll_number || activeUsn.slice(-3)}
                </span>
                {folderDetail?.student_name ? (
                  <span className="pill pill-green">{folderDetail.student_name}</span>
                ) : (
                  <span className="text-xs text-[var(--muted)]">Unlinked roster slot</span>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="pill pill-lilac font-mono tabular-nums">
                {folderDetail?.counts?.total ?? 0} Total Files
              </span>
              <button
                type="button"
                onClick={() => openFolder(activeUsn)}
                disabled={loadingDetail}
                className="btn-outline !min-h-[36px] !py-1 !px-3.5 !text-xs"
              >
                <IconRefresh className="w-3.5 h-3.5" />
                <span>{loadingDetail ? "Refreshing..." : "Refresh"}</span>
              </button>
            </div>
          </div>

          {loadingDetail && !folderDetail ? (
            <div className="editorial-card p-8 text-center text-xs text-[var(--muted)]">
              Loading folder {activeUsn}...
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-start">
              {SECTIONS.map((sec) => {
                const items = folderDetail?.sections?.[sec.key] || [];
                const storageSubpath = folderDetail?.storage_paths?.[sec.key] || `${activeUsn}/${sec.key}/`;
                const secErr = sectionErrors[sec.key];
                const isBusy = uploading[sec.key];

                return (
                  <section
                    key={sec.key}
                    data-testid={`section-${sec.key}`}
                    className="editorial-card p-4 sm:p-5 space-y-4 min-w-0"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h2 className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">{sec.title}</h2>
                        <div className="font-mono text-[11px] text-[var(--muted)] mt-0.5 truncate tabular-nums">
                          {storageSubpath}
                        </div>
                      </div>
                      <span className={`pill shrink-0 ${items.length > 0 ? sec.badgeClass : "pill-neutral"} font-mono tabular-nums`}>
                        {items.length} {items.length === 1 ? "file" : "files"}
                      </span>
                    </div>

                    <form onSubmit={(e) => handleUpload(e, sec)} className="editorial-soft p-3.5 space-y-2.5">
                      <div className="text-[11px] text-[var(--muted)]">{sec.hint}</div>

                      <div>
                        <label
                          htmlFor={`label-${sec.key}`}
                          className="block text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1"
                        >
                          Optional Label
                        </label>
                        <input
                          id={`label-${sec.key}`}
                          data-testid={`label-input-${sec.key}`}
                          type="text"
                          maxLength={160}
                          value={labels[sec.key]}
                          onChange={(e) => setLabels((prev) => ({ ...prev, [sec.key]: e.target.value }))}
                          placeholder={`e.g. ${sec.title} Front`}
                          className="field-input !min-h-[36px] !py-1 !text-xs"
                        />
                      </div>

                      <div>
                        <label
                          htmlFor={`file-${sec.key}`}
                          className="block text-[10px] font-semibold uppercase tracking-wider text-[var(--muted)] mb-1"
                        >
                          Choose File
                        </label>
                        <input
                          id={`file-${sec.key}`}
                          ref={(el) => {
                            fileInputRefs.current[sec.key] = el;
                          }}
                          data-testid={`file-input-${sec.key}`}
                          type="file"
                          accept={sec.accept}
                          onChange={(e) => {
                            const f = e.target.files?.[0] || null;
                            setSelectedFiles((prev) => ({ ...prev, [sec.key]: f }));
                            setSectionErrors((prev) => ({ ...prev, [sec.key]: "" }));
                          }}
                          className="block w-full text-xs text-[var(--ink-body)] file:mr-2.5 file:py-1.5 file:px-3 file:rounded-full file:border file:border-[var(--border-strong)] file:text-xs file:font-medium file:bg-[var(--bg-surface)] file:text-[var(--ink)] hover:file:bg-[var(--bg-soft)] cursor-pointer"
                        />
                      </div>

                      <button
                        type="submit"
                        data-testid={`upload-btn-${sec.key}`}
                        disabled={isBusy}
                        className="btn-primary w-full !min-h-[38px] !py-1.5 !text-xs"
                      >
                        <IconUpload className="w-3.5 h-3.5" />
                        <span>{isBusy ? "Uploading..." : `Upload to ${sec.title}`}</span>
                      </button>
                    </form>

                    {secErr && (
                      <div
                        role="alert"
                        data-testid={`error-${sec.key}`}
                        className="p-2.5 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs font-medium"
                      >
                        {secErr}
                      </div>
                    )}

                    <div className="space-y-2.5">
                      {items.length === 0 ? (
                        <div className="text-center text-xs text-[var(--muted)] py-5 border border-dashed border-[var(--border)] rounded-xl">
                          No {sec.title.toLowerCase()} uploaded yet.
                        </div>
                      ) : (
                        items.map((item) => {
                          const itemBusy = busyItemId === item.credential_id;
                          return (
                            <div
                              key={item.credential_id}
                              data-testid={`credential-item-${item.credential_id}`}
                              className="border border-[var(--border)] rounded-xl p-3 bg-[var(--bg-surface)] space-y-2"
                            >
                              <div className="flex items-start justify-between gap-2">
                                <div className="flex items-start gap-2.5 min-w-0">
                                  {sec.key === "photos" && (
                                    <StudentPhotoThumb
                                      usn={activeUsn}
                                      name={folderDetail?.student_name}
                                      hasPhoto={Boolean(item.view_url)}
                                      photoUrl={item.view_url}
                                      photoCredentialId={item.credential_id}
                                      photoUpdatedAt={item.updated_at || item.uploaded_at}
                                      sizeClass="w-10 h-10"
                                      photoTestId={`workspace-item-photo-${item.credential_id}`}
                                      placeholderTestId={`workspace-item-placeholder-${item.credential_id}`}
                                    />
                                  )}
                                  <div className="min-w-0">
                                    <div className="font-medium text-xs text-[var(--ink)] break-all">
                                      {item.original_filename}
                                    </div>
                                    {item.label && (
                                      <span className="inline-block mt-1 pill pill-neutral !text-[10px]">
                                        {item.label}
                                      </span>
                                    )}
                                  </div>
                                </div>
                                <span className="pill pill-neutral font-mono tabular-nums !text-[10px] shrink-0">
                                  {item.file_ext
                                    ? `${item.file_ext.toUpperCase()} • ${formatBytes(item.file_size)}`
                                    : formatBytes(item.file_size)}
                                </span>
                              </div>

                              <div className="text-[11px] text-[var(--muted)] space-y-0.5 tabular-nums">
                                <div>
                                  Uploaded {formatTimestamp(item.uploaded_at)} by{" "}
                                  <span className="font-medium text-[var(--ink-body)]">
                                    {item.uploaded_by_name}
                                  </span>{" "}
                                  ({item.uploaded_by_role})
                                </div>
                                {item.updated_by_name && (
                                  <div>
                                    Updated {formatTimestamp(item.updated_at)} by {item.updated_by_name}
                                  </div>
                                )}
                              </div>

                              <div className="flex flex-wrap items-center gap-1.5 pt-1">
                                <button
                                  type="button"
                                  data-testid={`view-btn-${item.credential_id}`}
                                  disabled={itemBusy}
                                  onClick={() => handleView(item)}
                                  className="btn-ink !min-h-[30px] !py-1 !px-2.5 !text-[11px]"
                                >
                                  <IconEye className="w-3 h-3" />
                                  <span>View</span>
                                </button>
                                <button
                                  type="button"
                                  data-testid={`download-btn-${item.credential_id}`}
                                  disabled={itemBusy}
                                  onClick={() => handleDownload(item)}
                                  className="btn-outline !min-h-[30px] !py-1 !px-2.5 !text-[11px]"
                                >
                                  <IconDownload className="w-3 h-3" />
                                  <span>Download</span>
                                </button>
                                <input
                                  ref={(el) => {
                                    replaceInputRefs.current[item.credential_id] = el;
                                  }}
                                  data-testid={`replace-input-${item.credential_id}`}
                                  type="file"
                                  accept={sec.accept}
                                  aria-label={`Replace ${item.original_filename}`}
                                  className="hidden"
                                  onChange={(e) => {
                                    const replacement = e.target.files?.[0];
                                    if (replacement) handleReplace(item, replacement, sec);
                                  }}
                                />
                                <button
                                  type="button"
                                  data-testid={`replace-btn-${item.credential_id}`}
                                  disabled={itemBusy}
                                  onClick={() => replaceInputRefs.current[item.credential_id]?.click()}
                                  className="btn-outline !min-h-[30px] !py-1 !px-2.5 !text-[11px]"
                                >
                                  <span>{itemBusy ? "Working..." : "Replace"}</span>
                                </button>
                                <button
                                  type="button"
                                  data-testid={`delete-btn-${item.credential_id}`}
                                  disabled={itemBusy}
                                  onClick={() => handleDelete(item, sec)}
                                  className="btn-outline !min-h-[30px] !py-1 !px-2.5 !text-[11px] !text-[var(--pink-err-ink)]"
                                >
                                  <IconTrash className="w-3 h-3" />
                                  <span>Delete</span>
                                </button>
                              </div>
                            </div>
                          );
                        })
                      )}
                    </div>
                  </section>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-5 min-w-0">
          {/* Search, Sort & Filter Toolbar */}
          <div className="editorial-card p-3.5 sm:p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2 w-full lg:w-auto min-w-0">
              <div className="relative w-full sm:w-72 min-w-0">
                <label htmlFor="credentials-search" className="sr-only">
                  Search USN or student name
                </label>
                <IconSearch className="w-3.5 h-3.5 text-[var(--muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  id="credentials-search"
                  data-testid="credentials-search"
                  type="search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search USN, student name, or course..."
                  className="field-input !pl-8 !min-h-[36px] !py-1.5 text-xs"
                />
              </div>

              <div className="flex items-center gap-2">
                <label htmlFor="sort-by-select" className="sr-only">
                  Sort students by
                </label>
                <select
                  id="sort-by-select"
                  data-testid="sort-by-select"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value)}
                  className="field-select !w-auto !min-h-[36px] !py-1 text-xs"
                >
                  <option value="usn">Sort by USN</option>
                  <option value="name">Sort by Name</option>
                </select>
                <button
                  type="button"
                  data-testid="sort-dir-btn"
                  aria-label={`Sort direction: ${sortDir === "asc" ? "Ascending" : "Descending"}`}
                  onClick={() => setSortDir((d) => (d === "asc" ? "desc" : "asc"))}
                  className="btn-outline !min-h-[36px] !py-1 !px-3 !text-xs font-mono shrink-0"
                >
                  <IconArrowUpDown className="w-3.5 h-3.5" />
                  <span>{sortDir === "asc" ? "Asc" : "Desc"}</span>
                </button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1 p-1 rounded-2xl sm:rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs font-medium max-w-full">
              {FILTERS.map((f) => {
                const active = filter === f.id;
                return (
                  <button
                    key={f.id}
                    type="button"
                    data-testid={`filter-${f.id.replace(/_/g, "-")}`}
                    onClick={() => setFilter(f.id)}
                    className={`px-3 py-1.5 rounded-full transition-all whitespace-nowrap border ${
                      active
                        ? "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border)] shadow-sm font-semibold"
                        : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"
                    }`}
                  >
                    {f.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Enrolled Student Directory with USN-Keyed Photo Upload */}
          <section className="space-y-3 min-w-0" aria-label="Enrolled Student Directory">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-[18px] font-semibold tracking-[-0.015em] text-[var(--ink)]">
                  Enrolled Student Directory
                </h2>
                <p className="text-[11px] text-[var(--muted)] mt-0.5">
                  Deduplicated course roster with USN-linked student photos (JPG, PNG, WEBP • max 5 MB)
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="pill pill-neutral font-mono tabular-nums">{studentsData.total_students} Students</span>
                <span className="pill pill-green font-mono tabular-nums">{studentsData.with_photo} With Photo</span>
                <span className="pill pill-amber font-mono tabular-nums">{studentsData.missing_photo} Missing Photo</span>
              </div>
            </div>

            {studentsError && (
              <div
                role="alert"
                className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs font-medium flex flex-wrap items-center justify-between gap-2"
              >
                <span>{studentsError}</span>
                <button type="button" onClick={fetchStudents} className="btn-outline !min-h-[30px] !py-1 !px-3 !text-xs">
                  Retry
                </button>
              </div>
            )}

            {loadingStudents && studentsData.students.length === 0 ? (
              <div className="editorial-card p-6 text-center text-xs text-[var(--muted)]">
                Loading enrolled students...
              </div>
            ) : studentsData.students.length === 0 ? (
              <div
                data-testid="student-credentials-list"
                className="editorial-card p-6 text-center text-xs text-[var(--muted)]"
              >
                No enrolled students match your current search or filter.
              </div>
            ) : (
              <div
                data-testid="student-credentials-list"
                className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3"
              >
                {studentsData.students.map((s) => {
                  const busy = Boolean(studentPhotoBusy[s.usn]);
                  const errMsg = studentPhotoErrors[s.usn];
                  return (
                    <div
                      key={s.usn}
                      data-testid={`student-card-${s.usn}`}
                      className="editorial-card p-3.5 space-y-3 flex flex-col justify-between min-w-0"
                    >
                      <div className="flex items-start gap-3 min-w-0">
                        <StudentPhotoThumb
                          usn={s.usn}
                          name={s.name}
                          hasPhoto={Boolean(s.has_photo)}
                          photoUrl={s.photo_url}
                          photoCredentialId={s.photo_credential_id}
                          photoUpdatedAt={s.photo_updated_at}
                          sizeClass="w-14 h-14"
                        />
                        <div className="min-w-0 flex-1 space-y-0.5">
                          <div className="flex items-center justify-between gap-1.5">
                            <span className="font-mono text-xs font-bold text-[var(--ink)] truncate tabular-nums">
                              {s.usn}
                            </span>
                            <span className={`pill !text-[10px] shrink-0 ${s.has_photo ? "pill-green" : "pill-neutral"}`}>
                              {s.has_photo ? "Photo" : "No Photo"}
                            </span>
                          </div>
                          <div className="text-xs font-semibold text-[var(--ink)] truncate">{s.name}</div>
                          {s.email && (
                            <div className="text-[11px] text-[var(--muted)] truncate">{s.email}</div>
                          )}
                          {Array.isArray(s.courses) && s.courses.length > 0 && (
                            <div className="flex flex-wrap gap-1 pt-1">
                              {s.courses.map((code) => (
                                <span key={code} className="pill pill-lilac font-mono !text-[10px] !py-0.5">
                                  {code}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      </div>

                      {errMsg && (
                        <div
                          role="alert"
                          data-testid={`student-photo-error-${s.usn}`}
                          className="p-2 rounded-lg bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-[11px] font-medium"
                        >
                          {errMsg}
                        </div>
                      )}

                      <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-[var(--border)]">
                        <input
                          ref={(el) => {
                            studentPhotoInputRefs.current[s.usn] = el;
                          }}
                          data-testid={`student-photo-input-${s.usn}`}
                          type="file"
                          accept=".jpg,.jpeg,.png,.webp"
                          aria-label={`Upload photo for ${s.usn}`}
                          className="hidden"
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            e.target.value = "";
                            if (f) handleStudentPhotoUpload(s.usn, f);
                          }}
                        />
                        <button
                          type="button"
                          data-testid={`student-photo-upload-btn-${s.usn}`}
                          disabled={busy}
                          onClick={() => studentPhotoInputRefs.current[s.usn]?.click()}
                          className="btn-outline flex-1 !min-h-[34px] !py-1 !px-3 !text-[11px]"
                        >
                          <IconUpload className="w-3 h-3" />
                          <span>{busy ? "Saving..." : s.has_photo ? "Replace Photo" : "Upload Photo"}</span>
                        </button>
                        {s.has_photo && (
                          <button
                            type="button"
                            data-testid={`student-photo-delete-btn-${s.usn}`}
                            disabled={busy}
                            onClick={() => handleStudentPhotoDelete(s.usn)}
                            className="btn-outline !min-h-[34px] !py-1 !px-2.5 !text-[11px] !text-[var(--pink-err-ink)]"
                          >
                            Remove
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Compact Folder Grid (066-137) */}
          <section className="space-y-3 min-w-0" aria-label="Credential Folders">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <IconFolderLock className="w-4 h-4 text-[var(--accent)]" />
                <h2 className="text-[18px] font-semibold tracking-[-0.015em] text-[var(--ink)] tabular-nums">
                  Credential Folders ({prefix}066–{prefix}137)
                </h2>
              </div>
              <span className="text-[11px] text-[var(--muted)] font-mono tabular-nums">
                {filteredFolders.length} / {folders.length || 72}
              </span>
            </div>

            {loadingFolders && folders.length === 0 ? (
              <div className="editorial-card p-8 text-center text-xs text-[var(--muted)]">
                Loading student folders (066–137)...
              </div>
            ) : filteredFolders.length === 0 ? (
              <div className="editorial-card p-8 text-center text-xs text-[var(--muted)]">
                No student credential folders match your current search or filter.
              </div>
            ) : (
              <div
                data-testid="folders-grid"
                className="grid grid-cols-2 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 gap-2.5"
              >
                {filteredFolders.map((f) => {
                  const counts = f.counts || { aadhaar: 0, photos: 0, documents: 0, total: 0 };
                  const hasFiles = counts.total > 0;
                  const hasFolderPhoto = Boolean(f.photo_url || counts.photos > 0);
                  return (
                    <button
                      key={f.usn}
                      type="button"
                      data-testid={`folder-card-${f.usn}`}
                      aria-label={`Open folder ${f.usn}`}
                      onClick={() => openFolder(f.usn)}
                      className={`editorial-card editorial-card-interactive p-3 text-left flex flex-col justify-between gap-2 min-w-0 w-full ${
                        hasFiles ? "!border-[var(--border-strong)]" : ""
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1.5 w-full">
                        <StudentPhotoThumb
                          usn={f.usn}
                          name={f.student_name}
                          hasPhoto={hasFolderPhoto}
                          photoUrl={
                            f.photo_url ||
                            (counts.photos > 0
                              ? `/api/student-credentials/students/${encodeURIComponent(f.usn)}/photo`
                              : null)
                          }
                          photoCredentialId={f.photo_credential_id}
                          photoUpdatedAt={f.photo_updated_at}
                          sizeClass="w-8 h-8"
                          photoTestId={`folder-photo-${f.usn}`}
                          placeholderTestId={`folder-photo-placeholder-${f.usn}`}
                        />
                        <span className="font-mono text-[11px] font-bold text-[var(--ink)] tabular-nums">
                          {f.roll_number}
                        </span>
                      </div>

                      <div className="min-w-0 w-full">
                        <div className="font-mono text-[11px] font-semibold text-[var(--ink)] truncate tabular-nums">
                          {f.usn}
                        </div>
                        <div className="text-[11px] text-[var(--muted)] truncate">
                          {f.student_name || `Slot ${f.roll_number}`}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-1 font-mono text-[10px] tabular-nums">
                        <span
                          className={`px-1.5 py-0.5 rounded ${
                            counts.aadhaar > 0
                              ? "bg-[var(--mint-bg)] text-[var(--mint-ink)] font-semibold"
                              : "bg-[var(--bg-soft)] text-[var(--muted)]"
                          }`}
                          title="Aadhaar files"
                        >
                          A:{counts.aadhaar}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 rounded ${
                            counts.photos > 0
                              ? "bg-[var(--mint-bg)] text-[var(--mint-ink)] font-semibold"
                              : "bg-[var(--bg-soft)] text-[var(--muted)]"
                          }`}
                          title="Photo files"
                        >
                          P:{counts.photos}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 rounded ${
                            counts.documents > 0
                              ? "bg-[var(--mint-bg)] text-[var(--mint-ink)] font-semibold"
                              : "bg-[var(--bg-soft)] text-[var(--muted)]"
                          }`}
                          title="Document files"
                        >
                          D:{counts.documents}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      )}

      {/* Authenticated File Preview Modal */}
      {preview && (
        <div
          data-testid="preview-modal"
          role="dialog"
          aria-modal="true"
          aria-label={`Preview ${preview.filename}`}
          className="fixed inset-0 z-50 bg-black/45 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) closePreview();
          }}
        >
          <div className="editorial-card w-full max-w-4xl max-h-[90dvh] flex flex-col overflow-hidden animate-reveal shadow-float">
            <div className="px-4 py-3 border-b border-[var(--border)] bg-[var(--bg-material-thick)] flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="font-semibold text-sm text-[var(--ink)] truncate">{preview.filename}</div>
                <div className="font-mono text-[10px] text-[var(--muted)]">{preview.mimeType}</div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() =>
                    handleDownload({
                      download_url: preview.downloadUrl,
                      original_filename: preview.filename,
                    })
                  }
                  className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs"
                >
                  <IconDownload className="w-3.5 h-3.5" />
                  <span>Download</span>
                </button>
                <button
                  type="button"
                  data-testid="close-preview-btn"
                  onClick={closePreview}
                  className="btn-ink !min-h-[34px] !py-1 !px-3 !text-xs"
                >
                  <IconX className="w-3.5 h-3.5" />
                  <span>Close</span>
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-auto p-4 bg-[var(--bg-soft)] flex items-center justify-center min-h-[300px]">
              {preview.mimeType.startsWith("image/") ? (
                <img
                  src={preview.url}
                  alt={preview.filename}
                  className="max-w-full max-h-[68dvh] object-contain rounded-lg shadow-sm"
                />
              ) : preview.mimeType === "application/pdf" ? (
                <iframe
                  title={preview.filename}
                  src={preview.url}
                  className="w-full h-[68dvh] rounded-lg border border-[var(--border)] bg-white"
                />
              ) : preview.textContent !== null ? (
                <pre className="w-full max-h-[68dvh] overflow-auto p-4 rounded-xl bg-[var(--bg-surface)] text-[var(--ink)] border border-[var(--border)] text-xs font-mono whitespace-pre-wrap break-words">
                  {preview.textContent}
                </pre>
              ) : (
                <div className="text-center space-y-3 py-8">
                  <p className="text-xs text-[var(--muted)]">
                    Inline preview is not available for <span className="font-mono">{preview.mimeType}</span>.
                  </p>
                  <button
                    type="button"
                    onClick={() =>
                      handleDownload({
                        download_url: preview.downloadUrl,
                        original_filename: preview.filename,
                      })
                    }
                    className="btn-primary !text-xs"
                  >
                    <IconDownload className="w-3.5 h-3.5" />
                    <span>Download {preview.filename}</span>
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
