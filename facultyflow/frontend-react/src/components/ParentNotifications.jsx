import { useEffect, useRef, useState } from "react";
import { api } from "../api";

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

export default function ParentNotifications({ courseId, students, isAdmin }) {
  const [selection, setSelection] = useState("");
  const studentId = students.some((s) => String(s.student_id) === selection)
    ? selection : String(students[0]?.student_id || "");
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
      .then((rows) => { if (current) setHistory(rows); })
      .catch((e) => { if (current) setFeedback({ error: true, text: e.message }); });
    return () => { current = false; };
  }, [courseId, refresh]);

  useEffect(() => {
    setGuardians([]);
    if (!isAdmin || !studentId) return;
    let current = true;
    api(`${base}/students/${studentId}/guardians`)
      .then((rows) => { if (current) setGuardians(rows); })
      .catch((e) => { if (current) setFeedback({ error: true, text: e.message }); });
    return () => { current = false; };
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
      lastRequest.current = { fingerprint, key: crypto.randomUUID() };
    }
    const route = action === "marks_report" ? "marks-report" : "request";
    submit(async () => {
      const result = await api(`${base}/courses/${courseId}/${route}`, {
        method: "POST",
        body: { ...payload, request_key: lastRequest.current.key },
      });
      lastRequest.current = null;
      if (result.duplicate) return "This request was already recorded.";
      return result.queued ? `Queued ${result.queued} WhatsApp deliveries.` : "No new deliveries for eligible guardians.";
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

  if (!courseId) return <p>Select a course to manage parent WhatsApp notifications.</p>;

  return (
    <section aria-label="Parent WhatsApp notifications" className="space-y-4 text-sm">
      <div className="editorial-card p-4 space-y-4">
        <h2 className="font-serif-display text-xl">Parent WhatsApp</h2>
        {feedback && <p role={feedback.error ? "alert" : "status"}>{feedback.text}</p>}
        <label className="block max-w-sm">
          Student
          <select className="field-input" value={studentId} disabled={pending || !students.length}
            onChange={(event) => setSelection(event.target.value)}>
            {!students.length && <option value="">No enrolled students</option>}
            {students.map((student) => <option key={student.student_id} value={student.student_id}>{student.name} ({student.usn})</option>)}
          </select>
        </label>
        <form onSubmit={queue} className="flex flex-wrap items-end gap-3">
          <label>
            Notification
            <select className="field-input" value={action} onChange={(event) => setAction(event.target.value)}>
              {Object.entries(actions).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          {action === "absence" && <>
            <label>Class date (defaults to today)<input className="field-input" type="date" value={date} onChange={(event) => setDate(event.target.value)} /></label>
            <label>Period (if needed)<input className="field-input" type="number" min="1" value={period} onChange={(event) => setPeriod(event.target.value)} /></label>
          </>}
          <button className="btn-ink" disabled={!studentId || pending}>Queue for guardians</button>
        </form>
      </div>

      {isAdmin && studentId && <div className="editorial-card p-4 space-y-3">
        <h3 className="font-serif-display text-lg">Guardian consent</h3>
        <ul className="space-y-2">
          {guardians.map((guardian) => <li key={guardian.link_id} className="flex items-center gap-3">
            <span>{guardian.guardian_name} ({guardian.phone}) · {guardian.live_consent ? (guardian.allow_marks ? "Live consent with marks" : "Live consent") : "Inactive"}</span>
            {guardian.live_consent && <button type="button" className="btn-outline" disabled={pending}
              onClick={() => submit(async () => {
                await api(`${base}/guardians/${guardian.link_id}/revoke`, { method: "POST" });
                return "Guardian consent revoked.";
              })}>Revoke consent</button>}
          </li>)}
        </ul>
        <form onSubmit={saveGuardian} key={studentId} className="space-y-2 max-w-lg">
          <label className="block">Guardian name<input className="field-input" name="guardian_name" required maxLength="100" /></label>
          <label className="block">WhatsApp number with country code<input className="field-input" name="phone" type="tel" required maxLength="16" /></label>
          <label className="block">Consent record reference<input className="field-input" name="consent_reference" required minLength="3" maxLength="75" /></label>
          <label className="block"><input type="checkbox" required /> I verified this number and recorded the guardian’s WhatsApp opt-in.</label>
          <label className="block"><input name="allow_marks" type="checkbox" /> Guardian agreed to receive marks.</label>
          <button className="btn-ink" disabled={pending}>Save guardian consent</button>
        </form>
      </div>}

      <div className="editorial-card overflow-x-auto p-4 space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="font-serif-display text-lg">Recent deliveries</h3>
          <button type="button" className="btn-outline" onClick={() => setRefresh((value) => value + 1)}>Refresh</button>
        </div>
        {history.length ? <table className="w-full text-left">
          <thead><tr><th>Student</th><th>Notification</th><th>Status</th><th>Queued</th></tr></thead>
          <tbody>{history.map((row) => <tr key={row.id} className="border-t border-[var(--border)]">
            <td className="py-2">{students.find((s) => s.student_id === row.student_id)?.name || row.student_id}</td>
            <td>{row.kind === "custom" ? actions[row.purpose] : kinds[row.kind]}</td>
            <td>{row.status}{row.failure ? ` · ${row.failure.replaceAll("_", " ")}` : ""}</td>
            <td>{new Date(row.created_at).toLocaleString()}</td>
          </tr>)}</tbody>
        </table> : <p>No deliveries recorded for this course.</p>}
      </div>
    </section>
  );
}
