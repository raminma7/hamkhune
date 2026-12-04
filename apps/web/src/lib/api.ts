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

/* The most sensitive administrative actions answer `step_up_required` when the last emailed code is more than a few
   minutes old. The administration registers a handler that asks for a new code; the request is then sent again once. */
let stepUp: (() => Promise<boolean>) | null = null;

export function setStepUpHandler(fn: (() => Promise<boolean>) | null): void {
  stepUp = fn;
}

async function request<T>(method: Method, path: string, body?: unknown, retried = false): Promise<T> {
  try {
    return await send<T>(method, path, body);
  } catch (e) {
    if (e instanceof ApiError && e.code === "step_up_required" && stepUp && !retried) {
      if (await stepUp()) return request<T>(method, path, body, true);
    }
    throw e;
  }
}

async function send<T>(method: Method, path: string, body?: unknown): Promise<T> {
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
  /** An administrator signed in on this device but hasn't entered the emailed code yet. */
  mfa_pending?: boolean;
  home_place: HomePlace | null;
};
export type AdminUser = User & {
  last_login_at: string | null;
  suspended_reason?: string | null;
  active_sessions?: number;
  risk_flagged_at?: string | null;
};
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
  slug?: string;
  rating?: number;
  body?: string;
  title_en?: string;
  title_fa?: string;
  business_id?: string;
  id: string;
  label: string;
  status: ModerationStatus;
  status_changed_at: string;
  kind?: string;
  mime?: string;
  url?: string;
  owner_email: string | null;
  owner_name: string | null;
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
  reason_labels?: { en: string; fa: string } | null;
  details: string;
  status: "open" | "resolved" | "dismissed";
  reporter_id: string;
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
export type PreferenceRow = { category: string; mandatory: boolean; marketing?: boolean; digest?: boolean; channels: Record<"in_app" | "email", boolean> & { push?: boolean }; locked?: string[] };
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
  categories?: string[];
  attributes?: string[];
  verified: boolean;
  data: Record<string, unknown>;
  distance_km: number | null;
  sponsored: boolean;
  /** Set on featured and sponsored items: their click is counted. */
  campaign_id?: string;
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
  /** Phase 9: the id of this search for result clicks; null when it isn't counted. */
  sid?: string | null;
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

