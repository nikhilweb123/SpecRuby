/**
 * Fetch wrapper. The access token lives only in memory; the refresh token is an httpOnly cookie the browser
 * sends to /api/v1/auth/*. On a 401 the client refreshes once (shared by concurrent requests) and retries.
 * All API errors are normalised to ApiError using the backend error shape.
 */

export const API_BASE = "/api/v1";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(status: number, code: string, message: string, details: unknown, requestId: string | null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

interface ErrorBody {
  error?: { code?: string; message?: string; details?: unknown; request_id?: string | null };
}

let accessToken: string | null = null;
/** Non-secret hint that a refresh cookie probably exists, so page loads don't probe /auth/refresh needlessly. */
const SESSION_HINT = "specruby.session";

export function hasSessionHint(): boolean {
  try {
    return localStorage.getItem(SESSION_HINT) === "1";
  } catch {
    return true;
  }
}
let refreshing: Promise<boolean> | null = null;
let onSessionLost: (() => void) | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
  try {
    if (token) localStorage.setItem(SESSION_HINT, "1");
    else localStorage.removeItem(SESSION_HINT);
  } catch {
    // storage unavailable: the hint is only an optimisation
  }
}

/** Called once when a refresh fails (the session is over), so the UI can return to sign-in. */
export function setSessionLostHandler(handler: (() => void) | null) {
  onSessionLost = handler;
}

/** Exchange the refresh cookie for a new access token. Concurrent callers share one request. */
export function refreshSession(): Promise<boolean> {
  refreshing ??= (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, { method: "POST", credentials: "same-origin" });
      if (!res.ok) {
        setAccessToken(null);
        return false;
      }
      setAccessToken(((await res.json()) as { access_token: string }).access_token);
      return true;
    } catch {
      return false;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

async function send(path: string, init: RequestInit): Promise<Response> {
  const headers = new Headers({ Accept: "application/json", ...(init.headers as Record<string, string>) });
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  try {
    return await fetch(`${API_BASE}${path}`, { ...init, headers, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Cannot reach the SpecRuby server", null, null);
  }
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<{ status: number; data: T }> {
  let response = await send(path, init);
  const isAuthCall = path.startsWith("/auth/login") || path.startsWith("/auth/refresh") || path.startsWith("/auth/register");
  if (response.status === 401 && accessToken !== null && !isAuthCall) {
    if (await refreshSession()) {
      response = await send(path, init);
    } else {
      setAccessToken(null);
      onSessionLost?.();
    }
  }

  const body: unknown = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const err = (body as ErrorBody | null)?.error;
    throw new ApiError(
      response.status,
      err?.code ?? "HTTP_ERROR",
      err?.message ?? `Request failed (${response.status})`,
      err?.details ?? body,
      err?.request_id ?? response.headers.get("x-request-id"),
    );
  }
  return { status: response.status, data: body as T };
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: body === undefined ? undefined : JSON.stringify(body),
});

export const api = {
  get: async <T,>(path: string, params?: Record<string, string | number | undefined>) => {
    const query = params
      ? "?" + new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== "").map(([k, v]) => [k, String(v)])).toString()
      : "";
    return (await apiFetch<T>(path + (query === "?" ? "" : query))).data;
  },
  post: async <T,>(path: string, body?: unknown) => (await apiFetch<T>(path, json("POST", body))).data,
  patch: async <T,>(path: string, body: unknown) => (await apiFetch<T>(path, json("PATCH", body))).data,
  delete: async (path: string) => {
    await apiFetch<null>(path, { method: "DELETE" });
  },
};
