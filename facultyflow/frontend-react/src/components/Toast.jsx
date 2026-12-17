import { useEffect } from "react";
import { createPortal } from "react-dom";
import { IconAlertTriangle, IconCheckCircle, IconX } from "./Icons";

export function Toast({ message, type = "success", onClear }) {
  useEffect(() => {
    if (!message) return;
    const t = setTimeout(() => onClear?.(), 3600);
    return () => clearTimeout(t);
  }, [message, onClear]);

  if (!message || typeof document === "undefined") return null;

  const isError = type === "error";

  return createPortal(
    <div
      role="status"
      aria-live="polite"
      className={`fixed top-3 right-3 left-3 sm:left-auto sm:top-5 sm:right-5 z-[60] w-auto sm:max-w-sm px-4 py-3 rounded-2xl border bg-[var(--bg-material-thick)] backdrop-blur-xl shadow-float text-xs font-medium animate-reveal flex items-center justify-between gap-3 ${
        isError
          ? "border-[var(--pink-err-ink)]/35 text-[var(--pink-err-ink)]"
          : "border-[var(--border-strong)] text-[var(--ink)]"
      }`}
    >
      <div className="flex items-center gap-2.5 min-w-0">
        {isError ? (
          <IconAlertTriangle className="w-4 h-4 shrink-0 text-[var(--pink-err-ink)]" />
        ) : (
          <IconCheckCircle className="w-4 h-4 shrink-0 text-[var(--mint-ink)]" />
        )}
        <span className="leading-snug break-words">{message}</span>
      </div>
      <button
        type="button"
        onClick={onClear}
        aria-label="Dismiss notification"
        className="w-6 h-6 rounded-full flex items-center justify-center text-[var(--muted)] hover:text-[var(--ink)] hover:bg-[var(--bg-soft)] transition-colors shrink-0"
      >
        <IconX className="w-3.5 h-3.5" />
      </button>
    </div>,
    document.body
  );
}
