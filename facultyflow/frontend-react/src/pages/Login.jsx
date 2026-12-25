import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, setAuth } from "../api";
import Footer from "../components/Footer";
import {
  IconAlertTriangle,
  IconCheck,
  IconGraduationCap,
  IconLock,
  IconMonitor,
  IconMoon,
  IconSun,
} from "../components/Icons";
import PasswordStrength, { evaluatePasswordStrength } from "../components/PasswordStrength";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";
import { useTheme } from "../context/ThemeContext";

const DEMO_ACCOUNTS = [
  { label: "HOD / Admin", email: "hod@college.edu", role: "AI & ML Dept Head", badge: "pill-lilac" },
  { label: "Ms. Likitha", email: "likitha@bitm.edu", role: "1BMDA301 · Maths", badge: "pill-green" },
  { label: "Mr. Tukaram", email: "tukaram@bitm.edu", role: "1BAI303 · Java / CP", badge: "pill-green" },
  { label: "Sem III B Student", email: "3br25ai001@student.college.edu", role: "3BR25AI001 Student", badge: "pill-amber" },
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
  const [mode, setMode] = useState("signin"); // signin | register | invite | forgot
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(false);
  const [regName, setRegName] = useState("");
  const [regUsn, setRegUsn] = useState("");
  const [regEmail, setRegEmail] = useState("");
  const [regPassword, setRegPassword] = useState("");
  const [regConfirm, setRegConfirm] = useState("");
  const [showRegPw, setShowRegPw] = useState(false);
  const [invitePassword, setInvitePassword] = useState("");
  const [showInvitePw, setShowInvitePw] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [token, setToken] = useState("");
  const [reason, setReason] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [toast, setToast] = useState({ msg: "", type: "success" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const signInPwRef = useRef(null);

  useEffect(() => {
    document.title = "Sign In — BITM AI & ML";
  }, []);

  const resetSecondaryFields = () => {
    setToken("");
    setReason("");
    setInvitePassword("");
    setRegName("");
    setRegUsn("");
    setRegEmail("");
    setRegPassword("");
    setRegConfirm("");
    setFieldErrors({});
  };

  const handleSignIn = async (e) => {
    e.preventDefault();
    setError("");
    const nextFieldErrors = {};
    const cleanEmail = email.trim();
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      nextFieldErrors.email = "Enter a valid institutional email address.";
    }
    if (!password) {
      nextFieldErrors.password = "Enter your password to sign in.";
    }
    if (Object.keys(nextFieldErrors).length > 0) {
      setFieldErrors(nextFieldErrors);
      setError(Object.values(nextFieldErrors)[0]);
      return;
    }
    setFieldErrors({});
    setLoading(true);
    try {
      const res = await api("/auth/login", { method: "POST", body: { email: cleanEmail, password } });
      setAuth(res.token, res.user, { remember });
      const userRole = (res.user.role || "").trim().toLowerCase();
      if (userRole !== "student" && userRole !== "principal") await refreshCourses();
      navigate(
        userRole === "student"
          ? "/student"
          : userRole === "principal"
          ? "/admin"
          : "/dashboard"
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e) => {
    e.preventDefault();
    setError("");
    const nextFieldErrors = {};
    const cleanName = regName.trim();
    const cleanUsn = regUsn.trim().toUpperCase();
    const cleanEmail = regEmail.trim().toLowerCase();
    if (cleanName.length < 2) {
      nextFieldErrors.regName = "Enter your full name (at least 2 characters).";
    }
    if (!/^[A-Z0-9]{5,20}$/.test(cleanUsn)) {
      nextFieldErrors.regUsn = "Enter a valid USN (e.g. 3BR25AI066).";
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      nextFieldErrors.regEmail = "Enter a valid institutional email address.";
    }
    const pwEval = evaluatePasswordStrength(regPassword, cleanEmail);
    if (!pwEval.valid) {
      nextFieldErrors.regPassword = "Password must be 8–72 chars with 3+ character classes.";
    }
    if (regPassword !== regConfirm) {
      nextFieldErrors.regConfirm = "Passwords do not match.";
    }
    if (Object.keys(nextFieldErrors).length > 0) {
      setFieldErrors(nextFieldErrors);
      setError(Object.values(nextFieldErrors)[0]);
      return;
    }
    setFieldErrors({});
    setLoading(true);
    try {
      const res = await api("/auth/register", {
        method: "POST",
        body: { name: cleanName, usn: cleanUsn, email: cleanEmail, password: regPassword },
      });
      setAuth(res.token, res.user, { remember });
      resetSecondaryFields();
      navigate("/student");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleAcceptInvite = async (e) => {
    e.preventDefault();
    setError("");
    const nextFieldErrors = {};
    if (!token.trim()) {
      nextFieldErrors.token = "Paste the activation token from your HOD.";
    }
    const pwEval = evaluatePasswordStrength(invitePassword);
    if (!pwEval.valid) {
      nextFieldErrors.invitePassword = "Password must be 8–72 chars with 3+ character classes.";
    }
    if (Object.keys(nextFieldErrors).length > 0) {
      setFieldErrors(nextFieldErrors);
      setError(Object.values(nextFieldErrors)[0]);
      return;
    }
    setFieldErrors({});
    setLoading(true);
    try {
      const res = await api("/invitations/accept", {
        method: "POST",
        body: { token: token.trim(), password: invitePassword },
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
    const cleanEmail = email.trim();
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      const msg = "Enter a valid registered email address.";
      setFieldErrors({ forgotEmail: msg });
      setError(msg);
      return;
    }
    setFieldErrors({});
    setLoading(true);
    try {
      await api("/auth/forgot-password", { method: "POST", body: { email: cleanEmail, reason } });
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
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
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
            BITM · Dept. of AI &amp; ML · Sem III B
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

      <main id="main-content" tabIndex={-1} className="max-w-6xl w-full mx-auto px-4 py-8 sm:py-12 flex-1 grid lg:grid-cols-12 gap-8 items-center outline-none">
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
              <div className="text-[11px] font-mono font-semibold uppercase tracking-wider text-[var(--accent)]">
                Ballari Institute of Technology &amp; Management
              </div>
              <h1 className="text-3xl sm:text-[38px] font-semibold tracking-tight text-[var(--ink)] leading-[1.1] text-balance">
                Department of AI &amp; ML Academic Portal
              </h1>

              <div className="flex flex-wrap items-center gap-1.5 text-xs font-medium text-[var(--accent)]">
                {["Timetable", "Attendance", "CIE Marks", "Student Credentials"].map((step, idx, arr) => (
                  <span key={step} className="inline-flex items-center gap-1.5">
                    <span className="px-2.5 py-0.5 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] font-semibold">
                      {step}
                    </span>
                    {idx < arr.length - 1 && (
                      <span className="text-[var(--muted)]" aria-hidden="true">
                        ·
                      </span>
                    )}
                  </span>
                ))}
              </div>

              <p className="text-sm sm:text-[15px] text-[var(--ink-body)] max-w-xl leading-relaxed text-pretty">
                Unified faculty and student portal for Semester III B attendance tracking, CIE performance analytics, batch schedules, and verified student document records.
              </p>

              {/* Official Term & Academic Policy Strip */}
              <div className="rounded-xl border border-[var(--border)] bg-[var(--bg-soft)] p-3.5 text-xs space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2 font-semibold text-[var(--ink)]">
                  <span>2026–2027 Odd Semester · Room LH-3 APG-BLOCK 2nd Floor</span>
                  <span className="font-mono text-[11px] text-[var(--muted)]">W.E.F. 07.09.2026</span>
                </div>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11.5px] text-[var(--muted)] tabular-nums">
                  <span className="inline-flex items-center gap-1 text-[var(--mint-ink)] font-medium">
                    <IconCheck className="w-3.5 h-3.5" />
                    <span>Min Attendance 75%</span>
                  </span>
                  <span aria-hidden="true">•</span>
                  <span>CIE Qualifying 40%</span>
                  <span aria-hidden="true">•</span>
                  <span>Batches B1 / B2 / B3</span>
                </div>
              </div>
            </div>
          </div>

          {/* 1-Click Email Quick-Fill (no hardcoded passwords in bundle) */}
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--muted)]">
              <span className="font-medium">BITM AI &amp; ML Sem III B Directory (Click to Fill Email)</span>
              <span className="text-[11px]">Passwords are never stored in client code</span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.email}
                  type="button"
                  onClick={() => {
                    setMode("signin");
                    setEmail(acc.email);
                    setPassword("");
                    resetSecondaryFields();
                    setError("");
                    requestAnimationFrame(() => signInPwRef.current?.focus());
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
                {mode === "signin"
                  ? "Sign in to FacultyFlow"
                  : mode === "register"
                  ? "Student Registration"
                  : mode === "invite"
                  ? "Accept Invitation"
                  : "Reset Access"}
              </h2>
              <p className="text-xs text-[var(--muted)] mt-0.5">
                {mode === "signin"
                  ? "Use your BITM AI & ML institutional credentials."
                  : mode === "register"
                  ? "Create your Sem III B student portal account."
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
            className="grid grid-cols-2 sm:flex gap-1 p-1 rounded-2xl sm:rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-[11px] font-medium"
          >
            {[
              { id: "signin", label: "Sign In" },
              { id: "register", label: "Student Register" },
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
                className={`flex-1 min-h-[40px] sm:min-h-[34px] py-1.5 px-2 rounded-full transition-all border whitespace-nowrap inline-flex items-center justify-center ${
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
              className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] border border-[var(--pink-err-ink)]/25 text-xs font-medium flex items-start gap-2"
            >
              <IconAlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <div className="space-y-0.5">
                <div>{error}</div>
                {mode === "signin" && /incorrect email or password/i.test(error) && (
                  <div className="text-[11px] opacity-90 font-normal">
                    Verify your email, check Caps Lock, or use the <span className="font-semibold">Reset Access</span> tab if your password needs updating.
                  </div>
                )}
              </div>
            </div>
          )}

          {mode === "signin" && (
            <form onSubmit={handleSignIn} noValidate className="space-y-4">
              <div>
                <label htmlFor="login-email" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Institutional Email
                </label>
                <input
                  id="login-email"
                  type="email"
                  required
                  autoComplete="email"
                  aria-invalid={Boolean(fieldErrors.email)}
                  aria-describedby={fieldErrors.email ? "login-email-err" : undefined}
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    if (fieldErrors.email) setFieldErrors((p) => ({ ...p, email: "" }));
                  }}
                  className="field-input min-h-[44px]"
                  placeholder="likitha@bitm.edu"
                />
                {fieldErrors.email && (
                  <p id="login-email-err" role="alert" className="mt-1 text-[11px] font-medium text-[var(--pink-err-ink)]">
                    {fieldErrors.email}
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="login-password" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Password
                </label>
                <div className="relative">
                  <input
                    ref={signInPwRef}
                    id="login-password"
                    type={showPw ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    aria-invalid={Boolean(fieldErrors.password)}
                    aria-describedby={fieldErrors.password ? "login-pw-err" : undefined}
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (fieldErrors.password) setFieldErrors((p) => ({ ...p, password: "" }));
                    }}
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
                {fieldErrors.password && (
                  <p id="login-pw-err" role="alert" className="mt-1 text-[11px] font-medium text-[var(--pink-err-ink)]">
                    {fieldErrors.password}
                  </p>
                )}
              </div>

              <label className="flex items-center gap-2 text-xs text-[var(--ink-body)] cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                  className="rounded accent-[var(--accent)]"
                />
                <span>Keep me signed in on this device</span>
              </label>

              <button type="submit" disabled={loading} className="btn-primary w-full min-h-[44px]">
                {loading ? "Signing in..." : "Sign In to Campus Portal"}
              </button>
            </form>
          )}

          {mode === "register" && (
            <form onSubmit={handleRegister} noValidate className="space-y-3.5">
              <div>
                <label htmlFor="reg-name" className="block text-xs font-semibold mb-1 text-[var(--ink-body)]">
                  Full Name
                </label>
                <input
                  id="reg-name"
                  type="text"
                  required
                  autoComplete="name"
                  aria-invalid={Boolean(fieldErrors.regName)}
                  aria-describedby={fieldErrors.regName ? "reg-name-err" : undefined}
                  value={regName}
                  onChange={(e) => setRegName(e.target.value)}
                  className="field-input min-h-[42px]"
                  placeholder="Student full name"
                />
                {fieldErrors.regName && (
                  <p id="reg-name-err" role="alert" className="mt-1 text-[11px] font-medium text-[var(--pink-err-ink)]">
                    {fieldErrors.regName}
                  </p>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label htmlFor="reg-usn" className="block text-xs font-semibold mb-1 text-[var(--ink-body)]">
                    USN
                  </label>
                  <input
                    id="reg-usn"
                    type="text"
                    required
                    aria-invalid={Boolean(fieldErrors.regUsn)}
                    aria-describedby={fieldErrors.regUsn ? "reg-usn-err" : undefined}
                    value={regUsn}
                    onChange={(e) => setRegUsn(e.target.value.toUpperCase())}
                    className="field-input font-mono min-h-[42px]"
                    placeholder="3BR25AI066"
                  />
                  {fieldErrors.regUsn && (
                    <p id="reg-usn-err" role="alert" className="mt-1 text-[11px] font-medium text-[var(--pink-err-ink)]">
                      {fieldErrors.regUsn}
                    </p>
                  )}
                </div>

                <div>
                  <label htmlFor="reg-email" className="block text-xs font-semibold mb-1 text-[var(--ink-body)]">
                    Email
                  </label>
                  <input
                    id="reg-email"
                    type="email"
                    required
                    autoComplete="email"
                    aria-invalid={Boolean(fieldErrors.regEmail)}
                    aria-describedby={fieldErrors.regEmail ? "reg-email-err" : undefined}
                    value={regEmail}
                    onChange={(e) => setRegEmail(e.target.value)}
                    className="field-input min-h-[42px]"
                    placeholder="3br25ai066@student.college.edu"
                  />
                  {fieldErrors.regEmail && (
                    <p id="reg-email-err" role="alert" className="mt-1 text-[11px] font-medium text-[var(--pink-err-ink)]">
                      {fieldErrors.regEmail}
                    </p>
                  )}
                </div>
              </div>

              <div>
                <label htmlFor="reg-password" className="block text-xs font-semibold mb-1 text-[var(--ink-body)]">
                  Password
                </label>
                <div className="relative">
                  <input
                    id="reg-password"
                    type={showRegPw ? "text" : "password"}
                    required
                    autoComplete="new-password"
                    aria-invalid={Boolean(fieldErrors.regPassword)}
                    aria-describedby="reg-pw-strength"
                    value={regPassword}
                    onChange={(e) => setRegPassword(e.target.value)}
                    className="field-input min-h-[42px] pr-[72px]"
                    placeholder="Create a strong password"
                  />
                  <button
                    type="button"
                    onClick={() => setShowRegPw((v) => !v)}
                    aria-label={showRegPw ? "Hide password" : "Show password"}
                    className="absolute right-1.5 top-1/2 -translate-y-1/2 py-1.5 px-2.5 min-h-[32px] rounded-md text-xs font-semibold text-[var(--muted)] hover:text-[var(--ink)] transition-colors inline-flex items-center justify-center"
                  >
                    {showRegPw ? "Hide" : "Show"}
                  </button>
                </div>
                <PasswordStrength password={regPassword} email={regEmail} id="reg-pw-strength" />
                {fieldErrors.regPassword && (
                  <p role="alert" className="mt-1 text-[11px] font-medium text-[var(--pink-err-ink)]">
                    {fieldErrors.regPassword}
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="reg-confirm" className="block text-xs font-semibold mb-1 text-[var(--ink-body)]">
                  Confirm Password
                </label>
                <input
                  id="reg-confirm"
                  type={showRegPw ? "text" : "password"}
                  required
                  autoComplete="new-password"
                  aria-invalid={Boolean(fieldErrors.regConfirm)}
                  aria-describedby={fieldErrors.regConfirm ? "reg-confirm-err" : undefined}
                  value={regConfirm}
                  onChange={(e) => setRegConfirm(e.target.value)}
                  className="field-input min-h-[42px]"
                  placeholder="Re-enter password"
                />
                {fieldErrors.regConfirm && (
                  <p id="reg-confirm-err" role="alert" className="mt-1 text-[11px] font-medium text-[var(--pink-err-ink)]">
                    {fieldErrors.regConfirm}
                  </p>
                )}
              </div>

              <button type="submit" disabled={loading} className="btn-primary w-full min-h-[44px]">
                {loading ? "Creating account..." : "Register Student Account"}
              </button>
            </form>
          )}

          {mode === "invite" && (
            <form onSubmit={handleAcceptInvite} noValidate className="space-y-4">
              <div>
                <label htmlFor="invite-token" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Single-Use 24h Token (from HOD)
                </label>
                <input
                  id="invite-token"
                  required
                  aria-invalid={Boolean(fieldErrors.token)}
                  aria-describedby={fieldErrors.token ? "invite-token-err" : undefined}
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  className="field-input font-mono min-h-[44px]"
                  placeholder="Paste activation token"
                />
                {fieldErrors.token && (
                  <p id="invite-token-err" role="alert" className="mt-1 text-[11px] font-medium text-[var(--pink-err-ink)]">
                    {fieldErrors.token}
                  </p>
                )}
              </div>
              <div>
                <label htmlFor="invite-password" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Set Password
                </label>
                <div className="relative">
                  <input
                    id="invite-password"
                    type={showInvitePw ? "text" : "password"}
                    required
                    minLength={8}
                    autoComplete="new-password"
                    aria-invalid={Boolean(fieldErrors.invitePassword)}
                    aria-describedby="invite-pw-strength"
                    value={invitePassword}
                    onChange={(e) => setInvitePassword(e.target.value)}
                    className="field-input min-h-[44px] pr-[72px]"
                    placeholder="Create a strong password"
                  />
                  <button
                    type="button"
                    onClick={() => setShowInvitePw((v) => !v)}
                    aria-label={showInvitePw ? "Hide password" : "Show password"}
                    className="absolute right-1.5 top-1/2 -translate-y-1/2 py-1.5 px-2.5 min-h-[32px] rounded-md text-xs font-semibold text-[var(--muted)] hover:text-[var(--ink)] transition-colors inline-flex items-center justify-center"
                  >
                    {showInvitePw ? "Hide" : "Show"}
                  </button>
                </div>
                <PasswordStrength password={invitePassword} id="invite-pw-strength" />
                {fieldErrors.invitePassword && (
                  <p role="alert" className="mt-1 text-[11px] font-medium text-[var(--pink-err-ink)]">
                    {fieldErrors.invitePassword}
                  </p>
                )}
              </div>
              <button type="submit" disabled={loading} className="btn-ink w-full min-h-[44px]">
                {loading ? "Activating..." : "Activate Account"}
              </button>
            </form>
          )}

          {mode === "forgot" && (
            <form onSubmit={handleForgot} noValidate className="space-y-4">
              <div>
                <label htmlFor="forgot-email" className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">
                  Registered Email
                </label>
                <input
                  id="forgot-email"
                  type="email"
                  required
                  aria-invalid={Boolean(fieldErrors.forgotEmail)}
                  aria-describedby={fieldErrors.forgotEmail ? "forgot-email-err" : undefined}
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    if (fieldErrors.forgotEmail) setFieldErrors((p) => ({ ...p, forgotEmail: "" }));
                  }}
                  className="field-input min-h-[44px]"
                  placeholder="likitha@bitm.edu"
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
