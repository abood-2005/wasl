import { apiRequest, clearAdminToken, getAdminToken } from "../api.js";
function signOut() {
  try {
    clearAdminToken();
  } catch {
    // Continue to the sign-in page if browser storage is unavailable.
  }
  window.location.replace("../sign_in/sign_in.html");
}

// The Sign out button: the server ends the session too, so a copy of the sign-in stops
// working at once. Signed out here anyway when the server can't be told (offline).
async function signOutEverywhere() {
  try {
    await Promise.race([
      apiRequest("/api/auth/admin/logout", { method: "POST" }),
      new Promise((resolve) => setTimeout(resolve, 3000))
    ]);
  } catch {
    // Signed out here all the same.
  }
  signOut();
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
    const me = await apiRequest("/api/auth/me");
    // Every admin must use two-step sign-in: the sign-in page sets it up before the site opens.
    if (me?.twoFactorSetupRequired) {
      signOut();
      return;
    }
  } catch (error) {
    if (error.status === 401) {
      signOut();
      return;
    }
    document.querySelector("#page-content").textContent =
      "Cannot reach Mooda right now. Refresh this page to try again.";
    return;
  }

  document.querySelector("#admin-sign-out").addEventListener("click", signOutEverywhere);
  await import("./app.js");
}

startAdminPage();
