"use client";

/** Errors carry the API's stable code; screens translate it with `errorText`. */
export class ApiError extends Error {
  status: number;
  code: string;
  field?: string;
  data: Record<string, unknown>;

  constructor(status: number, detail: { code?: string; message?: string; field?: string } & Record<string, unknown>) {
    super(detail.message ?? detail.code ?? "error");
    this.status = status;
    this.code = detail.code ?? "error";
    this.field = detail.field;
    this.data = detail;
  }
}

type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

async function request<T>(method: Method, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method,
      credentials: "same-origin",
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, { code: "network" });
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let json: unknown = null;
  try {
    json = text ? JSON.parse(text) : null;
  } catch {
    json = null;
  }
  if (!res.ok) {
    const detail = json && typeof json === "object" && "detail" in json ? (json as { detail: unknown }).detail : null;
    if (detail && typeof detail === "object") throw new ApiError(res.status, detail as Record<string, unknown>);
    throw new ApiError(res.status, { code: res.status >= 500 ? "server" : "error" });
  }
  return json as T;
}

export const api = {
  get: <T,>(path: string) => request<T>("GET", path),
  post: <T,>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T,>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  patch: <T,>(path: string, body?: unknown) => request<T>("PATCH", path, body ?? {}),
  del: <T,>(path: string) => request<T>("DELETE", path),
};

export type RoleRef = { id: string; key: string; name_en: string; name_fa: string; is_system: boolean };
export type User = {
  id: string;
  email: string;
  display_name: string;
  locale: "fa" | "en";
  status: "active" | "suspended";
  is_verified: boolean;
  created_at: string;
  roles: RoleRef[];
  permissions: string[];
};
export type AdminUser = User & { last_login_at: string | null; suspended_reason?: string | null; active_sessions?: number };
export type Role = RoleRef & {
  description_en: string;
  description_fa: string;
  all_permissions: boolean;
  is_default: boolean;
  permissions: string[];
  users: number;
};
export type PermissionInfo = { key: string; group: string; sensitive: boolean };
export type Page<T> = { items: T[]; total: number; page: number; size: number };
export type SessionInfo = { id: string; ip: string | null; user_agent: string | null; created_at: string; last_seen_at: string; current: boolean };
export type AuditEntry = {
  id: string;
  action: string;
  actor_id: string | null;
  actor_email: string | null;
  actor_name: string | null;
  target_type: string | null;
  target_id: string | null;
  data: Record<string, unknown>;
  ip: string | null;
  created_at: string;
};