/* ---------- Phase 3: the business directory ---------- */
export type Category = Named & {
  id: string;
  key: string;
  parent_id: string | null;
  parent_key: string | null;
  description_en: string;
  description_fa: string;
  icon: string;
  sort_order: number;
  enabled: boolean;
  businesses?: number;
};
export type CategoryNode = Category & { children: Category[] };
export type CategoryPage = Category & { parent: Category | null; children: Category[] };
export type MediaRef = { id: string; url: string; alt_en: string; alt_fa: string; width: number | null; height: number | null; status?: ModerationStatus };
export type Hours = { weekday: number; opens: string; closes: string };
export type SpecialHours = { day: string; closed: boolean; opens: string | null; closes: string | null; note_en: string; note_fa: string };
export type BusinessLocation = {
  id: string;
  is_primary: boolean;
  label_en: string;
  label_fa: string;
  address: string;
  postal_code: string;
  latitude: number | null;
  longitude: number | null;
  phone: string;
  city: Named & {
    id: string;
    slug: string;
    country_code: string;
    country_name_en: string;
    country_name_fa: string;
    region_name_en: string | null;
    region_name_fa: string | null;
  };
  timezone: string;
  open_now: boolean;
  hours: Hours[];
  special_hours: SpecialHours[];
};
export type Offer = {
  id: string;
  title_en: string;
  title_fa: string;
  description_en: string;
  description_fa: string;
  terms_en: string;
  terms_fa: string;
  code: string;
  starts_at: string;
  ends_at: string;
  status?: ModerationStatus;
  state?: "active" | "scheduled" | "expired";
};
export type RatingInfo = { count: number; average: number | null; minimum: number };
export type BusinessMode = "physical" | "online" | "hybrid";
export type OperatingStatus = "open" | "temporarily_closed" | "permanently_closed";
export type Membership = { plan: string; paid_available: boolean; promotion_available: boolean };
export type Business = {
  id: string;
  slug: string;
  name: string;
  name_alt: string;
  description_en: string;
  description_fa: string;
  mode: BusinessMode;
  phone: string;
  email: string;
  website: string;
  social: Record<string, string>;
  languages: string[];
  logo: MediaRef | null;
  cover: MediaRef | null;
  gallery: MediaRef[];
  categories: Category[];
  services: (Named & { id: string; description_en: string; description_fa: string })[];
  service_areas: (Named & { id: string; country_code: string })[];
  locations: BusinessLocation[];
  operating_status: OperatingStatus;
  reopens_on: string | null;
  verification: "unverified" | "verified";
  verified_at: string | null;
  claimed: boolean;
  status: ModerationStatus;
  membership: Membership;
  rating: RatingInfo;
  offers: Offer[];
  created_at: string;
  updated_at: string;
};
export type Claim = {
  id: string;
  business_id: string;
  kind: "claim" | "verification";
  method: "phone" | "documents";
  status: "pending" | "code_sent" | "approved" | "rejected" | "cancelled";
  document_ids: string[];
  message: string;
  reason: string | null;
  note: string;
  attempts_left: number | null;
  code_expires_at: string | null;
  created_at: string;
  decided_at: string | null;
  business?: { id: string; slug: string; name: string; phone_masked: string };
  user?: { id: string; email: string; name: string };
  documents?: { id: string; name: string; mime: string; url: string }[];
  claimed?: boolean;
};
export type Review = {
  id: string;
  business_id: string;
  rating: number;
  body: string;
  lang: "fa" | "en";
  author_name: string;
  created_at: string;
  edited_at: string | null;
  reply: { id: string; body: string; updated_at: string; status: ModerationStatus } | null;
  status?: ModerationStatus;
  status_reason?: string | null;
  status_note?: string;
  business?: { slug: string; name: string };
};
export type ReviewPage = Page<Review> & { rating: RatingInfo; distribution?: Record<string, number> };
export type PublicBusiness = Business & {
  preview: boolean;
  viewer_role: "owner" | "manager" | "admin" | null;
  my_review: Review | null;
  my_claim: Claim | null;
  claimable: boolean;
  phone_claim: boolean;
  phone_masked: string;
};
export type OwnedBusiness = Business & {
  role: "owner" | "manager" | "admin";
  status_reason: string | null;
  status_note: string;
  needs_approval: boolean;
  completeness: { percent: number; missing: string[] };
  pending_reviews: number;
  verification_request: Claim | null;
  transfer: { id: string; to_email: string | null; expires_at: string; keep_as_manager: boolean } | null;
};
export type BusinessSummary = {
  id: string;
  slug: string;
  name: string;
  name_alt: string;
  status: ModerationStatus;
  status_changed_at: string;
  operating_status: OperatingStatus;
  verification: "unverified" | "verified";
  claimed: boolean;
  mode: BusinessMode;
  plan: string;
  city_en: string | null;
  city_fa: string | null;
  owner_email: string | null;
  owner_name: string | null;
  created_at: string;
  updated_at: string;
  role?: "owner" | "manager";
  logo?: { id: string; url: string } | null;
  completeness?: number;
  rating?: RatingInfo;
};
export type Team = {
  role: string;
  members: { user_id: string; name: string; email: string; role: "owner" | "manager"; since: string }[];
  invites: { id: string; email: string; expires_at: string; created_at: string }[];
};
export type BusinessStats = {
  days: number;
  totals: Record<"views" | "calls" | "website" | "directions" | "shares" | "reviews", number>;
  series: ({ day: string } & Record<"views" | "calls" | "website" | "directions" | "shares", number>)[];
  rating: RatingInfo;
};
export type Similar = { id: string; slug: string; name: string; claimed: boolean; reasons: string[]; city_en: string | null; city_fa: string | null };
export type Duplicate = { id: string; reasons: string[]; score: number; status: string; created_at: string; a: BusinessSummary; b: BusinessSummary };

/* ---------- Events (Phase 4) ---------- */

export type ScheduleStatus = "scheduled" | "rescheduled" | "postponed" | "cancelled";
export type EventPhase = "upcoming" | "past";

