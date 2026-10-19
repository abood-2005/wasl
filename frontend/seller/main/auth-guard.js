const sessionKey = "wasl-seller-demo-session-v1";
const sessionAccountKey = "wasl-seller-demo-account-salt-v1";
const storageKey = "wasl-seller-demo-back-office-v1";
const ownerCredentialKey = "wasl-seller-demo-owner-credential-v1";
const demoOwnerEmail = "owner@demo.test";
const signInUrl = "../sign_in_seller/sign_in.html";
const apiBaseUrl = "https://waslapi-production.up.railway.app";
const cloudTokenKey = "wasl-store-api-token-v1";

function currentAccount() {
  try {
    const email = sessionStorage.getItem(sessionKey);
    if (!email) return null;
    const saved = JSON.parse(localStorage.getItem(storageKey));
    if (email === demoOwnerEmail) {
      const credential = JSON.parse(localStorage.getItem(ownerCredentialKey));
      return !credential || credential.salt === sessionStorage.getItem(sessionAccountKey) ? { role: "Owner" } : null;
    }
    const account = saved?.accounts?.find((item) => item.email === email && !item.blocked);
    return account?.salt === sessionStorage.getItem(sessionAccountKey) ? account : null;
  } catch {
    return null;
  }
}

function signOut() {
  sessionStorage.removeItem(sessionKey);
  sessionStorage.removeItem(sessionAccountKey);
  sessionStorage.removeItem(cloudTokenKey);
  window.location.replace(signInUrl);
}

async function startCloudSession() {
  try {
    const token = sessionStorage.getItem(cloudTokenKey);
    const response = await fetch(`${apiBaseUrl}/api/auth/store/me`, {
      headers: { Authorization: `Bearer ${token}` }
    });
    if (!response.ok) throw new Error("Store session expired.");

    const profile = await response.json();
    if (!profile?.storeId || profile.passwordResetRequired) {
      throw new Error("Store sign-in required.");
    }

    window.waslCloudProfile = profile;
    document.querySelector("#seller-sign-out").addEventListener("click", signOut);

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

const accountAtLoad = currentAccount();
if (sessionStorage.getItem(cloudTokenKey)) {
  document.documentElement.style.visibility = "hidden";
  document.addEventListener("DOMContentLoaded", startCloudSession);
} else if (!accountAtLoad) {
  signOut();
} else {
  function recheckAccess() {
    const account = currentAccount();
    if (!account) signOut();
    else if (account.role !== accountAtLoad.role) window.location.reload();
  }

  window.addEventListener("storage", (event) => {
    if (event.key === storageKey || event.key === ownerCredentialKey) recheckAccess();
  });
  window.addEventListener("focus", recheckAccess);

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelector("#seller-sign-out").addEventListener("click", signOut);

    const app = document.createElement("script");
    app.type = "module";
    app.src = "./app.js";
    document.head.append(app);
  });
}
