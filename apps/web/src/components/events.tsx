"use client";

import Link from "next/link";

import { promoClick } from "@/lib/promo";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { type Locale } from "@/i18n/config";
import { dateTileParts, formatEventDate, formatEventTime, formatMoney } from "@/i18n/format";
import { type T } from "@/i18n/translate";
import { api, ApiError, type EventLifecycle, type EventLink, type EventSummary, type ScheduleStatus, type SearchItem, type User } from "@/lib/api";
import { categoryIcon } from "@/lib/biz";
import { errorText } from "@/lib/errors";

import { ReportDialog } from "./business";
import { localSubtitle, localTitle } from "./discovery";
import { ArchImage, Badge, Button, DateTile, EventCard, Icon, type Tone } from "./ui";

/* Events in lists (search results, home and place pages, organizer pages), their status in words, and the visitor's
   actions on an event page (save, share, follow, report, ticket links). Dates are always the event's own local time. */

type EventData = {
  slug?: string;
  tz?: string;
  cover?: string | null;
  icon?: string;
  venue?: string;
  city_en?: string;
  city_fa?: string;
  organizer?: string;
  schedule?: ScheduleStatus;
  free?: boolean;
  price_from?: string | null;
  currency?: string | null;
};

const SCHEDULE_TONE: Record<ScheduleStatus, Tone> = { scheduled: "neutral", rescheduled: "zafaran", postponed: "zafaran", cancelled: "danger" };

/** The event's date status as a badge with a word (never colour alone). Scheduled events show nothing. */
export function ScheduleBadge({ status, past }: { status: ScheduleStatus; past?: boolean }) {
  const { t } = useI18n();
  if (past) return <Badge tone="neutral">{t("event.phase.past")}</Badge>;
  if (status === "scheduled") return null;
  return (
    <Badge tone={SCHEDULE_TONE[status]} dot>
      {t(`event.schedule.${status}`)}
    </Badge>
  );
}

const LIFECYCLE_TONE = { upcoming: "lajvard", ongoing: "firuzeh", completed: "neutral" } as const;

/** Where an event is in time (computed from its dates): always a word, colour only supports it. */
export function LifecycleBadge({ lifecycle }: { lifecycle: EventLifecycle }) {
  const { t } = useI18n();
  return (
    <Badge tone={LIFECYCLE_TONE[lifecycle]} dot={lifecycle === "ongoing"}>
      {t(`event.lifecycle.${lifecycle}`)}
    </Badge>
  );
}

export function priceText(d: { free?: boolean; price_from?: string | null; currency?: string | null }, locale: Locale, t: T): string {
  if (d.free) return t("event.free");
  if (d.price_from && d.currency) return t("event.priceFrom", { price: formatMoney(d.price_from, d.currency, locale) });
  return "";
}

function placeOf(d: EventData, locale: Locale): string {
  const city = locale === "fa" ? d.city_fa || d.city_en : d.city_en || d.city_fa;
  return [d.venue, city].filter(Boolean).join(locale === "fa" ? "، " : ", ");
}

/** A search document of an event as the design system's EventCard (grids and carousels). */
export function EventTile({ item }: { item: SearchItem }) {
  const { t, locale } = useI18n();
  const d = item.data as EventData;
  const cat = localSubtitle(item, locale);
  const when = item.starts_at ? `${cat ? `${cat} · ` : ""}${formatEventTime(item.starts_at, d.tz, locale)}` : cat;
  const status = d.schedule && d.schedule !== "scheduled" ? { tone: SCHEDULE_TONE[d.schedule], label: t(`event.schedule.${d.schedule}`) } : undefined;
  return (
    <EventCard
      href={`/${locale}${item.path}`}
      title={<bdi>{localTitle(item, locale)}</bdi>}
      kind={when}
      date={item.starts_at ? dateTileParts(item.starts_at, d.tz, locale) : undefined}
      place={<bdi>{placeOf(d, locale)}</bdi>}
      price={priceText(d, locale, t) || undefined}
      badge={status ?? (item.sponsored ? { tone: "zafaran", icon: "sparkle", label: t("search.sponsored") } : undefined)}
      src={d.cover ? `/api/media/${d.cover}/file` : undefined}
      imageLabel={<Icon name={categoryIcon(d.icon)} size={28} />}
    />
  );
}