export type EventCategory = {
  id: string;
  key: string;
  name_en: string;
  name_fa: string;
  description_en: string;
  description_fa: string;
  icon: string;
  sort_order: number;
  enabled: boolean;
  events?: number;
};

export type OrganizerCard = {
  id: string;
  slug: string;
  name: string;
  name_alt: string;
  logo: MediaRef | null;
  verification: "verified" | "unverified";
  followers: number;
  upcoming: number;
  past: number;
  status: ModerationStatus;
};

export type EventPlace = {
  city_id: string;
  city_slug: string;
  city_en: string;
  city_fa: string;
  country_code: string | null;
  country_en: string | null;
  country_fa: string | null;
};

export type EventPrice = {
  id: string;
  label_en: string;
  label_fa: string;
  amount: string;
  currency: string;
  currency_id: string;
  minor_units: number;
  note_en: string;
  note_fa: string;
};

export type EventLink = { id: string; label_en: string; label_fa: string; url: string };
export type Performer = { id: string; name: string; role_en: string; role_fa: string };
export type CollectionRef = { id: string; slug: string; name_en: string; name_fa: string };

export type PublicEvent = {
  id: string;
  slug: string;
  title: string;
  title_alt: string;
  description_en: string;
  description_fa: string;
  category: EventCategory | null;
  organizer: OrganizerCard;
  cover: MediaRef | null;
  gallery: MediaRef[];
  starts_at: string | null;
  ends_at: string | null;
  timezone: string;
  starts_local: string | null;
  ends_local: string | null;
  place: EventPlace | null;
  venue_name: string;
  address: string;
  latitude: number | null;
  longitude: number | null;
  venue_business: { id: string; slug: string; name: string; location_id: string } | null;
  capacity: number | null;
  is_free: boolean;
  prices: EventPrice[];
  ticket_links: EventLink[];
  performers: Performer[];
  age_min: number | null;
  age_note_en: string;
  age_note_fa: string;
  accessibility_en: string;
  accessibility_fa: string;
  contact_email: string;
  contact_phone: string;
  contact_website: string;
  cancellation_policy_en: string;
  cancellation_policy_fa: string;
  languages: string[];
  schedule_status: ScheduleStatus;
  status_note_en: string;
  status_note_fa: string;
  previous_starts_at: string | null;
  previous_starts_local: string | null;
  phase: EventPhase;
  lifecycle?: EventLifecycle | null;
  status: ModerationStatus;
  series_id: string | null;
  collections: CollectionRef[];
  saves: number;
  promotion: { promotion: string; available: boolean };
  ticketing: { native: boolean; available: boolean };
  first_published_at: string | null;
  created_at: string;
  updated_at: string;
  preview?: boolean;
  viewer_role?: string | null;
  saved?: boolean;
  following?: boolean;
};

export type EventSummary = {
  id: string;
  slug: string;
  title: string;
  title_alt: string;
  status: ModerationStatus;
  schedule_status: ScheduleStatus;
  phase: EventPhase;
  lifecycle?: EventLifecycle | null;
  starts_at: string | null;
  ends_at: string | null;
  timezone: string;
  starts_local: string | null;
  city_en: string | null;
  city_fa: string | null;
  series_id: string | null;
  organizer_id: string;
  cover?: MediaRef | null;
  saves?: number;
  views?: number;
  organizer?: string;
  organizer_slug?: string;
};

export type OwnedEvent = PublicEvent & {
  role: "owner" | "manager" | "admin";
  organizer_status: ModerationStatus;
  status_reason: string | null;
  status_note: string;
  needs_approval: boolean;
  public: boolean;
  series: EventSummary[];
  missing: string[];
  default_duration_hours: number;
};

export type PublicOrganizer = OrganizerCard & {
  description_en: string;
  description_fa: string;
  cover: MediaRef | null;
  email: string;
  phone: string;
  website: string;
  social: Record<string, string>;
  languages: string[];
  business: { id: string; slug: string; name: string; status: ModerationStatus } | null;
  verified_at: string | null;
  created_at: string;
  updated_at: string;
  preview?: boolean;
  viewer_role?: string | null;
  following?: boolean;
  upcoming_events?: Page<EventSummary>;
  past_events?: Page<EventSummary>;
};

