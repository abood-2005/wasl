const sessionKey = "wasl-seller-demo-session-v1";
const sessionAccountKey = "wasl-seller-demo-account-salt-v1";
const storageKey = "wasl-seller-demo-back-office-v1";
const ownerCredentialKey = "wasl-seller-demo-owner-credential-v1";
const demoEmail = "owner@demo.test";
const demoPassword = "seller123";

const apiBaseUrl = "https://waslapi-production.up.railway.app";
const cloudTokenKey = "wasl-store-api-token-v1";
let pendingCloudToken = null;

const form = document.querySelector("#seller-sign-in-form");
const storeIdInput = document.querySelector("#seller-store-id");
const storePasswordForm = document.querySelector("#store-password-form");
const storePasswordMessage = document.querySelector("#store-password-message");
const emailInput = document.querySelector("#seller-email");
const passwordInput = document.querySelector("#seller-password");
const togglePasswordButton = document.querySelector("#toggle-password");
const message = document.querySelector("#sign-in-message");

async function cloudRequest(path, { method = "GET", body, token } = {}) {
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
    const detail = typeof result?.detail === "string"
      ? result.detail
      : `Request failed (${response.status}).`;
    throw new Error(detail);
  }
  return result;
}

function storeAccounts() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    return Array.isArray(saved?.accounts) ? saved.accounts : [];
  } catch {
    return [];
  }
}

function ownerCredential() {
  try {
    const credential = JSON.parse(localStorage.getItem(ownerCredentialKey));
    return credential?.salt && credential?.passwordHash ? credential : null;
  } catch {
    return null;
  }
}

async function demoPasswordHash(salt, password) {
  const data = new TextEncoder().encode(`${salt}:${password}`);
  const digest = await crypto.subtle.digest("SHA-256", data);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}


const storeIdFromLink = new URLSearchParams(window.location.search).get("store");
if (storeIdFromLink) storeIdInput.value = storeIdFromLink;

togglePasswordButton.addEventListener("click", () => {
  const visible = passwordInput.type === "text";
  passwordInput.type = visible ? "password" : "text";
  togglePasswordButton.textContent = visible ? "Show" : "Hide";
  togglePasswordButton.setAttribute("aria-label", visible ? "Show password" : "Hide password");
  togglePasswordButton.setAttribute("aria-pressed", String(!visible));
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  message.textContent = "";
  message.classList.remove("error");

  const email = emailInput.value.trim().toLowerCase();
  const password = passwordInput.value;

  const storeId = storeIdInput.value.trim();
if (storeId) {
  try {
    const login = await cloudRequest("/api/auth/store/login", {
      method: "POST",
      body: { store_id: storeId, email, password }
    });
    if (typeof login?.access_token !== "string") {
      throw new Error("Invalid sign-in response.");
    }

    const profile = await cloudRequest("/api/auth/store/me", {
      token: login.access_token
    });
    if (!profile || typeof profile.storeId !== "string") {
      throw new Error("Could not load the store profile.");
    }

    if (profile.passwordResetRequired) {
      pendingCloudToken = login.access_token;
      form.hidden = true;
      storePasswordForm.hidden = false;
      document.querySelector("#store-current-password").focus();
    } else {
      sessionStorage.removeItem(sessionKey);
      sessionStorage.removeItem(sessionAccountKey);
      sessionStorage.setItem(cloudTokenKey, login.access_token);
      window.location.replace("../main/index.html");
    }
  } catch (error) {
    message.textContent = error.message || "Could not sign in.";
    message.classList.add("error");
  } finally {
    passwordInput.value = "";
  }
  return;
}

  const owner = ownerCredential();
  let valid = email === demoEmail && (owner
    ? await demoPasswordHash(owner.salt, password) === owner.passwordHash
    : password === demoPassword);
  let account = null;
  if (!valid) {
    account = storeAccounts().find((item) => item.email === email);
    if (account?.blocked) {
      message.textContent = "This account is blocked. Ask the store Owner for access.";
      message.classList.add("error");
      return;
    }
    if (account?.salt && account.passwordHash && email !== demoEmail) {
      try {
        valid = await demoPasswordHash(account.salt, password) === account.passwordHash;
      } catch {
        message.textContent = "This browser cannot verify demo accounts.";
        message.classList.add("error");
        return;
      }
    }
  }

  if (!valid) {
    message.textContent = "Incorrect demo email or password.";
    message.classList.add("error");
    return;
  }

  try {
    sessionStorage.removeItem(cloudTokenKey);
    sessionStorage.setItem(sessionKey, email);
    sessionStorage.setItem(sessionAccountKey, email === demoEmail ? (owner?.salt ?? "") : (account?.salt ?? ""));
    window.location.replace("../main/index.html");
  } catch {
    message.textContent = "Browser session storage is required for this demo sign-in.";
    message.classList.add("error");
  }
});
storePasswordForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  storePasswordMessage.textContent = "";
  storePasswordMessage.classList.remove("error");

  if (!pendingCloudToken) {
    storePasswordMessage.textContent = "Sign in again to change your password.";
    storePasswordMessage.classList.add("error");
    return;
  }

  try {
    await cloudRequest("/api/auth/store/password", {
      method: "POST",
      token: pendingCloudToken,
      body: {
        current_password: document.querySelector("#store-current-password").value,
        new_password: document.querySelector("#store-new-password").value
      }
    });

    pendingCloudToken = null;
    storePasswordForm.reset();
    storePasswordForm.hidden = true;
    form.hidden = false;
    message.textContent = "Password changed. Sign in with your new password.";
    message.classList.remove("error");
    passwordInput.focus();
  } catch (error) {
    storePasswordMessage.textContent = error.message || "Could not change password.";
    storePasswordMessage.classList.add("error");
  }
});