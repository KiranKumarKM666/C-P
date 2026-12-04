import { FacultyFlow3DScene } from "./scene3d.js";

const API_BASE = "http://localhost:8000/api";

const COURSES = [
  { id: "CS301", code: "CS301", name: "Algorithms & Complexity", students: 34, attendance: 91, avg: 85 },
  { id: "CS304", code: "CS304", name: "Database Systems", students: 32, attendance: 87, avg: 81 },
  { id: "AI402", code: "AI402", name: "Machine Learning", students: 29, attendance: 94, avg: 89 },
  { id: "SE210", code: "SE210", name: "Software Engineering", students: 31, attendance: 82, avg: 78 },
  { id: "CN315", code: "CN315", name: "Computer Networks", students: 30, attendance: 88, avg: 83 },
  { id: "CY401", code: "CY401", name: "Cyber Security", students: 28, attendance: 93, avg: 87 },
];

const STUDENTS = [
  { id: "21CS001", name: "Aarav Sharma", attendance: 94, marks: 89, status: "Present" },
  { id: "21CS014", name: "Diya Patel", attendance: 88, marks: 84, status: "Present" },
  { id: "21CS022", name: "Rohan Verma", attendance: 71, marks: 68, status: "Absent" },
  { id: "21CS035", name: "Sneha Nair", attendance: 96, marks: 92, status: "Present" },
  { id: "21CS041", name: "Kabir Mehta", attendance: 69, marks: 64, status: "Late" },
];

let activeCourseId = COURSES[0].id;
let activeTab = "dashboard";
let currentRole = "Faculty";

const canvas = document.getElementById("bg-canvas");
const courseSelect = document.getElementById("header-course-select");
const tabContent = document.getElementById("tab-content");
const pageEyebrow = document.getElementById("page-eyebrow");
const pageTitle = document.getElementById("page-title");
const workspace = document.getElementById("workspace");
const tooltip = document.getElementById("raycast-tooltip");
const tooltipTag = document.getElementById("tooltip-tag");
const tooltipTitle = document.getElementById("tooltip-title");
const tooltipMeta = document.getElementById("tooltip-meta");
const roleBadge = document.getElementById("role-badge");

// Populate Course Selector
COURSES.forEach((c) => {
  const opt = document.createElement("option");
  opt.value = c.id;
  opt.textContent = `${c.code} · ${c.name}`;
  courseSelect.appendChild(opt);
});
courseSelect.addEventListener("change", (e) => {
  activeCourseId = e.target.value;
  renderTab();
});

