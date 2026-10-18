const sessionKey = "wasl-seller-demo-session-v1";
const sessionAccountKey = "wasl-seller-demo-account-salt-v1";
const storageKey = "wasl-seller-demo-back-office-v1";
const ownerCredentialKey = "wasl-seller-demo-owner-credential-v1";
const demoEmail = "owner@demo.test";
const demoPassword = "seller123";

const form = document.querySelector("#seller-sign-in-form");
const emailInput = document.querySelector("#seller-email");
const passwordInput = document.querySelector("#seller-password");
const togglePasswordButton = document.querySelector("#toggle-password");
const message = document.querySelector("#sign-in-message");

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

try {
  const signedInEmail = sessionStorage.getItem(sessionKey);
  const signedInAccount = storeAccounts().find((account) => account.email === signedInEmail && !account.blocked);
  const owner = ownerCredential();
  if ((signedInEmail === demoEmail && (!owner || owner.salt === sessionStorage.getItem(sessionAccountKey))) ||
      (signedInEmail !== demoEmail && signedInAccount && signedInAccount.salt === sessionStorage.getItem(sessionAccountKey))) {
    window.location.replace("../main/index.html");
  }
} catch {
  message.textContent = "Browser session storage is required for this demo sign-in.";
  message.classList.add("error");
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
  message.textContent = "";
  message.classList.remove("error");

  const email = emailInput.value.trim().toLowerCase();
  const password = passwordInput.value;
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
    sessionStorage.setItem(sessionKey, email);
    sessionStorage.setItem(sessionAccountKey, email === demoEmail ? (owner?.salt ?? "") : (account?.salt ?? ""));
    window.location.replace("../main/index.html");
  } catch {
    message.textContent = "Browser session storage is required for this demo sign-in.";
    message.classList.add("error");
  }
});
