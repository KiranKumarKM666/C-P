import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, setAuth } from "../api";
import { Toast } from "../components/Toast";
import { useCourse } from "../context/CourseContext";

const DEMO_ACCOUNTS = [
  { label: "HOD / Admin", email: "hod@college.edu", pw: "admin123", role: "Department Head", badge: "pill-lilac" },
  { label: "Prof. Meera", email: "meera@college.edu", pw: "faculty123", role: "CS301 Faculty", badge: "pill-green" },
  { label: "Prof. Ravi", email: "ravi@college.edu", pw: "faculty123", role: "CS302 Faculty", badge: "pill-green" },
  { label: "Asha Rao", email: "asha@college.edu", pw: "student123", role: "1XX23CS001 Student", badge: "pill-amber" },
];

export default function Login() {
  const navigate = useNavigate();
  const { refreshCourses } = useCourse();
  const [mode, setMode] = useState("signin"); // signin | invite | forgot
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [token, setToken] = useState("");
  const [reason, setReason] = useState("");
  const [imgOk, setImgOk] = useState(true);
  const [toast, setToast] = useState({ msg: "", type: "success" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const handleSignIn = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const res = await api("/auth/login", { method: "POST", body: { email, password } });
      setAuth(res.token, res.user);
      if (res.user.role !== "student") await refreshCourses();
      navigate(res.user.role === "student" ? "/student" : "/dashboard");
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
      const res = await api("/invitations/accept", { method: "POST", body: { token, password } });
      setToast({ msg: `Activated ${res.email} (${res.role}). Sign in now.`, type: "success" });
      setEmail(res.email);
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
      setMode("signin");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-dvh bg-[var(--bg-canvas)] flex flex-col justify-between">
      <Toast message={toast.msg} type={toast.type} onClear={() => setToast({ msg: "", type: "success" })} />

      <div className="max-w-6xl w-full mx-auto px-4 py-8 sm:py-12 flex-1 grid lg:grid-cols-12 gap-8 items-center">
        {/* Left: Higgsfield-inspired layered porcelain editorial hero */}
        <div className="lg:col-span-7 space-y-6 animate-reveal">
          <div className="flex items-center gap-2.5">
            <span className="w-8 h-8 rounded-full bg-[var(--ink)] text-white flex items-center justify-center font-serif-display text-lg">
              *
            </span>
            <span className="font-serif-display font-semibold text-xl tracking-tight">FacultyFlow</span>
            <span className="pill pill-neutral font-mono ml-2">v2.0 Early-Warning Ops</span>
          </div>

          <div className="relative overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--bg-soft)] p-6 sm:p-8 shadow-sm">
            {imgOk && (
              <img
                src="https://images.unsplash.com/photo-1523050854058-8df90110c9f1?auto=format&fit=crop&w=1400&q=80"
                alt="University academic study hall"
                onError={() => setImgOk(false)}
                className="editorial-photo absolute inset-0 w-full h-full object-cover opacity-20 animate-hero-pan pointer-events-none"
              />
            )}
            <div className="relative z-10 space-y-4">
              <div className="text-xs font-mono uppercase tracking-widest text-[var(--coral)] font-semibold">
                Capture → Verify → Commit → Care
              </div>
              <h1 className="font-serif-display text-4xl sm:text-5xl font-normal text-[var(--ink)] leading-[1.08]">
                Academic clarity without noise.
              </h1>
              <p className="text-sm sm:text-base text-[var(--ink-body)] max-w-xl leading-relaxed text-pretty">
                Reconcile period attendance against verified rosters, resolve ambiguous USNs before commit, compute explainable recovery math, and keep parents & students informed with human approval.
              </p>

              {/* Claude Code style clean sample terminal block */}
              <div className="claude-terminal p-3.5 text-xs leading-relaxed">
                <div className="text-[#a09d96] mb-1">$ facultyflow import --session CS301-P2 --verify</div>
                <div>
                  <span className="text-[#5db872]">✓ 11 matched</span> •{" "}
                  <span className="text-[#e8a55a]">1 ambiguous resolved (021 → 1XX23CS021)</span> •{" "}
                  <span className="text-[#cc785c]">Audit trail locked</span>
                </div>
              </div>
            </div>
          </div>

          {/* 1-Click Synthetic Demo Quick-Fill */}
          <div className="space-y-2">
            <div className="text-xs font-mono uppercase tracking-wider text-[var(--muted)]">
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
                    setError("");
                  }}
                  className="editorial-card editorial-card-interactive p-3 text-left"
                >
                  <span className={`pill ${acc.badge} !text-[10px] mb-1.5`}>{acc.role}</span>
                  <div className="font-semibold text-xs text-[var(--ink)]">{acc.label}</div>
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Clean Claude x Figma Porcelain Sign-In Card */}
        <div className="lg:col-span-5 editorial-card p-6 sm:p-8 space-y-5 animate-reveal">
          <div className="flex gap-1.5 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs font-medium">
            {[
              { id: "signin", label: "Sign In" },
              { id: "invite", label: "Accept Invite" },
              { id: "forgot", label: "Reset Access" },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => {
                  setMode(t.id);
                  setError("");
                }}
                className={`flex-1 py-2 px-3 rounded-full transition-colors ${
                  mode === t.id ? "bg-[var(--ink)] text-white font-semibold" : "text-[var(--muted)] hover:text-[var(--ink)]"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {error && (
            <div className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs font-medium">
              {error}
            </div>
          )}

          {mode === "signin" && (
            <form onSubmit={handleSignIn} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">Institutional Email</label>
                <input
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="field-input"
                  placeholder="meera@college.edu"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1.5 text-[var(--ink-body)]">Password</label>
                <div className="relative">
                  <input
                    type={showPw ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="field-input pr-16"
                    placeholder="••••••••"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPw((v) => !v)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-xs font-semibold text-[var(--muted)] hover:text-[var(--ink)]"
                  >
                    {showPw ? "Hide" : "Show"}
                  </button>
                </div>
              </div>

              <button type="submit" disabled={loading} className="btn-coral w-full">
                {loading ? "Signing in..." : "Continue to Workspace"}
              </button>
            </form>
          )}

          {mode === "invite" && (
            <form onSubmit={handleAcceptInvite} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold mb-1.5">Single-Use 24h Token (from HOD)</label>
                <input required value={token} onChange={(e) => setToken(e.target.value)} className="field-input font-mono" placeholder="Paste activation token" />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1.5">Set Password (min 6 chars)</label>
                <input type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)} className="field-input" />
              </div>
              <button type="submit" disabled={loading} className="btn-ink w-full">
                {loading ? "Activating..." : "Activate Account"}
              </button>
            </form>
          )}

          {mode === "forgot" && (
            <form onSubmit={handleForgot} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold mb-1.5">Registered Email</label>
                <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="field-input" />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1.5">Reason for HOD Queue</label>
                <input required value={reason} onChange={(e) => setReason(e.target.value)} className="field-input" placeholder="Need password reset" />
              </div>
              <button type="submit" disabled={loading} className="btn-ink w-full">
                Submit Reset Request
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
