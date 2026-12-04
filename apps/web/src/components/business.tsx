"use client";

import Link from "next/link";

import { promoClick } from "@/lib/promo";
import { useEffect, useId, useState } from "react";

import { useI18n } from "@/i18n/client";
import { type Locale } from "@/i18n/config";
import { api, ApiError, type Claim, type Hours, type Media, type Offer, type PublicBusiness, type ReviewPage, type Review, type SearchItem, type SpecialHours, type User } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { categoryIcon, ratingText } from "@/lib/biz";
import { clockText, fromDoc, isOpen, languageName, weekdayNames } from "@/lib/hours";
import { useData } from "@/lib/use-data";

import { localSubtitle, localTitle } from "./discovery";
import { Check, FormDialog, SelectField, StatusBadge, TextArea, useAction } from "./kit";
import { MediaPicker } from "./media-picker";
import { Alert, ConfirmDialog, Empty, Pager } from "./states";
import { ArchImage, Badge, Button, Field, Icon } from "./ui";
import { useReasonChoices, useReasonText } from "./moderation";
import { AppealButton } from "./appeals";

/* ---------- small pieces ---------- */

/** Saffron star, the score and the count, as the design system's Rating. Only shown from the minimum number of reviews;
 *  below it, a sentence says so. */
export function Rating({ value, count }: { value: string; count?: string }) {
  return (
    <span className="hk-rating">
      <Icon name="star" size={15} />
      <b>{value}</b>
      {count ? <span>({count})</span> : null}
    </span>
  );
}

/** "Open now" / "Closed now", computed in the business's timezone after the page loads (so it is never stale). */
export function useOpenState(tz: string | null | undefined, weekly: Hours[], special: SpecialHours[]): boolean | null {
  const [open, setOpen] = useState<boolean | null>(null);
  useEffect(() => {
    if (!tz || (!weekly.length && !special.length)) return setOpen(null);
    const tick = () => setOpen(isOpen(tz, weekly, special));
    tick();
    const id = setInterval(tick, 60_000);
    return () => clearInterval(id);
  }, [tz, weekly, special]);
  return open;
}

export function OpenBadge({ tz, weekly, special }: { tz: string | null | undefined; weekly: Hours[]; special: SpecialHours[] }) {
  const { t } = useI18n();
  const open = useOpenState(tz, weekly, special);
  if (open == null) return null;
  return (
    <Badge tone={open ? "firuzeh" : "neutral"} dot>
      {open ? t("biz.openNow") : t("biz.closedNow")}
    </Badge>
  );
}

/** A business's closure state in words (nothing when it is open). */
export function ClosureBadge({ status, reopensOn }: { status: string; reopensOn?: string | null }) {
  const { t, date } = useI18n();
  if (status === "open") return null;
  return (
    <Badge tone={status === "permanently_closed" ? "danger" : "zafaran"} dot>
      {status === "temporarily_closed" && reopensOn ? t("biz.reopensOn", { date: date(reopensOn) }) : t(`biz.operating.${status}`)}
    </Badge>
  );
}

/* ---------- the business card (design system BusinessCard, row layout) ---------- */

