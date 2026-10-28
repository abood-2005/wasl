import { createApiClient } from "../shared/api-client.js";

const adminApi = createApiClient({ tokenKey: "wasl-admin-api-token-v1" });

export const getAdminToken = adminApi.getToken;
export const saveAdminToken = adminApi.saveToken;
export const clearAdminToken = adminApi.clearToken;

export function apiRequest(path, { method = "GET", body, authenticated = true } = {}) {
  return adminApi.request(path, { method, body, authenticated });
}
