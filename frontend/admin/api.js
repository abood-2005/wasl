import { createApiClient } from "./shared/api-client.js";

const adminApi = createApiClient({
  tokenKey: "wasl-admin-api-token-v1",
  signInUrl: new URL("./sign_in/sign_in.html", import.meta.url).href
});

export const getAdminToken = adminApi.getToken;
export const saveAdminToken = adminApi.saveToken;
export const clearAdminToken = adminApi.clearToken;

export function apiRequest(
  path,
  { method = "GET", body, authenticated = true, background = false, responseType } = {}
) {
  return adminApi.request(path, { method, body, authenticated, background, responseType });
}
