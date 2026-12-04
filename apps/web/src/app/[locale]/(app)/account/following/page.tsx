"use client";

import Link from "next/link";

import { Alert, Empty, Loading } from "@/components/states";
import { BusinessRow } from "@/components/business";
import { ArchImage, Badge, Button, Icon, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type OrganizerCard, type SearchItem } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/** The organizers (each new event) and businesses (updates and offers) this member follows. */
export default function Following() {
  const { t, locale, number } = useI18n();
  const list = useData<{ items: OrganizerCard[] }>("/me/following");
  const biz = useData<{ items: SearchItem[] }>("/me/following/businesses");
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("following.title")} />
      <p className="hk-muted">{t("following.desc")}</p>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      <SectionHead title={t("following.organizers")} />
      {list.data && !list.data.items.length ? <Empty title={t("following.none")} tone="brand" /> : null}
      <div className="hk-result-list">
        {(list.data?.items ?? []).map((o) => (
          <div key={o.id} className="hk-card hk-bizrow">
            {o.logo ? (
              <ArchImage tone="brand" height={84} src={o.logo.url} alt="" />
            ) : (
              <span className="hk-arch hk-tone-brand hk-result-arch" aria-hidden="true">
                <Icon name="user" size={24} />
              </span>
            )}
            <span className="hk-bizrow-main">
              <Link className="hk-card-title hk-textlink" href={`/${locale}/organizers/${o.slug}`}>
                <bdi>{o.name}</bdi>
              </Link>
              <span className="hk-meta">{t("organizer.upcomingCount", { count: o.upcoming, n: number(o.upcoming) })}</span>
              {o.verification === "verified" ? (
                <span className="hk-badges">
                  <Badge tone="firuzeh" icon="check">
                    {t("search.verified")}
                  </Badge>
                </span>
              ) : null}
            </span>
            <Button size="sm" variant="ghost" onClick={async () => (await api.del(`/organizers/${o.id}/follow`), await list.reload())}>
              {t("organizer.unfollow")}
            </Button>
          </div>
        ))}
      </div>
      <SectionHead title={t("following.businesses")} />
      <p className="hk-muted">{t("following.businessesDesc")}</p>
      {biz.error ? <Alert tone="danger">{errorText(biz.error, t)}</Alert> : null}
      {biz.data && !biz.data.items.length ? <Empty title={t("following.noBusinesses")} tone="firuzeh" /> : null}
      <div className="hk-result-list">
        {(biz.data?.items ?? []).map((b) => (
          <div key={b.id} className="hk-stack">
            <BusinessRow item={b} />
            <Button size="sm" variant="ghost" onClick={async () => (await api.del(`/businesses/${b.id}/follow`), await biz.reload())}>
              {t("engage.unfollow")}
            </Button>
          </div>
        ))}
      </div>
    </>
  );
}
