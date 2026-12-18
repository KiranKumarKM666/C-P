import { IconCheck, IconX } from "./Icons";

const COMMON_BLOCKLIST = new Set([
  "student123",
  "faculty123",
  "admin123",
  "password",
  "12345678",
  "qwerty123",
]);

export function evaluatePasswordStrength(password, email = "") {
  const pw = String(password || "");
  const local = String(email || "").split("@")[0].trim().toLowerCase();
  const hasLen = pw.length >= 8 && pw.length <= 72;
  const hasUpper = /[A-Z]/.test(pw);
  const hasLower = /[a-z]/.test(pw);
  const hasDigit = /[0-9]/.test(pw);
  const hasSymbol = /[^A-Za-z0-9]/.test(pw);
  const classCount = [hasUpper, hasLower, hasDigit, hasSymbol].filter(Boolean).length;
  const hasClasses = classCount >= 3;
  const lowerPw = pw.toLowerCase();
  const notCommon =
    pw.length > 0 &&
    !COMMON_BLOCKLIST.has(lowerPw) &&
    !(local && local.length >= 3 && lowerPw.includes(local));

  const valid = hasLen && hasClasses && notCommon;
  let score = 0;
  if (pw.length >= 8) score += 1;
  if (classCount >= 2) score += 1;
  if (classCount >= 3) score += 1;
  if (pw.length >= 12 && classCount === 4 && notCommon) score += 1;
  if (!notCommon && pw.length > 0) score = Math.min(score, 1);

  const label = !pw
    ? "Enter password"
    : !notCommon
    ? "Too common or matches email"
    : score <= 1
    ? "Weak"
    : score === 2
    ? "Fair"
    : score === 3
    ? "Good"
    : "Strong";

  return {
    valid,
    score,
    label,
    checks: [
      { id: "len", ok: hasLen, text: "8–72 characters" },
      { id: "classes", ok: hasClasses, text: "At least 3 of: A–Z, a–z, 0–9, symbol" },
      { id: "common", ok: notCommon, text: "Not a common word or email prefix" },
    ],
  };
}

export default function PasswordStrength({ password, email = "", id }) {
  const result = evaluatePasswordStrength(password, email);
  if (!password) {
    return (
      <div id={id} className="text-[11px] text-[var(--muted)] mt-1.5">
        Use 8–72 chars with at least 3 of: uppercase, lowercase, number, symbol.
      </div>
    );
  }

  const barColors = [
    "bg-[var(--pink-err-ink)]",
    "bg-[var(--pink-err-ink)]",
    "bg-[var(--cream-warn-ink)]",
    "bg-[var(--accent)]",
    "bg-[var(--mint-ink)]",
  ];
  const barColor = barColors[result.score] || barColors[0];
  const widthPct = Math.max(15, (result.score / 4) * 100);

  return (
    <div id={id} className="mt-2 space-y-1.5" aria-live="polite">
      <div className="flex items-center justify-between gap-2 text-[11px]">
        <span className="text-[var(--muted)]">Password strength</span>
        <span
          className={`font-semibold ${
            result.valid
              ? "text-[var(--mint-ink)]"
              : result.score >= 2
              ? "text-[var(--cream-warn-ink)]"
              : "text-[var(--pink-err-ink)]"
          }`}
        >
          {result.label}
        </span>
      </div>
      <div className="h-1.5 w-full rounded-full bg-[var(--bg-card-tint)] overflow-hidden">
        <div
          className={`h-full rounded-full transition-all duration-200 ${barColor}`}
          style={{ width: `${widthPct}%` }}
        />
      </div>
      <ul className="space-y-0.5 text-[11px]">
        {result.checks.map((c) => (
          <li
            key={c.id}
            className={`flex items-center gap-1.5 ${
              c.ok ? "text-[var(--mint-ink)]" : "text-[var(--muted)]"
            }`}
          >
            {c.ok ? <IconCheck className="w-3 h-3 shrink-0" /> : <IconX className="w-3 h-3 shrink-0" />}
            <span>{c.text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
