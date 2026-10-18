const apiBaseUrl = "https://waslapi-production.up.railway.app";
const tokenKey = "wasl-admin-api-token-v1";

export function getAdminToken() {
  return sessionStorage.getItem(tokenKey);
}

export function saveAdminToken(token) {
  sessionStorage.setItem(tokenKey, token);
}

export function clearAdminToken() {
  sessionStorage.removeItem(tokenKey);
}

export async function apiRequest(
  path,
  { method = "GET", body, authenticated = true } = {}
) {
  const token = authenticated ? getAdminToken() : null;

  const response = await fetch(`${apiBaseUrl}${path}`, {
    method,
    headers: {
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {})
    },
    body: body === undefined ? undefined : JSON.stringify(body)
  });

  const result = await response.json().catch(() => null);

  if (!response.ok) {
    const message = typeof result?.detail === "string"
      ? result.detail
      : `Request failed (${response.status}).`;
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }

  return result;
}