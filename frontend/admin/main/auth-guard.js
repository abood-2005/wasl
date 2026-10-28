import { apiRequest, clearAdminToken, getAdminToken } from "../api.js";
function signOut() {
  try {
    clearAdminToken();
  } catch {
    // Continue to the sign-in page if browser storage is unavailable.
  }
  window.location.replace("../sign_in/sign_in.html");
}

async function startAdminPage() {
  let token;
  try {
    token = getAdminToken();
  } catch {
    signOut();
    return;
  }

  if (!token) {
    signOut();
    return;
  }

  try {
    await apiRequest("/api/auth/me");
  } catch (error) {
    if (error.status === 401) {
      signOut();
      return;
    }
    document.querySelector("#page-content").textContent =
      "Cannot reach Wasl right now. Refresh this page to try again.";
    return;
  }

  document.querySelector("#admin-sign-out").addEventListener("click", signOut);
  await import("./app.js?v=2");
}

startAdminPage();
