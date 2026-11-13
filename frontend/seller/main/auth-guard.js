// Runs before the page shows: no valid store sign-in, no page.
// A normal script (not a module) so it can hide the page right away.
const signInUrl = "../sign_in_seller/sign_in.html";
const tokenKey = "wasl-store-api-token-v1"; // the same key as in ../api.js

function signOut() {
  try {
    sessionStorage.removeItem(tokenKey);
  } catch {
    // Continue to the sign-in page if browser storage is unavailable.
  }
  window.location.replace(signInUrl);
}

// The Sign out button: the server ends the session too, so a copy of the sign-in stops
// working at once. Signed out here anyway when the server can't be told (offline).
async function signOutEverywhere() {
  try {
    const { sellerApi } = await import("../api.js");
    await Promise.race([
      sellerApi.request("/api/auth/store/logout", { method: "POST", responseType: "none" }),
      new Promise((resolve) => setTimeout(resolve, 3000))
    ]);
  } catch {
    // Signed out here all the same.
  }
  signOut();
}

async function startSellerPage() {
  try {
    const { sellerApi } = await import("../api.js");
    const profile = await sellerApi.request("/api/auth/store/me");
    if (!profile?.storeId || profile.passwordResetRequired || profile.twoFactorSetupRequired) {
      throw new Error("Store sign-in required.");
    }

    window.waslCloudProfile = profile;
    document.querySelector("#seller-sign-out").addEventListener("click", signOutEverywhere);

    const app = document.createElement("script");
    app.type = "module";
    app.src = "./app.js";
    app.addEventListener("load", () => {
      document.documentElement.style.visibility = "";
    });
    app.addEventListener("error", signOut);
    document.head.append(app);
  } catch {
    signOut();
  }
}

let signedIn = false;
try {
  signedIn = Boolean(sessionStorage.getItem(tokenKey));
} catch {
  // Treated as signed out.
}

if (signedIn) {
  document.documentElement.style.visibility = "hidden";
  document.addEventListener("DOMContentLoaded", startSellerPage);
} else {
  signOut();
}
