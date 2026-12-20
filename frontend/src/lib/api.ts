// Thin fetch wrapper: bearer token in memory, one silent refresh on 401, problem+json errors.

const BASE = "/api/v1";

let accessToken: string | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(status: number, message: string, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function problemMessage(body: unknown, fallback: string): { message: string; code?: string } {
  if (!body || typeof body !== "object") return { message: fallback };
  const b = body as { title?: unknown; detail?: unknown };
  if (typeof b.detail === "string") return { message: b.detail };
  if (b.detail && typeof b.detail === "object") {
    const d = b.detail as { title?: string; code?: string };
    return { message: d.title ?? (typeof b.title === "string" ? b.title : fallback), code: d.code };
  }
  if (typeof b.title === "string") return { message: b.title };
  return { message: fallback };
}

async function refresh(): Promise<boolean> {
  const r = await fetch(`${BASE}/auth/refresh`, { method: "POST", credentials: "include" });
  if (!r.ok) return false;
  const body = (await r.json()) as { access_token: string };
  accessToken = body.access_token;
  return true;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  json?: unknown;
  form?: FormData;
  retried?: boolean;
  raw?: boolean;
}

export async function api<T = unknown>(path: string, opts: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (accessToken) headers["Authorization"] = `Bearer ${accessToken}`;
  let body: BodyInit | undefined;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  } else if (opts.form) {
    body = opts.form;
  }

  const response = await fetch(`${BASE}${path}`, {
    method: opts.method ?? "GET",
    headers,
    body,
    credentials: "include",
  });

  if (response.status === 401 && !opts.retried && path !== "/auth/refresh" && path !== "/auth/login") {
    if (await refresh()) return api<T>(path, { ...opts, retried: true });
  }

  if (!response.ok) {
    let parsed: unknown = null;
    try {
      parsed = await response.json();
    } catch {
      // non-JSON error body
    }
    const { message, code } = problemMessage(parsed, response.statusText || "Request failed");
    throw new ApiError(response.status, message, code);
  }

  if (opts.raw) return (await response.blob()) as unknown as T;
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
