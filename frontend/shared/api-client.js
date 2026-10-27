import { apiBaseUrl } from "./config.js";

// One API client per site; each keeps its sign-in token under its own key.
export function createApiClient({ tokenKey }) {
  const getToken = () => sessionStorage.getItem(tokenKey);
  const saveToken = (token) => sessionStorage.setItem(tokenKey, token);
  const clearToken = () => sessionStorage.removeItem(tokenKey);

  // body: sent as JSON. file: a File or Blob sent as it is (photos).
  // token: use this token instead of the saved one (e.g. right after sign-in).
    // responseType: "json" (default), "blob" (photos), "response" (the whole
  // response, for downloads that need its headers) or "none".
  async function request(
    path,
    { method = "GET", body, file, token, authenticated = true, responseType = "json" } = {}
  ) {
    const bearer = token ?? (authenticated ? getToken() : null);
    if (authenticated && !bearer) {
      const error = new Error("Sign in again.");
      error.status = 401;
      throw error;
    }

    const headers = {};
    if (bearer) headers.Authorization = `Bearer ${bearer}`;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (file) headers["Content-Type"] = file.type;

    const response = await fetch(`${apiBaseUrl}${path}`, {
      method,
      headers,
      body: file ?? (body === undefined ? undefined : JSON.stringify(body))
    });

    if (!response.ok) {
      const result = await response.json().catch(() => null);
      const error = new Error(
        typeof result?.detail === "string"
          ? result.detail
          : `Request failed (${response.status}).`
      );
      error.status = response.status;
      throw error;
    }

    if (responseType === "response") return response;
    if (responseType === "blob") return response.blob();
    if (responseType === "none") return null;
    return response.json().catch(() => null);
  }

  return { getToken, saveToken, clearToken, request };
}