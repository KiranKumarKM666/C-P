import { useState } from "react";
import { api, getUser } from "../api";
import { useCourse } from "../context/CourseContext";

export default function Chatbot() {
  const user = getUser();
  const { selectedCourseId } = useCourse();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [listening, setListening] = useState(false);
  const [loading, setLoading] = useState(false);
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "Ask scoped questions about attendance rules, class risk summaries, recovery classes, or prepare an editable parent draft.",
    },
  ]);

  if (!user) return null;

  const speakShort = (text) => {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text.slice(0, 220));
      u.rate = 1.02;
      window.speechSynthesis.speak(u);
    }
  };

  const runQuery = async (textToRun, fromVoice = false) => {
    const clean = textToRun.trim();
    if (!clean) return;
    setMessages((m) => [...m, { role: "user", text: clean }]);
    setQuery("");
    setLoading(true);
    try {
      const res = await api("/assistant/query", {
        method: "POST",
        body: {
          query: clean,
          course_id: user.role === "student" ? null : selectedCourseId || null,
          voice_initiated: fromVoice,
        },
      });
      setMessages((m) => [
        ...m,
        { role: "assistant", text: res.answer, sources: res.sources || [], draftCard: res.draft_card || null },
      ]);
      if (fromVoice) speakShort(res.answer);
    } catch (err) {
      setMessages((m) => [...m, { role: "assistant", text: `Error: ${err.message}` }]);
    } finally {
      setLoading(false);
    }
  };

  const startVoice = () => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      setMessages((m) => [...m, { role: "assistant", text: "Voice input requires SpeechRecognition support; type your question instead." }]);
      return;
    }
    const rec = new SR();
    rec.lang = "en-IN";
    setListening(true);
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || "";
      setListening(false);
      if (transcript) runQuery(transcript, true);
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    rec.start();
  };

  const quickPrompts =
    user.role === "student"
      ? ["My attendance & recovery math", "My complaints", "Attendance eligibility policy"]
      : ["Students below 75% attendance", "Which students are at risk?", "Draft parent update for Asha"];

  return (
    <div className="fixed bottom-5 right-5 z-40">
      {!open ? (
        <button type="button" onClick={() => setOpen(true)} className="btn-ink shadow-lg">
          <span className="font-serif-display text-base leading-none">*</span>
          <span>Ask Assistant</span>
        </button>
      ) : (
        <div className="editorial-card w-[360px] max-w-[92vw] flex flex-col max-h-[520px] overflow-hidden shadow-2xl animate-reveal">
          <div className="px-4 py-3 border-b border-[var(--border)] bg-[var(--bg-soft)] flex items-center justify-between">
            <div>
              <div className="font-serif-display font-semibold text-base">Academic Assistant</div>
              <div className="text-[11px] font-mono text-[var(--muted)]">role={user.role} • draft-only</div>
            </div>
            <button type="button" onClick={() => setOpen(false)} className="text-xs text-[var(--muted)] hover:text-[var(--ink)] font-semibold">
              Close
            </button>
          </div>

          <div className="p-3.5 overflow-y-auto flex-1 space-y-2.5 text-xs">
            {messages.map((m, i) => (
              <div
                key={i}
                className={`p-3 rounded-xl border ${
                  m.role === "user"
                    ? "ml-8 bg-[var(--bg-card-tint)] border-[var(--border)] text-[var(--ink)]"
                    : "mr-4 bg-[var(--bg-surface)] border-[var(--border)] text-[var(--ink-body)]"
                }`}
              >
                <div className="whitespace-pre-wrap leading-relaxed">{m.text}</div>
                {m.sources?.length > 0 && (
                  <div className="mt-1.5 text-[10px] font-mono text-[var(--muted)]">{m.sources.join(" • ")}</div>
                )}
                {m.draftCard && (
                  <div className="mt-2 claude-terminal p-2.5 text-[11px] space-y-1">
                    <div className="text-[var(--coral)] font-semibold">Draft Ready — Human Approval Required</div>
                    <div>{m.draftCard.draft_text}</div>
                  </div>
                )}
              </div>
            ))}
            {loading && <div className="text-[var(--muted)] font-mono text-[11px]">Querying scoped records...</div>}
          </div>

          <div className="px-3 pb-2 flex flex-wrap gap-1.5">
            {quickPrompts.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => runQuery(p, false)}
                className="px-2.5 py-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] hover:border-[var(--coral)] text-[11px]"
              >
                {p}
              </button>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              runQuery(query, false);
            }}
            className="p-2.5 border-t border-[var(--border)] flex gap-1.5 bg-[var(--bg-surface)]"
          >
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Ask a scoped question..."
              className="field-input !min-h-[34px] !py-1.5 !text-xs flex-1"
            />
            <button
              type="button"
              onClick={startVoice}
              className={`btn-outline !min-h-[34px] !py-1 !px-3 !text-xs ${listening ? "!bg-[var(--pink-err-bg)] !text-[var(--pink-err-ink)]" : ""}`}
            >
              {listening ? "Stop" : "Mic"}
            </button>
            <button type="submit" disabled={loading} className="btn-coral !min-h-[34px] !py-1 !px-3.5 !text-xs">
              Ask
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
