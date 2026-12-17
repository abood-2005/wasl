import { cameFromForSignUp } from '@/analytics/came-from';
import { ApiError, apiGet, apiSend } from '@/data/api-client';

// Sign-in with a phone number and a one-time code (backend/customer_auth.py).

export type Channel = 'whatsapp' | 'sms';

export type Customer = {
  // The customer's id on the server (analytics knows a customer by it, never by the phone).
  id: string;
  phone: string;
  name: string;
};

export type VerifyResult =
  | { ok: false }
  // `customer` is null for a new phone number: the app then asks for the name.
  | { ok: true; token: string; customer: Customer | null };

type ApiCustomer = { id: string; phone: string; name: string | null };

// Asks for a code by WhatsApp or SMS. Answers how many seconds before another one can be asked for.
// check: the one-time token of the Turnstile check (components/bot-check.tsx), when there is one.
export async function requestCode(phone: string, channel: Channel, check: string | null = null): Promise<number> {
  const answer = await apiSend<{ resendAfterSeconds: number }>('/api/customer/auth/code', {
    method: 'POST',
    body: check ? { phone, channel, check } : { phone, channel },
  });
  return answer?.resendAfterSeconds ?? 60;
}

export async function verifyCode(phone: string, code: string): Promise<VerifyResult> {
  // What brought them, kept by the server only when this phone number is new.
  const cameFrom = await cameFromForSignUp();
  try {
    const answer = await apiSend<{ token: string; customer: ApiCustomer }>('/api/customer/auth/verify', {
      method: 'POST',
      body: cameFrom ? { phone, code, cameFrom } : { phone, code },
    });
    if (!answer) return { ok: false };
    const { token, customer } = answer;
    return { ok: true, token, customer: customer.name ? { id: customer.id, phone: customer.phone, name: customer.name } : null };
  } catch (error) {
    // A wrong, old or used-up code.
    if (error instanceof ApiError && error.status === 400) return { ok: false };
    throw error;
  }
}

export async function saveName(token: string, name: string): Promise<Customer> {
  const customer = await apiSend<ApiCustomer>('/api/customer/me', { method: 'PUT', body: { name }, token });
  return { id: customer?.id ?? '', phone: customer?.phone ?? '', name: customer?.name ?? name };
}

// The customer as the API knows them now, or null when the sign-in no longer works
// (signed out, or the account was deleted on another phone).
export async function fetchMe(token: string): Promise<Customer | null> {
  try {
    const customer = await apiGet<ApiCustomer>('/api/customer/me', {}, token);
    return { id: customer.id, phone: customer.phone, name: customer.name ?? '' };
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

// Ends this phone's sign-in on the server too.
// pushToken: this phone's, so its notifications stop being this customer's at once.
export async function endSession(token: string, pushToken?: string | null): Promise<void> {
  await apiSend('/api/customer/auth/sign-out', {
    method: 'POST',
    body: pushToken ? { pushToken } : undefined,
    token,
  });
}

// Deletes the account: the server removes the phone number and name and ends every sign-in.
export async function deleteAccount(token: string): Promise<void> {
  await apiSend('/api/customer/me', { method: 'DELETE', token });
}