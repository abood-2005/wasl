// This phone's Expo push token, once push-notifications.tsx has it: sent with sign-out
// (auth-context.tsx) so the phone stops getting the signed-out customer's notifications.
let current: string | null = null;

export function rememberPushToken(token: string | null) {
  current = token;
}

export function thisPhonesPushToken(): string | null {
  return current;
}
