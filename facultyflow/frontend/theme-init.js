(function () {
  try {
    var raw = localStorage.getItem("ff_theme");
    var pref = raw === "light" || raw === "dark" || raw === "system" ? raw : "system";
    var isDark =
      pref === "dark" ||
      (pref === "system" && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    var root = document.documentElement;
    if (isDark) root.classList.add("dark");
    else root.classList.remove("dark");
    root.style.colorScheme = isDark ? "dark" : "light";
  } catch (e) {
    // Ignore storage access errors in private browsing
  }
})();
