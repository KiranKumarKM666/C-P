import { useEffect, useState } from "react";
import { ArcElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, LineElement, PointElement, Tooltip } from "chart.js";
import { Doughnut, Line } from "react-chartjs-2";
import { api } from "../api";
import ThreeDataPrism from "../components/ThreeDataPrism";
import { useCourse } from "../context/CourseContext";

ChartJS.register(ArcElement, CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend);

export default function Deficits() {
  const { selectedCourseId } = useCourse();
  const [flagged, setFlagged] = useState([]);
  const [summary, setSummary] = useState([]);
  const [trend, setTrend] = useState({ labels: [], values: [] });
  const [advisories, setAdvisories] = useState([]);
  const [interventions, setInterventions] = useState([]);

  // Advisory Modal Draft/Edit/Approve
  const [editingAdv, setEditingAdv] = useState(null); // { advisory_id, usn, name, text }
  // Intervention Form
  const [invTarget, setInvTarget] = useState(null);
  const [invAction, setInvAction] = useState("Mentor check-in + remedial assignment");
  const [invAssignee, setInvAssignee] = useState("Class Mentor");
  const [invDue, setInvDue] = useState(() => new Date().toISOString().slice(0, 10));

  // Per-Recipient Channel Composer (Phase 4)
  const [selectedIds, setSelectedIds] = useState([]);
  const [channel, setChannel] = useState("whatsapp");
  const [purpose, setPurpose] = useState("attendance");
  const [recipientType, setRecipientType] = useState("guardian");
  const [customMsg, setCustomMsg] = useState("");
  const [draft, setDraft] = useState(null);
  const [sendResult, setSendResult] = useState(null);

  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  const loadData = async () => {
    if (!selectedCourseId) return;
    try {
      const [defs, sum, tr, advs, invs] = await Promise.all([
        api(`/deficits?course_id=${selectedCourseId}`).catch(() => []),
        api(`/courses/${selectedCourseId}/summary`).catch(() => []),
        api(`/courses/${selectedCourseId}/attendance-trend`).catch(() => ({ labels: [], values: [] })),
        api(`/advisories?course_id=${selectedCourseId}`).catch(() => []),
        api(`/courses/${selectedCourseId}/interventions`).catch(() => []),
      ]);
      setFlagged(defs || []);
      setSummary(sum || []);
      setTrend(tr || { labels: [], values: [] });
      setAdvisories(advs || []);
      setInterventions(invs || []);
    } catch {}
  };

  useEffect(() => {
    loadData();
  }, [selectedCourseId]);

  const generateDraft = async (stu) => {
    setErr("");
    setMsg("");
    try {
      const res = await api("/advisories/generate", {
        method: "POST",
        body: { student_id: stu.student_id, course_id: selectedCourseId },
      });
      setEditingAdv({
        advisory_id: res.advisory_id,
        usn: stu.usn,
        name: stu.name,
        text: res.ai_draft,
      });
      loadData();
    } catch (e) {
      setErr(e.message);
    }
  };

  const approveAdvisory = async (e) => {
    e.preventDefault();
    if (!editingAdv) return;
    setErr("");
    try {
      await api(`/advisories/${editingAdv.advisory_id}/approve`, {
        method: "POST",
        body: { final_message: editingAdv.text },
      });
      setMsg(`Approved advisory for ${editingAdv.usn}. Visible now on Student Portal.`);
      setEditingAdv(null);
      loadData();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const submitIntervention = async (e) => {
    e.preventDefault();
    if (!invTarget) return;
    setErr("");
    try {
      await api("/interventions", {
        method: "POST",
        body: {
          student_id: invTarget.student_id,
          course_id: selectedCourseId,
          issue: (invTarget.reasons || ["Attendance/CIE Risk"]).join("; ").slice(0, 220),
          risk_level: invTarget.risk_level || "Yellow",
          action: invAction,
          assigned_to: invAssignee,
          due_date: invDue,
        },
      });
      setMsg(`Created closed-loop intervention for ${invTarget.usn}.`);
      setInvTarget(null);
      loadData();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const updateIntervention = async (id, patch) => {
    setErr("");
    try {
      await api(`/interventions/${id}`, { method: "PATCH", body: patch });
      loadData();
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleCreateDraft = async (e) => {
    e.preventDefault();
    setErr("");
    setSendResult(null);
    if (!selectedIds.length) return setErr("Select at least one flagged student.");
    try {
      setDraft(
        await api("/messages/drafts", {
          method: "POST",
          body: {
            channel,
            purpose,
            recipient_type: recipientType,
            student_ids: selectedIds,
            message_text: customMsg.trim() || undefined,
          },
        })
      );
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleApproveSend = async () => {
    if (!draft) return;
    setErr("");
    try {
      const res = await api(`/messages/drafts/${draft.campaign_id}/approve-send`, { method: "POST" });
      setSendResult(res);
      setMsg(`Sent/queued campaign (${res.mode}) across ${res.deliveries.length} individual delivery record(s).`);
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const handleRetry = async (deliveryId) => {
    setErr("");
    try {
      const res = await api(`/messages/deliveries/${deliveryId}/retry`, { method: "POST" });
      setSendResult((prev) =>
        prev ? { ...prev, deliveries: prev.deliveries.map((d) => (d.delivery_id === deliveryId ? { ...d, status: res.status } : d)) } : prev
      );
      setMsg(res.retried ? `Retried #${deliveryId}.` : `Already "${res.status}" (deduplicated).`);
    } catch (e2) {
      setErr(e2.message);
    }
  };

  const riskScatterItems = summary.map((s) => ({ label: s.usn, value: s.attendance_pct ?? 0, cie: s.cie_pct ?? 0, risk: s.risk_level }));
  const tierCounts = ["Safe", "Advisory", "Critical"].map((st) => summary.filter((s) => s.attendance_status === st).length);

  return (
    <div className="space-y-6">
      <div>
        <div className="text-xs font-semibold uppercase tracking-wider text-[var(--accent)]">
          3D Risk Matrix • Trend Analytics • Closed-Loop Interventions • Consent-Gated Outreach
        </div>
        <h1 className="text-2xl font-display font-bold mt-1">Deficits, Explainable Advisories & Messaging</h1>
      </div>

      {err && <div className="p-3 rounded-xl bg-[var(--crimson-soft)] text-[var(--crimson)] text-xs font-medium">{err}</div>}
      {msg && <div className="p-3 rounded-xl bg-[var(--emerald-soft)] text-[var(--emerald)] text-xs font-medium">{msg}</div>}

      {/* 3D Risk Scatter + Chart.js Doughnut & Trend */}
      <div className="grid lg:grid-cols-3 gap-5">
        <div className="ff-card p-4">
          <div className="text-xs font-semibold text-[var(--muted)] mb-1">3D Risk Cube (Attendance × CIE × Risk)</div>
          <ThreeDataPrism mode="risk" items={riskScatterItems} height={190} />
        </div>
        <div className="ff-card p-4 flex flex-col items-center">
          <div className="text-xs font-semibold text-[var(--muted)] self-start mb-2">Attendance Tiers</div>
          <div className="w-40 h-40">
            <Doughnut
              data={{
                labels: ["Safe", "Advisory", "Critical"],
                datasets: [{ data: tierCounts, backgroundColor: ["#059669", "#d97706", "#dc2626"], borderWidth: 0 }],
              }}
              options={{ plugins: { legend: { position: "bottom", labels: { boxWidth: 10, font: { size: 10 } } } }, maintainAspectRatio: false }}
            />
          </div>
        </div>
        <div className="ff-card p-4">
          <div className="text-xs font-semibold text-[var(--muted)] mb-2">Attendance % Trend</div>
          <div className="h-40">
            <Line
              data={{
                labels: trend.labels || [],
                datasets: [{ label: "Attendance %", data: trend.values || [], borderColor: "#2563eb", backgroundColor: "rgba(37,99,235,0.12)", tension: 0.3 }],
              }}
              options={{ maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { min: 0, max: 100 } } }}
            />
          </div>
        </div>
      </div>

      {/* Explainable Advisory Edit/Approve Modal */}
      {editingAdv && (
        <form onSubmit={approveAdvisory} className="ff-card p-5 border-[var(--accent)]/40 bg-[var(--accent-soft)] space-y-3 text-xs">
          <div className="font-display font-bold text-sm">Review, Edit & Explicitly Approve Advisory — {editingAdv.name} ({editingAdv.usn})</div>
          <textarea rows={7} value={editingAdv.text} onChange={(e) => setEditingAdv({ ...editingAdv, text: e.target.value })} className="ff-textarea font-mono" />
          <div className="flex gap-2">
            <button type="submit" className="ff-btn ff-btn-emerald">Approve & Publish to Student Portal</button>
            <button type="button" onClick={() => setEditingAdv(null)} className="ff-btn ff-btn-outline">Close Draft</button>
          </div>
        </form>
      )}

      {/* New Intervention Modal */}
      {invTarget && (
        <form onSubmit={submitIntervention} className="ff-card p-5 border-[var(--amber)]/40 bg-[var(--amber-soft)] space-y-3 text-xs">
          <div className="font-display font-bold text-sm">Assign Actionable Follow-Up — {invTarget.name} ({invTarget.usn})</div>
          <div className="grid sm:grid-cols-3 gap-2">
            <input required value={invAction} onChange={(e) => setInvAction(e.target.value)} placeholder="Action" className="ff-input" />
            <input required value={invAssignee} onChange={(e) => setInvAssignee(e.target.value)} placeholder="Owner / Mentor" className="ff-input" />
            <input required type="date" value={invDue} onChange={(e) => setInvDue(e.target.value)} className="ff-input" />
          </div>
          <div className="flex gap-2">
            <button type="submit" className="ff-btn ff-btn-primary">Create Intervention Task</button>
            <button type="button" onClick={() => setInvTarget(null)} className="ff-btn ff-btn-outline">Cancel</button>
          </div>
        </form>
      )}

      {/* Flagged Students + Per-Recipient Messenger */}
      <div className="grid lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 ff-card overflow-hidden">
          <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between">
            <h2 className="font-display font-bold text-base">Flagged Students & Recovery Need</h2>
            <span className="text-xs text-[var(--muted)]">{selectedIds.length} picked</span>
          </div>
          <div className="overflow-x-auto">
            <table className="ff-table text-xs">
              <thead><tr><th>Pick</th><th>USN & Name</th><th>Standing</th><th>Explainability Pills</th><th>Actions</th></tr></thead>
              <tbody>
                {flagged.map((f) => (
                  <tr key={f.student_id}>
                    <td>
                      <input type="checkbox" checked={selectedIds.includes(f.student_id)} onChange={() => setSelectedIds((p) => (p.includes(f.student_id) ? p.filter((x) => x !== f.student_id) : [...p, f.student_id]))} />
                    </td>
                    <td>
                      <div className="font-mono font-semibold">{f.usn}</div>
                      <div>{f.name}</div>
                    </td>
                    <td className="tabular-nums">
                      <div>Att: {f.attendance_pct ?? "—"}%</div>
                      <div>CIE: {f.cie_pct ?? "—"}%</div>
                    </td>
                    <td className="max-w-xs space-y-1">
                      {(f.explain || []).map((ex, i) => (
                        <div key={i} className="ff-badge ff-badge-neutral !text-[10px] mr-1">{ex.rule}: {ex.value} (req {ex.threshold})</div>
                      ))}
                      {(!f.explain || !f.explain.length) && <span className="text-[var(--muted)]">{(f.reasons || []).join("; ")}</span>}
                    </td>
                    <td className="flex flex-col gap-1">
                      <button type="button" onClick={() => generateDraft(f)} className="ff-btn ff-btn-outline !py-1 !px-2 !text-[11px]">Draft Advisory</button>
                      <button type="button" onClick={() => setInvTarget(f)} className="ff-btn ff-btn-primary !py-1 !px-2 !text-[11px]">+ Intervene</button>
                    </td>
                  </tr>
                ))}
                {flagged.length === 0 && <tr><td colSpan={5} className="text-center text-[var(--muted)] py-8">No flagged students.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>

        {/* Consent-Gated Multi-Channel Composer */}
        <div className="ff-card p-5 space-y-3 text-xs">
          <h2 className="font-display font-bold text-base">Per-Recipient Outreach Composer</h2>
          <form onSubmit={handleCreateDraft} className="space-y-2.5">
            <div className="grid grid-cols-2 gap-2">
              <select value={channel} onChange={(e) => setChannel(e.target.value)} className="ff-select">
                <option value="whatsapp">WhatsApp Queue/API</option>
                <option value="click_to_chat">Click-to-Chat</option>
                <option value="in_app">In-App Notice</option>
              </select>
              <select value={recipientType} onChange={(e) => setRecipientType(e.target.value)} className="ff-select">
                <option value="guardian">Verified Guardian</option>
                <option value="student">Student</option>
              </select>
            </div>
            <select value={purpose} onChange={(e) => setPurpose(e.target.value)} className="ff-select">
              <option value="attendance">Attendance Digest</option>
              <option value="marks">Marks (Opt-In Only)</option>
              <option value="general">Mentor Check-In</option>
            </select>
            <textarea rows={3} value={customMsg} onChange={(e) => setCustomMsg(e.target.value)} className="ff-textarea" placeholder="Optional template override..." />
            <button type="submit" className="ff-btn ff-btn-primary w-full">Preview Individual Messages</button>
          </form>

          {draft && (
            <div className="space-y-2 pt-2 border-t border-[var(--border)]">
              {draft.omitted?.length > 0 && (
                <div className="p-2 rounded bg-[var(--amber-soft)] text-[var(--amber)]">
                  Omitted ({draft.omitted.length}): {draft.omitted.map((o) => `${o.usn || o.student_id} (${o.reason})`).join(", ")}
                </div>
              )}
              {draft.previews?.map((p) => (
                <div key={p.delivery_id} className="p-2 rounded bg-[var(--bg-subtle)] border border-[var(--border)]">
                  <div className="font-semibold">{p.recipient_label}</div>
                  <div>{p.rendered_text}</div>
                  {p.click_to_chat_url && <a href={p.click_to_chat_url} target="_blank" rel="noreferrer" className="text-[var(--accent)] underline">Open Click-to-Chat</a>}
                </div>
              ))}
              <button type="button" disabled={!draft.previews?.length} onClick={handleApproveSend} className="ff-btn ff-btn-emerald w-full">{draft.button_label}</button>
            </div>
          )}

          {sendResult && (
            <div className="space-y-1.5 pt-2 border-t border-[var(--border)]">
              {sendResult.deliveries.map((d) => (
                <div key={d.delivery_id} className="flex items-center justify-between p-1.5 rounded bg-[var(--bg-subtle)]">
                  <span className="ff-badge ff-badge-blue">{d.status}</span>
                  <button type="button" onClick={() => handleRetry(d.delivery_id)} className="ff-btn ff-btn-outline !py-0.5 !px-2 !text-[10px]">Safe Retry</button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Closed-Loop Interventions + Advisories */}
      <div className="grid lg:grid-cols-2 gap-5 text-xs">
        <div className="ff-card p-5 space-y-3">
          <h2 className="font-display font-bold text-base">Intervention Follow-Up Tracker ({interventions.length})</h2>
          <div className="space-y-2 max-h-60 overflow-y-auto">
            {interventions.map((inv) => (
              <div key={inv.intervention_id} className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border)] space-y-1.5">
                <div className="flex justify-between font-semibold">
                  <span>{inv.usn} — {inv.student_name}</span>
                  <span>Due: {inv.due_date || "—"}</span>
                </div>
                <div>{inv.action} (Owner: {inv.assigned_to})</div>
                <div className="flex gap-2">
                  <select value={inv.status} onChange={(e) => updateIntervention(inv.intervention_id, { status: e.target.value })} className="ff-select !py-1 !text-xs">
                    {["Pending", "In Progress", "Completed"].map((s) => <option key={s}>{s}</option>)}
                  </select>
                  <select value={inv.outcome || "Pending"} onChange={(e) => updateIntervention(inv.intervention_id, { outcome: e.target.value })} className="ff-select !py-1 !text-xs">
                    {["Pending", "Attendance improved", "No improvement", "Escalated"].map((o) => <option key={o}>{o}</option>)}
                  </select>
                </div>
              </div>
            ))}
            {interventions.length === 0 && <div className="text-[var(--muted)]">No interventions assigned yet.</div>}
          </div>
        </div>

        <div className="ff-card p-5 space-y-3">
          <h2 className="font-display font-bold text-base">Advisories History ({advisories.length})</h2>
          <div className="space-y-2 max-h-60 overflow-y-auto">
            {advisories.map((a) => (
              <div key={a.advisory_id} className="p-3 rounded-xl bg-[var(--bg-subtle)] border border-[var(--border)] space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">{a.student_name} ({a.usn})</span>
                  <div className="flex gap-1.5 items-center">
                    <span className={`ff-badge ${a.faculty_approved ? "ff-badge-green" : "ff-badge-yellow"}`}>{a.faculty_approved ? "Approved" : "Draft"}</span>
                    {!a.faculty_approved && (
                      <button type="button" onClick={() => setEditingAdv({ advisory_id: a.advisory_id, usn: a.usn, name: a.student_name, text: a.ai_draft })} className="text-[var(--accent)] underline">Review</button>
                    )}
                  </div>
                </div>
                <div className="whitespace-pre-wrap text-[var(--ink-2)]">{a.final_message || a.ai_draft}</div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