export type OwnedOrganizer = PublicOrganizer & {
  role: "owner" | "manager" | "admin";
  status_reason: string | null;
  status_note: string;
  needs_approval: boolean;
  event_counts: Partial<Record<ModerationStatus, number>>;
  transfer: { id: string; to_email: string | null; expires_at: string; keep_as_manager: boolean } | null;
};

export type MyOrganizer = OrganizerCard & { role: "owner" | "manager"; drafts: number };

export type EventCollection = {
  id: string;
  slug: string;
  name_en: string;
  name_fa: string;
  description_en: string;
  description_fa: string;
  cover: MediaRef | null;
  display_from: string | null;
  display_to: string | null;
  events_from: string | null;
  events_to: string | null;
  category_ids: string[];
  accept_tags: boolean;
  tags_need_approval: boolean;
  enabled: boolean;
  sort_order: number;
  visible: boolean;
  events?: number;
  counts?: Record<string, number>;
  items?: SearchItem[];
  pinned?: string[];
  state?: "pending" | "approved" | "pinned" | "excluded" | null;
  source?: "organizer" | "admin" | null;
  rule?: boolean;
  fits?: boolean;
};

export type CollectionMember = EventSummary & {
  organizer: string;
  source: "organizer" | "admin" | "rule";
  state: "pending" | "approved" | "pinned" | "excluded" | "auto";
  rule: boolean;
  public: boolean;
};

export type EventStats = {
  days: number;
  totals: { views: number; saves: number; shares: number; ticket_clicks: number; saved_now: number };
  series: { day: string; views: number; saves: number; shares: number; ticket_clicks: number }[];
};

export type OrganizerStats = {
  days: number;
  totals: { profile_views: number; follows: number; event_views: number; saves: number; shares: number; ticket_clicks: number; followers: number; upcoming: number };
  series: { day: string; profile_views: number; follows: number; event_views: number; saves: number; shares: number; ticket_clicks: number }[];
};

export type OrganizerVerification = {
  id: string;
  organizer_id: string;
  status: "draft" | "pending" | "approved" | "rejected" | "cancelled";
  document_ids: string[];
  message: string;
  phone: string;
  phone_masked: string;
  phone_checked: boolean;
  phone_checked_at: string | null;
  code_sent: boolean;
  code_expires_at: string | null;
  attempts_left: number;
  reason: string | null;
  note: string;
  created_at: string;
  submitted_at: string | null;
  decided_at: string | null;
  organizer?: { id: string; slug: string; name: string; status: ModerationStatus };
  user?: { id: string; email: string; name: string };
};

export type CalendarResponse = { from: string; to: string; days: Record<string, (SearchItem & { continues: boolean })[]> };

// ---------- Phase 5: administration and trust ----------

