const API_BASE = import.meta.env?.VITE_API_BASE || "/api";
const REQUEST_TIMEOUT_MS = 15000;

export function getToken() {
  return sessionStorage.getItem("ff_token") || localStorage.getItem("ff_token");
}

export function getUser() {
  try {
    const raw = sessionStorage.getItem("ff_user") || localStorage.getItem("ff_user") || "null";
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

function notifyAuthChanged() {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event("ff-auth-changed"));
  }
}

export function getLocalISODate(date = new Date()) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function formatErrorDetail(detail) {
  if (!detail) return "";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") {
          const locParts = Array.isArray(item.loc)
            ? item.loc.filter((part) => part !== "body")
            : [];
          const loc = locParts.join(".");
          const msg = item.msg || JSON.stringify(item);
          return loc ? `${loc}: ${msg}` : msg;
        }
        return String(item);
      })
      .filter(Boolean)
      .join("; ");
  }
  return JSON.stringify(detail);
}

export function setAuth(token, user, options = {}) {
  const prevToken = sessionStorage.getItem("ff_token") || localStorage.getItem("ff_token");
  const prevUserRaw = sessionStorage.getItem("ff_user") || localStorage.getItem("ff_user");
  const nextUserRaw = JSON.stringify(user);
  const keepRemembered =
    options.remember !== undefined
      ? Boolean(options.remember)
      : Boolean(localStorage.getItem("ff_token"));

  sessionStorage.setItem("ff_token", token);
  sessionStorage.setItem("ff_user", nextUserRaw);

  if (keepRemembered) {
    localStorage.setItem("ff_token", token);
    localStorage.setItem("ff_user", nextUserRaw);
  } else {
    localStorage.removeItem("ff_token");
    localStorage.removeItem("ff_user");
  }

  if (prevToken !== token || prevUserRaw !== nextUserRaw) {
    notifyAuthChanged();
  }
}

export function clearAuth() {
  const hadAuth = Boolean(
    sessionStorage.getItem("ff_token") ||
      localStorage.getItem("ff_token") ||
      sessionStorage.getItem("ff_user") ||
      localStorage.getItem("ff_user")
  );
  sessionStorage.removeItem("ff_token");
  sessionStorage.removeItem("ff_user");
  localStorage.removeItem("ff_token");
  localStorage.removeItem("ff_user");
  localStorage.removeItem("ff_course_id");
  if (hadAuth) {
    notifyAuthChanged();
  }
}

export async function api(path, opts = {}) {
  const token = getToken();
  const headers = { ...(opts.headers || {}) };
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const isFormData = opts.body instanceof FormData;
  if (!isFormData && opts.body !== undefined && typeof opts.body !== "string") {
    headers["Content-Type"] = "application/json";
    opts = { ...opts, body: JSON.stringify(opts.body) };
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...opts,
      headers,
      signal: opts.signal || controller.signal,
    });
    if (
      res.status === 401 &&
      path !== "/auth/login" &&
      path !== "/auth/register" &&
      path !== "/invitations/accept" &&
      path !== "/auth/forgot-password"
    ) {
      clearAuth();
      if (window.location.pathname !== "/login") window.location.href = "/login";
      throw new Error("Session expired. Please sign in again.");
    }

    if (opts.rawResponse) {
      if (!res.ok) throw new Error(await res.text());
      return res;
    }

    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text };
    }
    if (!res.ok) {
      const msg = (data && formatErrorDetail(data.detail)) || `Request failed (${res.status})`;
      throw new Error(msg);
    }
    return data;
  } catch (err) {
    if (err.name === "AbortError") {
      throw new Error("Request timed out after 15 seconds. Please retry.");
    }
    throw err;
  } finally {
    clearTimeout(timer);
  }
}

export async function downloadBlob(path, fallbackFilename) {
  const res = await api(path, { rawResponse: true });
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition") || "";
  const match = cd.match(/filename="?([^"]+)"?/i);
  const fname = match ? match[1] : fallbackFilename;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = fname;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export function csvEscape(value) {
  let str = String(value ?? "");
  if (/^[=+\-@\t\r]/.test(str)) {
    str = `'${str}`;
  }
  return `"${str.replace(/"/g, '""')}"`;
}

export function downloadErrorsCsv(errors, filename = "import_errors.csv") {
  const header = "row_or_line,token,error\n";
  const rows = (errors || []).map((e) => {
    const loc = csvEscape(e.row ?? e.line ?? "");
    const tok = csvEscape(e.usn ?? e.token ?? "");
    const msg = csvEscape(e.error ?? "");
    return `${loc},${tok},${msg}`;
  });
  const blob = new Blob([header + rows.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
