import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { IconAlertTriangle, IconCheckCircle, IconRefresh, IconSend, IconShield } from "./Icons";

const base = "/parent-notifications";
const actions = {
  marks_report: "Individual marks report",
  absence: "Recorded class absence",
  low_attendance: "Low-attendance warning",
  progress: "Academic progress report",
};
const kinds = {
  absence: "Class absence",
  low_attendance: "Low attendance",
  marks_report: "Marks report",
  performance: "Performance update",
  intervention: "Academic intervention",
  custom: "Faculty request",
};

function deliveryPillClass(status) {
  const s = (status || "").toLowerCase();
  if (["sent", "delivered", "read"].includes(s)) return "pill pill-green";
  if (["failed", "rejected", "undeliverable", "error"].includes(s)) return "pill pill-red";
  if (["queued", "pending", "accepted"].includes(s)) return "pill pill-amber";
  return "pill pill-neutral";
}

function createRequestKey() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

function formatTimestamp(value) {
  if (!value) return "—";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "—" : parsed.toLocaleString();
}

export default function ParentNotifications({ courseId, students, isAdmin }) {
  const [selection, setSelection] = useState("");
  const studentId = students.some((s) => String(s.student_id) === selection)
    ? selection
    : String(students[0]?.student_id || "");
  const [action, setAction] = useState("marks_report");
  const [date, setDate] = useState("");
  const [period, setPeriod] = useState("");
  const [history, setHistory] = useState([]);
  const [guardians, setGuardians] = useState([]);
  const [refresh, setRefresh] = useState(0);
  const [feedback, setFeedback] = useState(null);
  const [pending, setPending] = useState(false);
  const lastRequest = useRef(null);

  useEffect(() => {
    if (!courseId) return;
    let current = true;
    api(`${base}/courses/${courseId}/history`)
      .then((rows) => {
        if (current) setHistory(rows);
      })
      .catch((e) => {
        if (current) setFeedback({ error: true, text: e.message });
      });
    return () => {
      current = false;
    };
  }, [courseId, refresh]);

  useEffect(() => {
    setGuardians([]);
    if (!isAdmin || !studentId) return;
    let current = true;
    api(`${base}/students/${studentId}/guardians`)
      .then((rows) => {
        if (current) setGuardians(rows);
      })
      .catch((e) => {
        if (current) setFeedback({ error: true, text: e.message });
      });
    return () => {
      current = false;
    };
  }, [isAdmin, studentId, refresh]);

  async function submit(operation) {
    setPending(true);
    setFeedback(null);
    try {
      setFeedback({ text: await operation() });
      setRefresh((value) => value + 1);
    } catch (e) {
      setFeedback({ error: true, text: e.message });
    } finally {
      setPending(false);
    }
  }

  function queue(event) {
    event.preventDefault();
    const payload = {
      student_id: Number(studentId),
      action,
      ...(action === "absence" && {
        class_date: date || null,
        period: period ? Number(period) : null,
      }),
    };
    const fingerprint = JSON.stringify(payload);
    if (lastRequest.current?.fingerprint !== fingerprint) {
      lastRequest.current = { fingerprint, key: createRequestKey() };
    }
    const route = action === "marks_report" ? "marks-report" : "request";
    submit(async () => {
      const result = await api(`${base}/courses/${courseId}/${route}`, {
        method: "POST",
        body: { ...payload, request_key: lastRequest.current.key },
      });
      lastRequest.current = null;
      if (result.duplicate) return "This request was already recorded.";
      return result.queued
        ? `Queued ${result.queued} WhatsApp deliveries.`
        : "No new deliveries for eligible guardians.";
    });
  }

  function saveGuardian(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    submit(async () => {
      await api(`${base}/students/${studentId}/guardians`, {
        method: "PUT",
        body: {
          guardian_name: data.get("guardian_name"),
          phone: data.get("phone").trim(),
          consent_reference: data.get("consent_reference"),
          allow_marks: data.has("allow_marks"),
        },
      });
      form.reset();
      return "Guardian consent saved.";
    });
  }

  if (!courseId) {
    return (
      <div className="editorial-card p-5 text-sm text-[var(--muted)]">
        Select a course to manage parent WhatsApp notifications.
      </div>
    );
  }

  return (
    <section aria-label="Parent WhatsApp notifications" className="space-y-4 text-sm">
      <div className="editorial-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-[18px] font-semibold tracking-tight text-[var(--ink)]">Parent WhatsApp</h2>
            <p className="text-xs text-[var(--muted)] mt-0.5">
              Queue verified academic updates and attendance notices for opted-in guardians.
            </p>
          </div>
        </div>

        {feedback && (
          <p
            role={feedback.error ? "alert" : "status"}
            className={`p-3 rounded-xl border text-xs font-medium flex items-center gap-2 ${
              feedback.error
                ? "bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border-[var(--pink-err-ink)]/25"
                : "bg-[var(--mint-bg)] text-[var(--mint-ink)] border-[var(--mint-ink)]/25"
            }`}
          >
            {feedback.error ? (
              <IconAlertTriangle className="w-4 h-4 shrink-0" />
            ) : (
              <IconCheckCircle className="w-4 h-4 shrink-0" />
            )}
            <span>{feedback.text}</span>
          </p>
        )}

        <div className="editorial-soft p-4 space-y-4">
          <label className="block max-w-sm space-y-1.5 text-xs font-semibold text-[var(--ink-body)]">
            <span>Student</span>
            <select
              className="field-select"
              value={studentId}
              disabled={pending || !students.length}
              onChange={(event) => setSelection(event.target.value)}
            >
              {!students.length && <option value="">No enrolled students</option>}
              {students.map((student) => (
                <option key={student.student_id} value={student.student_id}>
                  {student.name} ({student.usn})
                </option>
              ))}
            </select>
          </label>

          <form onSubmit={queue} className="flex flex-wrap items-end gap-3">
            <label className="space-y-1.5 text-xs font-semibold text-[var(--ink-body)] min-w-[220px] flex-1 sm:flex-initial">
              <span>Notification</span>
              <select
                className="field-select"
                value={action}
                onChange={(event) => setAction(event.target.value)}
              >
                {Object.entries(actions).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>

            {action === "absence" && (
              <>
                <label className="space-y-1.5 text-xs font-semibold text-[var(--ink-body)]">
                  <span>Class date (defaults to today)</span>
                  <input
                    className="field-input"
                    type="date"
                    value={date}
                    onChange={(event) => setDate(event.target.value)}
                  />
                </label>
                <label className="space-y-1.5 text-xs font-semibold text-[var(--ink-body)] w-32">
                  <span>Period (if needed)</span>
                  <input
                    className="field-input tabular-nums"
                    type="number"
                    min="1"
                    value={period}
                    onChange={(event) => setPeriod(event.target.value)}
                  />
                </label>
              </>
            )}

            <button type="submit" className="btn-primary" disabled={!studentId || pending}>
              <IconSend className="w-3.5 h-3.5" />
              <span>Queue for guardians</span>
            </button>
          </form>
        </div>
      </div>

      {isAdmin && studentId && (
        <div className="editorial-card p-5 space-y-4">
          <div className="flex items-center gap-2">
            <IconShield className="w-4 h-4 text-[var(--accent)]" />
            <h3 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">Guardian consent</h3>
          </div>

          {guardians.length > 0 && (
            <ul className="space-y-2">
              {guardians.map((guardian) => (
                <li
                  key={guardian.link_id}
                  className="editorial-soft px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-3"
                >
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-semibold text-[var(--ink)]">{guardian.guardian_name}</span>
                    <span className="font-mono text-[var(--muted)]">({guardian.phone})</span>
                    <span className={guardian.live_consent ? "pill pill-green" : "pill pill-neutral"}>
                      {guardian.live_consent
                        ? guardian.allow_marks
                          ? "Live consent with marks"
                          : "Live consent"
                        : "Inactive"}
                    </span>
                  </div>
                  {guardian.live_consent && (
                    <button
                      type="button"
                      className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs"
                      disabled={pending}
                      onClick={() =>
                        submit(async () => {
                          await api(`${base}/guardians/${guardian.link_id}/revoke`, { method: "POST" });
                          return "Guardian consent revoked.";
                        })
                      }
                    >
                      Revoke consent
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}

          <form onSubmit={saveGuardian} key={studentId} className="space-y-3 max-w-lg pt-1">
            <label className="block space-y-1.5 text-xs font-semibold text-[var(--ink-body)]">
              <span>Guardian name</span>
              <input className="field-input" name="guardian_name" required maxLength="100" />
            </label>
            <label className="block space-y-1.5 text-xs font-semibold text-[var(--ink-body)]">
              <span>WhatsApp number with country code</span>
              <input className="field-input font-mono" name="phone" type="tel" required maxLength="16" />
            </label>
            <label className="block space-y-1.5 text-xs font-semibold text-[var(--ink-body)]">
              <span>Consent record reference</span>
              <input
                className="field-input"
                name="consent_reference"
                required
                minLength="3"
                maxLength="75"
              />
            </label>
            <label className="flex items-start gap-2.5 text-xs text-[var(--ink-body)] cursor-pointer select-none pt-1">
              <input type="checkbox" required className="mt-0.5 rounded accent-[var(--accent)]" />
              <span>I verified this number and recorded the guardian’s WhatsApp opt-in.</span>
            </label>
            <label className="flex items-start gap-2.5 text-xs text-[var(--ink-body)] cursor-pointer select-none">
              <input name="allow_marks" type="checkbox" className="mt-0.5 rounded accent-[var(--accent)]" />
              <span>Guardian agreed to receive marks.</span>
            </label>
            <div className="pt-1">
              <button type="submit" className="btn-ink" disabled={pending}>
                Save guardian consent
              </button>
            </div>
          </form>
        </div>
      )}

      <div className="editorial-card p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[15px] font-semibold tracking-tight text-[var(--ink)]">Recent deliveries</h3>
          <button
            type="button"
            className="btn-outline !min-h-[34px] !py-1 !px-3 !text-xs"
            onClick={() => setRefresh((value) => value + 1)}
          >
            <IconRefresh className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
        </div>

        {history.length ? (
          <div className="overflow-x-auto rounded-xl border border-[var(--border)]">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Notification</th>
                  <th>Status</th>
                  <th>Queued</th>
                </tr>
              </thead>
              <tbody>
                {history.map((row) => (
                  <tr key={row.id}>
                    <td className="font-medium">
                      {students.find((s) => s.student_id === row.student_id)?.name || row.student_id}
                    </td>
                    <td className="text-[var(--ink-body)]">
                      {row.kind === "custom"
                        ? actions[row.purpose] || row.purpose || "Faculty request"
                        : kinds[row.kind] || row.kind || "Notification"}
                    </td>
                    <td>
                      <span className={deliveryPillClass(row.status)}>
                        {row.status}
                        {row.failure ? ` · ${row.failure.replaceAll("_", " ")}` : ""}
                      </span>
                    </td>
                    <td className="text-xs text-[var(--muted)] tabular-nums whitespace-nowrap">
                      {formatTimestamp(row.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-xs text-[var(--muted)] py-2">No deliveries recorded for this course.</p>
        )}
      </div>
    </section>
  );
}
