import { apiRequest, clearAdminToken, getAdminToken, saveAdminToken } from "../api.js";

const form = document.querySelector("#admin-sign-in-form");
const emailInput = document.querySelector("#admin-email");
const passwordInput = document.querySelector("#admin-password");
const togglePasswordButton = document.querySelector("#toggle-password");
const codeStep = document.querySelector("#code-step");
const codeInput = document.querySelector("#admin-code");
const message = document.querySelector("#sign-in-message");
const submitButton = form.querySelector('button[type="submit"]');

async function continueExistingSession() {
  try {
    if (!getAdminToken()) return;
    await apiRequest("/api/auth/me");
    window.location.replace("../main/index.html");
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

    saveAdminToken(result.access_token);
    passwordInput.value = "";
    codeInput.value = "";
    window.location.replace("../main/index.html");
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