export type ReasonLabels = { en: string; fa: string } | null;
export type EventLifecycle = "upcoming" | "ongoing" | "completed";
export type Overview = {
  users: number;
  verified: number;
  suspended: number;
  new_7d: number;
  pending_moderation: number;
  pending_by_type: Record<string, number>;
  open_reports: number;
  pending_claims: number;
  pending_verifications: number;
  open_duplicates: number;
  open_appeals: number;
  open_signals: number;
  flagged_accounts: number;
};
export type AppealStatus = "open" | "upheld" | "denied" | "withdrawn";
export type Appeal = {
  id: string;
  subject_type: string;
  subject_id: string;
  decision: "rejected" | "suspended";
  decision_reason: string | null;
  decision_reason_labels?: ReasonLabels;
  message: string;
  media_ids: string[];
  status: AppealStatus;
  reason: string | null;
  reason_labels?: ReasonLabels;
  note: string;
  created_at: string;
  decided_at: string | null;
};
export type AdminAppeal = Appeal & {
  appellant_name: string;
  appellant_email: string;
  decided_by_name: string | null;
  subject: { label: string; status: string; email?: string } | null;
};
export type AppealCheck = {
  decision: "rejected" | "suspended";
  reason: string | null;
  reason_labels: ReasonLabels;
  note: string;
  decided_at: string;
  deadline: string;
  can_appeal: boolean;
  appeal: Appeal | null;
};
export type Signal = {
  id: string;
  kind: string;
  subject_type: "user" | "network" | "content";
  subject_id: string;
  target_type: string | null;
  target_id: string | null;
  details: Record<string, unknown>;
  status: "open" | "cleared" | "actioned";
  created_at: string;
  resolved_at: string | null;
  subject: { label: string | null; email?: string; status?: string; flagged?: boolean };
  target: { type: string; id: string; label: string; status: ModerationStatus } | null;
};
export type ModerationReasonRow = {
  id: string;
  key: string;
  label_en: string;
  label_fa: string;
  help_en: string;
  help_fa: string;
  content_types: string[];
  actions: ("reject" | "suspend" | "report" | "appeal")[];
  note_required: boolean;
  enabled: boolean;
  sort_order: number;
  used: number;
};
export type ModerationRuleRow = {
  content_type: string;
  pre_approval: boolean | null;
  pre_approval_setting: string | null;
  min_account_hours: number;
  auto_hold_reports: number;
  hold_flagged: boolean;
  note_required: boolean;
};
export type TranslationOverrideRow = { id: string; key: string; locale: "fa" | "en"; value: string | Record<string, string>; updated_at: string; updated_by_name: string | null };
export type ContentTranslation = {
  type: string;
  id: string;
  label: string;
  fields: Record<string, { en: string; fa: string }>;
  missing: ("en" | "fa")[];
  required: string[];
};
export type AdminReview = {
  id: string;
  rating: number;
  body: string;
  lang: string;
  status: ModerationStatus;
  status_changed_at: string;
  created_at: string;
  edited_at: string | null;
  business: { id: string; slug: string; name: string };
  author_id: string;
  author_name: string;
  author_email: string;
  author_flagged: boolean;
};
export type Suspension =
  | { id: string; name: string; email: string; reason: string | null; since: string | null }
  | { type: string; id: string; label: string; since: string; reason: string | null; reason_labels: ReasonLabels; note: string };

/* ---------- Phase 6: plans, payments, invoices, promotions ---------- */

