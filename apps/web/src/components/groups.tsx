"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useI18n } from "@/i18n/client";
import { type Locale } from "@/i18n/config";
import { api, ApiError, type ModerationStatus, type Named } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

import { SelectField, StatusBadge } from "./kit";
import { Alert } from "./states";
import { Badge, Icon, type Tone } from "./ui";

/* Phase 8 community groups: country and city groups that members propose and moderators approve. Public groups can be
   read by anyone, closed ones by their members (joining is a request), private ones are invisible except by invitation. */

export type Privacy = "public" | "closed" | "private";
export type GroupRole = "owner" | "admin" | "member";
export type Group = {
  id: string;
  slug: string;
  name: string;
  description: string;
  rules: string;
  privacy: Privacy;
  posting: "members" | "admins";
  status: ModerationStatus;
  member_count: number;
  created_at: string;
  country: (Named & { id: string; code: string }) | null;
  city: (Named & { id: string; slug: string }) | null;
  membership: { role: GroupRole; status: "active" | "requested" | "banned"; joined_at: string | null } | null;
  can: { read: boolean; post: boolean; announce: boolean; admin: boolean; join: boolean; report: boolean };
  reason?: string | null;
  note?: string;
};
export type Author = { id: string; name: string } | null;
export type GroupComment = { id: string; body: string; hidden: boolean; status: ModerationStatus; author: Author; mine: boolean; edited_at: string | null; created_at: string };
export type GroupPost = {
  id: string;
  kind: "discussion" | "announcement";
  title: string;
  body: string;
  pinned: boolean;
  locked: boolean;
  hidden: boolean;
  status: ModerationStatus;
  comment_count: number;
  author: Author;
  mine: boolean;
  edited_at: string | null;
  created_at: string;
};

export const PRIVACY_TONE: Record<Privacy, Tone> = { public: "firuzeh", closed: "zafaran", private: "lajvard" };

export function groupPlace(g: Pick<Group, "country" | "city">, locale: Locale): string {
  return [g.city ? localName(g.city, locale) : null, g.country ? localName(g.country, locale) : null].filter(Boolean).join(locale === "fa" ? "، " : ", ");
}

export function signInHref(locale: Locale): string {
  return `/${locale}/sign-in?next=${encodeURIComponent(typeof window !== "undefined" ? window.location.pathname : "")}`;
}

/** Privacy in words (and colour only as support). */
export function PrivacyBadge({ privacy }: { privacy: Privacy }) {
  const { t } = useI18n();
  return (
    <Badge tone={PRIVACY_TONE[privacy]} icon={privacy === "public" ? "globe" : "user"}>
      {t(`group.privacy.${privacy}`)}
    </Badge>
  );
}

/** A group in a list: name, place, privacy, members, and the member's own standing. */
export function GroupRow({ g, showStatus }: { g: Group; showStatus?: boolean }) {
  const { t, locale, number } = useI18n();
  const ms = g.membership;
  return (
    <Link className="hk-card hk-bizrow hk-result" href={`/${locale}/groups/${g.slug}`}>
      <span className="hk-arch hk-tone-lajvard hk-result-arch" aria-hidden="true">
        <Icon name="chat" size={24} />
      </span>
      <span className="hk-bizrow-main">
        <span className="hk-card-title">
          <bdi>{g.name}</bdi>
        </span>
        <span className="hk-meta">
          <Icon name="pin" size={15} />
          {groupPlace(g, locale)} · {t("group.members", { count: g.member_count, n: number(g.member_count) })}
        </span>
        {g.description ? (
          <span className="hk-cell-sub">
            <bdi>{g.description}</bdi>
          </span>
        ) : null}
        <span className="hk-badges">
          <PrivacyBadge privacy={g.privacy} />
          {showStatus && g.status !== "published" ? <StatusBadge status={g.status} /> : null}
          {ms?.status === "active" ? (
            <Badge tone="firuzeh" icon="check">
              {t(`group.role.${ms.role}`)}
            </Badge>
          ) : null}
          {ms?.status === "requested" ? <Badge tone="zafaran">{t("group.memberStatus.requested")}</Badge> : null}
        </span>
      </span>
    </Link>
  );
}