/** A search document of an event as a row (search results, place pages). */
export function EventRow({ item }: { item: SearchItem }) {
  const { t, locale } = useI18n();
  const d = item.data as EventData;
  const cat = localSubtitle(item, locale);
  const price = priceText(d, locale, t);
  return (
    <Link href={`/${locale}${item.path}`} onClick={() => promoClick(item.campaign_id)} className="hk-card hk-event-row hk-result">
      {item.starts_at ? <DateTile {...dateTileParts(item.starts_at, d.tz, locale)} /> : null}
      <span className="hk-event-row-main">
        <span className="hk-kicker hk-kicker-brand">{cat || t("search.kind.event")}</span>
        <span className="hk-card-title">
          <bdi>{localTitle(item, locale)}</bdi>
        </span>
        <span className="hk-meta">
          {item.starts_at ? (
            <span>
              <Icon name="clock" size={15} /> {formatEventTime(item.starts_at, d.tz, locale)}
            </span>
          ) : null}
          {placeOf(d, locale) ? (
            <span>
              <Icon name="pin" size={15} /> <bdi>{placeOf(d, locale)}</bdi>
            </span>
          ) : null}
          {price ? <span className="hk-price">{price}</span> : null}
        </span>
        <span className="hk-badges">
          {item.sponsored ? (
            <Badge tone="zafaran" icon="sparkle">
              {t("search.sponsored")}
            </Badge>
          ) : null}
          {d.schedule ? <ScheduleBadge status={d.schedule} /> : null}
          {item.verified ? (
            <Badge tone="firuzeh" icon="check">
              {t("event.verifiedOrganizer")}
            </Badge>
          ) : null}
        </span>
      </span>
      {d.cover ? <ArchImage tone="brand" height={84} src={`/api/media/${d.cover}/file`} alt="" /> : null}
    </Link>
  );
}

/** An organizer's search document as a row. */
export function OrganizerRow({ item }: { item: SearchItem }) {
  const { t, locale, number } = useI18n();
  const d = item.data as { logo?: string | null; upcoming?: number; followers?: number; name_alt?: string };
  return (
    <Link href={`/${locale}${item.path}`} className="hk-card hk-bizrow hk-result">
      {d.logo ? (
        <ArchImage tone="brand" height={84} src={`/api/media/${d.logo}/file`} alt="" />
      ) : (
        <span className="hk-arch hk-tone-brand hk-result-arch" aria-hidden="true">
          <Icon name="user" size={24} />
        </span>
      )}
      <span className="hk-bizrow-main">
        <span className="hk-kicker hk-kicker-brand">{t("search.kind.organizer")}</span>
        <span className="hk-card-title">
          <bdi>{localTitle(item, locale)}</bdi>
        </span>
        <span className="hk-meta">
          <span>{t("organizer.upcomingCount", { count: d.upcoming ?? 0, n: number(d.upcoming ?? 0) })}</span>
          <span>{t("organizer.followersCount", { count: d.followers ?? 0, n: number(d.followers ?? 0) })}</span>
        </span>
        {item.verified ? (
          <span className="hk-badges">
            <Badge tone="firuzeh" icon="check">
              {t("search.verified")}
            </Badge>
          </span>
        ) : null}
      </span>
      <Icon name="chevron" size={18} className="hk-bizrow-go" />
    </Link>
  );
}

