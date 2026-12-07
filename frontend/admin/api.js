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
  { method = "GET", body, file, authenticated = true, background = false, responseType } = {}
) {
  // file: a picture sent as it is (Home banners).
  return adminApi.request(path, { method, body, file, authenticated, background, responseType });
}