export type Money = { amount_minor: number; currency: string; minor_units: number };
export type BilingualText = { en: string; fa: string };
export type PlanPrice = Money & { id: string; interval: "month" | "year"; country_id: string | null; enabled?: boolean };
export type Plan = {
  id: string;
  key: string;
  name_en: string;
  name_fa: string;
  description_en: string;
  description_fa: string;
  is_free: boolean;
  tier: number;
  trial_days: number;
  limits: Record<string, number>;
  benefits: BilingualText[];
  promotion_credits: Record<string, number>;
  prices?: PlanPrice[];
};
export type SubscriptionStatus = "trialing" | "active" | "past_due" | "paused" | "canceled" | "expired";
export type MembershipDetail = Membership & {
  role: "owner" | "manager" | "admin";
  country: { id: string; code: string } | null;
  plan_detail: Plan | null;
  offers: Plan[];
  credits: Record<string, number>;
  had_trial: boolean;
  change?: "upgrade" | "downgrade";
  subscription: null | {
    id: string;
    status: SubscriptionStatus;
    interval: "month" | "year" | null;
    source: "payment" | "admin";
    current_period_start: string | null;
    current_period_end: string | null;
    trial_end: string | null;
    cancel_at_period_end: boolean;
    grace_until: string | null;
    price: Money | null;
    price_id: string | null;
    pending: { kind: "upgrade" | "downgrade"; plan: Plan } | null;
  };
};
export type Quote = {
  subtotal_minor: number;
  discount_minor: number;
  tax_minor: number;
  total_minor: number;
  currency: string;
  minor_units: number;
  tax: { name_en: string; name_fa: string; percent: string; inclusive: boolean } | null;
  trial_days?: number;
  interval?: "month" | "year";
};
export type PaymentStatus = "pending" | "succeeded" | "failed" | "refunded" | "partially_refunded" | "disputed" | "canceled";
export type PaymentKind = "subscription" | "renewal" | "upgrade" | "promotion";
export type Payment = {
  id: string;
  kind: PaymentKind;
  status: PaymentStatus;
  business_id: string | null;
  organizer_id: string | null;
  currency: string;
  minor_units: number;
  subtotal_minor: number;
  discount_minor: number;
  tax_minor: number;
  total_minor: number;
  refunded_minor: number;
  checkout_url: string | null;
  failure_code: string | null;
  paid_at: string | null;
  created_at: string;
  invoice_id: string | null;
  invoice_number: string | null;
  item?: { key: string; name_en: string; name_fa: string; period_start: string | null; period_end: string | null };
  credit_notes?: { id: string; number: string }[];
  campaign?: Campaign | null;
  subscription_status?: SubscriptionStatus | null;
};
export type InvoiceLine = {
  name_en: string;
  name_fa: string;
  period_start?: string | null;
  period_end?: string | null;
  amount_minor: number;
  /** Ticket receipts (Phase 7): "ticket" | "ticket_fee" | "ticket_refund", with the event and quantity. */
  key?: string;
  event?: string;
  quantity?: number;
};
export type Invoice = {
  id: string;
  number: string;
  kind: "invoice" | "credit_note";
  payment_id: string;
  seller: { name?: string; address?: string; tax_id?: string; email?: string; organizer_id?: string; platform?: string };
  buyer: { name?: string; email?: string | null; business?: string | null; order?: string };
  lines: InvoiceLine[];
  currency: string;
  minor_units: number;
  subtotal_minor: number;
  discount_minor: number;
  tax_minor: number;
  total_minor: number;
  tax: { name_en: string; name_fa: string; percent: string; inclusive: boolean } | null;
  locale: string;
  issued_at: string;
};
export type PlacementKey = "home" | "country" | "city" | "category" | "search" | "newsletter";
export type PromotionPackage = {
  id: string;
  placement: PlacementKey;
  target: "none" | "country" | "city" | "category";
  subject: "business" | "event";
  name_en: string;
  name_fa: string;
  description_en: string;
  description_fa: string;
  duration_days: number;
  enabled: boolean;
  sort_order: number;
  price?: Money & { id: string };
  prices?: (Money & { id: string; country_id: string | null; enabled: boolean })[];
  available?: boolean;
};
export type CampaignState = "awaiting_payment" | "in_review" | "scheduled" | "live" | "ended" | "rejected" | "suspended" | "archived" | "paused";
export type Campaign = {
  id: string;
  placement: PlacementKey;
  subject: "business" | "event";
  subject_name: string;
  business_id: string | null;
  event_id: string | null;
  organizer_id: string | null;
  package: PromotionPackage | null;
  target: {
    country: (Named & { id: string; code: string }) | null;
    city: (Named & { id: string }) | null;
    category: string | null;
  };
  starts_at: string;
  ends_at: string;
  source: "purchase" | "admin" | "credit";
  status: ModerationStatus | "draft";
  state: CampaignState;
  paused: boolean;
  payment_id: string | null;
  note: string;
  stats?: { impressions: number; clicks: number };
};
export type PromotionOffers = {
  available: boolean;
  items: PromotionPackage[];
  credits: Record<string, number>;
  country: { id: string; code: string } | null;
  placements: { key: PlacementKey; target: string; available: boolean; enabled: boolean }[];
  targets: {
    country: (Named & { id: string; code: string }) | null;
    cities: (Named & { id: string })[];
    categories: (Named & { id: string; key: string })[];
  };
};

/* ---------- native ticketing (Phase 7) ---------- */