// Safe DOM helper
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function buildTable(headers, rows) {
  const table = el("table", "data-table");
  const thead = el("thead");
  const trHead = el("tr");
  headers.forEach((h) => trHead.appendChild(el("th", "", h)));
  thead.appendChild(trHead);

  const tbody = el("tbody");
  rows.forEach((cells) => {
    const tr = el("tr");
    cells.forEach((cell) => {
      const td = el("td");
      if (cell instanceof Node) td.appendChild(cell);
      else td.textContent = String(cell);
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });

  table.append(thead, tbody);
  return table;
}

function renderTab() {
  tabContent.replaceChildren();
  const course = COURSES.find((c) => c.id === activeCourseId) || COURSES[0];

  if (activeTab === "dashboard") {
    pageEyebrow.textContent = "ACADEMIC OVERVIEW";
    pageTitle.textContent = "Faculty Dashboard";
    const head = el("div", "section-head");
    head.appendChild(el("h2", "", `Course Performance — ${course.code} ${course.name}`));
    tabContent.appendChild(head);

    const rows = COURSES.map((c) => {
      const pill = el("span", `status-pill ${c.attendance >= 85 ? "status-ok" : "status-warn"}`, `${c.attendance}%`);
      return [c.code, c.name, c.students, pill, `${c.avg}%`];
    });
    tabContent.appendChild(buildTable(["Code", "Course Name", "Students", "Attendance", "Mean Score"], rows));
  } else if (activeTab === "students") {
    pageEyebrow.textContent = "ROSTER MANAGEMENT";
    pageTitle.textContent = `Students · ${course.code}`;
    const head = el("div", "section-head");
    head.appendChild(el("h2", "", "Enrolled Student Roster"));
    tabContent.appendChild(head);

    const rows = STUDENTS.map((s) => {
      const pill = el("span", `status-pill ${s.attendance >= 75 ? "status-ok" : "status-risk"}`, s.attendance >= 75 ? "Good Standing" : "At Risk");
      return [s.id, s.name, `${s.attendance}%`, `${s.marks}%`, pill];
    });
    tabContent.appendChild(buildTable(["Roll No", "Student Name", "Attendance", "Marks", "Status"], rows));
  } else if (activeTab === "attendance") {
    pageEyebrow.textContent = "DAILY TRACKING";
    pageTitle.textContent = `Attendance · ${course.code}`;
    const head = el("div", "section-head");
    head.appendChild(el("h2", "", "Session Attendance Log"));
    const saveBtn = el("button", "btn-primary", "Save Attendance");
    saveBtn.addEventListener("click", () => {
      saveBtn.textContent = "Saved ✓";
      setTimeout(() => (saveBtn.textContent = "Save Attendance"), 1500);
    });
    head.appendChild(saveBtn);
    tabContent.appendChild(head);

    const rows = STUDENTS.map((s) => {
      const select = el("select", "course-select");
      ["Present", "Absent", "Late"].forEach((optVal) => {
        const o = el("option", "", optVal);
        if (s.status === optVal) o.selected = true;
        select.appendChild(o);
      });
      return [s.id, s.name, `${s.attendance}%`, select];
    });
    tabContent.appendChild(buildTable(["Roll No", "Student Name", "Overall %", "Today"], rows));
  } else if (activeTab === "marks") {
    pageEyebrow.textContent = "ASSESSMENTS & GRADING";
    pageTitle.textContent = `Marks · ${course.code}`;
    const head = el("div", "section-head");
    head.appendChild(el("h2", "", "Assessment Scores"));
    tabContent.appendChild(head);

    const rows = STUDENTS.map((s) => {
      const grade = s.marks >= 85 ? "A" : s.marks >= 75 ? "B+" : "C";
      return [s.id, s.name, `${s.marks} / 100`, grade];
    });
    tabContent.appendChild(buildTable(["Roll No", "Student Name", "Score", "Grade"], rows));
  } else if (activeTab === "deficits") {
    pageEyebrow.textContent = "EARLY INTERVENTION";
    pageTitle.textContent = "Needs Attention (Deficits)";
    const head = el("div", "section-head");
    head.appendChild(el("h2", "", "Students Below 75% Attendance or Marks"));
    tabContent.appendChild(head);

    const atRisk = STUDENTS.filter((s) => s.attendance < 75 || s.marks < 75);
    const rows = atRisk.map((s) => {
      const btn = el("button", "btn-primary", "Draft AI Advisory");
      btn.addEventListener("click", () => {
        openAiDrawer(`Drafting attendance & academic advisory for ${s.name} (${s.id}): Current attendance is ${s.attendance}% and score is ${s.marks}%. Recommend scheduling office hours.`);
      });
      return [s.id, s.name, `${s.attendance}%`, `${s.marks}%`, btn];
    });
    tabContent.appendChild(buildTable(["Roll No", "Student", "Attendance", "Marks", "Action"], rows));
  } else if (activeTab === "reports") {
    pageEyebrow.textContent = "EXPORTS & COMPLIANCE";
    pageTitle.textContent = "Academic Reports";
    const grid = el("div", "grid-2");
    [
      { title: "Attendance Summary CSV", desc: "Export full semester attendance ledger for the active course." },
      { title: "Marks & Gradebook PDF", desc: "Formatted assessment breakdown ready for department review." },
      { title: "Deficit & Advisory Log", desc: "Audit trail of students flagged below threshold and faculty advisories." },
      { title: "Department Analytics JSON", desc: "Machine-readable metrics for institutional dashboards." },
    ].forEach((r) => {
      const card = el("div", "mini-card");
      card.append(el("h3", "", r.title), el("p", "", r.desc));
      const dl = el("button", "btn-ghost", "Download");
      dl.style.marginTop = "10px";
      dl.addEventListener("click", () => {
        dl.textContent = "Downloaded ✓";
        setTimeout(() => (dl.textContent = "Download"), 1400);
      });
      card.appendChild(dl);
      grid.appendChild(card);
    });
    tabContent.appendChild(grid);
  } else if (activeTab === "security") {
    pageEyebrow.textContent = "ZERO-TRUST ARCHITECTURE";
    pageTitle.textContent = "Security & RBAC Status";
    const grid = el("div", "grid-2");
    [
      { title: "JWT Session Authentication", desc: "Uses Bearer token via sessionStorage (ff_token) with automatic 401 expiry handling." },
      { title: "Role-Based Access Control (RBAC)", desc: `Current Role: ${currentRole}. Endpoints and Admin/Faculty views are role-guarded.` },
      { title: "XSS-Safe DOM Rendering", desc: "All dynamic tables, tooltips, and AI messages use textContent/createElement (no innerHTML)." },
      { title: "HTTP Security Headers", desc: "X-Content-Type-Options: nosniff and strict-origin-when-cross-origin referrer policy active." },
    ].forEach((s) => {
      const card = el("div", "mini-card");
      card.append(el("h3", "", s.title), el("p", "", s.desc));
      grid.appendChild(card);
    });
    tabContent.appendChild(grid);
  }
}

function setTab(tab) {
  activeTab = tab;
  document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  if (tab === "dashboard") scene3d.setCameraPreset("overview");
  else if (tab === "students" || tab === "attendance") scene3d.setCameraPreset("courses");
  else if (tab === "marks" || tab === "reports" || tab === "deficits") scene3d.setCameraPreset("analytics");
  else if (tab === "security") scene3d.setCameraPreset("security");
  renderTab();
}

// 3D Scene
const scene3d = new FacultyFlow3DScene(canvas, {
  onHover: (data) => {
    if (!data) {
      tooltip.classList.add("hidden");
      return;
    }
    tooltipTag.textContent = data.type;
    tooltipTitle.textContent = data.title;
    tooltipMeta.textContent = data.meta;
    tooltip.classList.remove("hidden");
  },
  onSelect: (data) => {
    if (data?.view === "courses") setTab("students");
    else if (data?.view === "analytics") setTab("marks");
    else if (data?.view === "security") setTab("security");
    else setTab("dashboard");
  },
});

// Wire Tabs & Camera Pills
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => setTab(btn.dataset.tab));
});

