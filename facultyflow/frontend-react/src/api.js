// ─── Single API module ───────────────────────────────────────────────────────
const BASE = import.meta.env.VITE_API_BASE || '/api'

function getToken() { return sessionStorage.getItem('ff_token') }
function setToken(t) { sessionStorage.setItem('ff_token', t) }
function clearToken() { sessionStorage.removeItem('ff_token'); sessionStorage.removeItem('ff_user') }
function getUser() {
  try { return JSON.parse(sessionStorage.getItem('ff_user')) } catch { return null }
}
function setUser(u) { sessionStorage.setItem('ff_user', JSON.stringify(u)) }

function authHeader() {
  const t = getToken()
  return t ? { Authorization: `Bearer ${t}` } : {}
}

async function request(method, path, body, isFile = false) {
  const headers = { ...authHeader() }
  const controller = new AbortController()
  const timeoutId = window.setTimeout(() => controller.abort(), 15000)
  let fetchBody
  if (isFile) {
    fetchBody = body // FormData — do NOT set Content-Type
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    fetchBody = JSON.stringify(body)
  }

  let res
  try {
    res = await fetch(BASE + path, {
      method,
      headers,
      body: fetchBody,
      signal: controller.signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') {
      throw new Error('The request timed out. Please try again.')
    }
    throw new Error('Unable to reach the server. Check your connection and try again.')
  } finally {
    window.clearTimeout(timeoutId)
  }

  if (res.status === 401) {
    clearToken()
    window.location.href = '/login'
    throw new Error('Session expired')
  }

  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    const msg = Array.isArray(err.detail)
      ? err.detail.map(e => e.msg || JSON.stringify(e)).join('; ')
      : err.detail || 'Request failed'
    throw new Error(msg)
  }

  const ct = res.headers.get('Content-Type') || ''
  if (ct.includes('application/json')) return res.json()
  return res
}

