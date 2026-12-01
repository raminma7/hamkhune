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
  const form = typeof FormData !== "undefined" && body instanceof FormData;
  try {
    res = await fetch(`/api${path}`, {
      method,
      credentials: "same-origin",
      headers: body !== undefined && !form ? { "Content-Type": "application/json" } : undefined,
      body: body === undefined ? undefined : form ? (body as FormData) : JSON.stringify(body),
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
  /** multipart/form-data (file uploads); the browser sets the boundary. */
  upload: <T,>(path: string, form: FormData) => request<T>("POST", path, form),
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
  home_place: HomePlace | null;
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

export type Named = { name_en: string; name_fa: string };
export type Timezone = { name: string; label_en: string; label_fa: string; enabled: boolean; offset: number; used?: number };
export type Currency = Named & { id: string; code: string; symbol: string; minor_units: number; enabled: boolean; countries?: number };
export type Country = Named & {
  id: string;
  code: string;
  enabled: boolean;
  sort_order: number;
  default_currency_id: string | null;
  default_currency: string | null;
  default_timezone: string | null;
  regions: number;
  cities: number;
};
export type Region = Named & { id: string; country_id: string; code: string; enabled: boolean; sort_order: number; cities: number };
export type City = Named & {
  id: string;
  country_id: string;
  region_id: string | null;
  slug: string;
  timezone: string | null;
  latitude: number | null;
  longitude: number | null;
  enabled: boolean;
  sort_order: number;
};
export type SettingRow = {
  key: string;
  type: "bool" | "int" | "email" | "text" | "url";
  group: string;
  public: boolean;
  min: number | null;
  max: number | null;
  default: unknown;
  value: unknown;
  updated_at: string | null;
};
export type FeatureRow = { key: string; paid: boolean; commercial_ready: boolean; enabled: boolean; country_codes: string[] | null; updated_at: string | null };
export type ModerationStatus = "draft" | "pending" | "published" | "rejected" | "suspended" | "archived";
export type Media = {
  id: string;
  kind: "image" | "document";
  mime: string;
  size: number;
  width: number | null;
  height: number | null;
  original_name: string;
  visibility: "public" | "private";
  status: ModerationStatus;
  status_changed_at: string;
  status_reason: string | null;
  status_note: string;
  alt_en: string;
  alt_fa: string;
  created_at: string;
  url: string;
  owner_id?: string;
  owner_email?: string;
  owner_name?: string;
};
export type MyMedia = Page<Media> & { used_bytes: number; quota_bytes: number; pre_approval: boolean };
export type QueueItem = {
  type: string;
  id: string;
  label: string;
  status: ModerationStatus;
  status_changed_at: string;
  kind?: string;
  mime?: string;
  url?: string;
  owner_email: string;
  owner_name: string;
};
export type Queue = Page<QueueItem> & { pending: Record<string, number>; types: string[] };
export type HistoryEntry = {
  id: string;
  from_status: ModerationStatus;
  to_status: ModerationStatus;
  reason: string | null;
  note: string;
  actor_email: string | null;
  actor_name: string | null;
  created_at: string;
};
export type Report = {
  id: string;
  target_type: string;
  target_id: string;
  target: Omit<QueueItem, "owner_email" | "owner_name"> | null;
  reason: string;
  details: string;
  status: "open" | "resolved" | "dismissed";
  reporter_email: string | null;
  reporter_name: string | null;
  resolution_note: string;
  resolved_by_email: string | null;
  open_reports: number;
  created_at: string;
  resolved_at: string | null;
};
export type AppNotification = { id: string; kind: string; params: Record<string, string | null>; link: string | null; read_at: string | null; created_at: string };
export type NotificationPage = Page<AppNotification> & { unread: number };
export type PreferenceRow = { category: string; mandatory: boolean; channels: Record<"in_app" | "email", boolean> };
export type EmailLogEntry = {
  id: string;
  to: string;
  template: string;
  locale: string;
  subject: string;
  status: "queued" | "sent" | "failed";
  attempts: number;
  last_error: string | null;
  created_at: string;
  sent_at: string | null;
};

/* ---------- Phase 2: places, search and the home page ---------- */
export type CountryRef = Named & { code: string };
export type CityRef = Named & { id: string; slug: string };
export type HomePlace = { country: CountryRef; city: CityRef | null };
export type PublicCountry = CountryRef & { default_currency: string | null; default_timezone: string | null };
export type PublicCountryPage = PublicCountry & { regions: (Named & { id: string; code: string })[]; cities: number; updated_at: string };
export type PublicCityRow = Named & { id: string; slug: string; region_id: string | null; timezone: string | null };
export type PublicCity = Named & {
  id: string;
  slug: string;
  timezone: string | null;
  latitude: number | null;
  longitude: number | null;
  country: CountryRef;
  region: (Named & { id: string }) | null;
  distance_km?: number;
  updated_at?: string;
};
export type SearchItem = {
  kind: string;
  id: string;
  title_en: string;
  title_fa: string;
  subtitle_en: string;
  subtitle_fa: string;
  path: string;
  latitude: number | null;
  longitude: number | null;
  starts_at: string | null;
  ends_at: string | null;
  languages: string[];
  verified: boolean;
  data: Record<string, unknown>;
  distance_km: number | null;
  sponsored: boolean;
};
export type SearchResponse = {
  results: SearchItem[];
  sponsored: SearchItem[];
  total: number;
  page: number;
  size: number;
  sort: string;
  kinds: string[];
  facets: Record<string, number>;
};
export type Suggestion = Pick<SearchItem, "kind" | "id" | "title_en" | "title_fa" | "subtitle_en" | "subtitle_fa" | "path">;
export type PopularCity = Named & {
  id: string;
  slug: string;
  country_code: string;
  country_name_en: string;
  country_name_fa: string;
  region_name_en: string | null;
  region_name_fa: string | null;
};
export type HomeSection = { key: string; feature: string | null; available: boolean; items: (SearchItem | PopularCity)[] };
export type HomeResponse = { country: CountryRef | null; city: CityRef | null; sections: HomeSection[] };
export type MapResponse = { center: { latitude: number; longitude: number; zoom: number } | null; pins: SearchItem[] };
export type PublicConfig = { locales: string[]; settings: Record<string, unknown>; features: string[]; ip_location: boolean };
export type SectionRow = { key: string; fixed: boolean; feature: string | null; enabled: boolean; sort_order: number; updated_at: string | null };
export type HomepageAdmin = {
  sections: SectionRow[];
  cities: (Named & { id: string; slug: string; country_code: string; country_name_en: string; country_name_fa: string; visible: boolean })[];
};
export type SearchStatus = { kinds: { kind: string; documents: number }[]; updated_at: string | null };