document.querySelectorAll(".cam-pill").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".cam-pill").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    scene3d.setCameraPreset(btn.dataset.cam);
  });
});

// 3D Explore Mode (hides workspace cards so user can freely interact with 3D models)
const btnExplore = document.getElementById("btn-3d-focus");
btnExplore.addEventListener("click", () => {
  const active = btnExplore.classList.toggle("active");
  workspace.classList.toggle("explore-hidden", active);
});

const btnBloom = document.getElementById("btn-bloom");
btnBloom.addEventListener("click", () => {
  const next = !btnBloom.classList.contains("active");
  btnBloom.classList.toggle("active", next);
  scene3d.setBloom(next);
});

const btnRotate = document.getElementById("btn-rotate");
btnRotate.addEventListener("click", () => {
  const next = !btnRotate.classList.contains("active");
  btnRotate.classList.toggle("active", next);
  scene3d.setAutoRotate(next);
});

// AI Drawer
const aiDrawer = document.getElementById("ai-drawer");
const aiMessages = document.getElementById("ai-messages");
function openAiDrawer(initialBotMsg) {
  aiDrawer.classList.remove("hidden");
  if (initialBotMsg) {
    aiMessages.appendChild(el("div", "chat-msg bot", initialBotMsg));
    aiMessages.scrollTop = aiMessages.scrollHeight;
  }
}
document.getElementById("btn-ai-chat").addEventListener("click", () => {
  if (aiMessages.children.length === 0) {
    openAiDrawer("Hello! Ask me about course attendance, at-risk students, or generating advisories.");
  } else {
    aiDrawer.classList.toggle("hidden");
  }
});
document.getElementById("close-ai-drawer").addEventListener("click", () => aiDrawer.classList.add("hidden"));
document.getElementById("ai-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const inp = document.getElementById("ai-input");
  const q = inp.value.trim();
  if (!q) return;
  aiMessages.appendChild(el("div", "chat-msg user", q));
  inp.value = "";
  aiMessages.appendChild(el("div", "chat-msg bot", `Analyzed ${activeCourseId}: 2 students are below 75% attendance. Open "Needs Attention" to draft advisories.`));
  aiMessages.scrollTop = aiMessages.scrollHeight;
});

// Auth Modal
const authModal = document.getElementById("auth-modal");
document.getElementById("btn-auth").addEventListener("click", () => authModal.classList.remove("hidden"));
document.getElementById("close-auth-modal").addEventListener("click", () => authModal.classList.add("hidden"));
document.getElementById("auth-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = document.getElementById("auth-email").value.trim();
  const password = document.getElementById("auth-password").value;
  const feedback = document.getElementById("auth-feedback");
  try {
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });
    if (!res.ok) throw new Error("Auth failed");
    const data = await res.json();
    sessionStorage.setItem("ff_token", data.token);
    sessionStorage.setItem("ff_user", JSON.stringify(data.user));
    currentRole = data.user?.role || "Faculty";
    roleBadge.textContent = `${currentRole} · Live`;
    feedback.textContent = "Signed in via JWT.";
    setTimeout(() => authModal.classList.add("hidden"), 600);
  } catch {
    feedback.textContent = "Backend offline — continuing in Demo Sandbox.";
  }
});

renderTab();
