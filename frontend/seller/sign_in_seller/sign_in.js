import { sellerApi } from "../api.js";

const form = document.querySelector("#seller-sign-in-form");
const emailInput = document.querySelector("#seller-email");
const passwordInput = document.querySelector("#seller-password");
const togglePasswordButton = document.querySelector("#toggle-password");
const submitButton = form.querySelector('button[type="submit"]');
const message = document.querySelector("#sign-in-message");
const storeChoice = document.querySelector("#store-choice");
const storeChoiceList = document.querySelector("#store-choice-list");
const storeChoiceMessage = document.querySelector("#store-choice-message");
const codeForm = document.querySelector("#store-code-form");
const codeInput = document.querySelector("#store-code");
const codeMessage = document.querySelector("#store-code-message");
const setupForm = document.querySelector("#store-setup-form");
const setupQr = document.querySelector("#store-setup-qr");
const setupMessage = document.querySelector("#store-setup-message");
const storePasswordForm = document.querySelector("#store-password-form");
const storePasswordMessage = document.querySelector("#store-password-message");

const arrival = new URLSearchParams(window.location.search);
if (arrival.has("ended")) {
  message.textContent =
    "You were signed out: 30 minutes without activity, or 8 hours since you signed in.";
} else if (arrival.has("changed")) {
  // From the Profile page (main/change-password.js).
  message.textContent = "Password changed. Sign in with your new password.";
}

// Kept only while the seller chooses a store or enters a code, then forgotten.
let pendingSignIn = null;
// The token from a sign-in that must set a new password, or set up two-step
// sign-in, before using the site.
let pendingToken = null;

function showError(element, text) {
  element.textContent = text;
  element.classList.add("error");
}

function clearMessage(element) {
  element.textContent = "";
  element.classList.remove("error");
}

// Shows one step of the sign-in card and hides the others.
function showStep(step) {
  for (const element of [form, storeChoice, codeForm, setupForm, storePasswordForm]) {
    element.hidden = element !== step;
  }
}

function showSignInForm() {
  pendingSignIn = null;
  pendingToken = null;
  codeForm.reset();
  setupForm.reset();
  if (setupQr.src) URL.revokeObjectURL(setupQr.src);
  setupQr.removeAttribute("src");
  showStep(form);
  passwordInput.focus();
}

function showStoreChoice(stores) {
  storeChoiceList.replaceChildren();
  for (const store of stores) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "store-choice";
    button.textContent = store.storeName;
    button.addEventListener("click", () => chooseStore(store.storeId));
    storeChoiceList.append(button);
  }
  clearMessage(storeChoiceMessage);
  showStep(storeChoice);
  storeChoiceList.querySelector("button")?.focus();
}

// One API call checks the email and password. When they open more than one
// store, the API lists them instead, and the call is repeated with the store.
// With two-step sign-in on, it asks for the code, and the call is repeated with it.
async function signIn(code = null) {
  const { email, password, storeId } = pendingSignIn;
  const login = await sellerApi.request("/api/auth/store/login", {
    method: "POST",
    authenticated: false,
    body: { email, password, ...(storeId ? { store_id: storeId } : {}), ...(code ? { code } : {}) }
  });

  if (Array.isArray(login?.stores) && !storeId) {
    showStoreChoice(login.stores);
    return;
  }
  if (login?.two_factor_required) {
    clearMessage(codeMessage);
    showStep(codeForm);
    codeInput.focus();
    return;
  }
  if (typeof login?.access_token !== "string") throw new Error("Invalid sign-in response.");

  const profile = await sellerApi.request("/api/auth/store/me", { token: login.access_token });
  if (typeof profile?.storeId !== "string") throw new Error("Could not load the store profile.");

  if (profile.passwordResetRequired) {
    pendingSignIn = null;
    pendingToken = login.access_token;
    showStep(storePasswordForm);
    document.querySelector("#store-current-password").focus();
  } else if (profile.twoFactorSetupRequired) {
    pendingToken = login.access_token;
    await startSetup(password);
    pendingSignIn = null;
  } else {
    pendingSignIn = null;
    sellerApi.saveToken(login.access_token);
    window.location.replace("../main/");
  }
}

