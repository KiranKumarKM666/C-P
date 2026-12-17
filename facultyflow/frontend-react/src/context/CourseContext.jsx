import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, getToken, getUser } from "../api";

const CourseContext = createContext(null);

export function CourseProvider({ children }) {
  const [courses, setCourses] = useState([]);
  const [offerings, setOfferings] = useState([]);
  const [selectedCourseId, setSelectedCourseId] = useState(() => {
    const saved = localStorage.getItem("ff_course_id");
    return saved ? Number(saved) : null;
  });
  const [loading, setLoading] = useState(false);

  const refreshCourses = useCallback(async () => {
    const token = getToken();
    const user = getUser();
    if (!token || !user || user.role === "student") return;
    setLoading(true);
    try {
      const [cs, offs] = await Promise.all([
        api("/courses").catch(() => []),
        api("/course-offerings").catch(() => []),
      ]);
      const list = cs || [];
      setCourses(list);
      setOfferings(offs || []);
      const savedId = Number(localStorage.getItem("ff_course_id") || "0");
      if (list.length > 0 && !list.some((c) => c.course_id === savedId)) {
        const firstId = list[0].course_id;
        setSelectedCourseId(firstId);
        localStorage.setItem("ff_course_id", String(firstId));
      } else if (savedId) {
        setSelectedCourseId(savedId);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshCourses();
  }, [refreshCourses]);

  const selectCourse = (id) => {
    const num = Number(id);
    setSelectedCourseId(num);
    localStorage.setItem("ff_course_id", String(num));
  };

  const selectedCourse = courses.find((c) => c.course_id === selectedCourseId) || courses[0] || null;
  const activeCourseId = selectedCourse?.course_id || selectedCourseId;
  const selectedOffering =
    offerings.find((o) => o.course_id === activeCourseId) || null;

  return (
    <CourseContext.Provider
      value={{
        courses,
        offerings,
        selectedCourseId: selectedCourse?.course_id || selectedCourseId,
        selectedCourse,
        selectedOffering,
        selectCourse,
        refreshCourses,
        loading,
      }}
    >
      {children}
    </CourseContext.Provider>
  );
}

export function useCourse() {
  const ctx = useContext(CourseContext);
  if (!ctx) throw new Error("useCourse must be used inside CourseProvider");
  return ctx;
}
