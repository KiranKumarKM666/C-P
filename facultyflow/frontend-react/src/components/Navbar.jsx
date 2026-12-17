import { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { api, clearAuth, getUser, setAuth, getToken } from "../api";
import { useCourse } from "../context/CourseContext";

export default function Navbar() {
  const user = getUser();
  const navigate = useNavigate();
  const { courses, selectedCourseId, selectCourse } = useCourse();

  const [profileOpen, setProfileOpen] = useState(false);
  const [profile, setProfile] = useState({ name: user?.name || "", email: user?.email || "", password: "" });
  const [profileMsg, setProfileMsg] = useState("");
  const [profileErr, setProfileErr] = useState("");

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
        { to: "/dashboard", label: "Dashboard" },
        { to: "/students", label: "Students" },
        { to: "/attendance", label: "Attendance" },
        { to: "/marks", label: "Marks" },
        { to: "/deficits", label: "Needs Attention" },
        { to: "/reports", label: "Reports" },
        ...(isCredentialAuthorized(user)
          ? [
              { to: "/credentials", label: "Student Credentials" },
              { to: "/document-registry", label: "Document Registry" },
            ]
          : []),
        ...(isHod ? [{ to: "/admin", label: "Admin" }] : []),
      ]
    : role === "student"
    ? [{ to: "/student", label: "My Portal" }]
    : [];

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

  return (
    <>
      <header className="sticky top-0 z-30 border-b border-[var(--border)] bg-[#faf9f5]/90 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-4 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-4 overflow-x-auto">
            <div className="flex items-center gap-2.5 shrink-0">
              <span className="w-8 h-8 rounded-full bg-[var(--ink)] text-white flex items-center justify-center font-serif-display text-lg">
                *
              </span>
              <span className="font-serif-display font-semibold text-lg tracking-tight">FacultyFlow</span>
            </div>

            <nav className="flex items-center gap-0.5 text-[13px] font-medium">
              {links.map((lk) => (
                <NavLink
                  key={lk.to}
                  to={lk.to}
                  className={({ isActive }) =>
                    `px-3 py-1.5 rounded-full whitespace-nowrap transition-colors ${
                      isActive
                        ? "bg-[var(--bg-card-tint)] text-[var(--ink)] font-semibold"
                        : "text-[var(--muted)] hover:text-[var(--ink)] hover:bg-[var(--bg-soft)]"
                    }`
                  }
                >
                  {lk.label}
                </NavLink>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            {isStaff && courses.length > 0 && (
              <select
                aria-label="Active Course"
                value={selectedCourseId || ""}
                onChange={(e) => selectCourse(e.target.value)}
                className="field-select !w-auto !min-h-[34px] !py-1 !text-xs font-medium max-w-[190px]"
              >
                {courses.map((c) => (
                  <option key={c.course_id} value={c.course_id}>
                    {c.course_code} — {c.course_name}
                  </option>
                ))}
              </select>
            )}

            <button
              type="button"
              onClick={() => {
                setProfile({ name: user.name, email: user.email, password: "" });
                setProfileMsg("");
                setProfileErr("");
                setProfileOpen(true);
              }}
              title="Edit your account profile"
              className="hidden sm:flex items-center gap-2 px-3 py-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] hover:border-[var(--border-strong)] text-xs cursor-pointer"
            >
              <span className="font-semibold">{user.name}</span>
              <span className="uppercase text-[10px] font-mono text-[var(--muted)]">{user.role}</span>
            </button>

            <button type="button" onClick={logout} className="btn-outline !min-h-[34px] !py-1 !px-3.5 !text-xs">
              Sign out
            </button>
          </div>
        </div>
      </header>

      {profileOpen && (
        <div
          className="fixed inset-0 z-50 bg-black/25 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={(e) => e.target === e.currentTarget && setProfileOpen(false)}
        >
          <form onSubmit={saveProfile} className="editorial-card w-full max-w-md p-6 space-y-4 animate-reveal">
            <div className="flex items-center justify-between">
              <h2 className="font-serif-display text-xl font-medium">Edit Profile</h2>
              <button type="button" onClick={() => setProfileOpen(false)} className="text-xs text-[var(--muted)]">Close</button>
            </div>
            {profileErr && <div className="p-2.5 rounded-lg bg-[var(--pink-err-bg)] text-[var(--pink-err-ink)] text-xs">{profileErr}</div>}
            {profileMsg && <div className="p-2.5 rounded-lg bg-[var(--mint-bg)] text-[var(--mint-ink)] text-xs">{profileMsg}</div>}
            <div>
              <label className="block text-xs font-semibold mb-1">Full Name</label>
              <input required value={profile.name} onChange={(e) => setProfile({ ...profile, name: e.target.value })} className="field-input" />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">Email</label>
              <input required type="email" value={profile.email} onChange={(e) => setProfile({ ...profile, email: e.target.value })} className="field-input" />
            </div>
            <div>
              <label className="block text-xs font-semibold mb-1">New Password (optional)</label>
              <input type="password" minLength={6} value={profile.password} onChange={(e) => setProfile({ ...profile, password: e.target.value })} placeholder="Leave blank to keep existing password" className="field-input" />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button type="button" onClick={() => setProfileOpen(false)} className="btn-outline">Close</button>
              <button type="submit" className="btn-coral">Save Profile</button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
