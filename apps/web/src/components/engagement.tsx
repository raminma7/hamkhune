"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { type Locale } from "@/i18n/config";
import { api, type SearchItem, type User } from "@/lib/api";
import { errorText } from "@/lib/errors";

import { ResultRow } from "./discovery";
import { Badge, Button, Icon } from "./ui";

/* Phase 8: favorites and follows of businesses, the member's feed and recommendations, browser notifications and the
   opt-in viewing history. Favorites are a private list with no notices; following sends updates and offers. */

export type Engagement = { favorite: boolean; following: boolean };

function useMe() {
  const [me, setMe] = useState<User | null | undefined>(undefined);
  useEffect(() => {
    api.get<User>("/me").then(
      (u) => setMe(u.is_verified ? u : null),
      () => setMe(null),
    );
  }, []);
  return me;
}

function signIn(locale: Locale): string {
  return `/${locale}/sign-in?next=${encodeURIComponent(typeof window !== "undefined" ? window.location.pathname : "")}`;
}

/** Favorite and Follow on a business page (the page itself is rendered without the session). */
export function BusinessEngagement({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const me = useMe();
  const [state, setState] = useState<Engagement | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!me) return;
    api.get<Engagement>(`/businesses/${id}/engagement`).then(setState, () => setState({ favorite: false, following: false }));
  }, [me, id]);
  if (me === null)
    return (
      <div className="hk-row">
        <Link className="hk-btn hk-btn-secondary hk-btn-sm" href={signIn(locale)}>
          <Icon name="heart" />
          <span>{t("engage.favorite")}</span>
        </Link>
        <Link className="hk-btn hk-btn-secondary hk-btn-sm" href={signIn(locale)}>
          <Icon name="plus" />
          <span>{t("engage.follow")}</span>
        </Link>
      </div>
    );
  const toggle = async (what: "favorite" | "follow") => {
    if (!state) return;
    const key = what === "favorite" ? "favorite" : "following";
    setBusy(what);
    setError(null);
    try {
      if (state[key]) await api.del(`/businesses/${id}/${what}`);
      else await api.put(`/businesses/${id}/${what}`, {});
      setState({ ...state, [key]: !state[key] });
    } catch (e) {
      setError(errorText(e, t));
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="hk-stack">
      <div className="hk-row" role="group" aria-label={t("engage.actions")}>
        <Button size="sm" variant="secondary" icon="heart" aria-pressed={!!state?.favorite} busy={busy === "favorite"} disabled={!state} onClick={() => void toggle("favorite")}>
          {state?.favorite ? t("engage.favorited") : t("engage.favorite")}
        </Button>
        <Button size="sm" variant="secondary" icon={state?.following ? "check" : "plus"} aria-pressed={!!state?.following} busy={busy === "follow"} disabled={!state} onClick={() => void toggle("follow")}>
          {state?.following ? t("engage.following") : t("engage.follow")}
        </Button>
      </div>
      <p className="hk-muted hk-small">{t("engage.help")}</p>
      {error ? (
        <span role="alert" className="hk-help is-error">
          {error}
        </span>
      ) : null}
    </div>
  );
}

/** Notes a view in the member's own history (the server keeps it only if they turned history on). */
export function RecordView({ kind, id }: { kind: "business" | "event" | "organizer"; id: string }) {
  useEffect(() => {
    void fetch("/api/me/history/views", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ kind, id }),
      keepalive: true,
    }).catch(() => undefined);
  }, [kind, id]);
  return null;
}

/* ---------- feed ---------- */

type Bi = { title_en: string; title_fa: string };
export type FeedItem =
  | { type: "offer"; at: string; id: string; business: SearchItem; following: boolean; offer: Bi & { description_en: string; description_fa: string; code: string | null; ends_at: string } }
  | { type: "event"; at: string; id: string; event: SearchItem }
  | { type: "collection"; at: string; id: string; collection: { slug: string; name_en: string; name_fa: string } }
  | { type: "announcement"; at: string; id: string; announcement: Bi & { body_en: string; body_fa: string } }
  | { type: "group_post"; at: string; id: string; group: { slug: string; name: string }; post: { title: string; kind: string; comments: number } };

function bi(locale: string, en?: string | null, fa?: string | null): string {
  return (locale === "fa" ? fa || en : en || fa) ?? "";
}

