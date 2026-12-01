import { type T } from "@/i18n/translate";

import { ApiError } from "./api";

const KNOWN = new Set([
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
]);

/** A sentence in the interface language for any error the API (or the network) can return. */
export function errorText(e: unknown, t: T): string {
  if (!(e instanceof ApiError)) return t("errors.generic");
  if (e.code === "weak_password") return t(`password.rule.${String(e.data.reason ?? "too_short")}`);
  if (e.code === "rate_limited" || e.code === "account_locked") {
    const secs = Number(e.data.retry_after ?? 60);
    return t(`errors.${e.code}`, { minutes: Math.max(1, Math.ceil(secs / 60)) });
  }
  return KNOWN.has(e.code) ? t(`errors.${e.code}`) : t("errors.generic");
}

/** Client-side check with the same rule as the API (app/core/security.py), so people see it before sending. */
export function passwordProblem(p: string): string | null {
  if (p.length < 10) return "too_short";
  if (p.length > 256) return "too_long";
  if (!/\p{L}/u.test(p) || !/\p{Nd}/u.test(p)) return "needs_letter_and_digit";
  return null;
}