/** Country (and optionally city) pickers from the enabled places. */
export function PlacePicker({
  countryId,
  cityId,
  onChange,
  anyLabel,
  cityRequired,
}: {
  countryId: string;
  cityId: string;
  onChange: (country: string, city: string) => void;
  anyLabel: string;
  cityRequired?: boolean;
}) {
  const { t, locale } = useI18n();
  const countries = useData<(Named & { id: string; code: string })[]>("/geo/countries");
  const [cities, setCities] = useState<(Named & { id: string })[]>([]);
  const code = (countries.data ?? []).find((c) => c.id === countryId)?.code;
  useEffect(() => {
    if (!code) return setCities([]);
    api.get<(Named & { id: string })[]>(`/geo/countries/${code}/cities`).then(setCities, () => setCities([]));
  }, [code]);
  return (
    <div className="hk-grid-2">
      <SelectField label={t("groups.country")} value={countryId} onChange={(v) => onChange(v, "")}>
        <option value="">{anyLabel}</option>
        {(countries.data ?? []).map((c) => (
          <option key={c.id} value={c.id}>
            {localName(c, locale)}
          </option>
        ))}
      </SelectField>
      <SelectField label={t("groups.city")} value={cityId} onChange={(v) => onChange(countryId, v)}>
        <option value="">{cityRequired ? t("groups.chooseCity") : t("groups.wholeCountry")}</option>
        {cities.map((c) => (
          <option key={c.id} value={c.id}>
            {localName(c, locale)}
          </option>
        ))}
      </SelectField>
    </div>
  );
}

/** What a failed load means for the visitor: sign in, not available, or the error itself. */
export function LoadProblem({ error }: { error: unknown }) {
  const { t, locale } = useI18n();
  if (error instanceof ApiError && error.status === 401)
    return (
      <Alert tone="info">
        {t("groups.signInToSee")}{" "}
        <Link className="hk-textlink" href={signInHref(locale)}>
          {t("chrome.signIn")}
        </Link>
      </Alert>
    );
  if (error instanceof ApiError && error.code === "feature_disabled") return <Alert tone="info">{t("groups.unavailable")}</Alert>;
  return <Alert tone="danger">{errorText(error, t)}</Alert>;
}

/** Plain text with line breaks; links stay text the visitor can copy (no rendered HTML from members). */
export function Ugc({ text }: { text: string }) {
  return (
    <p className="hk-ugc">
      <bdi>{text}</bdi>
    </p>
  );
}

/** One post in the group's list: what kind, who wrote it, and its moderation state in words. */
export function PostCard({ slug, post }: { slug: string; post: GroupPost }) {
  const { t, locale, date, number } = useI18n();
  return (
    <article className={`hk-post${post.pinned ? " is-pinned" : ""}`}>
      <span className="hk-badges">
        {post.kind === "announcement" ? <Badge tone="brand">{t("group.kind.announcement")}</Badge> : null}
        {post.pinned ? <Badge tone="zafaran">{t("group.pinned")}</Badge> : null}
        {post.locked ? <Badge tone="neutral">{t("group.locked")}</Badge> : null}
        {post.hidden ? <Badge tone="danger">{t("group.hidden")}</Badge> : null}
        {post.status !== "published" ? <StatusBadge status={post.status} /> : null}
      </span>
      <h3>
        <Link className="hk-post-title" href={`/${locale}/groups/${slug}/posts/${post.id}`}>
          <bdi>{post.title || t("group.hiddenTitle")}</bdi>
        </Link>
      </h3>
      {post.body ? (
        <p className="hk-ugc">
          <bdi>{post.body.length > 280 ? `${post.body.slice(0, 280)}…` : post.body}</bdi>
        </p>
      ) : null}
      <span className="hk-meta">
        <Icon name="user" size={15} />
        <bdi>{post.author?.name ?? t("group.formerMember")}</bdi> · {date(post.created_at)} · {t("group.comments", { count: post.comment_count, n: number(post.comment_count) })}
      </span>
    </article>
  );
}