/** One item of the member's feed: what it is in words, then its content. */
export function FeedEntry({ item }: { item: FeedItem }) {
  const { t, locale, date, number } = useI18n();
  const kicker = <span className="hk-kicker hk-kicker-brand">{t(`feed.type.${item.type}`)}</span>;
  if (item.type === "event")
    return (
      <div className="hk-stack">
        {kicker}
        <ResultRow item={item.event} locale={locale} kindLabel={t("search.kind.event")} sponsoredLabel={t("search.sponsored")} />
      </div>
    );
  if (item.type === "offer") {
    const name = bi(locale, item.business.title_en, item.business.title_fa);
    return (
      <article className="hk-card hk-offer">
        {kicker}
        <h3 className="hk-card-title">
          <bdi>{bi(locale, item.offer.title_en, item.offer.title_fa)}</bdi>
        </h3>
        <Link className="hk-textlink" href={`/${locale}${item.business.path}`}>
          <bdi>{name}</bdi>
        </Link>
        <span className="hk-meta">
          <Icon name="calendar" size={15} />
          {t("biz.offerUntil", { date: date(item.offer.ends_at) })}
        </span>
        {item.offer.code ? (
          <span className="hk-offer-code">
            {t("biz.offerCode")} <b className="hk-ltr">{item.offer.code}</b>
          </span>
        ) : null}
        <span className="hk-badges">
          <Badge tone={item.following ? "firuzeh" : "neutral"} icon={item.following ? "check" : undefined}>
            {item.following ? t("feed.fromFollowed") : t("feed.fromCity")}
          </Badge>
        </span>
      </article>
    );
  }
  if (item.type === "collection")
    return (
      <Link className="hk-card hk-bizrow hk-result" href={`/${locale}/events/collections/${item.collection.slug}`}>
        <span className="hk-arch hk-tone-zafaran hk-result-arch" aria-hidden="true">
          <Icon name="sparkle" size={24} />
        </span>
        <span className="hk-bizrow-main">
          {kicker}
          <span className="hk-card-title">
            <bdi>{bi(locale, item.collection.name_en, item.collection.name_fa)}</bdi>
          </span>
        </span>
      </Link>
    );
  if (item.type === "announcement")
    return (
      <article className="hk-card hk-card-body">
        {kicker}
        <h3 className="hk-card-title">
          <bdi>{bi(locale, item.announcement.title_en, item.announcement.title_fa)}</bdi>
        </h3>
        <p className="hk-ugc">
          <bdi>{bi(locale, item.announcement.body_en, item.announcement.body_fa)}</bdi>
        </p>
        <span className="hk-cell-sub">{date(item.at)}</span>
      </article>
    );
  return (
    <Link className="hk-card hk-bizrow hk-result" href={`/${locale}/groups/${item.group.slug}/posts/${item.id}`}>
      <span className="hk-arch hk-tone-lajvard hk-result-arch" aria-hidden="true">
        <Icon name="user" size={24} />
      </span>
      <span className="hk-bizrow-main">
        {kicker}
        <span className="hk-card-title">
          <bdi>{item.post.title}</bdi>
        </span>
        <span className="hk-meta">
          <bdi>{item.group.name}</bdi> · {t("group.comments", { count: item.post.comments, n: number(item.post.comments) })}
        </span>
      </span>
    </Link>
  );
}

/* ---------- browser notifications ---------- */

function keyBytes(b64: string): Uint8Array {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

export function pushSupported(): boolean {
  return typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

/** Asks the browser for permission and registers this device (the service worker shows the notifications). */
export async function subscribePush(publicKey: string): Promise<void> {
  const reg = await navigator.serviceWorker.register("/sw.js");
  const perm = await Notification.requestPermission();
  if (perm !== "granted") throw new Error("denied");
  const sub = (await reg.pushManager.getSubscription()) ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(publicKey) as BufferSource }));
  const json = sub.toJSON() as { endpoint: string; keys: { p256dh: string; auth: string } };
  await api.post("/me/push/subscriptions", { endpoint: json.endpoint, keys: json.keys });
}

export async function unsubscribePush(): Promise<void> {
  const reg = await navigator.serviceWorker.getRegistration("/sw.js");
  const sub = await reg?.pushManager.getSubscription();
  if (sub) {
    await api.post("/me/push/unsubscribe", { endpoint: sub.endpoint });
    await sub.unsubscribe();
  }
}

export async function pushOnThisDevice(): Promise<boolean> {
  if (!pushSupported()) return false;
  const reg = await navigator.serviceWorker.getRegistration("/sw.js");
  return !!(await reg?.pushManager.getSubscription());
}
