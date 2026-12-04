"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { formatDate, formatEventDate, formatEventTime } from "@/i18n/format";
import { api, type AppNotification } from "@/lib/api";

import { Icon } from "./ui";
import { useReasonText } from "./moderation";

/** Title and text of a notification in the reader's language, from its kind and stored params. */
export function useNotificationText() {
  const { t, locale } = useI18n();
  const reasonText = useReasonText();
  // Administrators' own reasons travel with the notification ({en, fa}); built-in ones are labelled here.
  const reasonOf = (p: Record<string, unknown>): string => {
    const own = p.reason_labels as { en?: string; fa?: string } | undefined;
    if (own && (own.en || own.fa)) return (locale === "fa" ? own.fa || own.en : own.en || own.fa) ?? "";
    return typeof p.reason === "string" ? reasonText(p.reason) : "";
  };
  const textOf = (v: unknown): string => {
    if (typeof v === "string") return v;
    const o = v as { en?: string; fa?: string } | null | undefined;
    return (locale === "fa" ? o?.fa || o?.en : o?.en || o?.fa) ?? "";
  };
  return (n: AppNotification): { title: string; body: string } => {
    const p = n.params ?? {};
    if (n.kind === "admin.announcement") {
      const fa = locale === "fa";
      return { title: (fa ? p.title_fa : p.title_en) || p.title_en || "", body: (fa ? p.body_fa : p.body_en) || p.body_en || "" };
    }
    // Every stored text value (names of businesses, events, organizers…), then the ones that need translating.
    const params: Record<string, string> = {};
    for (const [k, v] of Object.entries(p)) if (typeof v === "string" || typeof v === "number") params[k] = String(v);
    Object.assign(params, {
      item: p.item ?? "",
      reason: reasonOf(p),
      note: p.note ?? "",
      when: p.starts_at ? `${formatEventDate(p.starts_at, p.tz, locale)} · ${formatEventTime(p.starts_at, p.tz, locale)}` : "",
      change: p.change ? t(`notification.change.${p.change}`) : "",
      // Phase 8: reminders ("day" or "week"), referral rewards, group roles; place and event names in both languages.
      soon: typeof p.soon === "string" ? t(`notification.soon.${p.soon}`) : "",
      reward: typeof p.reward === "string" ? t(`notification.reward.${p.reward}`) : "",
      role: typeof p.role === "string" ? t(`group.role.${p.role}`) : "",
      city: (locale === "fa" ? p.city_fa || p.city_en : p.city_en || p.city_fa) ?? p.city ?? "",
      title: (locale === "fa" ? p.title_fa || p.title_en : p.title_en || p.title_fa) ?? p.title ?? "",
      collection: (locale === "fa" ? p.collection_fa : p.collection_en) ?? "",
      decision: p.decision ? t(`notification.decision.${p.decision}`) : "",
      outcome: typeof p.outcome === "string" ? t(`appeals.outcome.${p.outcome}`) : "",
      subject: typeof p.type === "string" ? t(`appeals.subject.${p.type}`) : "",
      // Billing (Phase 6): amounts come formatted in both languages, dates as ISO, plan names in both languages.
      amount: textOf(p.amount),
      date: typeof p.date === "string" ? formatDate(p.date, locale) : "",
      grace_until: typeof p.grace_until === "string" ? formatDate(p.grace_until, locale) : "",
      plan: (locale === "fa" ? p.plan_fa : p.plan_en) ?? p.plan ?? "",
      placement: typeof p.placement === "string" ? t(`promo.placement.${p.placement}`) : "",
    });
    let body = t(`notification.${n.kind}.body`, params);
    if (p.note) body += `\n${t("notification.note", { note: p.note })}`;
    return { title: t(`notification.${n.kind}.title`, params), body };
  };
}

/** The bell in the night header: unread count as a number and a word, refreshed every minute. */
export function NotificationBell() {
  const { t, locale, number } = useI18n();
  const [unread, setUnread] = useState<number | null>(null);
  useEffect(() => {
    let live = true;
    const load = () =>
      api
        .get<{ unread: number }>("/me/notifications/unread")
        .then((r) => live && setUnread(r.unread))
        .catch(() => live && setUnread(null));
    void load();
    const id = window.setInterval(load, 60_000);
    const onChange = () => void load();
    window.addEventListener("hk:notifications", onChange);
    return () => {
      live = false;
      window.clearInterval(id);
      window.removeEventListener("hk:notifications", onChange);
    };
  }, []);
  if (unread === null) return null;
  const label = unread > 0 ? t("notifications.bellUnread", { count: unread }) : t("notifications.bell");
  return (
    <Link href={`/${locale}/account/notifications`} className="hk-bell" aria-label={label} title={label}>
      <Icon name="bell" size={18} />
      {unread > 0 ? <span className="hk-bell-count">{number(unread)}</span> : null}
    </Link>
  );
}

/** Tells the bell to refresh after the list changed. */
export function notificationsChanged() {
  window.dispatchEvent(new Event("hk:notifications"));
}
