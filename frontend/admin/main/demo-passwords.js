export const adminCredentialKey = "wasl-admin-demo-credential-v1";
export const ownerCredentialKey = "wasl-seller-demo-owner-credential-v1";
export const adminSessionKey = "wasl-admin-demo-session-v1";

export function readDemoCredential(key) {
  try {
    const credential = JSON.parse(localStorage.getItem(key));
    return credential?.salt && credential?.passwordHash ? credential : null;
  } catch {
    return null;
  }
}

export async function demoPasswordHash(salt, password) {
  const bytes = new TextEncoder().encode(`${salt}:${password}`);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function newDemoCredential(password) {
  const salt = [...crypto.getRandomValues(new Uint8Array(16))]
    .map((byte) => byte.toString(16).padStart(2, "0")).join("");
  return { salt, passwordHash: await demoPasswordHash(salt, password) };
}

export async function matchesDemoCredential(credential, password) {
  return Boolean(credential && await demoPasswordHash(credential.salt, password) === credential.passwordHash);
}
