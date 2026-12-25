import { useEffect, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { api, clearAuth, getToken, getUser, setAuth } from "../api";
import { useCourse } from "../context/CourseContext";
import { useTheme } from "../context/ThemeContext";
import {
  IconAlertTriangle,
  IconChartBar,
  IconCheckCircle,
  IconDashboard,
  IconDatabase,
  IconFileText,
  IconFolderLock,
  IconGraduationCap,
  IconLogOut,
  IconMonitor,
  IconMoon,
  IconShield,
  IconSun,
  IconUser,
  IconUsers,
  IconX,
} from "./Icons";
import Modal from "./Modal";
import PasswordStrength, { evaluatePasswordStrength } from "./PasswordStrength";

const THEME_META = {
  light: { label: "Light", Icon: IconSun },
  dark: { label: "Dark", Icon: IconMoon },
  system: { label: "Auto", Icon: IconMonitor },
};

export default function Navbar() {
  const [user, setUser] = useState(() => getUser());
  const navigate = useNavigate();
  const location = useLocation();
  const navRef = useRef(null);
  const { courses, selectedCourseId, selectCourse } = useCourse();
  const { theme, setTheme, cycleTheme } = useTheme();

  const [profileOpen, setProfileOpen] = useState(false);
  const [profile, setProfile] = useState({
    name: user?.name || "",
    email: user?.email || "",
    currentPassword: "",
    newPassword: "",
    confirmPassword: "",
  });
  const [showNewPw, setShowNewPw] = useState(false);
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileMsg, setProfileMsg] = useState("");
  const [profileErr, setProfileErr] = useState("");

  useEffect(() => {
    const syncUser = () => setUser(getUser());
    window.addEventListener("ff-auth-changed", syncUser);
    window.addEventListener("storage", syncUser);
    return () => {
      window.removeEventListener("ff-auth-changed", syncUser);
      window.removeEventListener("storage", syncUser);
    };
  }, []);

  const logout = () => {
    clearAuth();
    window.dispatchEvent(new Event("ff-auth-changed"));
    navigate("/login");
  };

  const role = (user?.role || "").trim().toLowerCase();
  const isCredentialAuthorized = (u) =>
    ["admin", "hod", "faculty"].includes((u?.role || "").trim().toLowerCase());
  const isStaff = isCredentialAuthorized(user);
  const isAdmin = role === "admin" || role === "hod";
  const isPrincipal = role === "principal";

  const links = !user
    ? []
    : isStaff
    ? [
        { to: "/dashboard", label: "Dashboard", Icon: IconDashboard },
        { to: "/students", label: "Students", Icon: IconUsers },
        { to: "/attendance", label: "Attendance", Icon: IconCheckCircle },
        { to: "/marks", label: "Marks", Icon: IconChartBar },
        { to: "/deficits", label: "Needs Attention", Icon: IconAlertTriangle },
        { to: "/reports", label: "Reports", Icon: IconFileText },
        ...(isCredentialAuthorized(user)
          ? [
              { to: "/credentials", label: "Student Credentials", Icon: IconFolderLock },
              { to: "/document-registry", label: "Document Registry", Icon: IconDatabase },
            ]
          : []),
        ...(isAdmin ? [{ to: "/admin", label: "Admin", Icon: IconShield }] : []),
      ]
    : isPrincipal
    ? [{ to: "/admin", label: "Grievance Desk", Icon: IconShield }]
    : role === "student"
    ? [{ to: "/student", label: "My Portal", Icon: IconGraduationCap }]
    : [];

  useEffect(() => {
    const navEl = navRef.current;
    if (!navEl) return;
    const activeEl = navEl.querySelector('[aria-current="page"]');
    if (!activeEl) return;
    const navRect = navEl.getBoundingClientRect();
    const linkRect = activeEl.getBoundingClientRect();
    if (linkRect.left < navRect.left || linkRect.right > navRect.right) {
      const targetLeft =
        navEl.scrollLeft + (linkRect.left - navRect.left) - (navRect.width - linkRect.width) / 2;
      if (typeof navEl.scrollTo === "function") {
        navEl.scrollTo({ left: Math.max(0, targetLeft), behavior: "smooth" });
      } else {
        navEl.scrollLeft = Math.max(0, targetLeft);
      }
    }
  }, [location.pathname, links.length]);

  if (!user) return null;

  const openProfile = () => {
    setProfile({
      name: user.name || "",
      email: user.email || "",
      currentPassword: "",
      newPassword: "",
      confirmPassword: "",
    });
    setShowNewPw(false);
    setProfileMsg("");
    setProfileErr("");
    setProfileOpen(true);
  };

  const emailChanged =
    profile.email.trim().toLowerCase() !== String(user?.email || "").trim().toLowerCase();
  const wantsPasswordChange = Boolean(profile.newPassword);

  const saveProfile = async (e) => {
    e.preventDefault();
    setProfileErr("");
    setProfileMsg("");

    const trimmedName = profile.name.trim();
    const trimmedEmail = profile.email.trim().toLowerCase();
    if (trimmedName.length < 2) {
      setProfileErr("Full name must be at least 2 characters.");
      return;
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setProfileErr("Enter a valid email address.");
      return;
    }
    if (wantsPasswordChange) {
      const check = evaluatePasswordStrength(profile.newPassword, trimmedEmail);
      if (!check.valid) {
        setProfileErr("New password does not meet the strength requirements.");
        return;
      }
      if (profile.newPassword !== profile.confirmPassword) {
        setProfileErr("New password and confirmation do not match.");
        return;
      }
    }
    if ((emailChanged || wantsPasswordChange) && !profile.currentPassword) {
      setProfileErr("Enter your current password to change email or password.");
      return;
    }

    setProfileSaving(true);
    try {
      const body = { name: trimmedName, email: trimmedEmail };
      if (emailChanged || wantsPasswordChange) {
        body.current_password = profile.currentPassword;
      }
      if (wantsPasswordChange) {
        body.new_password = profile.newPassword;
      }
      const res = await api("/auth/me", { method: "PUT", body });
      const nextUser = res?.user || res;
      const nextToken = res?.token || getToken();
      setAuth(nextToken, nextUser);
      setUser(nextUser);
      window.dispatchEvent(new Event("ff-auth-changed"));
      setProfile({
        name: nextUser.name || trimmedName,
        email: nextUser.email || trimmedEmail,
        currentPassword: "",
        newPassword: "",
        confirmPassword: "",
      });
      setProfileMsg("Profile updated cleanly.");
    } catch (err) {
      setProfileErr(err.message);
    } finally {
      setProfileSaving(false);
    }
  };

  const ActiveThemeIcon = THEME_META[theme]?.Icon || IconMonitor;
  const activeThemeLabel = THEME_META[theme]?.label || "Auto";

  return (
    <>
      <header className="no-print sticky top-0 z-30 border-b border-[var(--border)] bg-[var(--bg-material)] backdrop-blur-xl supports-[backdrop-filter]:bg-[var(--bg-material)]">
        <div className="max-w-7xl mx-auto px-3 sm:px-4 min-w-0">
          {/* Row 1: Brand + Course Picker + Theme Switcher + Profile + Sign out */}
          <div className="py-2 sm:py-2.5 flex flex-wrap items-center justify-between gap-2 min-w-0">
            <div className="flex items-center gap-2 sm:gap-2.5 shrink-0 min-w-0">
              <span className="w-7 h-7 sm:w-8 sm:h-8 rounded-xl bg-[var(--ink)] text-[var(--ink-inverse)] flex items-center justify-center shadow-sm shrink-0">
                <IconGraduationCap className="w-4 h-4" />
              </span>
              <div className="min-w-0">
                <div className="font-semibold text-[15px] sm:text-[16px] tracking-tight text-[var(--ink)] leading-tight whitespace-nowrap">
                  FacultyFlow
                </div>
                <div className="hidden sm:block text-[10.5px] font-medium text-[var(--muted)] leading-none mt-0.5 whitespace-nowrap">
                  BITM · Dept. of AI &amp; ML · Sem III B
                </div>
              </div>
            </div>

            {isStaff && courses.length > 0 && (
              <div className="w-full sm:w-auto sm:max-w-[200px] order-last sm:order-none min-w-0 sm:ml-auto sm:mr-1">
                <select
                  aria-label="Active Course"
                  value={selectedCourseId || ""}
                  onChange={(e) => selectCourse(e.target.value)}
                  className="field-select w-full !min-h-[36px] !py-1 !px-2.5 !text-xs font-medium truncate"
                >
                  {courses.map((c) => (
                    <option key={c.course_id} value={c.course_id}>
                      {c.course_code} — {c.course_name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
              {/* Compact cycle button on <640px */}
              <button
                type="button"
                onClick={cycleTheme}
                aria-label={`Theme: ${activeThemeLabel} (switch)`}
                title={`Theme: ${activeThemeLabel} — click to switch`}
                className="sm:hidden min-w-[40px] min-h-[40px] rounded-full bg-[var(--bg-soft)] border border-[var(--border)] hover:border-[var(--border-strong)] flex items-center justify-center text-[var(--ink)] transition-colors"
              >
                <ActiveThemeIcon className="w-4 h-4" />
              </button>

              {/* Segmented theme switcher on sm:+ */}
              <div
                role="group"
                aria-label="Appearance theme"
                className="hidden sm:inline-flex items-center p-0.5 rounded-full bg-[var(--bg-soft)] border border-[var(--border)]"
              >
                {["light", "dark", "system"].map((mode) => {
                  const { label, Icon } = THEME_META[mode];
                  const selected = theme === mode;
                  return (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => setTheme(mode)}
                      aria-pressed={selected}
                      className={`px-2.5 py-1 rounded-full text-[11.5px] font-medium flex items-center gap-1 transition-all border ${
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

              {/* Compact profile icon on <md */}
              <button
                type="button"
                onClick={openProfile}
                aria-label="Edit your account profile"
                title="Edit your account profile"
                className="md:hidden min-w-[40px] min-h-[40px] sm:min-w-[36px] sm:min-h-[36px] rounded-full bg-[var(--bg-soft)] border border-[var(--border)] hover:border-[var(--border-strong)] flex items-center justify-center text-[var(--ink)] transition-colors"
              >
                <IconUser className="w-4 h-4" />
              </button>

              {/* Full profile pill on md:+ */}
              <button
                type="button"
                onClick={openProfile}
                title="Edit your account profile"
                className="hidden md:flex items-center gap-2 px-3 py-1 min-h-[34px] rounded-full bg-[var(--bg-soft)] border border-[var(--border)] hover:border-[var(--border-strong)] text-xs cursor-pointer transition-colors max-w-[190px]"
              >
                <IconUser className="w-3.5 h-3.5 text-[var(--muted)] shrink-0" />
                <span className="font-semibold text-[var(--ink)] truncate">{user.name}</span>
                <span className="uppercase text-[10px] font-mono text-[var(--muted)] shrink-0">{user.role}</span>
              </button>

              <button
                type="button"
                onClick={logout}
                className="btn-outline !min-h-[36px] sm:!min-h-[34px] !py-1 !px-2.5 sm:!px-3 !text-xs whitespace-nowrap shrink-0"
              >
                <IconLogOut className="w-3.5 h-3.5" />
                <span>Sign out</span>
              </button>
            </div>
          </div>

          {/* Row 2: Always-visible horizontal pill navigation strip (375px safe, zero page overflow) */}
          <nav ref={navRef} aria-label="Primary navigation" className="w-full overflow-x-auto no-scrollbar pb-2 sm:pb-2.5 pt-0.5">
            <div className="inline-flex items-center gap-1 p-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)]">
              {links.map((lk) => {
                const NavIcon = lk.Icon;
                return (
                  <NavLink
                    key={lk.to}
                    to={lk.to}
                    className={({ isActive }) =>
                      `inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full whitespace-nowrap text-[12.5px] transition-all border ${
                        isActive
                          ? "bg-[var(--bg-surface)] text-[var(--ink)] font-semibold border-[var(--border)] shadow-sm"
                          : "border-transparent text-[var(--muted)] font-medium hover:text-[var(--ink)]"
                      }`
                    }
                  >
                    <NavIcon className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{lk.label}</span>
                  </NavLink>
                );
              })}
            </div>
          </nav>
        </div>
      </header>

      <Modal
        open={profileOpen}
        onClose={() => setProfileOpen(false)}
        labelledBy="edit-profile-heading"
        maxWidthClass="max-w-md"
      >
        <form onSubmit={saveProfile} className="flex flex-col overflow-hidden">
          <div className="px-6 py-4 border-b border-[var(--border)] bg-[var(--bg-material-thick)] flex items-center justify-between">
            <h2 id="edit-profile-heading" className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">
              Edit Profile
            </h2>
            <button
              type="button"
              onClick={() => setProfileOpen(false)}
              aria-label="Close Edit Profile"
              className="w-9 h-9 rounded-full bg-[var(--bg-soft)] hover:bg-[var(--bg-card-tint)] text-[var(--muted)] hover:text-[var(--ink)] flex items-center justify-center transition-colors"
            >
              <IconX className="w-4 h-4" />
            </button>
          </div>

          <div className="p-6 space-y-4 overflow-y-auto">
            {profileErr && (
              <div
                role="alert"
                className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs font-medium flex items-center gap-2"
              >
                <IconAlertTriangle className="w-4 h-4 shrink-0" />
                <span>{profileErr}</span>
              </div>
            )}
            {profileMsg && (
              <div
                role="status"
                className="p-3 rounded-xl bg-[var(--mint-bg)] text-[var(--mint-ink)] text-xs font-medium flex items-center gap-2"
              >
                <IconCheckCircle className="w-4 h-4 shrink-0" />
                <span>{profileMsg}</span>
              </div>
            )}

            <div>
              <label htmlFor="profile-name" className="block text-xs font-semibold text-[var(--ink-body)] mb-1.5">
                Full Name
              </label>
              <input
                id="profile-name"
                required
                value={profile.name}
                onChange={(e) => setProfile({ ...profile, name: e.target.value })}
                className="field-input"
              />
            </div>

            <div>
              <label htmlFor="profile-email" className="block text-xs font-semibold text-[var(--ink-body)] mb-1.5">
                Email
              </label>
              <input
                id="profile-email"
                required
                type="email"
                value={profile.email}
                onChange={(e) => setProfile({ ...profile, email: e.target.value })}
                className="field-input"
              />
            </div>

            {(emailChanged || wantsPasswordChange) && (
              <div>
                <label htmlFor="profile-current-password" className="block text-xs font-semibold text-[var(--ink-body)] mb-1.5">
                  Current Password <span className="text-[var(--pink-err-ink)]">*</span>
                </label>
                <input
                  id="profile-current-password"
                  type="password"
                  required
                  autoComplete="current-password"
                  value={profile.currentPassword}
                  onChange={(e) => setProfile({ ...profile, currentPassword: e.target.value })}
                  placeholder="Required to verify email or password change"
                  className="field-input"
                />
              </div>
            )}

            <div>
              <label htmlFor="profile-password" className="block text-xs font-semibold text-[var(--ink-body)] mb-1.5">
                New Password (optional)
              </label>
              <div className="relative">
                <input
                  id="profile-password"
                  type={showNewPw ? "text" : "password"}
                  autoComplete="new-password"
                  aria-describedby="profile-pw-strength"
                  value={profile.newPassword}
                  onChange={(e) => setProfile({ ...profile, newPassword: e.target.value })}
                  placeholder="Leave blank to keep existing password"
                  className="field-input pr-[72px]"
                />
                <button
                  type="button"
                  onClick={() => setShowNewPw((v) => !v)}
                  aria-label={showNewPw ? "Hide new password" : "Show new password"}
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 py-1.5 px-2.5 min-h-[32px] rounded-md text-xs font-semibold text-[var(--muted)] hover:text-[var(--ink)] transition-colors inline-flex items-center justify-center"
                >
                  {showNewPw ? "Hide" : "Show"}
                </button>
              </div>
              <PasswordStrength password={profile.newPassword} email={profile.email} id="profile-pw-strength" />
            </div>

            {wantsPasswordChange && (
              <div>
                <label htmlFor="profile-confirm-password" className="block text-xs font-semibold text-[var(--ink-body)] mb-1.5">
                  Confirm New Password
                </label>
                <input
                  id="profile-confirm-password"
                  type={showNewPw ? "text" : "password"}
                  required
                  autoComplete="new-password"
                  value={profile.confirmPassword}
                  onChange={(e) => setProfile({ ...profile, confirmPassword: e.target.value })}
                  placeholder="Re-enter new password"
                  className="field-input"
                />
              </div>
            )}

            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setProfileOpen(false)} className="btn-outline">
                Close
              </button>
              <button type="submit" disabled={profileSaving} className="btn-primary">
                {profileSaving ? "Saving..." : "Save Profile"}
              </button>
            </div>
          </div>
        </form>
      </Modal>
    </>
  );
}
