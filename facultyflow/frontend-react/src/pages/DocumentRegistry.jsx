import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, downloadBlob, getUser } from "../api";
import {
  IconChevronLeft,
  IconDatabase,
  IconDownload,
  IconEye,
  IconFolderLock,
  IconRefresh,
  IconSearch,
  IconX,
} from "../components/Icons";
import { Toast } from "../components/Toast";
import { isCredentialAuthorized, toApiPath } from "./StudentCredentials";

const CATEGORY_OPTIONS = [
  { id: "all", label: "All Sections" },
  { id: "aadhaar", label: "Aadhaar Card" },
  { id: "photos", label: "Photos" },
  { id: "documents", label: "Documents" },
];

const CATEGORY_META = {
  aadhaar: { label: "Aadhaar", badgeClass: "pill-lilac" },
  photos: { label: "Photos", badgeClass: "pill-green" },
  documents: { label: "Documents", badgeClass: "pill-amber" },
};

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

export default function DocumentRegistry() {
  const user = getUser();
  const authorized = isCredentialAuthorized(user);
  const navigate = useNavigate();

  const [records, setRecords] = useState([]);
  const [summary, setSummary] = useState({
    total_records: 0,
    total_bytes: 0,
    unique_students: 0,
    counts: { aadhaar: 0, photos: 0, documents: 0, total: 0 },
  });
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("all");
  const [busyId, setBusyId] = useState(null);

  const [preview, setPreview] = useState(null);
  const previewUrlRef = useRef(null);
  const [toast, setToast] = useState({ msg: "", type: "success" });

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

  const fetchRecords = useCallback(async () => {
    if (!authorized) return;
    setLoading(true);
    setLoadError("");
    try {
      const data = await api("/student-credentials/records");
      setRecords(Array.isArray(data?.records) ? data.records : []);
      setSummary({
        total_records: Number(data?.total_records || 0),
        total_bytes: Number(data?.total_bytes || 0),
        unique_students: Number(data?.unique_students || 0),
        counts: data?.counts || { aadhaar: 0, photos: 0, documents: 0, total: 0 },
      });
    } catch (err) {
      setLoadError(err.message || "Failed to load document registry.");
    } finally {
      setLoading(false);
    }
  }, [authorized]);

  useEffect(() => {
    if (!authorized) return;
    fetchRecords();
  }, [authorized, fetchRecords]);

  const filteredRecords = useMemo(() => {
    const q = search.trim().toLowerCase();
    return records.filter((rec) => {
      if (category !== "all" && rec.category !== category) return false;
      if (!q) return true;
      const haystack = [
        rec.usn,
        rec.roll_number,
        rec.student_name,
        rec.original_filename,
        rec.label,
        rec.file_type,
        rec.file_path,
        rec.uploaded_by_name,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [records, search, category]);

  const handlePreview = async (item) => {
    if (!authorized) return;
    setBusyId(item.credential_id);
    try {
      const viewPath = toApiPath(item.view_url || `/api/student-credentials/files/${item.credential_id}/view`);
      const res = await api(viewPath, { rawResponse: true });
      const blob = await res.blob();
      const mime = item.mime_type || item.file_type || blob.type || "application/octet-stream";

      revokePreviewUrl();
      if (mime.startsWith("text/")) {
        const textContent = await blob.text();
        setPreview({
          url: null,
          filename: item.original_filename,
          mimeType: mime,
          textContent,
          item,
        });
      } else {
        const url = URL.createObjectURL(blob);
        previewUrlRef.current = url;
        setPreview({
          url,
          filename: item.original_filename,
          mimeType: mime,
          textContent: null,
          item,
        });
      }
    } catch (err) {
      setToast({ msg: err.message || "Preview failed", type: "error" });
    } finally {
      setBusyId(null);
    }
  };

  const handleDownload = async (item) => {
    if (!authorized) return;
    setBusyId(item.credential_id);
    try {
      const dlPath = toApiPath(item.download_url || `/api/student-credentials/files/${item.credential_id}/download`);
      await downloadBlob(dlPath, item.original_filename || `credential-${item.credential_id}`);
    } catch (err) {
      setToast({ msg: err.message || "Download failed", type: "error" });
    } finally {
      setBusyId(null);
    }
  };

  if (!authorized) {
    return (
      <div className="max-w-3xl mx-auto p-6">
        <div role="alert" className="editorial-card p-6 space-y-3" data-testid="registry-access-denied">
          <span className="pill pill-red">Access Denied</span>
          <h1 className="text-[24px] font-semibold tracking-tight text-[var(--ink)]">Document Registry Restricted</h1>
          <p className="text-sm text-[var(--muted)] leading-relaxed">
            Only HOD, Admin, and Faculty users are authorized to view stored student document records.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6 animate-reveal min-w-0" data-testid="document-registry-page">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      {/* Header & Summary */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[24px] sm:text-[28px] font-semibold tracking-[-0.025em] leading-[1.15] text-[var(--ink)]">
            Document Registry
          </h1>
          <p className="text-xs text-[var(--muted)] mt-1 tabular-nums">
            Centralized database index of all uploaded Aadhaar cards, photos, and student documents (USNs 066–137)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="pill pill-neutral font-mono tabular-nums" data-testid="registry-total-records">
            {summary.total_records} Records
          </span>
          <span className="pill pill-lilac font-mono tabular-nums" data-testid="registry-unique-students">
            {summary.unique_students} Students
          </span>
          <span className="pill pill-green font-mono tabular-nums">
            {summary.counts?.aadhaar || 0} Aadhaar
          </span>
          <span className="pill pill-amber font-mono tabular-nums">
            {summary.counts?.photos || 0} Photos
          </span>
          <span className="pill pill-neutral font-mono tabular-nums">
            {summary.counts?.documents || 0} Docs
          </span>
          <span className="pill pill-neutral font-mono tabular-nums">
            {formatBytes(summary.total_bytes)}
          </span>
        </div>
      </div>

      {loadError && (
        <div
          role="alert"
          className="p-3.5 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs font-medium flex flex-wrap items-center justify-between gap-2"
        >
          <span>{loadError}</span>
          <button type="button" onClick={fetchRecords} className="btn-outline !min-h-[30px] !py-1 !px-3 !text-xs">
            Retry
          </button>
        </div>
      )}

      {/* Search & Filter Toolbar */}
      <div className="editorial-card p-3.5 sm:p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2.5 w-full lg:w-auto lg:flex-1 min-w-0">
          <div className="relative w-full sm:w-auto sm:min-w-[240px] sm:max-w-md min-w-0">
            <IconSearch className="w-3.5 h-3.5 text-[var(--muted)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="search"
              data-testid="registry-search-input"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search USN, student name, filename, label, or uploader..."
              aria-label="Search document records"
              className="field-input !pl-8 !min-h-[36px] !py-1.5 !text-xs w-full"
            />
          </div>
          <div className="flex items-center gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] max-w-full overflow-x-auto no-scrollbar">
            {CATEGORY_OPTIONS.map((opt) => {
              const active = category === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  data-testid={`registry-filter-${opt.id}`}
                  onClick={() => setCategory(opt.id)}
                  className={`shrink-0 px-3 py-1.5 rounded-full text-xs transition-all cursor-pointer whitespace-nowrap border ${
                    active
                      ? "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border)] shadow-sm font-semibold"
                      : "border-transparent text-[var(--muted)] font-medium hover:text-[var(--ink)]"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-end lg:justify-start gap-2 w-full sm:w-auto shrink-0">
          <button
            type="button"
            onClick={() => navigate("/credentials")}
            className="btn-outline !min-h-[36px] !py-1 !px-3.5 !text-xs"
          >
            <IconChevronLeft className="w-3.5 h-3.5" />
            <span>Student Folders</span>
          </button>
          <button
            type="button"
            onClick={fetchRecords}
            disabled={loading}
            className="btn-outline !min-h-[36px] !py-1 !px-3.5 !text-xs"
          >
            <IconRefresh className="w-3.5 h-3.5" />
            <span>{loading ? "Refreshing..." : "Refresh"}</span>
          </button>
        </div>
      </div>

      {/* Records List */}
      {loading && records.length === 0 ? (
        <div className="editorial-card p-8 text-center text-xs text-[var(--muted)]">
          Loading document registry...
        </div>
      ) : filteredRecords.length === 0 ? (
        <div className="editorial-card p-8 text-center space-y-2" data-testid="registry-empty">
          <div className="w-10 h-10 rounded-xl bg-[var(--bg-soft)] border border-[var(--border)] mx-auto flex items-center justify-center text-[var(--muted)]">
            <IconDatabase className="w-5 h-5" />
          </div>
          <div className="text-sm font-semibold text-[var(--ink)]">
            {records.length === 0 ? "No documents uploaded yet" : "No matching document records"}
          </div>
          <p className="text-xs text-[var(--muted)] max-w-md mx-auto text-pretty">
            {records.length === 0
              ? "Open a student folder in Student Credentials to upload Aadhaar cards, photos, or documents."
              : "Try clearing the search query or switching the section filter."}
          </p>
        </div>
      ) : (
        <>
          {/* Desktop / Tablet Table */}
          <div className="hidden md:block editorial-card overflow-x-auto max-h-[600px] overflow-y-auto">
            <table className="data-table" data-testid="registry-table">
              <thead>
                <tr>
                  <th>Student / USN</th>
                  <th>Section</th>
                  <th>Document &amp; Label</th>
                  <th>Type &amp; Size</th>
                  <th>Storage Path</th>
                  <th>Uploaded By &amp; Time</th>
                  <th className="text-right">Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredRecords.map((rec) => {
                  const meta = CATEGORY_META[rec.category] || { label: rec.category, badgeClass: "pill-neutral" };
                  const isBusy = busyId === rec.credential_id;
                  return (
                    <tr key={rec.credential_id} data-testid={`registry-row-${rec.credential_id}`}>
                      <td className="align-top">
                        <div className="font-mono font-semibold text-[var(--ink)] tabular-nums">{rec.usn}</div>
                        <div className="text-[11px] text-[var(--muted)] tabular-nums">
                          {rec.student_name || `Roll ${rec.roll_number}`}
                        </div>
                      </td>
                      <td className="align-top">
                        <span className={`pill ${meta.badgeClass}`}>{meta.label}</span>
                      </td>
                      <td className="align-top max-w-[220px]">
                        <div className="font-medium text-[var(--ink)] truncate" title={rec.original_filename}>
                          {rec.original_filename}
                        </div>
                        {rec.label && (
                          <div className="text-[11px] text-[var(--muted)] truncate" title={rec.label}>
                            Label: {rec.label}
                          </div>
                        )}
                      </td>
                      <td className="align-top font-mono text-[11px] tabular-nums">
                        <div>{rec.file_type}</div>
                        <div className="text-[var(--muted)]">{formatBytes(rec.file_size)}</div>
                      </td>
                      <td className="align-top font-mono text-[11px] max-w-[220px] tabular-nums">
                        <div className="truncate text-[var(--ink-body)]" title={rec.file_path}>
                          {rec.file_path}
                        </div>
                        <div className="text-[10px] text-[var(--muted)]">
                          SHA-256: {String(rec.sha256 || "").slice(0, 12)}…
                        </div>
                      </td>
                      <td className="align-top text-[11px] tabular-nums">
                        <div className="font-medium text-[var(--ink)]">{rec.uploaded_by_name}</div>
                        <div className="text-[var(--muted)]">{formatTimestamp(rec.uploaded_at)}</div>
                      </td>
                      <td className="align-top text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handlePreview(rec)}
                            className="btn-outline !min-h-[30px] !py-0.5 !px-2.5 !text-[11px]"
                          >
                            <IconEye className="w-3 h-3" />
                            <span>View</span>
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleDownload(rec)}
                            className="btn-outline !min-h-[30px] !py-0.5 !px-2.5 !text-[11px]"
                          >
                            <IconDownload className="w-3 h-3" />
                            <span>Download</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => navigate(`/credentials?usn=${encodeURIComponent(rec.usn)}`)}
                            className="btn-outline !min-h-[30px] !py-0.5 !px-2.5 !text-[11px]"
                          >
                            <IconFolderLock className="w-3 h-3" />
                            <span>Folder</span>
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {/* Mobile Card Layout */}
          <div className="grid grid-cols-1 gap-3 md:hidden" data-testid="registry-mobile-list">
            {filteredRecords.map((rec) => {
              const meta = CATEGORY_META[rec.category] || { label: rec.category, badgeClass: "pill-neutral" };
              const isBusy = busyId === rec.credential_id;
              return (
                <div key={rec.credential_id} className="editorial-card p-3.5 space-y-2 text-xs min-w-0">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <span className="font-mono font-semibold text-[var(--ink)] tabular-nums">{rec.usn}</span>
                      <div className="text-[11px] text-[var(--muted)] truncate">
                        {rec.student_name || `Roll ${rec.roll_number}`}
                      </div>
                    </div>
                    <span className={`pill shrink-0 ${meta.badgeClass}`}>{meta.label}</span>
                  </div>
                  <div className="font-medium text-[var(--ink)] break-all">{rec.original_filename}</div>
                  {rec.label && <div className="text-[11px] text-[var(--muted)]">Label: {rec.label}</div>}
                  <div className="font-mono text-[11px] text-[var(--muted)] break-all">{rec.file_path}</div>
                  <div className="text-[11px] text-[var(--muted)] tabular-nums">
                    {rec.file_type} • {formatBytes(rec.file_size)} • By {rec.uploaded_by_name} on {formatTimestamp(rec.uploaded_at)}
                  </div>
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handlePreview(rec)}
                      className="btn-outline !min-h-[32px] !py-0.5 !px-2.5 !text-[11px]"
                    >
                      <IconEye className="w-3 h-3" />
                      <span>View</span>
                    </button>
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleDownload(rec)}
                      className="btn-outline !min-h-[32px] !py-0.5 !px-2.5 !text-[11px]"
                    >
                      <IconDownload className="w-3 h-3" />
                      <span>Download</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => navigate(`/credentials?usn=${encodeURIComponent(rec.usn)}`)}
                      className="btn-outline !min-h-[32px] !py-0.5 !px-2.5 !text-[11px]"
                    >
                      <IconFolderLock className="w-3 h-3" />
                      <span>Open Folder</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}

      {/* Preview Modal */}
      {preview && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Preview ${preview.filename}`}
          className="fixed inset-0 z-50 bg-black/45 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) closePreview();
          }}
        >
          <div className="editorial-card max-w-4xl w-full max-h-[90dvh] flex flex-col overflow-hidden animate-reveal shadow-float">
            <div className="px-4 py-3 border-b border-[var(--border)] bg-[var(--bg-material-thick)] flex items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="font-semibold text-sm text-[var(--ink)] truncate">{preview.filename}</div>
                <div className="font-mono text-[11px] text-[var(--muted)] tabular-nums">
                  {preview.item?.usn} • {preview.mimeType}
                </div>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => handleDownload(preview.item)}
                  className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs"
                >
                  <IconDownload className="w-3.5 h-3.5" />
                  <span>Download</span>
                </button>
                <button
                  type="button"
                  onClick={closePreview}
                  className="btn-ink !min-h-[34px] !py-1 !px-3 !text-xs"
                >
                  <IconX className="w-3.5 h-3.5" />
                  <span>Close</span>
                </button>
              </div>
            </div>
            <div className="p-4 overflow-auto flex-1 bg-[var(--bg-soft)] flex items-center justify-center min-h-[280px]">
              {preview.textContent !== null ? (
                <pre className="w-full text-xs font-mono whitespace-pre-wrap break-words bg-[var(--bg-surface)] text-[var(--ink)] p-4 rounded-xl border border-[var(--border)] max-h-[68dvh] overflow-auto">
                  {preview.textContent}
                </pre>
              ) : preview.mimeType.startsWith("image/") ? (
                <img src={preview.url} alt={preview.filename} className="max-h-[68dvh] max-w-full rounded-lg object-contain" />
              ) : preview.mimeType === "application/pdf" ? (
                <iframe
                  title={preview.filename}
                  src={preview.url}
                  className="w-full h-[68dvh] rounded-lg border border-[var(--border)] bg-white"
                />
              ) : (
                <div className="text-center space-y-3 p-6">
                  <p className="text-xs text-[var(--muted)]">
                    Inline browser preview is not available for <span className="font-mono">{preview.mimeType}</span>.
                  </p>
                  <button type="button" onClick={() => handleDownload(preview.item)} className="btn-primary text-xs">
                    <IconDownload className="w-3.5 h-3.5" />
                    <span>Download File</span>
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
