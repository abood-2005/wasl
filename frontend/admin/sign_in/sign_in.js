import { apiRequest, clearAdminToken, getAdminToken, saveAdminToken } from "../api.js";

const form = document.querySelector("#admin-sign-in-form");
const passwordInput = document.querySelector("#admin-password");
const togglePasswordButton = document.querySelector("#toggle-password");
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

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  message.textContent = "Signing in...";
  submitButton.disabled = true;

  try {
    const email = document.querySelector("#admin-email").value.trim().toLowerCase();
    const result = await apiRequest("/api/auth/admin/login", {
      method: "POST",
      body: { email, password: passwordInput.value },
      authenticated: false
    });

    if (typeof result?.access_token !== "string") {
      throw new Error("Sign-in response is incomplete");
    }

    saveAdminToken(result.access_token);
    passwordInput.value = "";
    window.location.replace("../main/index.html");
  } catch (error) {
    message.textContent =
      error.status === 401
        ? "Incorrect admin email or password."
        : error.status === 429
          ? error.message
          : "Could not sign in. Please try again.";
  } finally {
    submitButton.disabled = false;
  }
});
