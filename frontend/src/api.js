const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message, { status = 0, isNetworkError = false } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.isNetworkError = isNetworkError;
  }
}

async function request(path, options = {}) {
  const controller = new AbortController();
  const {
    headers: customHeaders,
    timeoutMs = 45000,
    onSlowRequest,
    slowDelayMs = 1500,
    ...fetchOptions
  } = options;

  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const slowTimer =
    typeof onSlowRequest === "function"
      ? setTimeout(() => onSlowRequest(true), slowDelayMs)
      : null;

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...fetchOptions,
      headers: {
        "Content-Type": "application/json",
        ...(customHeaders || {}),
      },
      signal: controller.signal,
    });
  } catch (err) {
    clearTimeout(timer);
    if (slowTimer) clearTimeout(slowTimer);
    if (typeof onSlowRequest === "function") onSlowRequest(false);

    if (err?.name === "AbortError") {
      throw new ApiError(
        "The analytics engine took too long to respond while waking up. Wait a moment and retry.",
        { isNetworkError: true }
      );
    }
    throw new ApiError(
      API_BASE
        ? "Unable to reach the analytics engine right now. If the server is waking from sleep, wait a moment and retry."
        : "Cannot reach the Spend It Right API server. Verify the backend is running or waking up and retry.",
      { isNetworkError: true }
    );
  }
  clearTimeout(timer);
  if (slowTimer) clearTimeout(slowTimer);
  if (typeof onSlowRequest === "function") onSlowRequest(false);

  if (!res.ok) {
    let detail = `Server returned status ${res.status}.`;
    try {
      const payload = await res.json();
      if (payload?.detail) {
        detail = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail);
      }
    } catch {
      // ignore non-json body
    }
    throw new ApiError(detail, { status: res.status });
  }

  return res.json();
}

export function fetchHealth(options = {}) {
  return request("/api/health", options);
}

export function fetchPresets() {
  return request("/api/presets");
}

export function createPlan(prompt, sessionId = null, extraOptions = {}) {
  return request("/api/plan/create", {
    method: "POST",
    body: JSON.stringify({ prompt, session_id: sessionId }),
    ...extraOptions,
  });
}

export function refinePlan(sessionId, message, fallbackPrompt = null) {
  return request("/api/plan/refine", {
    method: "POST",
    body: JSON.stringify({
      session_id: sessionId,
      message,
      fallback_prompt: fallbackPrompt,
    }),
  });
}

export function approvePlan(sessionId) {
  return request("/api/plan/approve", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId }),
  });
}

export function fetchCreatorDiagnostic(creatorId, sessionId = null) {
  const q = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return request(`/api/creators/${encodeURIComponent(creatorId)}${q}`);
}

export function fetchEvidence() {
  return request("/api/evidence");
}

export function fetchTrendsAudit(sessionId = null) {
  const q = sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : "";
  return request(`/api/trends-audit${q}`);
}

export function getChartUrl(chartPath) {
  if (!chartPath) return "";
  const filename = chartPath.split("/").pop();
  return `${API_BASE}/api/charts/${filename}`;
}

export function authSignup(email, password, extraOptions = {}) {
  return request("/api/auth/signup", {
    method: "POST",
    body: JSON.stringify({ email, password }),
    ...extraOptions,
  });
}

export function authLogin(email, password, extraOptions = {}) {
  return request("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
    ...extraOptions,
  });
}

export function authLogout(token) {
  return request("/api/auth/logout", {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
}

export function authMe(token, extraOptions = {}) {
  return request("/api/auth/me", {
    headers: { Authorization: `Bearer ${token}` },
    ...extraOptions,
  });
}

export function biometricRegister(token, payload) {
  return request("/api/auth/biometric/register", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify(payload),
  });
}

export function biometricLogin(email, payloadOrCredId) {
  const body =
    typeof payloadOrCredId === "string"
      ? { email, credential_id: payloadOrCredId }
      : {
          email,
          credential_id: payloadOrCredId.credential_id,
          rp_id: payloadOrCredId.rp_id,
          origin: payloadOrCredId.origin,
        };
  return request("/api/auth/biometric/login", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function biometricRemove(token, credentialId = null) {
  const q = credentialId ? `?credential_id=${encodeURIComponent(credentialId)}` : "";
  return request(`/api/auth/biometric${q}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
}

export function mayaChat(payload) {
  return request("/api/maya/chat", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
