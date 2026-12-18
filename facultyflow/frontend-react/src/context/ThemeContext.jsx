import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

const STORAGE_KEY = "ff_theme";
const VALID_THEMES = new Set(["light", "dark", "system"]);
const CYCLE_ORDER = ["light", "dark", "system"];

function readStoredTheme() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    return VALID_THEMES.has(raw) ? raw : "system";
  } catch {
    return "system";
  }
}

function getSystemDark() {
  try {
    return Boolean(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  } catch {
    return false;
  }
}

function applyThemeToDom(resolved) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  const isDark = resolved === "dark";
  if (isDark) root.classList.add("dark");
  else root.classList.remove("dark");
  root.style.colorScheme = isDark ? "dark" : "light";
}

const ThemeContext = createContext(null);

export function ThemeProvider({ children }) {
  const [theme, setThemeState] = useState(readStoredTheme);
  const [systemDark, setSystemDark] = useState(getSystemDark);

  const resolvedTheme = theme === "system" ? (systemDark ? "dark" : "light") : theme;

  useEffect(() => {
    applyThemeToDom(resolvedTheme);
  }, [resolvedTheme]);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const handleChange = (e) => {
      const nextSystemDark = Boolean(e.matches);
      setSystemDark(nextSystemDark);
      if (theme === "system") {
        applyThemeToDom(nextSystemDark ? "dark" : "light");
      }
    };
    setSystemDark(mq.matches);
    if (mq.addEventListener) {
      mq.addEventListener("change", handleChange);
      return () => mq.removeEventListener("change", handleChange);
    }
    mq.addListener(handleChange);
    return () => mq.removeListener(handleChange);
  }, [theme]);

  const setTheme = useCallback((next) => {
    const normalized = VALID_THEMES.has(next) ? next : "system";
    setThemeState(normalized);
    try {
      localStorage.setItem(STORAGE_KEY, normalized);
    } catch {
      // Ignore storage quota / privacy mode errors
    }
    const nextResolved = normalized === "system" ? (getSystemDark() ? "dark" : "light") : normalized;
    applyThemeToDom(nextResolved);
  }, []);

  const cycleTheme = useCallback(() => {
    const idx = CYCLE_ORDER.indexOf(theme);
    const next = CYCLE_ORDER[(idx + 1) % CYCLE_ORDER.length];
    setTheme(next);
  }, [theme, setTheme]);

  const getChartColors = useCallback(() => {
    const isDark = resolvedTheme === "dark";
    let computed = null;
    if (typeof window !== "undefined" && typeof document !== "undefined") {
      try {
        computed = getComputedStyle(document.documentElement);
      } catch {
        computed = null;
      }
    }
    const readVar = (name, fallback) => {
      const v = computed?.getPropertyValue(name)?.trim();
      return v || fallback;
    };

    return {
      isDark,
      surface: readVar("--bg-surface", isDark ? "#1C1C1E" : "#FFFFFF"),
      soft: readVar("--bg-soft", isDark ? "#2C2C2E" : "#F5F5F7"),
      ink: readVar("--ink", isDark ? "#F5F5F7" : "#1D1D1F"),
      inkBody: readVar("--ink-body", isDark ? "#D1D1D6" : "#3A3A3C"),
      muted: readVar("--muted", isDark ? "#98989D" : "#6E6E73"),
      border: readVar("--border", isDark ? "rgba(235, 235, 245, 0.14)" : "rgba(60, 60, 67, 0.14)"),
      accent: readVar("--accent", isDark ? "#4DA3FF" : "#005BB5"),
      accentFill: readVar("--accent-soft", isDark ? "rgba(77, 163, 255, 0.16)" : "rgba(0, 91, 181, 0.11)"),
      safe: isDark ? "#30D158" : "#137333",
      advisory: isDark ? "#FF9F0A" : "#9A5500",
      critical: isDark ? "#FF453A" : "#B42318",
      indigo: isDark ? "#8E8CFF" : "#4338CA",
      tooltipBg: isDark ? "#2C2C2E" : "#1D1D1F",
      tooltipInk: "#F5F5F7",
      grid: isDark ? "rgba(235, 235, 245, 0.10)" : "rgba(60, 60, 67, 0.10)",
    };
  }, [resolvedTheme]);

  const value = useMemo(
    () => ({
      theme,
      resolvedTheme,
      setTheme,
      cycleTheme,
      getChartColors,
    }),
    [theme, resolvedTheme, setTheme, cycleTheme, getChartColors]
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside ThemeProvider");
  return ctx;
}