/** An event from an organizer's or member's list (not a search document). */
export function EventSummaryRow({ e, href }: { e: EventSummary; href?: string }) {
  const { locale } = useI18n();
  const city = locale === "fa" ? e.city_fa || e.city_en : e.city_en || e.city_fa;
  return (
    <Link href={href ?? `/${locale}/events/${e.slug}`} className="hk-card hk-event-row hk-result">
      {e.starts_at ? <DateTile {...dateTileParts(e.starts_at, e.timezone, locale)} /> : null}
      <span className="hk-event-row-main">
        <span className="hk-card-title">
          <bdi>{e.title}</bdi>
        </span>
        <span className="hk-meta">
          {e.starts_at ? <span>{formatEventTime(e.starts_at, e.timezone, locale)}</span> : null}
          {city ? (
            <span>
              <Icon name="pin" size={15} /> <bdi>{city}</bdi>
            </span>
          ) : null}
        </span>
        <span className="hk-badges">
          <ScheduleBadge status={e.schedule_status} past={e.phase === "past"} />
        </span>
      </span>
      {e.cover ? <ArchImage tone="brand" height={84} src={e.cover.url} alt="" /> : null}
    </Link>
  );
}

/* ---------- on the event page ---------- */

async function track(kind: "event" | "organizer", id: string, event: "view" | "share" | "ticket") {
  try {
    if (kind === "event") await api.post(`/events/${id}/track`, { event });
    else await api.post(`/organizers/${id}/track`, {});
  } catch {
    /* statistics never bother the visitor */
  }
}

export function TrackEventView({ id, kind = "event" }: { id: string; kind?: "event" | "organizer" }) {
  useEffect(() => {
    void track(kind, id, "view");
  }, [id, kind]);
  return null;
}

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

function signInHref(locale: Locale): string {
  return `/${locale}/sign-in?next=${encodeURIComponent(typeof window !== "undefined" ? window.location.pathname : "")}`;
}

/** Save and Share on the event page (light buttons on the night hero). Saving needs an account. */
export function EventActions({ id, slug, title }: { id: string; slug: string; title: string }) {
  const { t, locale } = useI18n();
  const me = useMe();
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    if (!me) return;
    api.get<{ saved: boolean }>(`/events/${slug}`).then(
      (e) => setSaved(!!e.saved),
      () => undefined,
    );
  }, [me, slug]);
  const toggle = async () => {
    setBusy(true);
    setNote(null);
    try {
      if (saved) await api.del(`/events/${id}/save`);
      else await api.put(`/events/${id}/save`, {});
      setSaved(!saved);
      setNote(saved ? t("event.unsavedNote") : t("event.savedNote"));
    } catch (e) {
      setNote(errorText(e as ApiError, t));
    } finally {
      setBusy(false);
    }
  };
  const share = async () => {
    const url = window.location.href.split("#")[0];
    void track("event", id, "share");
    try {
      if (navigator.share) {
        await navigator.share({ title, url });
        return;
      }
      await navigator.clipboard.writeText(url);
      setNote(t("biz.linkCopied"));
    } catch {
      /* the visitor cancelled */
    }
  };
  return (
    <div className="hk-event-actions">
      {me === null ? (
        <Link className="hk-btn hk-btn-light hk-btn-md" href={signInHref(locale)}>
          <Icon name="heart" />
          <span>{t("event.save")}</span>
        </Link>
      ) : (
        <Button variant="light" icon="heart" onClick={() => void toggle()} busy={busy} disabled={me === undefined} aria-pressed={saved}>
          {saved ? t("event.saved") : t("event.save")}
        </Button>
      )}
      <Button variant="light" icon="share" onClick={() => void share()}>
        {t("event.share")}
      </Button>
      <span role="status" className="hk-small" aria-live="polite">
        {note}
      </span>
    </div>
  );
}

