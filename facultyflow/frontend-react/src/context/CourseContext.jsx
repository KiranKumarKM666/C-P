import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api, getToken, getUser } from "../api";

const CourseContext = createContext(null);

function readSavedCourseId() {
  try {
    const saved = localStorage.getItem("ff_course_id");
    if (!saved || !saved.trim()) return null;
    const num = Number(saved);
    return Number.isFinite(num) && num > 0 ? num : null;
  } catch {
    return null;
  }
}

export function CourseProvider({ children }) {
  const [courses, setCourses] = useState([]);
  const [offerings, setOfferings] = useState([]);
  const [selectedCourseId, setSelectedCourseId] = useState(readSavedCourseId);
  const [loading, setLoading] = useState(false);
  const requestSeqRef = useRef(0);

  const refreshCourses = useCallback(async () => {
    const reqId = ++requestSeqRef.current;
    const token = getToken();
    const user = getUser();
    const role = (user?.role || "").trim().toLowerCase();
    if (!token || !user || role === "student") {
      setCourses([]);
      setOfferings([]);
      setSelectedCourseId(null);
      try {
        localStorage.removeItem("ff_course_id");
      } catch {
        // Ignore storage errors
      }
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [cs, offs] = await Promise.all([
        api("/courses").catch(() => []),
        api("/course-offerings").catch(() => []),
      ]);
      if (reqId !== requestSeqRef.current) return;
      const list = Array.isArray(cs) ? cs : [];
      setCourses(list);
      setOfferings(Array.isArray(offs) ? offs : []);
      if (list.length === 0) {
        setSelectedCourseId(null);
        try {
          localStorage.removeItem("ff_course_id");
        } catch {
          // Ignore storage errors
        }
        return;
      }
      const savedId = readSavedCourseId();
      if (savedId && list.some((c) => c.course_id === savedId)) {
        setSelectedCourseId(savedId);
      } else {
        const firstId = list[0].course_id;
        setSelectedCourseId(firstId);
        try {
          localStorage.setItem("ff_course_id", String(firstId));
        } catch {
          // Ignore storage errors
        }
      }
    } finally {
      if (reqId === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    refreshCourses();
    const handleAuthChange = () => {
      refreshCourses();
    };
    window.addEventListener("ff-auth-changed", handleAuthChange);
    window.addEventListener("storage", handleAuthChange);
    return () => {
      window.removeEventListener("ff-auth-changed", handleAuthChange);
      window.removeEventListener("storage", handleAuthChange);
    };
  }, [refreshCourses]);

  const selectCourse = (id) => {
    const num = Number(id);
    if (!Number.isFinite(num) || num <= 0) {
      setSelectedCourseId(null);
      try {
        localStorage.removeItem("ff_course_id");
      } catch {
        // Ignore storage errors
      }
      return;
    }
    setSelectedCourseId(num);
    try {
      localStorage.setItem("ff_course_id", String(num));
    } catch {
      // Ignore storage errors
    }
  };

  const selectedCourse = courses.find((c) => c.course_id === selectedCourseId) || courses[0] || null;
  const activeCourseId = selectedCourse?.course_id ?? selectedCourseId ?? null;
  const selectedOffering =
    activeCourseId != null ? offerings.find((o) => o.course_id === activeCourseId) || null : null;

  return (
    <CourseContext.Provider
      value={{
        courses,
        offerings,
        selectedCourseId: activeCourseId,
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
