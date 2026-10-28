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
const storePasswordForm = document.querySelector("#store-password-form");
const storePasswordMessage = document.querySelector("#store-password-message");

if (new URLSearchParams(window.location.search).has("ended")) {
  message.textContent =
    "You were signed out: 30 minutes without activity, or 8 hours since you signed in.";
}

// Kept only while the seller chooses a store, then forgotten.
let pendingSignIn = null;
// The token from a sign-in that must set a new password before using the site.
let pendingToken = null;

function showError(element, text) {
  element.textContent = text;
  element.classList.add("error");
}

function clearMessage(element) {
  element.textContent = "";
  element.classList.remove("error");
}

function showSignInForm() {
  pendingSignIn = null;
  storeChoice.hidden = true;
  storePasswordForm.hidden = true;
  form.hidden = false;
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
  form.hidden = true;
  storeChoice.hidden = false;
  storeChoiceList.querySelector("button")?.focus();
}

// One API call checks the email and password. When they open more than one
// store, the API lists them instead, and the call is repeated with the store.
async function signIn(storeId = null) {
  const { email, password } = pendingSignIn;
  const login = await sellerApi.request("/api/auth/store/login", {
    method: "POST",
    authenticated: false,
    body: { email, password, ...(storeId ? { store_id: storeId } : {}) }
  });

  if (Array.isArray(login?.stores) && !storeId) {
    showStoreChoice(login.stores);
    return;
  }
  if (typeof login?.access_token !== "string") throw new Error("Invalid sign-in response.");
  pendingSignIn = null;

  const profile = await sellerApi.request("/api/auth/store/me", { token: login.access_token });
  if (typeof profile?.storeId !== "string") throw new Error("Could not load the store profile.");

  if (profile.passwordResetRequired) {
    pendingToken = login.access_token;
    form.hidden = true;
    storeChoice.hidden = true;
    storePasswordForm.hidden = false;
    document.querySelector("#store-current-password").focus();
  } else {
    sellerApi.saveToken(login.access_token);
    window.location.replace("../main/index.html");
  }
}

async function chooseStore(storeId) {
  clearMessage(storeChoiceMessage);
  const buttons = [...storeChoiceList.querySelectorAll("button")];
  buttons.forEach((button) => {
    button.disabled = true;
  });
  try {
    await signIn(storeId);
  } catch (error) {
    if (pendingSignIn) {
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
  pendingSignIn = { email: emailInput.value.trim().toLowerCase(), password: passwordInput.value };
  passwordInput.value = "";

  submitButton.disabled = true;
  try {
    await signIn();
  } catch (error) {
    pendingSignIn = null;
    showError(message, error.message || "Could not sign in.");
  } finally {
    submitButton.disabled = false;
  }
});

document.querySelector("#store-choice-back").addEventListener("click", showSignInForm);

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
