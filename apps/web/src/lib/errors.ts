import { type T } from "@/i18n/translate";

import { ApiError } from "./api";

const KNOWN = new Set([
  "mfa_required",
  "step_up_required",
  "code_not_found",
  "invalid_code",
  "mfa_not_needed",
  "appeal_window_closed",
  "already_appealed",
  "appeal_closed",
  "not_suspended",
  "decision_changed",
  "signal_closed",
  "message_not_found",
  "placeholders_differ",
  "time_skipped",
  "use_reschedule",
  "use_edit",
  "organizer_not_published",
  "organizer_unavailable",
  "event_incomplete",
  "organizer_incomplete",
  "event_in_past",
  "invalid_venue",
  "invalid_currency",
  "invalid_amount",
  "invalid_collection",
  "collection_dates",
  "no_occurrences",
  "too_far",
  "invalid_dates",
  "too_long",
  "sms_unavailable",
  "invalid_phone",
  "phone_unchecked",
  "verification_pending",
  "invalid_business",
  "content_suspended",
  "network",
  "server",
  "rate_limited",
  "account_locked",
  "invalid_credentials",
  "account_suspended",
  "invalid_token",
  "expired_token",
  "email_taken",
  "wrong_password",
  "same_email",
  "forbidden",
  "self_action",
  "higher_privileges",
  "member_required",
  "role_exists",
  "system_role",
  "unknown_permission",
  "not_found",
  "bad_origin",
  "invalid_input",
  "unauthenticated",
  "email_not_verified",
  "registration_closed",
  "in_use",
  "code_taken",
  "slug_taken",
  "region_mismatch",
  "unknown_timezone",
  "unknown_currency",
  "unknown_country",
  "unknown_setting",
  "invalid_setting",
  "commercial_not_configured",
  "feature_disabled",
  "unsupported_file",
  "unsafe_file",
  "quota_exceeded",
  "image_too_large",
  "document_private",
  "invalid_transition",
  "approval_required",
  "reason_required",
  "note_required",
  "own_content",
  "already_reported",
  "report_limit",
  "report_closed",
  "mandatory_notification",
  "unknown_role",
  "place_not_found",
  "geoip_unavailable",
  "location_unknown",
  "no_nearby_city",
  "invalid_sections",
  "account_too_new",
  "own_business",
  "already_reviewed",
  "phone_claim_unavailable",
  "documents_required",
  "invalid_media",
  "already_claimed",
  "claim_closed",
  "code_expired",
  "wrong_code",
  "sms_failed",
  "key_taken",
  "invalid_parent",
  "invalid_order",
  "user_not_found",
  "too_many",
  "invalid_category",
  "business_suspended",
  "business_incomplete",
  "already_member",
  "owner_cannot_leave",
  "invite_invalid",
  "invite_wrong_account",
  "transfer_invalid",
  "already_verified",
]);

/** A sentence in the interface language for any error the API (or the network) can return. */
export function errorText(e: unknown, t: T): string {
  if (!(e instanceof ApiError)) return t("errors.generic");
  if (e.code === "weak_password") return t(`password.rule.${String(e.data.reason ?? "too_short")}`);
  if (e.code === "rate_limited" || e.code === "account_locked") {
    const secs = Number(e.data.retry_after ?? 60);
    return t(`errors.${e.code}`, { minutes: Math.max(1, Math.ceil(secs / 60)) });
  }
  if (e.code === "file_too_large") return t("errors.file_too_large", { mb: Number(e.data.max_mb ?? 0) });
  return KNOWN.has(e.code) ? t(`errors.${e.code}`) : t("errors.generic");
}

/** The message to show under a form field, when the error is about that field. */
export function fieldError(e: unknown, field: string, t: T): string | undefined {
  if (!(e instanceof ApiError) || e.field !== field) return undefined;
  return e.code === "invalid_input" || e.code === "invalid_setting" ? t("errors.invalid_field") : errorText(e, t);
}

/** Client-side check with the same rule as the API (app/core/security.py), so people see it before sending. */
export function passwordProblem(p: string): string | null {
  if (p.length < 10) return "too_short";
  if (p.length > 256) return "too_long";
  if (!/\p{L}/u.test(p) || !/\p{Nd}/u.test(p)) return "needs_letter_and_digit";
  return null;
}
