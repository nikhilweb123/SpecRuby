/** Thin fetch wrapper. All API errors are normalised to ApiError using the backend error shape. */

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

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<{ status: number; data: T }> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { Accept: "application/json", ...init.headers },
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Cannot reach the SpecRuby server", null, null);
  }

  const body: unknown = await response.json().catch(() => null);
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
