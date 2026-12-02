"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { formatEventDate, formatEventTime } from "@/i18n/format";
import { api, type AppNotification } from "@/lib/api";

import { Icon } from "./ui";

/** Title and text of a notification in the reader's language, from its kind and stored params. */
export function useNotificationText() {
  const { t, locale } = useI18n();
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
      reason: p.reason ? t(`moderation.reason.${p.reason}`) : "",
      note: p.note ?? "",
      when: p.starts_at ? `${formatEventDate(p.starts_at, p.tz, locale)} · ${formatEventTime(p.starts_at, p.tz, locale)}` : "",
      change: p.change ? t(`notification.change.${p.change}`) : "",
      collection: (locale === "fa" ? p.collection_fa : p.collection_en) ?? "",
      decision: p.decision ? t(`notification.decision.${p.decision}`) : "",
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
