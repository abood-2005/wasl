import { isSampleFailing } from '@/data/sample-network';

// The Mooda API. Builds and .env.local set EXPO_PUBLIC_API_URL (https://api.mooda.company);
// without it, the app talks to the test environment.
export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? 'https://waslapi-test.up.railway.app';

// A request that takes longer than this fails, so a page shows "Try again" instead of waiting forever.
const TIMEOUT = 15000;

// A request the API answered with an error (404 Not found, for example), or that never got an answer (status 0).
// Errors the app explains to the customer also have a `code` (such as 'not_enough_stock') and its details.
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly code?: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message);
  }
}

// Told when the API refuses a request sent with a customer's token as signed out (401):
// auth/auth-context.tsx signs out then. Gets the token that was refused.
let signInEnded: ((token: string) => void) | null = null;
export function whenSignInEnds(listener: ((token: string) => void) | null) {
  signInEnded = listener;
}

type QueryValue = string | number | null | undefined;
type Query = Record<string, QueryValue | QueryValue[]>;

// "?page=1&sizes=Small&sizes=Large": a list is sent as the same name repeated; empty values are left out.
function queryString(query: Query): string {
  const parts: string[] = [];
  for (const [name, value] of Object.entries(query)) {
    for (const item of Array.isArray(value) ? value : [value]) {
      if (item === null || item === undefined || item === '') continue;
      parts.push(`${encodeURIComponent(name)}=${encodeURIComponent(String(item))}`);
    }
  }
  return parts.length > 0 ? `?${parts.join('&')}` : '';
}

// Sends one request and reads its JSON answer (null for an answer without a body, such as 204).
// `token` is the signed-in customer's, for requests that need sign-in.
async function request<T>(url: string, init: RequestInit, token?: string, timeout = TIMEOUT): Promise<T | null> {
  // In development, Profile's sample failure switch makes these fail too, to try the "Try again" screens.
  if (__DEV__ && isSampleFailing()) {
    throw new ApiError(0, 'Sample: the request failed');
  }

  const headers: Record<string, string> = { Accept: 'application/json' };
  if (init.body) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  let response: Response;
  try {
    response = await fetch(url, { ...init, headers, signal: controller.signal });
  } catch {
    throw new ApiError(0, 'No answer from the server.');
  } finally {
    clearTimeout(timer);
  }

  if (!response.ok) {
    if (response.status === 401 && token) signInEnded?.(token);
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    if (detail && typeof detail === 'object' && typeof detail.code === 'string') {
      throw new ApiError(response.status, String(detail.message ?? detail.code), detail.code, detail);
    }
    throw new ApiError(
      response.status,
      typeof detail === 'string' ? detail : `Request failed (${response.status}).`,
    );
  }
  if (response.status === 204) return null;
  return (await response.json()) as T;
}

// Reads JSON from the API, such as apiGet('/api/customer/stores', { query: 'zara' }).
export async function apiGet<T>(path: string, query: Query = {}, token?: string): Promise<T> {
  return (await request<T>(`${API_URL}${path}${queryString(query)}`, { method: 'GET' }, token)) as T;
}

// Sends a change to the API, such as apiSend('/api/customer/me', { method: 'PUT', body: { name }, token }).
// `timeout` (ms) is for the few requests that take longer, such as the shopping assistant's answers.
export async function apiSend<T>(
  path: string,
  {
    method,
    body,
    token,
    timeout,
  }: { method: 'POST' | 'PUT' | 'DELETE'; body?: unknown; token?: string; timeout?: number },
): Promise<T | null> {
  return request<T>(
    `${API_URL}${path}`,
    { method, body: body === undefined ? undefined : JSON.stringify(body) },
    token,
    timeout,
  );
}

// The API sends photo addresses without the server, such as "/api/customer/stores/…/photo?v=…".
export function photoUrl(path: string | null): string | null {
  return path ? `${API_URL}${path}` : null;
}