/** A business in search results and home shelves: logo in the arch, category, name, rating, distance and badges. */
export function BusinessRow({ item, distance }: { item: SearchItem; distance?: string | null }) {
  const { t, locale } = useI18n();
  const d = item.data as {
    logo?: string | null;
    icon?: string;
    rating?: number | null;
    reviews?: number;
    status?: string;
    reopens_on?: string | null;
    offers?: number;
    mode?: string;
    hours?: unknown;
  };
  const hours = fromDoc(d.hours);
  const [weekly, special] = [hours?.weekly ?? NONE_H, hours?.special ?? NONE_S];
  const cat = localSubtitle(item, locale);
  return (
    <Link href={`/${locale}${item.path}`} onClick={() => promoClick(item.campaign_id)} className="hk-card hk-bizrow hk-result">
      {d.logo ? (
        <ArchImage tone="firuzeh" height={84} src={`/api/media/${d.logo}/file`} alt="" />
      ) : (
        <span className="hk-arch hk-tone-firuzeh hk-result-arch" aria-hidden="true">
          <Icon name={categoryIcon(d.icon)} size={24} />
        </span>
      )}
      <span className="hk-bizrow-main">
        {cat ? <span className="hk-kicker hk-kicker-firuzeh">{cat}</span> : <span className="hk-kicker hk-kicker-firuzeh">{t("search.kind.business")}</span>}
        <span className="hk-card-title">
          <bdi>{localTitle(item, locale)}</bdi>
        </span>
        {d.rating != null || distance || d.mode === "online" ? (
          <span className="hk-meta">
            {d.rating != null ? <Rating value={ratingText(d.rating, locale)} count={new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en").format(d.reviews ?? 0)} /> : null}
            {distance ? <span>{distance}</span> : null}
            {d.mode === "online" ? <span>{t("biz.mode.online")}</span> : null}
          </span>
        ) : null}
        <span className="hk-badges">
          {item.sponsored ? <Badge tone="zafaran" icon="sparkle">{t("search.sponsored")}</Badge> : null}
          {item.verified ? (
            <Badge tone="firuzeh" icon="check">
              {t("search.verified")}
            </Badge>
          ) : null}
          {d.status && d.status !== "open" ? <ClosureBadge status={d.status} reopensOn={d.reopens_on} /> : hours ? <OpenBadge tz={hours.tz} weekly={weekly} special={special} /> : null}
          {d.offers ? <Badge tone="brand">{t("biz.hasOffer")}</Badge> : null}
          {item.languages.includes("fa") ? <Badge tone="neutral">{t("biz.persianSpeaking")}</Badge> : null}
        </span>
      </span>
      <Icon name="chevron" size={18} className="hk-bizrow-go" />
    </Link>
  );
}
const NONE_H: Hours[] = [];
const NONE_S: SpecialHours[] = [];

/* ---------- hours ---------- */

export function HoursTable({ tz, weekly, special, locale }: { tz: string; weekly: Hours[]; special: SpecialHours[]; locale: Locale }) {
  const { t, date } = useI18n();
  const names = weekdayNames(locale);
  const [today, setToday] = useState<number | null>(null);
  useEffect(() => {
    const f = new Intl.DateTimeFormat("en-GB", { timeZone: tz, weekday: "short" }).format(new Date());
    setToday(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].indexOf(f));
  }, [tz]);
  return (
    <div className="hk-hours">
      <table className="hk-hours-table">
        <caption className="hk-sr">{t("biz.hours")}</caption>
        <tbody>
          {names.map((n, i) => {
            const rows = weekly.filter((h) => h.weekday === i);
            return (
              <tr key={i} className={today === i ? "is-today" : undefined}>
                <th scope="row">{n}</th>
                <td>{rows.length ? rows.map((h) => `${clockText(h.opens, locale)}–${clockText(h.closes, locale)}`).join(t("common.listSep")) : t("biz.closed")}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {special.length ? (
        <ul className="hk-special-hours">
          {special.map((s) => {
            const note = locale === "fa" ? s.note_fa || s.note_en : s.note_en || s.note_fa;
            return (
              <li key={s.day}>
                <b>{date(`${s.day}T12:00:00`)}</b>
                <span>{s.closed ? t("biz.closed") : `${clockText(s.opens, locale)}–${clockText(s.closes, locale)}`}</span>
                {note ? <bdi className="hk-ugc">{note}</bdi> : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}

/* ---------- actions on the public page ---------- */

async function track(id: string, event: string) {
  try {
    await fetch(`/api/businesses/${id}/track`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ event }), keepalive: true });
  } catch {
    /* statistics are best effort */
  }
}

/** An offer seen on its business's page, or its code revealed (counted like the business's own actions). */
async function trackOffer(id: string, event: "view" | "code") {
  try {
    await fetch(`/api/offers/${id}/track`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ event }), keepalive: true });
  } catch {
    /* statistics are best effort */
  }
}

/** Counts one view per page load (no personal data is stored). */
export function TrackView({ id }: { id: string }) {
  useEffect(() => {
    void track(id, "view");
  }, [id]);
  return null;
}

/** Call, directions, website and share, as the four quick actions of the design system's business profile. */
export function QuickActions({ business, mapsQuery }: { business: { id: string; name: string; phone: string; website: string }; mapsQuery: string | null }) {
  const { t } = useI18n();
  const [note, setNote] = useState<string | null>(null);
  const share = async () => {
    const url = window.location.href.split("#")[0];
    void track(business.id, "share");
    try {
      if (navigator.share) {
        await navigator.share({ title: business.name, url });
        return;
      }
      await navigator.clipboard.writeText(url);
      setNote(t("biz.linkCopied"));
    } catch {
      /* the visitor cancelled */
    }
  };
  return (
    <>
      <div className="hk-quick" role="group" aria-label={t("biz.actions")}>
        {business.phone ? (
          <a className="hk-quick-a" href={`tel:${business.phone.replace(/[^+\d]/g, "")}`} onClick={() => void track(business.id, "call")}>
            <Icon name="phone" size={22} />
            {t("biz.call")}
          </a>
        ) : null}
        {mapsQuery ? (
          <a className="hk-quick-a" href={`https://www.openstreetmap.org/search?query=${encodeURIComponent(mapsQuery)}`} target="_blank" rel="noopener noreferrer" onClick={() => void track(business.id, "directions")}>
            <Icon name="map" size={22} />
            {t("biz.directions")}
          </a>
        ) : null}
        {business.website ? (
          <a className="hk-quick-a" href={business.website} target="_blank" rel="noopener noreferrer nofollow" onClick={() => void track(business.id, "website")}>
            <Icon name="globe" size={22} />
            {t("biz.website")}
          </a>
        ) : null}
        <button type="button" className="hk-quick-a" onClick={() => void share()}>
          <Icon name="share" size={22} />
          {t("biz.share")}
        </button>
      </div>
      {note ? (
        <p role="status" className="hk-muted hk-small">
          {note}
        </p>
      ) : null}
    </>
  );
}

export function OfferCard({ offer, locale }: { offer: Offer; locale: Locale }) {
  const { t, date } = useI18n();
  const title = locale === "fa" ? offer.title_fa || offer.title_en : offer.title_en || offer.title_fa;
  const body = locale === "fa" ? offer.description_fa || offer.description_en : offer.description_en || offer.description_fa;
  const terms = locale === "fa" ? offer.terms_fa || offer.terms_en : offer.terms_en || offer.terms_fa;
  const [shown, setShown] = useState(false);
  useEffect(() => {
    void trackOffer(offer.id, "view");
  }, [offer.id]);
  return (
    <article className="hk-offer">
      <span className="hk-kicker hk-kicker-brand">{t("biz.offer")}</span>
      <h3 className="hk-card-title">
        <bdi>{title}</bdi>
      </h3>
      {body ? <p className="hk-ugc">{body}</p> : null}
      <span className="hk-meta">
        <Icon name="calendar" size={15} />
        {t("biz.offerUntil", { date: date(offer.ends_at) })}
      </span>
      {offer.code ? (
        shown ? (
          <span className="hk-offer-code" aria-live="polite">
            {t("biz.offerCode")} <b className="hk-ltr">{offer.code}</b>
          </span>
        ) : (
          <div className="hk-row">
            <Button size="sm" variant="secondary" onClick={() => (setShown(true), void trackOffer(offer.id, "code"))}>
              {t("biz.offerShowCode")}
            </Button>
          </div>
        )
      ) : null}
      {terms ? (
        <details>
          <summary>{t("biz.offerTerms")}</summary>
          <p className="hk-ugc">{terms}</p>
        </details>
      ) : null}
    </article>
  );
}

/* ---------- report incorrect information ---------- */

export function ReportDialog({ open, onClose, targetType, targetId, title, defaultReason }: { open: boolean; onClose: () => void; targetType: string; targetId: string; title: string; defaultReason?: string }) {
  const { t } = useI18n();
  const reasonText = useReasonText();
  const choices = useReasonChoices("report", targetType);
  const [reason, setReason] = useState(defaultReason ?? "");
  const [details, setDetails] = useState("");
  const act = useAction();
  return (
    <FormDialog
      open={open}
      title={title}
      submit={t("reports.send")}
      busy={act.busy}
      onClose={() => (onClose(), act.setNotice(null), act.setError(null))}
      onSubmit={async () => {
        const ok = await act.run(() => api.post("/reports", { target_type: targetType, target_id: targetId, reason, details }), t("reports.sent"));
        if (ok) setTimeout(onClose, 900);
      }}
    >
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <SelectField label={t("reports.reason")} value={reason} onChange={setReason} error={fieldError(act.error, "reason", t)}>
        <option value="">{t("reports.chooseReason")}</option>
        {(choices ?? []).map((r) => (
          <option key={r.key} value={r.key}>
            {reasonText(r.key)}
          </option>
        ))}
      </SelectField>
      <TextArea label={t("reports.details")} value={details} onChange={setDetails} maxLength={1000} />
    </FormDialog>
  );
}

/** A signed-in visitor's own session, or null for guests (public pages don't require one). */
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

export function ReportInfo({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const me = useMe();
  const [open, setOpen] = useState(false);
  if (me === undefined) return null;
  if (!me)
    return (
      <Link className="hk-textlink hk-small" href={`/${locale}/sign-in?next=${encodeURIComponent(typeof window !== "undefined" ? window.location.pathname : "")}`}>
        {t("biz.reportInfo")}
      </Link>
    );
  return (
    <>
      <button type="button" className="hk-textlink hk-small hk-linkbtn" onClick={() => setOpen(true)}>
        {t("biz.reportInfo")}
      </button>
      <ReportDialog open={open} onClose={() => setOpen(false)} targetType="business" targetId={id} title={t("biz.reportInfo")} defaultReason="wrong_info" />
    </>
  );
}

/* ---------- reviews ---------- */

function Stars({ value, onChange, label }: { value: number; onChange: (n: number) => void; label: string }) {
  const { number } = useI18n();
  const name = useId();
  return (
    <fieldset className="hk-stars-input">
      <legend className="hk-field-label">{label}</legend>
      <div>
        {[1, 2, 3, 4, 5].map((n) => (
          <label key={n} className={n <= value ? "is-on" : undefined}>
            <input type="radio" name={name} value={n} checked={value === n} onChange={() => onChange(n)} className="hk-sr" />
            <Icon name="star" size={28} />
            <span className="hk-sr">{number(n)}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function ReviewForm({ businessId, mine, onDone }: { businessId: string; mine: Review | null; onDone: () => void }) {
  const { t, locale } = useI18n();
  const [rating, setRating] = useState(mine?.rating ?? 0);
  const [body, setBody] = useState(mine?.body ?? "");
  const [lang, setLang] = useState<"fa" | "en">(mine?.lang ?? locale);
  const act = useAction();
  const submit = async () => {
    if (!rating) return act.setError(new ApiError(422, { code: "invalid_input", field: "rating" }));
    const body_ = { rating, body, lang };
    const ok = await act.run(() => (mine ? api.patch(`/reviews/${mine.id}`, body_) : api.post(`/businesses/${businessId}/reviews`, body_)));
    if (ok) onDone();
  };
  return (
    <form
      className="hk-form hk-review-form"
      onSubmit={(e) => {
        e.preventDefault();
        void submit();
      }}
      noValidate
    >
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      <Stars value={rating} onChange={setRating} label={t("reviews.yourRating")} />
      <TextArea label={t("reviews.yourReview")} value={body} onChange={setBody} maxLength={4000} lang={lang} error={fieldError(act.error, "body", t)} />
      <SelectField label={t("reviews.language")} value={lang} onChange={(v) => setLang(v as "fa" | "en")}>
        <option value="fa">{languageName("fa", locale)}</option>
        <option value="en">{languageName("en", locale)}</option>
      </SelectField>
      <p className="hk-muted hk-small">{t("reviews.rules")}</p>
      <div className="hk-row">
        <Button type="submit" busy={act.busy}>
          {mine ? t("reviews.update") : t("reviews.send")}
        </Button>
      </div>
    </form>
  );
}

function ReviewItem({ r, canReport, onReport }: { r: Review; canReport: boolean; onReport: (r: Review) => void }) {
  const { t, date, locale } = useI18n();
  return (
    <article className="hk-review" lang={r.lang}>
      <div className="hk-review-head">
        <span className="hk-avatar hk-tone-zafaran" style={{ width: 40, height: 40, fontSize: 17 }} aria-hidden="true">
          {Array.from(r.author_name.trim())[0] ?? "?"}
        </span>
        <div>
          <b>
            <bdi>{r.author_name}</bdi>
          </b>
          <span className="hk-meta">
            <Rating value={new Intl.NumberFormat(locale === "fa" ? "fa-IR" : "en").format(r.rating)} />
            <span>{date(r.created_at)}</span>
            {r.edited_at ? <span>{t("reviews.edited")}</span> : null}
          </span>
        </div>
      </div>
      <p className="hk-ugc">{r.body}</p>
      {r.reply ? (
        <div className="hk-reply">
          <b>{t("reviews.ownerReply")}</b>
          <p className="hk-ugc">{r.reply.body}</p>
        </div>
      ) : null}
      {canReport ? (
        <button type="button" className="hk-textlink hk-small hk-linkbtn" onClick={() => onReport(r)}>
          {t("reviews.report")}
        </button>
      ) : null}
    </article>
  );
}

export function ReviewsSection({ businessId, slug, enabled }: { businessId: string; slug: string; enabled: boolean }) {
  const { t, locale, number } = useI18n();
  const reasonText = useReasonText();
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState("newest");
  const list = useData<ReviewPage>(enabled ? `/businesses/${businessId}/reviews?sort=${sort}&page=${page}` : null);
  const me = useMe();
  const view = useData<PublicBusiness>(me ? `/businesses/${slug}` : null);
  const [writing, setWriting] = useState(false);
  const [reporting, setReporting] = useState<Review | null>(null);
  const [deleting, setDeleting] = useState(false);
  const act = useAction();
  if (!enabled) return null;
  const mine = view.data?.my_review ?? null;
  const member = !!view.data?.viewer_role && view.data.viewer_role !== "admin";
  const r = list.data?.rating;
  const done = async () => {
    setWriting(false);
    act.setNotice(t("reviews.saved"));
    await Promise.all([list.reload(), view.reload()]);
  };
  return (
    <section className="hk-biz-section" aria-labelledby="reviews-title">
      <div className="hk-row">
        <h2 id="reviews-title">{t("reviews.title")}</h2>
        {r ? (
          r.average != null ? (
            <Rating value={ratingText(r.average, locale)} count={number(r.count)} />
          ) : (
            <span className="hk-muted hk-small">{r.count ? t("reviews.notEnough", { min: number(r.minimum) }) : t("reviews.none")}</span>
          )
        ) : null}
        {list.data && list.data.total > 1 ? (
          <div className="hk-row-end">
            <SelectField label={t("search.sort")} value={sort} onChange={(v) => (setSort(v), setPage(1))}>
              {["newest", "highest", "lowest"].map((s) => (
                <option key={s} value={s}>
                  {t(`reviews.sort.${s}`)}
                </option>
              ))}
            </SelectField>
          </div>
        ) : null}
      </div>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}

      {me === null ? (
        <p className="hk-muted">
          <Link className="hk-textlink" href={`/${locale}/sign-in?next=${encodeURIComponent(`/${locale}/businesses/${slug}`)}`}>
            {t("reviews.signIn")}
          </Link>
        </p>
      ) : me && !member ? (
        mine && !writing ? (
          <div className="hk-panel hk-my-review">
            <div className="hk-row">
              <b>{t("reviews.mine")}</b>
              {mine.status ? <StatusBadge status={mine.status} /> : null}
            </div>
            {mine.status === "pending" ? <p className="hk-muted hk-small">{t("reviews.pendingNote")}</p> : null}
            {mine.status_reason ? <p className="hk-muted hk-small">{t("moderation.reason")}: {reasonText(mine.status_reason)}</p> : null}
            <ReviewItem r={mine} canReport={false} onReport={() => {}} />
            {mine.status !== "suspended" ? (
              <div className="hk-row">
                <Button size="sm" variant="secondary" icon="edit" onClick={() => setWriting(true)}>
                  {t("reviews.edit")}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setDeleting(true)}>
                  {t("reviews.delete")}
                </Button>
              </div>
            ) : null}
          </div>
        ) : writing || !mine ? (
          writing ? (
            <ReviewForm businessId={businessId} mine={mine} onDone={() => void done()} />
          ) : (
            <Button variant="firuzeh" icon="star" onClick={() => setWriting(true)}>
              {t("reviews.write")}
            </Button>
          )
        ) : null
      ) : member ? (
        <p className="hk-muted hk-small">{t("reviews.ownNote")}</p>
      ) : null}

      {list.data && list.data.items.length ? (
        <div className="hk-reviews">
          {list.data.items.map((x) => (
            <ReviewItem key={x.id} r={x} canReport={!!me && x.id !== mine?.id} onReport={setReporting} />
          ))}
        </div>
      ) : list.data && !mine ? (
        <Empty title={t("reviews.empty")} tone="zafaran" />
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
      {reporting ? <ReportDialog open onClose={() => setReporting(null)} targetType="review" targetId={reporting.id} title={t("reviews.report")} /> : null}
      <ConfirmDialog
        open={deleting}
        title={t("reviews.deleteTitle")}
        confirm={t("reviews.delete")}
        busy={act.busy}
        onCancel={() => setDeleting(false)}
        onConfirm={async () => {
          if (!mine) return;
          const ok = await act.run(() => api.del(`/reviews/${mine.id}`), t("reviews.deleted"));
          setDeleting(false);
          if (ok) await Promise.all([list.reload(), view.reload()]);
        }}
      >
        <p>{t("reviews.deleteBody")}</p>
      </ConfirmDialog>
    </section>
  );
}

/* ---------- claiming an unclaimed listing ---------- */

export function ClaimPanel({ slug, businessId, name }: { slug: string; businessId: string; name: string }) {
  const { t, locale } = useI18n();
  const reasonText = useReasonText();
  const me = useMe();
  const view = useData<PublicBusiness>(me ? `/businesses/${slug}` : null);
  const [method, setMethod] = useState<"phone" | "documents" | null>(null);
  const [claim, setClaim] = useState<Claim | null>(null);
  const [docs, setDocs] = useState<Media[]>([]);
  const [picking, setPicking] = useState(false);
  const [message, setMessage] = useState("");
  const [code, setCode] = useState("");
  const [agree, setAgree] = useState(false);
  const act = useAction();
  useEffect(() => setClaim(view.data?.my_claim ?? null), [view.data]);
  if (me === undefined) return null;
  const head = (
    <>
      <h2>{t("claim.title")}</h2>
      <p className="hk-muted">{t("claim.body", { name })}</p>
    </>
  );
  if (!me)
    return (
      <section className="hk-panel hk-claim">
        {head}
        <Link className="hk-textlink" href={`/${locale}/sign-in?next=${encodeURIComponent(`/${locale}/businesses/${slug}`)}`}>
          {t("claim.signIn")}
        </Link>
      </section>
    );
  const b = view.data;
  if (!b || !b.claimable) return null;
  const open = claim && (claim.status === "pending" || claim.status === "code_sent");
  return (
    <section className="hk-panel hk-claim" aria-labelledby="claim-title">
      <h2 id="claim-title">{t("claim.title")}</h2>
      <p className="hk-muted">{t("claim.body", { name })}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {claim?.status === "rejected" ? <Alert tone="warn">{t("claim.rejected", { reason: claim.reason ? reasonText(claim.reason) : "" })}</Alert> : null}
      {claim?.status === "rejected" ? <AppealButton subjectType="claim" subjectId={claim.id} /> : null}
      {open && claim.method === "documents" ? <Alert tone="info">{t("claim.pending")}</Alert> : null}
      {open && claim.method === "phone" ? (
        <form
          className="hk-form"
          onSubmit={async (e) => {
            e.preventDefault();
            const ok = await act.run(async () => setClaim(await api.post<Claim>(`/claims/${claim.id}/verify`, { code })), t("claim.done"));
            if (ok) window.location.assign(`/${locale}/account/businesses/${businessId}`);
          }}
          noValidate
        >
          <p>{t("claim.codeSent", { phone: b.phone_masked })}</p>
          <Field label={t("claim.code")} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" autoComplete="one-time-code" dir="ltr" error={fieldError(act.error, "code", t)} />
          <div className="hk-row">
            <Button type="submit" busy={act.busy} disabled={code.length !== 6}>
              {t("claim.verify")}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => void act.run(async () => setClaim(await api.post<Claim>(`/claims/${claim.id}/resend`)), t("claim.resent"))}>
              {t("claim.resend")}
            </Button>
          </div>
        </form>
      ) : null}
      {!open ? (
        <>
          <div className="hk-row" role="group" aria-label={t("claim.how")}>
            {b.phone_claim ? (
              <Button variant={method === "phone" ? "firuzeh" : "secondary"} icon="phone" aria-pressed={method === "phone"} onClick={() => setMethod("phone")}>
                {t("claim.byPhone")}
              </Button>
            ) : null}
            <Button variant={method === "documents" ? "firuzeh" : "secondary"} icon="briefcase" aria-pressed={method === "documents"} onClick={() => setMethod("documents")}>
              {t("claim.byDocuments")}
            </Button>
          </div>
          {method === "phone" ? (
            <div className="hk-form">
              <p>{t("claim.phoneHelp", { phone: b.phone_masked })}</p>
              <Check label={t("claim.agree")} checked={agree} onChange={setAgree} />
              <div className="hk-row">
                <Button busy={act.busy} disabled={!agree} onClick={() => void act.run(async () => setClaim(await api.post<Claim>(`/businesses/${businessId}/claims`, { method: "phone" })))}>
                  {t("claim.sendCode")}
                </Button>
              </div>
            </div>
          ) : null}
          {method === "documents" ? (
            <div className="hk-form">
              <p>{t("claim.documentsHelp")}</p>
              <div className="hk-row">
                <Button variant="secondary" icon="plus" onClick={() => setPicking(true)}>
                  {t("claim.addDocuments")}
                </Button>
                {docs.length ? <span className="hk-muted">{t("claim.documentsChosen", { count: docs.length })}</span> : null}
              </div>
              <TextArea label={t("claim.message")} value={message} onChange={setMessage} maxLength={1000} />
              <Check label={t("claim.agree")} checked={agree} onChange={setAgree} />
              <div className="hk-row">
                <Button
                  busy={act.busy}
                  disabled={!agree || !docs.length}
                  onClick={() => void act.run(async () => setClaim(await api.post<Claim>(`/businesses/${businessId}/claims`, { method: "documents", document_ids: docs.map((d) => d.id), message })), t("claim.sent"))}
                >
                  {t("claim.send")}
                </Button>
              </div>
              <MediaPicker open={picking} kind="document" multiple title={t("claim.addDocuments")} initial={docs.map((d) => d.id)} onClose={() => setPicking(false)} onPick={(f) => (setDocs(f), setPicking(false))} />
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

/* ---------- labels ---------- */

export function useBusinessLabels() {
  const { t, locale } = useI18n();
  return {
    mode: (m: string) => t(`biz.mode.${m}`),
    language: (code: string) => languageName(code, locale),
  };
}
