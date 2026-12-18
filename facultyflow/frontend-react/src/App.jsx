import { Component, Suspense, lazy, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, clearAuth, getToken, getUser, setAuth } from "./api";
import Chatbot from "./components/Chatbot";
import Footer from "./components/Footer";
import { IconAlertTriangle, IconShield } from "./components/Icons";
import Navbar from "./components/Navbar";
import { PageSkeleton } from "./components/Skeleton";
import { CourseProvider } from "./context/CourseContext";
import { ThemeProvider } from "./context/ThemeContext";

const AcademicsCare = lazy(() => import("./pages/AcademicsCare"));
const Attendance = lazy(() => import("./pages/Attendance"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const DocumentRegistry = lazy(() => import("./pages/DocumentRegistry"));
const Governance = lazy(() => import("./pages/Governance"));
const Login = lazy(() => import("./pages/Login"));
const StudentCredentials = lazy(() => import("./pages/StudentCredentials"));
const StudentPortal = lazy(() => import("./pages/StudentPortal"));

class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error) {
    return { error };
  }
  render() {
    if (this.state.error) {
      return (
        <div className="min-h-dvh flex items-center justify-center p-6 bg-[var(--bg-canvas)] text-[var(--ink)]">
          <div className="editorial-card p-6 max-w-md w-full space-y-4 animate-reveal">
            <div className="flex items-center gap-3">
              <span className="w-10 h-10 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] flex items-center justify-center shrink-0">
                <IconAlertTriangle className="w-5 h-5" />
              </span>
              <div>
                <h2 className="text-lg font-semibold tracking-tight text-[var(--ink)]">View Recovered</h2>
                <p className="text-xs text-[var(--muted)]">An unexpected display issue occurred.</p>
              </div>
            </div>
            <p className="text-xs text-[var(--ink-body)] bg-[var(--bg-soft)] border border-[var(--border)] rounded-xl p-3 font-mono break-words">
              {String(this.state.error?.message || this.state.error)}
            </p>
            <button
              type="button"
              onClick={() => {
                clearAuth();
                this.setState({ error: null });
                window.location.href = "/login";
              }}
              className="btn-ink text-xs"
            >
              Return to Sign In
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

const ROUTE_TITLES = {
  "/dashboard": "Dashboard — BITM AI & ML",
  "/students": "Student Roster — BITM AI & ML",
  "/attendance": "Attendance Register — BITM AI & ML",
  "/marks": "CIE Marks — BITM AI & ML",
  "/academics": "CIE & Advisories — BITM AI & ML",
  "/deficits": "Needs Attention — BITM AI & ML",
  "/reports": "Academic Reports — BITM AI & ML",
  "/admin": "Department Governance — BITM AI & ML",
  "/governance": "Department Governance — BITM AI & ML",
  "/complaints": "Grievance Desk — BITM AI & ML",
  "/credentials": "Student Credentials — BITM AI & ML",
  "/document-registry": "Document Registry — BITM AI & ML",
  "/student": "Student Portal — BITM AI & ML",
};

function ProtectedLayout({ children, staffOnly = false, allowedRoles = null }) {
  const navigate = useNavigate();
  const location = useLocation();
  const token = getToken();
  const [verifiedUser, setVerifiedUser] = useState(() => getUser());

  useEffect(() => {
    document.title = ROUTE_TITLES[location.pathname] || "BITM AI & ML · Academic Portal";
  }, [location.pathname]);

  useEffect(() => {
    const syncUser = () => {
      const next = getUser();
      setVerifiedUser((prev) =>
        JSON.stringify(prev) === JSON.stringify(next) ? prev : next
      );
    };
    window.addEventListener("ff-auth-changed", syncUser);
    window.addEventListener("storage", syncUser);
    return () => {
      window.removeEventListener("ff-auth-changed", syncUser);
      window.removeEventListener("storage", syncUser);
    };
  }, []);

  useEffect(() => {
    if (!token) {
      setVerifiedUser(null);
      return;
    }
    let active = true;
    api("/auth/me")
      .then((u) => {
        if (!active || !u) return;
        const nextUser = u.user || u;
        setAuth(u.token || token, nextUser);
        setVerifiedUser(nextUser);
      })
      .catch(() => {
        // 401 is handled inside api() by clearing auth and redirecting to /login.
        // Keep current session on transient 5xx or timeout errors.
      });
    return () => {
      active = false;
    };
  }, [token]);

  if (!token || !verifiedUser) return <Navigate to="/login" replace />;

  const role = (verifiedUser.role || "").trim().toLowerCase();
  const effectiveRoles = allowedRoles || (staffOnly ? ["admin", "hod", "faculty"] : null);
  const isAllowed = !effectiveRoles || effectiveRoles.some((r) => r.toLowerCase() === role);

  if (!isAllowed) {
    if (role === "student") return <Navigate to="/student" replace />;
    return (
      <div className="min-h-dvh flex items-center justify-center p-6 bg-[var(--bg-canvas)] text-[var(--ink)]">
        <div role="alert" className="editorial-card p-6 max-w-md w-full space-y-4 animate-reveal">
          <div className="flex items-center justify-between gap-3">
            <span className="pill pill-red">
              <IconShield className="w-3.5 h-3.5" />
              Access Denied
            </span>
          </div>
          <div className="space-y-1.5">
            <h1 className="text-xl font-semibold tracking-tight text-[var(--ink)]">Restricted Section</h1>
            <p className="text-xs text-[var(--muted)] leading-relaxed">
              Your current role (<span className="font-mono font-semibold text-[var(--ink-body)]">{verifiedUser.role || "unknown"}</span>) does not have permission to access this page.
            </p>
          </div>
          <div className="pt-1">
            <button
              type="button"
              onClick={() => {
                clearAuth();
                navigate("/login", { replace: true });
              }}
              className="btn-ink text-xs"
            >
              Return to Sign In
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-dvh flex flex-col bg-[var(--bg-canvas)] text-[var(--ink)]">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
      <Navbar />
      <main id="main-content" tabIndex={-1} className="flex-1 max-w-7xl w-full mx-auto px-4 py-6 outline-none">
        {children}
      </main>
      <Footer />
      <Chatbot />
    </div>
  );
}

function DefaultRedirect() {
  const token = getToken();
  const user = getUser();
  if (!token || !user) return <Navigate to="/login" replace />;
  const role = (user.role || "").trim().toLowerCase();
  if (role === "student") return <Navigate to="/student" replace />;
  if (role === "principal") return <Navigate to="/admin" replace />;
  if (["admin", "hod", "faculty"].includes(role)) return <Navigate to="/dashboard" replace />;
  return <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <ThemeProvider>
      <ErrorBoundary>
        <CourseProvider>
          <Suspense fallback={<PageSkeleton />}>
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route path="/dashboard" element={<ProtectedLayout staffOnly><Dashboard /></ProtectedLayout>} />
              <Route path="/attendance" element={<ProtectedLayout staffOnly><Attendance /></ProtectedLayout>} />
              <Route path="/academics" element={<ProtectedLayout staffOnly><AcademicsCare /></ProtectedLayout>} />
              <Route path="/governance" element={<ProtectedLayout staffOnly><Governance /></ProtectedLayout>} />
              {/* Clean aliases so bookmarked legacy URLs open directly into the unified flow */}
              <Route path="/marks" element={<ProtectedLayout staffOnly><AcademicsCare defaultTab="marks" /></ProtectedLayout>} />
              <Route path="/deficits" element={<ProtectedLayout staffOnly><AcademicsCare defaultTab="advisories" /></ProtectedLayout>} />
              <Route path="/students" element={<ProtectedLayout staffOnly><Governance defaultTab="roster" /></ProtectedLayout>} />
              <Route path="/reports" element={<ProtectedLayout staffOnly><Governance defaultTab="reports" /></ProtectedLayout>} />
              <Route path="/admin" element={<ProtectedLayout allowedRoles={["admin", "hod", "principal"]}><Governance defaultTab="inbox" /></ProtectedLayout>} />
              <Route path="/complaints" element={<ProtectedLayout allowedRoles={["admin", "hod", "principal"]}><Governance defaultTab="inbox" /></ProtectedLayout>} />
              <Route
                path="/credentials"
                element={
                  <ProtectedLayout allowedRoles={["admin", "hod", "faculty"]}>
                    <StudentCredentials />
                  </ProtectedLayout>
                }
              />
              <Route
                path="/document-registry"
                element={
                  <ProtectedLayout allowedRoles={["admin", "hod", "faculty"]}>
                    <DocumentRegistry />
                  </ProtectedLayout>
                }
              />
              <Route path="/student" element={<ProtectedLayout><StudentPortal /></ProtectedLayout>} />
              <Route path="*" element={<DefaultRedirect />} />
            </Routes>
          </Suspense>
        </CourseProvider>
      </ErrorBoundary>
    </ThemeProvider>
  );
}