export type TicketBadge = "none" | "early_bird" | "vip";
export type TicketTypeState = "off" | "not_started" | "ended" | "sold_out" | "on_sale" | "unavailable";
export type MoneyOut = { amount_minor: number; currency: string | null; minor_units: number };
export type TicketTypeOut = {
  id: string;
  name_en: string;
  name_fa: string;
  description_en: string;
  description_fa: string;
  badge: TicketBadge;
  price: MoneyOut;
  free: boolean;
  state: TicketTypeState;
  remaining: number;
  sales_start: string | null;
  sales_end: string | null;
  min_per_order: number;
  max_per_order: number;
  max_per_buyer: number | null;
  quantity?: number;
  sold?: number;
  reserved?: number;
  enabled?: boolean;
  sort_order?: number;
};
export type TaxOut = { name_en: string; name_fa: string; percent: string; inclusive: boolean } | null;
export type TicketOffer = {
  available: boolean;
  reason: string | null;
  sold_out?: boolean;
  types: TicketTypeOut[];
  currency?: string | null;
  fee_payer?: "buyer" | "organizer";
  refund_policy?: "none" | "until";
  refund_days?: number;
  attendee_names?: boolean;
  max_per_order?: number;
  hold_minutes?: number;
  tax?: TaxOut;
  paid_unavailable?: string | null;
};
export type TicketQuote = {
  subtotal_minor: number;
  discount_minor: number;
  tax_minor: number;
  fee_minor: number;
  total_minor: number;
  commission_minor: number;
  organizer_net_minor: number;
  currency: string | null;
  minor_units: number;
  tax: TaxOut;
  fee_payer: "buyer" | "organizer";
};
export type TicketStatus = "valid" | "canceled" | "refunded";
export type TicketOut = {
  id: string;
  code: string;
  status: TicketStatus;
  attendee_name: string;
  price_minor: number;
  type: { id: string; name_en: string; name_fa: string; badge: TicketBadge };
  checked_in_at: string | null;
  qr?: string;
};
export type TicketOrderStatus = "reserved" | "paid" | "expired" | "canceled" | "refunded" | "partially_refunded" | "disputed";
export type TicketOrder = {
  id: string;
  number: string;
  status: TicketOrderStatus;
  event: {
    id: string;
    slug: string;
    title: string;
    title_alt: string | null;
    starts_at: string | null;
    ends_at: string | null;
    timezone: string | null;
    venue_name: string | null;
    address: string | null;
    schedule_status: ScheduleStatus;
  };
  organizer: { id: string; name: string; slug: string; email: string | null };
  currency: string | null;
  minor_units: number;
  items: { ticket_type_id: string; name_en: string; name_fa: string; badge: TicketBadge; quantity: number; unit_price_minor: number; unit_discount_minor: number }[];
  subtotal_minor: number;
  discount_minor: number;
  fee_minor: number;
  tax_minor: number;
  tax: TaxOut;
  total_minor: number;
  refunded_minor: number;
  fee_payer: "buyer" | "organizer";
  expires_at: string | null;
  checkout_url: string | null;
  paid_at: string | null;
  created_at: string;
  receipt_id: string | null;
  credit_notes: { id: string; number: string }[];
  refund_policy: { policy: "none" | "until"; days: number; open: boolean };
  request: { status: "open" | "approved" | "declined" | "withdrawn"; amount_minor: number; note: string; created_at: string } | null;
  tickets?: TicketOut[];
  buyer?: { id?: string; name: string; email: string | null } | null;
};
export type TicketDiscountOut = {
  id: string;
  code: string;
  kind: "percent" | "fixed";
  percent: string | null;
  amount_minor: number | null;
  ticket_type_ids: string[];
  max_uses: number | null;
  used: number;
  starts_at: string | null;
  ends_at: string | null;
  enabled: boolean;
};
export type PayoutAccountOut = {
  country: string;
  charges_enabled: boolean;
  payouts_enabled: boolean;
  details_submitted: boolean;
  requirements: string[];
  disabled_reason: string | null;
  status: "verified" | "pending" | "incomplete";
};
export type EventTicketingAdmin = {
  role: string;
  available: boolean;
  settings: {
    on_sale: boolean;
    currency: { id: string; code: string; minor_units: number } | null;
    capacity: number | null;
    event_capacity: number | null;
    fee_payer: "buyer" | "organizer";
    refund_policy: "none" | "until";
    refund_days: number;
    attendee_names: boolean;
    sold: number;
    reserved: number;
  };
  types: TicketTypeOut[];
  discounts: TicketDiscountOut[];
  payout_account: PayoutAccountOut | null;
  paid_unavailable: string | null;
  commission: { id: string; scope: string; percent: string; fixed_minor: number } | null;
};
export type TicketSales = {
  currency: string | null;
  minor_units: number;
  types: (TicketTypeOut & { checked_in: number })[];
  orders: number;
  sold: number;
  reserved: number;
  capacity: number | null;
  checked_in: number;
  gross_minor: number;
  refunded_minor: number;
  commission_minor: number;
  fees_minor: number;
  tax_minor: number;
  net_minor: number;
  by_day: { day: string; orders: number; total_minor: number }[];
  open_requests: number;
};
export type Attendee = {
  ticket_id: string;
  code: string;
  order: string;
  order_id: string;
  type: { id: string; name_en: string; name_fa: string };
  attendee_name: string;
  buyer_name: string;
  buyer_email: string;
  price_minor: number;
  status: TicketStatus;
  checked_in_at: string | null;
  paid_at: string | null;
};
export type TicketRequestOut = {
  id: string;
  order_id: string;
  order: string | null;
  kind: "cancel" | "refund";
  ticket_ids: string[];
  reason: string;
  status: "open" | "approved" | "declined" | "withdrawn";
  amount_minor: number;
  note: string;
  buyer: string;
  created_at: string;
  decided_at: string | null;
};
export type CheckInResult = "ok" | "duplicate" | "invalid" | "wrong_event" | "canceled" | "undone";
export type ScanOut = {
  result: CheckInResult;
  code: string | null;
  ticket?: { id: string; type: { name_en: string; name_fa: string; badge: TicketBadge }; attendee_name: string; checked_in_at: string | null; status: TicketStatus };
  previous?: { at: string; by: string | null };
  checked_in: number;
  sold: number;
};
export type ScanRow = { id: string; code: string; result: CheckInResult; method: "camera" | "typed"; by: string; at: string; ticket_id: string | null };
export type PayoutStatus = "scheduled" | "held" | "in_transit" | "paid" | "failed" | "canceled";
export type PayoutOut = {
  id: string;
  organizer_id: string;
  event_id: string;
  event: string | null;
  currency: string;
  minor_units: number;
  amount_minor: number;
  status: PayoutStatus;
  available_on: string;
  failure_code: string | null;
  held_reason: string;
  attempts: number;
  paid_at: string | null;
  created_at: string;
  organizer?: string | null;
};
export type OrganizerPayouts = { role: string; configured: boolean; countries: string[]; account: PayoutAccountOut | null; payouts: PayoutOut[]; onboarding_url?: string };
export type StatementRow = {
  event_id: string;
  event: string;
  currency: string;
  minor_units: number;
  orders: number;
  tickets_minor: number;
  fees_minor: number;
  tax_minor: number;
  gross_minor: number;
  commission_minor: number;
  refunded_minor: number;
  net_minor: number;
  payout: { status: PayoutStatus; amount_minor: number; available_on: string; paid_at: string | null } | null;
};
export type Statement = {
  rows: StatementRow[];
  totals: { currency: string; minor_units: number; gross_minor: number; commission_minor: number; refunded_minor: number; net_minor: number; paid_out_minor: number }[];
};
export type OrganizerTicketEvent = {
  id: string;
  title: string;
  starts_at: string | null;
  timezone: string | null;
  on_sale: boolean;
  sold: number;
  reserved: number;
  capacity: number | null;
  currency: string | null;
  minor_units: number;
  gross_minor: number;
  schedule_status: ScheduleStatus;
};
export type CommissionRuleOut = {
  id: string;
  scope: "global" | "country" | "organizer";
  country: (Named & { id: string; code: string }) | null;
  organizer: { id: string; name: string } | null;
  currency: { id: string; code: string; minor_units: number } | null;
  percent: string;
  fixed_minor: number;
  enabled: boolean;
  note: string;
  created_at: string;
  updated_at: string;
};
export type TicketingOverview = {
  provider: string;
  provider_configured: boolean;
  connect_ready: boolean;
  ready: boolean;
  feature_enabled: boolean;
  rules_enabled: number;
  orders_30d: number;
  tickets_30d: number;
  requests_open: number;
  disputed: number;
  payouts: Partial<Record<PayoutStatus, number>>;
  accounts: number;
  countries: string[];
};
