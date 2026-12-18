import { useEffect, useRef, useState } from "react";
import { api, getUser } from "../api";
import { useCourse } from "../context/CourseContext";
import { IconMic, IconSend, IconSparkles, IconX } from "./Icons";

export default function Chatbot() {
  const user = getUser();
  const { selectedCourseId } = useCourse();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [listening, setListening] = useState(false);
  const [loading, setLoading] = useState(false);
  const recognitionRef = useRef(null);
  const messagesContainerRef = useRef(null);
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text: "Ask scoped questions about attendance rules, class risk summaries, recovery classes, or prepare an editable parent draft.",
    },
  ]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  useEffect(() => {
    if (!open || !messagesContainerRef.current) return;
    messagesContainerRef.current.scrollTop = messagesContainerRef.current.scrollHeight;
  }, [messages, loading, open]);

  useEffect(() => {
    return () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.abort?.();
        } catch {
          // Ignore recognition cleanup errors
        }
        recognitionRef.current = null;
      }
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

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

  const toggleVoice = () => {
    if (listening && recognitionRef.current) {
      try {
        recognitionRef.current.stop();
      } catch {
        // Ignore stop errors
      }
      recognitionRef.current = null;
      setListening(false);
      return;
    }
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      setMessages((m) => [
        ...m,
        { role: "assistant", text: "Voice input requires SpeechRecognition support; type your question instead." },
      ]);
      return;
    }
    const rec = new SR();
    rec.lang = "en-IN";
    recognitionRef.current = rec;
    setListening(true);
    rec.onresult = (ev) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || "";
      recognitionRef.current = null;
      setListening(false);
      if (transcript) runQuery(transcript, true);
    };
    rec.onerror = () => {
      recognitionRef.current = null;
      setListening(false);
    };
    rec.onend = () => {
      recognitionRef.current = null;
      setListening(false);
    };
    try {
      rec.start();
    } catch {
      recognitionRef.current = null;
      setListening(false);
    }
  };

  const quickPrompts =
    user.role === "student"
      ? ["My attendance & recovery math", "My complaints", "Attendance eligibility policy"]
      : ["Students below 75% attendance", "Which students are at risk?", "Draft parent update for 3BR25AI066"];

  return (
    <div className="no-print fixed bottom-4 right-4 sm:bottom-5 sm:right-5 z-40">
      {!open ? (
        <button
          type="button"
          onClick={() => setOpen(true)}
          className="btn-ink shadow-float !min-h-[42px] !px-4"
        >
          <IconSparkles className="w-4 h-4" />
          <span>Ask Assistant</span>
        </button>
      ) : (
        <div
          role="dialog"
          aria-label="Academic Assistant"
          className="editorial-card w-[380px] max-w-[calc(100vw-2rem)] flex flex-col max-h-[min(540px,calc(100dvh-5.5rem))] overflow-hidden shadow-float animate-reveal"
        >
          <div className="px-4 py-3 border-b border-[var(--border)] bg-[var(--bg-material-thick)] backdrop-blur-xl flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="w-8 h-8 rounded-xl bg-[var(--accent-soft)] text-[var(--accent)] flex items-center justify-center shrink-0">
                <IconSparkles className="w-4 h-4" />
              </span>
              <div className="min-w-0">
                <div className="font-semibold text-[14px] tracking-tight text-[var(--ink)] truncate">
                  Academic Assistant
                </div>
                <div className="text-[11px] font-mono text-[var(--muted)] truncate">
                  Role: {user.role} · Campus Assistant
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Close assistant"
              className="w-7 h-7 rounded-full bg-[var(--bg-soft)] hover:bg-[var(--bg-card-tint)] text-[var(--muted)] hover:text-[var(--ink)] flex items-center justify-center transition-colors shrink-0"
            >
              <IconX className="w-3.5 h-3.5" />
            </button>
          </div>

          <div ref={messagesContainerRef} className="p-3.5 overflow-y-auto flex-1 space-y-2.5 text-xs bg-[var(--bg-canvas)]/40">
            {messages.map((m, i) => (
              <div
                key={i}
                className={`p-3 rounded-2xl border ${
                  m.role === "user"
                    ? "ml-8 bg-[var(--accent-soft)] border-[var(--accent)]/25 text-[var(--ink)]"
                    : "mr-4 bg-[var(--bg-surface)] border-[var(--border)] text-[var(--ink-body)]"
                }`}
              >
                <div className="whitespace-pre-wrap leading-relaxed">{m.text}</div>
                {m.sources?.length > 0 && (
                  <div className="mt-1.5 text-[10px] font-mono text-[var(--muted)]">
                    {m.sources.join(" · ")}
                  </div>
                )}
                {m.draftCard && (
                  <div className="mt-2.5 claude-terminal p-2.5 text-[11px] space-y-1">
                    <div className="text-[#409CFF] font-semibold">
                      Draft Ready — Human Approval Required
                    </div>
                    <div className="leading-relaxed">{m.draftCard.draft_text}</div>
                  </div>
                )}
              </div>
            ))}
            {loading && (
              <div className="text-[var(--muted)] font-mono text-[11px] px-1">
                Querying scoped records...
              </div>
            )}
          </div>

          <div className="px-3 py-2 border-t border-[var(--border)] bg-[var(--bg-surface)] flex flex-wrap gap-1.5">
            {quickPrompts.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => runQuery(p, false)}
                className="px-2.5 py-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] hover:border-[var(--accent)] text-[var(--ink-body)] hover:text-[var(--ink)] text-[11px] font-medium transition-colors"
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
            className="p-2.5 border-t border-[var(--border)] flex items-center gap-1.5 bg-[var(--bg-surface)]"
          >
            <input
              aria-label="Ask a scoped question"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Ask a scoped question..."
              className="field-input !min-h-[36px] !py-1.5 !text-xs flex-1 min-w-0"
            />
            <button
              type="button"
              onClick={toggleVoice}
              aria-label={listening ? "Stop voice input" : "Start voice input"}
              className={`btn-outline !min-h-[36px] !py-1 !px-2.5 !text-xs shrink-0 ${
                listening
                  ? "!bg-[var(--pink-err-bg)] !text-[var(--pink-err-ink)] !border-[var(--pink-err-ink)]/35"
                  : ""
              }`}
            >
              <IconMic className="w-3.5 h-3.5" />
              <span>{listening ? "Stop" : "Mic"}</span>
            </button>
            <button
              type="submit"
              disabled={loading}
              className="btn-primary !min-h-[36px] !py-1 !px-3.5 !text-xs shrink-0"
            >
              <IconSend className="w-3.5 h-3.5" />
              <span>Ask</span>
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
