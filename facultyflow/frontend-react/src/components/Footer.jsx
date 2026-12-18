export default function Footer() {
  return (
    <footer className="no-print border-t border-[var(--border)] bg-[var(--bg-surface)] text-[var(--muted)]">
      <div className="max-w-7xl w-full mx-auto px-4 py-3.5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-1.5 text-xs min-w-0">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 min-w-0">
          <span className="font-semibold text-[var(--ink-body)]">
            Ballari Institute of Technology &amp; Management
          </span>
          <span aria-hidden="true">·</span>
          <span>Department of AI &amp; ML · FacultyFlow Academic Portal</span>
        </div>
        <div className="text-[11px] font-mono text-[var(--muted)] tabular-nums">
          Sem III B · LH-3 APG-BLOCK 2nd Floor · AY 2026–27 (Odd)
        </div>
      </div>
    </footer>
  );
}
