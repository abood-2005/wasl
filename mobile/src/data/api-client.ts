import { isSampleFailing } from '@/data/sample-network';

// The Wasl API: the test environment for now. A store build will set EXPO_PUBLIC_API_URL
// (in .env, or the build's settings) to the production address.
export const API_URL = process.env.EXPO_PUBLIC_API_URL ?? 'https://waslapi-test.up.railway.app';

// A request that takes longer than this fails, so a page shows "Try again" instead of waiting forever.
const TIMEOUT = 15000;

// A request the API answered with an error (404 Not found, for example), or that never got an answer (status 0).
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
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

// Reads JSON from the API, such as apiGet('/api/customer/stores', { query: 'zara' }).
export async function apiGet<T>(path: string, query: Query = {}): Promise<T> {
  // In development, Profile's sample failure switch makes these fail too, to try the "Try again" screens.
  if (__DEV__ && isSampleFailing()) {
    throw new ApiError(0, 'Sample: the request failed');
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT);
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}${queryString(query)}`, { signal: controller.signal });
  } catch {
    throw new ApiError(0, 'No answer from the server.');
  } finally {
    clearTimeout(timer);
  }

  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === 'string' ? body.detail : `Request failed (${response.status}).`;
    throw new ApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

// The API sends photo addresses without the server, such as "/api/customer/stores/…/photo?v=…".
export function photoUrl(path: string | null): string | null {
  return path ? `${API_URL}${path}` : null;
}