async function downloadFile(path) {
  const res = await request('GET', path)
  const blob = await res.blob()
  const disp = res.headers.get('Content-Disposition') || ''
  const match = disp.match(/filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/)
  const filename = match ? match[1].replace(/['"]/g, '') : 'report'
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url; a.download = filename; a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// ─── Auth ────────────────────────────────────────────────────────────────────
export async function login(email, password) {
  const data = await request('POST', '/auth/login', { email, password })
  setToken(data.token)
  setUser(data.user)
  return data.user
}
export { getToken, clearToken, getUser, setUser }
export const getCurrentUser = () => request('GET', '/auth/me')

export const updateProfile = (body) => request('PUT', '/auth/me', body)
export const forgotPassword = (body) => request('POST', '/auth/forgot-password', body)

// ─── Courses ─────────────────────────────────────────────────────────────────
export const getCourses = () => request('GET', '/courses')
export const createCourse = (body) => request('POST', '/courses', body)

// ─── Dashboard ───────────────────────────────────────────────────────────────
export const getDashboard = () => request('GET', '/dashboard')

// ─── Students ────────────────────────────────────────────────────────────────
export const getStudents = (cid) => request('GET', `/courses/${cid}/students`)
export const addStudent = (cid, body) => request('POST', `/courses/${cid}/students`, body)
export const removeStudent = (cid, sid) => request('DELETE', `/courses/${cid}/students/${sid}`)
export const updateStudent = (cid, sid, body) => request('PUT', `/courses/${cid}/students/${sid}`, body)
export const uploadStudents = (cid, fd) => request('POST', `/courses/${cid}/students/upload`, fd, true)

// ─── Attendance ──────────────────────────────────────────────────────────────
export const getAttendance = (cid, date) => request('GET', `/courses/${cid}/attendance${date ? `?date=${date}` : ''}`)
export const saveAttendance = (body) => request('POST', '/attendance', body)
export const uploadAttendance = (cid, fd) => request('POST', `/attendance/upload?course_id=${cid}`, fd, true)
export const getAttendanceTrend = (cid) => request('GET', `/courses/${cid}/attendance-trend`)

// ─── Marks ───────────────────────────────────────────────────────────────────
export const getMarks = (cid) => request('GET', `/courses/${cid}/marks`)
export const saveMarks = (body) => request('POST', '/marks', body)
export const uploadMarks = (cid, fd) => request('POST', `/marks/upload?course_id=${cid}`, fd, true)

// ─── Summary / Deficits ──────────────────────────────────────────────────────
export const getSummary = (cid) => request('GET', `/courses/${cid}/summary`)
export const getDeficits = (cid) => request('GET', `/courses/${cid}/deficits`)

// ─── Advisories ──────────────────────────────────────────────────────────────
export const draftAdvisory = (body) => request('POST', '/advisories/draft', body)
export const approveAdvisory = (id, body) => request('POST', `/advisories/${id}/approve`, body)
export const getCourseAdvisories = (cid) => request('GET', `/courses/${cid}/advisories`)
export const getStudentAdvisories = () => request('GET', '/student/me')

// ─── Reports ─────────────────────────────────────────────────────────────────
export const downloadReport = (type, params) => {
  const q = new URLSearchParams(params).toString()
  return downloadFile(`/reports/${type}?${q}`)
}

// ─── Users (admin) ───────────────────────────────────────────────────────────
export const getUsers = () => request('GET', '/users')
export const createUser = (body) => request('POST', '/users', body)
export const updateUser = (uid, body) => request('PUT', `/users/${uid}`, body)
export const deleteUser = (uid) => request('DELETE', `/users/${uid}`)
export const getPasswordRequests = () => request('GET', '/auth/password-requests')
export const resolvePasswordRequest = (rid, body) => request('POST', `/auth/password-requests/${rid}/resolve`, body)

// ─── Settings ────────────────────────────────────────────────────────────────
export const getSettings = () => request('GET', '/settings')
export const updateSettings = (body) => request('PUT', '/settings', body)

// ─── Templates ───────────────────────────────────────────────────────────────
export const getTemplate = (type) => downloadFile(`/templates/${type}`)

// ─── Day 1-4 Extensions: Preview/Commit, Audit, Corrections, Interventions, HOD ─
export const previewAttendance = (cid, fd) => request('POST', `/attendance/preview?course_id=${cid}`, fd, true)
export const commitAttendance = (cid, records) => request('POST', `/attendance/commit?course_id=${cid}`, records)
export const editAttendance = (id, body) => request('PATCH', `/attendance/${id}`, body)
export const lockAttendance = (cid, date) => request('POST', `/courses/${cid}/attendance/lock?date=${date}`)
export const getAttendanceAudit = (cid) => request('GET', `/courses/${cid}/attendance/audit`)

export const previewMarks = (cid, fd) => request('POST', `/marks/preview?course_id=${cid}`, fd, true)
export const commitMarks = (cid, records) => request('POST', `/marks/commit?course_id=${cid}`, records)
export const editMark = (id, body) => request('PATCH', `/marks/${id}`, body)
export const lockMarks = (cid, assessment) => request('POST', `/courses/${cid}/marks/lock?assessment_name=${encodeURIComponent(assessment)}`)
export const requestMarkCorrection = (id, body) => request('POST', `/marks/${id}/correction-request`, body)
export const getCorrectionRequests = (cid) => request('GET', cid ? `/correction-requests?course_id=${cid}` : '/correction-requests')
export const reviewCorrectionRequest = (rid, body) => request('POST', `/correction-requests/${rid}/review`, body)
export const getMarksAudit = (cid) => request('GET', `/courses/${cid}/marks/audit`)

export const createIntervention = (body) => request('POST', '/interventions', body)
export const getInterventions = (cid) => request('GET', `/courses/${cid}/interventions`)
export const updateIntervention = (id, body) => request('PATCH', `/interventions/${id}`, body)

export const getHodDashboard = () => request('GET', '/hod/dashboard')

// ─── Assistant & WhatsApp ─────────────────────────────────────────────────────
export const queryAssistant = (query, course_id = null) => request('POST', '/assistant/query', { query, course_id })
export const draftWhatsApp = (body) => request('POST', '/whatsapp/draft', body)
export const approveWhatsApp = (id) => request('POST', `/whatsapp/${id}/approve`)
export const sendWhatsApp = (id) => request('POST', `/whatsapp/${id}/send`)
export const getCourseWhatsApp = (cid) => request('GET', `/courses/${cid}/whatsapp`)
