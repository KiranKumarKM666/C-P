import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, setAuth } from "../api";
import {
  IconAlertTriangle,
  IconCheck,
  IconGraduationCap,
  IconLock,
  IconMonitor,
  IconMoon,
  IconSun,
} from "../components/Icons";
import { Toast } from "../components/Toast";
import Footer from "../components/Footer";
import { useCourse } from "../context/CourseContext";
import { useTheme } from "../context/ThemeContext";

const DEMO_ACCOUNTS = [
  { label: "HOD / Admin", email: "hod@college.edu", pw: "admin123", role: "Department Head", badge: "pill-lilac" },
  { label: "Prof. Meera", email: "meera@college.edu", pw: "faculty123", role: "CS301 Faculty", badge: "pill-green" },
  { label: "Prof. Ravi", email: "ravi@college.edu", pw: "faculty123", role: "CS302 Faculty", badge: "pill-green" },
  { label: "Asha Rao", email: "asha@college.edu", pw: "student123", role: "1XX23CS001 Student", badge: "pill-amber" },
];

const THEME_META = {
  light: { label: "Light", Icon: IconSun },
  dark: { label: "Dark", Icon: IconMoon },
  system: { label: "Auto", Icon: IconMonitor },
};

export default function Login() {
  const navigate = useNavigate();
  const { refreshCourses } = useCourse();
  const { theme, setTheme, cycleTheme } = useTheme();
  const [mode, setMode] = useState("signin"); // signin | invite | forgot
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [invitePassword, setInvitePassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [token, setToken] = useState("");
  const [reason, setReason] = useState("");
  const [toast, setToast] = useState({ msg: "", type: "success" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const resetSecondaryFields = () => {
    setToken("");
    setReason("");
    setInvitePassword("");
  };

  const handleSignIn = async (e) => {
    e.preventDefault();
    setError("");
    resetSecondaryFields();
    setLoading(true);
    try {
      const res = await api("/auth/login", { method: "POST", body: { email, password } });
      setAuth(res.token, res.user);
      if (res.user.role !== "student" && res.user.role !== "principal") await refreshCourses();
      navigate(
        res.user.role === "student"
          ? "/student"
          : res.user.role === "principal"
          ? "/admin"
          : "/dashboard"
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleAcceptInvite = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api("/invitations/accept", {
        method: "POST",
        body: { token, password: invitePassword },
      });
      setToast({ msg: `Activated ${res.email} (${res.role}). Sign in now.`, type: "success" });
      setEmail(res.email);
      setPassword("");
      resetSecondaryFields();
      setMode("signin");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleForgot = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await api("/auth/forgot-password", { method: "POST", body: { email, reason } });
      setToast({ msg: "Password reset queued for HOD approval.", type: "success" });
      resetSecondaryFields();
      setMode("signin");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const ActiveThemeIcon = THEME_META[theme]?.Icon || IconMonitor;
  const activeThemeLabel = THEME_META[theme]?.label || "Auto";

  return (
    <div className="min-h-dvh bg-[var(--bg-canvas)] text-[var(--ink)] flex flex-col">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      {/* Top utility bar with brand & theme switcher */}
      <header className="w-full max-w-6xl mx-auto px-4 pt-5 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <span className="w-9 h-9 rounded-xl bg-[var(--ink)] text-[var(--ink-inverse)] flex items-center justify-center shadow-sm shrink-0">
            <IconGraduationCap className="w-5 h-5" />
          </span>
          <span className="font-semibold text-[18px] tracking-tight text-[var(--ink)] truncate">
            FacultyFlow
          </span>
          <span className="pill pill-neutral font-mono hidden sm:inline-flex">
            v2.0 Early-Warning Ops
          </span>
        </div>

        <div className="flex items-center shrink-0">
          <button
            type="button"
            onClick={cycleTheme}
            aria-label={`Theme: ${activeThemeLabel} (switch)`}
            title={`Theme: ${activeThemeLabel} — click to switch`}
            className="sm:hidden min-w-[40px] min-h-[40px] rounded-full bg-[var(--bg-surface)] border border-[var(--border)] hover:border-[var(--border-strong)] flex items-center justify-center text-[var(--ink)] transition-colors shadow-sm"
          >
            <ActiveThemeIcon className="w-4 h-4" />
          </button>

          <div
            role="group"
            aria-label="Appearance theme"
            className="hidden sm:inline-flex items-center p-0.5 rounded-full bg-[var(--bg-soft)] border border-[var(--border)]"
          >
            {["light", "dark", "system"].map((modeKey) => {
              const { label, Icon } = THEME_META[modeKey];
              const selected = theme === modeKey;
              return (
                <button
                  key={modeKey}
                  type="button"
                  onClick={() => setTheme(modeKey)}
                  aria-pressed={selected}
                  className={`px-3 py-1 rounded-full text-xs font-medium flex items-center gap-1.5 transition-all border ${
                    selected
                      ? "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border)] shadow-sm"
                      : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span>{label}</span>
                </button>
              );
            })}
          </div>
        </div>
      </header>

      <main className="max-w-6xl w-full mx-auto px-4 py-8 sm:py-12 flex-1 grid lg:grid-cols-12 gap-8 items-center">
        {/* Left: Calm Apple Product Overview */}
        <div className="lg:col-span-7 space-y-6 animate-reveal min-w-0">
          <div className="relative overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg-surface)] p-6 sm:p-8 shadow-card">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0"
              style={{
                background:
                  "radial-gradient(circle at 88% 12%, var(--accent-soft) 0%, transparent 56%)",
              }}
            />

            <div className="relative z-10 space-y-4">
              <h1 className="text-3xl sm:text-[40px] font-semibold tracking-tight text-[var(--ink)] leading-[1.1] text-balance">
                Academic clarity without noise.
              </h1>

              <div className="flex flex-wrap items-center gap-1.5 text-xs font-medium text-[var(--accent)]">
                {["Capture", "Verify", "Commit", "Care"].map((step, idx, arr) => (
                  <span key={step} className="inline-flex items-center gap-1.5">
                    <span className="px-2.5 py-0.5 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] font-semibold">
                      {step}
                    </span>
                    {idx < arr.length - 1 && (
                      <span className="text-[var(--muted)]" aria-hidden="true">
                        →
                      </span>
                    )}
                  </span>
                ))}
              </div>

              <p className="text-sm sm:text-[15px] text-[var(--ink-body)] max-w-xl leading-relaxed text-pretty">
                Reconcile period attendance against verified rosters, resolve ambiguous USNs before commit, compute explainable recovery math, and keep parents &amp; students informed with human approval.
              </p>

              {/* Clean verification audit flow preview */}
              <div className="claude-terminal p-3.5 text-xs leading-relaxed">
                <div className="text-[#98989D] mb-1.5">$ facultyflow import --session CS301-P2 --verify</div>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 tabular-nums">
                  <span className="inline-flex items-center gap-1 text-[#4CD964]">
                    <IconCheck className="w-3.5 h-3.5" />
                    <span>11 matched</span>
                  </span>
                  <span className="text-[#98989D]">•</span>
                  <span className="text-[#FFB340]">1 ambiguous resolved (021 → 1XX23CS021)</span>
                  <span className="text-[#98989D]">•</span>
                  <span className="text-[#409CFF]">Audit trail locked</span>
                </div>
              </div>
            </div>
          </div>

          {/* 1-Click Synthetic Demo Quick-Fill */}
          <div className="space-y-2.5">
            <div className="text-xs font-medium text-[var(--muted)]">
              Demo Accounts (Click to Fill Form)
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  onClick={() => {
                    setMode("signin");
                    setEmail(acc.email);
                    setPassword(acc.pw);
                    resetSecondaryFields();
                    setError("");
                  }}
                  className="editorial-card editorial-card-interactive p-3.5 text-left min-w-0"
                >
                  <span className={`pill ${acc.badge} !text-[10px] mb-1.5 !inline-block truncate max-w-full`}>
                    {acc.role}
                  </span>
                  <div className="font-semibold text-[13px] text-[var(--ink)] truncate">{acc.label}</div>
                  <div className="font-mono text-[10.5px] text-[var(--muted)] truncate mt-0.5">{acc.email}</div>
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Clean Apple Auth Sheet */}
        <div className="lg:col-span-5 editorial-card p-6 sm:p-8 space-y-5 animate-reveal min-w-0">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-[18px] font-semibold tracking-tight text-[var(--ink)]">
                {mode === "signin" ? "Sign in to FacultyFlow" : mode === "invite" ? "Accept Invitation" : "Reset Access"}
              </h2>
              <p className="text-xs text-[var(--muted)] mt-0.5">
                {mode === "signin"
                  ? "Use your institutional credentials or a demo account."
                  : mode === "invite"
                  ? "Activate your account with a single-use HOD token."
                  : "Queue a password reset request for department review."}
              </p>
            </div>
            <span className="w-8 h-8 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] flex items-center justify-center text-[var(--muted)] shrink-0">
              <IconLock className="w-4 h-4" />
            </span>
          </div>

          <div
            role="tablist"
            aria-label="Authentication mode"
            className="flex gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-[11.5px] sm:text-xs font-medium"
          >
            {[
              { id: "signin", label: "Sign In" },
              { id: "invite", label: "Accept Invite" },
              { id: "forgot", label: "Reset Access" },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={mode === t.id}
                onClick={() => {
                  setMode(t.id);
                  resetSecondaryFields();
                  setError("");
                }}
                className={`flex-1 min-h-[40px] sm:min-h-[34px] py-2 px-2 sm:px-2.5 rounded-full transition-all border whitespace-nowrap inline-flex items-center justify-center ${
                  mode === t.id
                    ? "bg-[var(--bg-surface)] text-[var(--ink)] border-[var(--border)] shadow-sm font-semibold"
                    : "border-transparent text-[var(--muted)] hover:text-[var(--ink)]"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {error && (
            <div
              role="alert"
              className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 text-xs font-medium flex items-center gap-2"
            >
              <IconAlertTriangle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {mode === "signin" && (
            <form onSubmit={handleSignIn} className="space-y-4">
              <div>
                <label htmlFor="login-email" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Institutional Email
                </label>
                <input
                  id="login-email"
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="field-input min-h-[44px]"
                  placeholder="meera@college.edu"
                />
              </div>

              <div>
                <label htmlFor="login-password" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="login-password"
                    type={showPw ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="field-input min-h-[44px] pr-[72px]"
                    placeholder="••••••••"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPw((v) => !v)}
                    aria-label={showPw ? "Hide password" : "Show password"}
                    className="absolute right-1.5 top-1/2 -translate-y-1/2 py-1.5 px-2.5 min-h-[32px] rounded-md text-xs font-semibold text-[var(--muted)] hover:text-[var(--ink)] transition-colors inline-flex items-center justify-center"
                  >
                    {showPw ? "Hide" : "Show"}
                  </button>
                </div>
              </div>

              <button type="submit" disabled={loading} className="btn-primary w-full min-h-[44px]">
                {loading ? "Signing in..." : "Continue to Workspace"}
              </button>
            </form>
          )}

          {mode === "invite" && (
            <form onSubmit={handleAcceptInvite} className="space-y-4">
              <div>
                <label htmlFor="invite-token" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Single-Use 24h Token (from HOD)
                </label>
                <input
                  id="invite-token"
                  required
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  className="field-input font-mono min-h-[44px]"
                  placeholder="Paste activation token"
                />
              </div>
              <div>
                <label htmlFor="invite-password" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Set Password (min 6 chars)
                </label>
                <input
                  id="invite-password"
                  type="password"
                  required
                  minLength={6}
                  autoComplete="new-password"
                  value={invitePassword}
                  onChange={(e) => setInvitePassword(e.target.value)}
                  className="field-input min-h-[44px]"
                />
              </div>
              <button type="submit" disabled={loading} className="btn-ink w-full min-h-[44px]">
                {loading ? "Activating..." : "Activate Account"}
              </button>
            </form>
          )}

          {mode === "forgot" && (
            <form onSubmit={handleForgot} className="space-y-4">
              <div>
                <label htmlFor="forgot-email" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Registered Email
                </label>
                <input
                  id="forgot-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="field-input min-h-[44px]"
                  placeholder="meera@college.edu"
                />
              </div>
              <div>
                <label htmlFor="forgot-reason" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Reason for HOD Queue
                </label>
                <input
                  id="forgot-reason"
                  required
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  className="field-input min-h-[44px]"
                  placeholder="Need password reset"
                />
              </div>
              <button type="submit" disabled={loading} className="btn-ink w-full min-h-[44px]">
                {loading ? "Submitting..." : "Submit Reset Request"}
              </button>
            </form>
          )}
        </div>
      </main>
      <Footer />
    </div>
  );
}
