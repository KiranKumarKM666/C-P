import { NavLink, useNavigate } from "react-router-dom";
import { clearAuth, getUser } from "../api";
import { useCourse } from "../context/CourseContext";

export default function Navbar() {
  const user = getUser();
  const navigate = useNavigate();
  const { courses, selectedCourseId, selectCourse } = useCourse();

  const logout = () => {
    clearAuth();
    navigate("/login");
  };

  if (!user) return null;

  const isStaff = user.role === "faculty" || user.role === "admin";
  const isHod = user.role === "admin";

  const links = isStaff
    ? [
        { to: "/dashboard", label: "Overview" },
        { to: "/attendance", label: "Attendance" },
        { to: "/academics", label: "Marks & Advisories" },
        { to: "/governance", label: isHod ? "Governance & Reports" : "Roster & Reports" },
      ]
    : [{ to: "/student", label: "My Portal" }];

  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border)] bg-[#faf9f5]/90 backdrop-blur-md">
      <div className="max-w-6xl mx-auto px-4 h-16 flex items-center justify-between gap-4">
        <div className="flex items-center gap-6 overflow-x-auto">
          <div className="flex items-center gap-2.5 shrink-0">
            {/* Claude-inspired clean editorial asterisk mark */}
            <span className="w-8 h-8 rounded-full bg-[var(--ink)] text-white flex items-center justify-center font-serif-display text-lg">
              *
            </span>
            <span className="font-serif-display font-semibold text-lg tracking-tight">FacultyFlow</span>
          </div>

          <nav className="flex items-center gap-1 text-[13px] font-medium">
            {links.map((lk) => (
              <NavLink
                key={lk.to}
                to={lk.to}
                className={({ isActive }) =>
                  `px-3.5 py-1.5 rounded-full whitespace-nowrap transition-colors ${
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

          <div className="hidden sm:flex items-center gap-2 px-3 py-1 rounded-full bg-[var(--bg-soft)] border border-[var(--border)] text-xs">
            <span className="font-semibold">{user.name}</span>
            <span className="uppercase text-[10px] font-mono text-[var(--muted)]">{user.role}</span>
          </div>

          <button type="button" onClick={logout} className="btn-outline !min-h-[34px] !py-1 !px-3.5 !text-xs">
            Sign out
          </button>
        </div>
      </div>
    </header>
  );
}
