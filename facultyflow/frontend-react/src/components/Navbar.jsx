import { useEffect, useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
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

const THEME_META = {
  light: { label: "Light", Icon: IconSun },
  dark: { label: "Dark", Icon: IconMoon },
  system: { label: "Auto", Icon: IconMonitor },
};

export default function Navbar() {
  const user = getUser();
  const navigate = useNavigate();
  const { courses, selectedCourseId, selectCourse } = useCourse();
  const { theme, setTheme, cycleTheme } = useTheme();

  const [profileOpen, setProfileOpen] = useState(false);
  const [profile, setProfile] = useState({ name: user?.name || "", email: user?.email || "", password: "" });
  const [profileMsg, setProfileMsg] = useState("");
  const [profileErr, setProfileErr] = useState("");

  useEffect(() => {
    if (!profileOpen) return;
    const onKey = (e) => {
      if (e.key === "Escape") setProfileOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [profileOpen]);

  const logout = () => {
    clearAuth();
    navigate("/login");
  };

  if (!user) return null;

  const role = (user.role || "").trim().toLowerCase();
  const isCredentialAuthorized = (u) =>
    ["admin", "hod", "faculty"].includes((u?.role || "").trim().toLowerCase());
  const isStaff = isCredentialAuthorized(user);
  const isHod = ["admin", "hod"].includes(role);

  const links = isStaff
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
        ...(isHod ? [{ to: "/admin", label: "Admin", Icon: IconShield }] : []),
      ]
    : role === "student"
    ? [{ to: "/student", label: "My Portal", Icon: IconGraduationCap }]
    : [];

  const openProfile = () => {
    setProfile({ name: user.name, email: user.email, password: "" });
    setProfileMsg("");
    setProfileErr("");
    setProfileOpen(true);
  };

  const saveProfile = async (e) => {
    e.preventDefault();
    setProfileErr("");
    setProfileMsg("");
    try {
      const body = { name: profile.name, email: profile.email };
      if (profile.password) body.password = profile.password;
      const updated = await api("/auth/me", { method: "PUT", body });
      setAuth(getToken(), updated);
      setProfile({ name: updated.name, email: updated.email, password: "" });
      setProfileMsg("Profile updated cleanly.");
    } catch (err) {
      setProfileErr(err.message);
    }
  };

  const ActiveThemeIcon = THEME_META[theme]?.Icon || IconMonitor;
  const activeThemeLabel = THEME_META[theme]?.label || "Auto";

  return (
    <>
      <header className="sticky top-0 z-30 border-b border-[var(--border)] bg-[var(--bg-material)] backdrop-blur-xl supports-[backdrop-filter]:bg-[var(--bg-material)]">
        <div className="max-w-7xl mx-auto px-4 min-w-0">
          {/* Row 1: Brand + Course Picker + Theme Switcher + Profile + Sign out */}
          <div className="py-2.5 flex flex-wrap items-center justify-between gap-2 min-w-0">
            <div className="flex items-center gap-2.5 shrink-0 min-w-0">
              <span className="w-8 h-8 rounded-xl bg-[var(--ink)] text-[var(--ink-inverse)] flex items-center justify-center shadow-sm shrink-0">
                <IconGraduationCap className="w-4 h-4" />
              </span>
              <span className="font-semibold text-[16px] tracking-tight text-[var(--ink)] truncate">
                FacultyFlow
              </span>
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
                className="md:hidden min-w-[40px] min-h-[40px] sm:min-w-[34px] sm:min-h-[34px] rounded-full bg-[var(--bg-soft)] border border-[var(--border)] hover:border-[var(--border-strong)] flex items-center justify-center text-[var(--ink)] transition-colors"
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
                className="btn-outline !min-h-[40px] sm:!min-h-[34px] !py-1 !px-3 !text-xs shrink-0"
              >
                <IconLogOut className="w-3.5 h-3.5" />
                <span>Sign out</span>
              </button>
            </div>
          </div>

          {/* Row 2: Always-visible horizontal pill navigation strip (375px safe, zero page overflow) */}
          <nav aria-label="Primary navigation" className="w-full overflow-x-auto no-scrollbar pb-2.5 pt-0.5">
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

      {profileOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={(e) => e.target === e.currentTarget && setProfileOpen(false)}
        >
          <form
            role="dialog"
            aria-modal="true"
            aria-labelledby="edit-profile-heading"
            onSubmit={saveProfile}
            className="editorial-card w-full max-w-md overflow-hidden animate-reveal shadow-float"
          >
            <div className="px-6 py-4 border-b border-[var(--border)] bg-[var(--bg-material-thick)] flex items-center justify-between">
              <h2 id="edit-profile-heading" className="text-[17px] font-semibold tracking-tight text-[var(--ink)]">
                Edit Profile
              </h2>
              <button
                type="button"
                onClick={() => setProfileOpen(false)}
                aria-label="Close Edit Profile"
                className="w-8 h-8 rounded-full bg-[var(--bg-soft)] hover:bg-[var(--bg-card-tint)] text-[var(--muted)] hover:text-[var(--ink)] flex items-center justify-center transition-colors"
              >
                <IconX className="w-4 h-4" />
              </button>
            </div>

            <div className="p-6 space-y-4">
              {profileErr && (
                <div className="p-3 rounded-xl bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs font-medium flex items-center gap-2">
                  <IconAlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{profileErr}</span>
                </div>
              )}
              {profileMsg && (
                <div className="p-3 rounded-xl bg-[var(--mint-bg)] text-[var(--mint-ink)] text-xs font-medium flex items-center gap-2">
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

              <div>
                <label htmlFor="profile-password" className="block text-xs font-semibold text-[var(--ink-body)] mb-1.5">
                  New Password (optional)
                </label>
                <input
                  id="profile-password"
                  type="password"
                  minLength={6}
                  value={profile.password}
                  onChange={(e) => setProfile({ ...profile, password: e.target.value })}
                  placeholder="Leave blank to keep existing password"
                  className="field-input"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button type="button" onClick={() => setProfileOpen(false)} className="btn-outline">
                  Close
                </button>
                <button type="submit" className="btn-primary">
                  Save Profile
                </button>
              </div>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