// The store requires two-step sign-in and this account has not set it up yet.
async function startSetup(password) {
  const setup = await sellerApi.request("/api/store/two-factor/setup", {
    method: "POST",
    token: pendingToken,
    body: { current_password: password }
  });
  // The QR code comes as SVG text; a blob address shows it as a picture.
  setupQr.src = URL.createObjectURL(new Blob([setup.qrSvg], { type: "image/svg+xml" }));
  document.querySelector("#store-setup-secret").textContent = setup.secret
    .replace(/(.{4})/g, "$1 ")
    .trim();
  clearMessage(setupMessage);
  showStep(setupForm);
  document.querySelector("#store-setup-code").focus();
}

async function chooseStore(storeId) {
  clearMessage(storeChoiceMessage);
  const buttons = [...storeChoiceList.querySelectorAll("button")];
  buttons.forEach((button) => {
    button.disabled = true;
  });
  try {
    pendingSignIn.storeId = storeId;
    await signIn();
  } catch (error) {
    if (pendingSignIn && error.status !== 403) {
      pendingSignIn.storeId = null;
      showError(storeChoiceMessage, error.message || "Could not sign in.");
    } else {
      showSignInForm();
      showError(message, error.message || "Could not sign in.");
    }
  } finally {
    buttons.forEach((button) => {
      button.disabled = false;
    });
  }
}

togglePasswordButton.addEventListener("click", () => {
  const visible = passwordInput.type === "text";
  passwordInput.type = visible ? "password" : "text";
  togglePasswordButton.textContent = visible ? "Show" : "Hide";
  togglePasswordButton.setAttribute("aria-label", visible ? "Show password" : "Hide password");
  togglePasswordButton.setAttribute("aria-pressed", String(!visible));
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearMessage(message);
  pendingSignIn = {
    email: emailInput.value.trim().toLowerCase(),
    password: passwordInput.value,
    storeId: null
  };
  passwordInput.value = "";

  submitButton.disabled = true;
  try {
    await signIn();
  } catch (error) {
    showSignInForm();
    showError(message, error.message || "Could not sign in.");
  } finally {
    submitButton.disabled = false;
  }
});

document.querySelector("#store-choice-back").addEventListener("click", showSignInForm);
document.querySelector("#store-code-back").addEventListener("click", showSignInForm);

codeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearMessage(codeMessage);
  const button = codeForm.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    await signIn(codeInput.value.trim());
  } catch (error) {
    if (error.status === 401 && pendingSignIn) {
      // A wrong or old code: try again with the newest one.
      codeInput.value = "";
      codeInput.focus();
      showError(codeMessage, error.message || "Could not sign in.");
    } else {
      showSignInForm();
      showError(message, error.message || "Could not sign in.");
    }
  } finally {
    button.disabled = false;
  }
});

setupForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearMessage(setupMessage);
  const button = setupForm.querySelector('button[type="submit"]');
  button.disabled = true;
  try {
    await sellerApi.request("/api/store/two-factor/enable", {
      method: "POST",
      token: pendingToken,
      body: { code: document.querySelector("#store-setup-code").value.trim() }
    });
    sellerApi.saveToken(pendingToken);
    pendingToken = null;
    window.location.replace("../main/");
  } catch (error) {
    showError(setupMessage, error.message || "Could not turn on two-step sign-in.");
  } finally {
    button.disabled = false;
  }
});

storePasswordForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearMessage(storePasswordMessage);

  if (!pendingToken) {
    showError(storePasswordMessage, "Sign in again to change your password.");
    return;
  }

  try {
    await sellerApi.request("/api/auth/store/password", {
      method: "POST",
      token: pendingToken,
      body: {
        current_password: document.querySelector("#store-current-password").value,
        new_password: document.querySelector("#store-new-password").value
      }
    });

    pendingToken = null;
    storePasswordForm.reset();
    showSignInForm();
    message.textContent = "Password changed. Sign in with your new password.";
    message.classList.remove("error");
  } catch (error) {
    showError(storePasswordMessage, error.message || "Could not change password.");
  }
});
