import { useEffect } from "react";

export function Toast({ message, type = "success", onClear }) {
  useEffect(() => {
    if (!message) return;
    const t = setTimeout(() => onClear?.(), 3600);
    return () => clearTimeout(t);
  }, [message, onClear]);

  if (!message) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className={`fixed top-5 right-5 z-50 max-w-sm px-4 py-3 rounded-xl border shadow-lg text-xs font-medium animate-reveal flex items-center justify-between gap-3 ${
        type === "error"
          ? "bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border-[var(--pink-err-ink)]/20"
          : "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border-strong)]"
      }`}
    >
      <span>{message}</span>
      <button type="button" onClick={onClear} className="text-[var(--muted)] hover:text-[var(--ink)] font-bold">
        ×
      </button>
    </div>
  );
}
