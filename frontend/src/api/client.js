function getCookie(name) {
  const match = document.cookie.match(new RegExp(`(^| )${name}=([^;]+)`));
  return match ? decodeURIComponent(match[2]) : "";
}

async function ensureCsrfCookie() {
  if (!getCookie("csrftoken")) {
    await fetch("/api/auth/csrf/", { credentials: "include" });
  }
}

export async function apiRequest(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const headers = { ...(options.headers || {}) };

  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    await ensureCsrfCookie();
    headers["X-CSRFToken"] = getCookie("csrftoken");
  }

  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: "include"
  });

  if (response.status === 204) {
    return null;
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.detail || "Request failed");
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

export function fetchHealth() {
  return apiRequest("/api/health/");
}

export function fetchMe() {
  return apiRequest("/api/auth/me/");
}

export function login(mobile, password) {
  return apiRequest("/api/auth/login/", {
    method: "POST",
    body: JSON.stringify({ mobile, password })
  });
}

export function logout() {
  return apiRequest("/api/auth/logout/", { method: "POST" });
}

export function fetchApplications() {
  return apiRequest("/api/applications/");
}

export function fetchApplicationConfig() {
  return apiRequest("/api/applications/config/");
}

export function fetchApplication(id) {
  return apiRequest(`/api/applications/${id}/`);
}

export function createApplication(payload) {
  return apiRequest("/api/applications/", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function updateApplication(id, payload) {
  return apiRequest(`/api/applications/${id}/`, {
    method: "PATCH",
    body: JSON.stringify(payload)
  });
}

export function submitApplication(id, note = "") {
  return apiRequest(`/api/applications/${id}/submit/`, {
    method: "POST",
    body: JSON.stringify({ note })
  });
}

export function uploadDocument(applicationId, type, file) {
  const form = new FormData();
  form.append("type", type);
  form.append("file", file);
  return apiRequest(`/api/applications/${applicationId}/documents/`, {
    method: "POST",
    body: form
  });
}

export function deleteDocument(applicationId, docId) {
  return apiRequest(`/api/applications/${applicationId}/documents/${docId}/`, {
    method: "DELETE"
  });
}

export function confirmLand(applicationId, payload) {
  return apiRequest(`/api/applications/${applicationId}/land/`, {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function recordInspection(applicationId, formData) {
  return apiRequest(`/api/applications/${applicationId}/inspection/`, {
    method: "POST",
    body: formData
  });
}

export function submitDecision(applicationId, payload) {
  return apiRequest(`/api/applications/${applicationId}/decision/`, {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function cancelPermit(applicationId, reason) {
  return apiRequest(`/api/applications/${applicationId}/permit/cancel/`, {
    method: "POST",
    body: JSON.stringify({ reason })
  });
}

export async function verifyPermit(token) {
  const response = await fetch(`/api/verify/${encodeURIComponent(token)}/`);
  const data = await response.json().catch(() => ({}));
  return { statusCode: response.status, data };
}

export function uploadTreePhoto(treeId, formData, idempotencyKey) {
  const headers = idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {};
  return apiRequest(`/api/trees/${treeId}/photos/`, {
    method: "POST",
    headers,
    body: formData
  });
}

export function reviewFlag(flagId, state, reason = "") {
  return apiRequest(`/api/flags/${flagId}/review/`, {
    method: "POST",
    body: JSON.stringify({ state, reason })
  });
}

export function recordSapling(treeId, species, plantedOn) {
  return apiRequest(`/api/trees/${treeId}/saplings/`, {
    method: "POST",
    body: JSON.stringify({ species, planted_on: plantedOn })
  });
}

export function recordSaplingCheck(checkId, formData) {
  return apiRequest(`/api/sapling-checks/${checkId}/record/`, {
    method: "POST",
    body: formData
  });
}

export function startReplanting(applicationId, reason = "") {
  return apiRequest(`/api/applications/${applicationId}/replanting/`, {
    method: "POST",
    body: JSON.stringify({ reason })
  });
}

export function closeApplication(applicationId, reason = "") {
  return apiRequest(`/api/applications/${applicationId}/close/`, {
    method: "POST",
    body: JSON.stringify({ reason })
  });
}

export function recordInspectionWithIdempotency(applicationId, formData, idempotencyKey) {
  const headers = idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {};
  return apiRequest(`/api/applications/${applicationId}/inspection/`, {
    method: "POST",
    headers,
    body: formData
  });
}

export async function submitPublicReport(formData) {
  const response = await fetch("/api/reports/", {
    method: "POST",
    body: formData
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const err = new Error(data.detail || "Report failed");
    err.status = response.status;
    err.data = data;
    throw err;
  }
  return data;
}

export async function fetchVerifiedPublicReports() {
  const response = await fetch("/api/reports/public/");
  return response.json();
}

export function fetchStaffReports() {
  return apiRequest("/api/reports/staff/");
}

export function handleStaffReport(reportId, statusValue, actionNotes) {
  return apiRequest(`/api/reports/${reportId}/handle/`, {
    method: "POST",
    body: JSON.stringify({ status: statusValue, action_notes: actionNotes })
  });
}

export function fetchDashboard(includeSample = true) {
  return apiRequest(`/api/dashboard/?include_sample=${includeSample ? "true" : "false"}`);
}

export function fetchAdminUsers() {
  return apiRequest("/api/admin/users/");
}

export function createAdminUser(payload) {
  return apiRequest("/api/admin/users/", {
    method: "POST",
    body: JSON.stringify(payload)
  });
}

export function updateAdminUser(userId, payload) {
  return apiRequest(`/api/admin/users/${userId}/`, {
    method: "PATCH",
    body: JSON.stringify(payload)
  });
}

export function fetchAdminSettings() {
  return apiRequest("/api/admin/settings/");
}

export function updateAdminSetting(key, value) {
  return apiRequest(`/api/admin/settings/${encodeURIComponent(key)}/`, {
    method: "PATCH",
    body: JSON.stringify({ value })
  });
}

export function fetchAdminAuditLogs() {
  return apiRequest("/api/admin/audit-logs/");
}
