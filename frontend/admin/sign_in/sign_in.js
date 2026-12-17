import { apiRequest, clearAdminToken, getAdminToken, saveAdminToken } from "../api.js";

const form = document.querySelector("#admin-sign-in-form");
const emailInput = document.querySelector("#admin-email");
const passwordInput = document.querySelector("#admin-password");
const togglePasswordButton = document.querySelector("#toggle-password");
const codeStep = document.querySelector("#code-step");
const codeInput = document.querySelector("#admin-code");
const message = document.querySelector("#sign-in-message");
const submitButton = form.querySelector('button[type="submit"]');
const setupForm = document.querySelector("#admin-setup-form");
const setupQr = document.querySelector("#admin-setup-qr");
const setupSecret = document.querySelector("#admin-setup-secret");
const setupCode = document.querySelector("#admin-setup-code");
const setupMessage = document.querySelector("#admin-setup-message");
// The new sign-in, kept here (not saved) until two-step sign-in is set up.
let setupToken = null;

async function continueExistingSession() {
  try {
    if (!getAdminToken()) return;
    const me = await apiRequest("/api/auth/me");
    if (me?.twoFactorSetupRequired) {
      clearAdminToken();
      return;
    }
    window.location.replace("../main/");
  } catch {
    clearAdminToken();
  }
}

continueExistingSession();

if (new URLSearchParams(window.location.search).has("ended")) {
  message.textContent =
    "You were signed out: 30 minutes without activity, or 8 hours since you signed in.";
}

togglePasswordButton.addEventListener("click", () => {
  const passwordIsVisible = passwordInput.type === "text";
  passwordInput.type = passwordIsVisible ? "password" : "text";
  togglePasswordButton.textContent = passwordIsVisible ? "Show" : "Hide";
  togglePasswordButton.setAttribute(
    "aria-label",
    passwordIsVisible ? "Show password" : "Hide password"
  );
  togglePasswordButton.setAttribute("aria-pressed", String(!passwordIsVisible));
});

// Two-step sign-in: after a right password, the API asks for the code from
// the admin's authenticator app, and the form shows the code field.
function showCodeStep(shown) {
  codeStep.hidden = !shown;
  codeInput.required = shown;
  if (!shown) codeInput.value = "";
}

// A different email or password starts again from the password step.
for (const input of [emailInput, passwordInput]) {
  input.addEventListener("input", () => showCodeStep(false));
}

async function startSetup(token, password) {
  const setup = await apiRequest("/api/auth/admin/two-factor/setup", {
    method: "POST",
    token,
    body: { current_password: password }
  });
  setupToken = token;
  // The QR code comes as SVG text; a blob address shows it as a picture.
  setupQr.src = URL.createObjectURL(new Blob([setup.qrSvg], { type: "image/svg+xml" }));
  setupSecret.textContent = setup.secret.replace(/(.{4})/g, "$1 ").trim();
  message.textContent = "";
  form.hidden = true;
  setupForm.hidden = false;
  setupCode.focus();
}

setupForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  setupMessage.textContent = "";
  const button = setupForm.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    await apiRequest("/api/auth/admin/two-factor/enable", {
      method: "POST",
      token: setupToken,
      body: { code: setupCode.value.trim() }
    });
    saveAdminToken(setupToken);
    setupToken = null;
    window.location.replace("../main/");
  } catch (error) {
    setupCode.value = "";
    setupCode.focus();
    setupMessage.textContent = error.message || "Could not turn on two-step sign-in.";
  } finally {
    button.disabled = false;
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  message.textContent = "Signing in...";
  submitButton.disabled = true;
  const code = codeStep.hidden ? undefined : codeInput.value.trim();

  try {
    const email = emailInput.value.trim().toLowerCase();
    const result = await apiRequest("/api/auth/admin/login", {
      method: "POST",
      body: { email, password: passwordInput.value, code },
      authenticated: false
    });

    if (result?.two_factor_required) {
      showCodeStep(true);
      codeInput.focus();
      message.textContent = "Enter the 6-digit code from your authenticator app.";
      return;
    }
    if (typeof result?.access_token !== "string") {
      throw new Error("Sign-in response is incomplete");
    }

    const me = await apiRequest("/api/auth/me", { token: result.access_token });
    if (me?.twoFactorSetupRequired) {
      // Every admin must use two-step sign-in: set it up now, before the admin site opens.
      await startSetup(result.access_token, passwordInput.value);
      passwordInput.value = "";
      return;
    }

    saveAdminToken(result.access_token);
    passwordInput.value = "";
    codeInput.value = "";
    window.location.replace("../main/");
  } catch (error) {
    const wrongCode = error.status === 401 && code && !error.message.startsWith("Invalid email");
    if (wrongCode) {
      codeInput.value = "";
      codeInput.focus();
    }
    message.textContent = wrongCode
      ? error.message
      : error.status === 401
        ? "Incorrect admin email or password."
        : error.status === 429
          ? error.message
          : "Could not sign in. Please try again.";
  } finally {
    submitButton.disabled = false;
  }
});