/** Follow an organizer (an account is needed). */
export function FollowButton({ id, slug }: { id: string; slug: string }) {
  const { t, locale } = useI18n();
  const me = useMe();
  const [following, setFollowing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!me) return;
    api.get<{ following: boolean }>(`/organizers/${slug}`).then(
      (o) => setFollowing(!!o.following),
      () => undefined,
    );
  }, [me, slug]);
  if (me === null)
    return (
      <Link className="hk-btn hk-btn-secondary hk-btn-md" href={signInHref(locale)}>
        <Icon name="plus" />
        <span>{t("organizer.follow")}</span>
      </Link>
    );
  const toggle = async () => {
    setBusy(true);
    setError(null);
    try {
      if (following) await api.del(`/organizers/${id}/follow`);
      else await api.put(`/organizers/${id}/follow`, {});
      setFollowing(!following);
    } catch (e) {
      setError(errorText(e as ApiError, t));
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className="hk-row">
      <Button variant="secondary" icon={following ? "check" : "plus"} onClick={() => void toggle()} busy={busy} disabled={me === undefined} aria-pressed={following}>
        {following ? t("organizer.following") : t("organizer.follow")}
      </Button>
      {error ? (
        <span role="alert" className="hk-help is-error">
          {error}
        </span>
      ) : null}
    </span>
  );
}

/** The organizer's own ticket links; a click is counted for their statistics. */
export function TicketLinks({ id, links }: { id: string; links: EventLink[] }) {
  const { t, locale } = useI18n();
  return (
    <div className="hk-ticket-links">
      {links.map((l, i) => {
        const label = (locale === "fa" ? l.label_fa || l.label_en : l.label_en || l.label_fa) || t("event.buyTickets");
        return (
          <a
            key={l.id}
            className={`hk-btn ${i === 0 ? "hk-btn-primary" : "hk-btn-secondary"} hk-btn-md hk-btn-block`}
            href={l.url}
            target="_blank"
            rel="nofollow noopener noreferrer"
            onClick={() => void track("event", id, "ticket")}
          >
            <Icon name="ticket" />
            <span>{label}</span>
          </a>
        );
      })}
      <span className="hk-small hk-muted">{t("event.externalTickets")}</span>
    </div>
  );
}

/** "Report" for an event or organizer (wrong information, spam…); guests are sent to sign in. */
export function ReportLink({ type, id }: { type: "event" | "organizer"; id: string }) {
  const { t, locale } = useI18n();
  const me = useMe();
  const [open, setOpen] = useState(false);
  if (me === undefined) return null;
  if (!me)
    return (
      <Link className="hk-textlink hk-small" href={signInHref(locale)}>
        {t("event.report")}
      </Link>
    );
  return (
    <>
      <button type="button" className="hk-textlink hk-small hk-linkbtn" onClick={() => setOpen(true)}>
        {t("event.report")}
      </button>
      <ReportDialog open={open} onClose={() => setOpen(false)} targetType={type} targetId={id} title={t("event.report")} defaultReason="wrong_info" />
    </>
  );
}

/** "Mon 21 Dec 2026 · 19:30–23:00" in the event's zone, with the zone named when the visitor's own differs. */
export function EventWhen({ starts, ends, tz }: { starts: string; ends: string | null; tz: string }) {
  const { t, locale } = useI18n();
  const [other, setOther] = useState(false);
  useEffect(() => {
    try {
      setOther(Intl.DateTimeFormat().resolvedOptions().timeZone !== tz);
    } catch {
      setOther(false);
    }
  }, [tz]);
  const date = formatEventDate(starts, tz, locale);
  const s = formatEventTime(starts, tz, locale);
  const multi = ends && formatEventDate(ends, tz, locale) !== date;
  return (
    <>
      <span>
        <Icon name="calendar" size={20} />
        <b>{multi ? `${formatEventDate(starts, tz, locale, { year: false })} – ${formatEventDate(ends, tz, locale)}` : date}</b>
      </span>
      <span>
        <Icon name="clock" size={20} />
        <b>{ends && !multi ? `${s}–${formatEventTime(ends, tz, locale)}` : s}</b>
        {other ? <small>({t("event.localTime", { zone: `\u2066${tz}\u2069` })})</small> : null}
      </span>
    </>
  );
}
