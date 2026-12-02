"use client";

import Link from "next/link";

import { Alert, Empty, Loading } from "@/components/states";
import { ArchImage, Badge, Button, Icon, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type OrganizerCard } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/** The organizers this member follows (they hear about each new event). */
export default function Following() {
  const { t, locale, number } = useI18n();
  const list = useData<{ items: OrganizerCard[] }>("/me/following");
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("following.title")} />
      <p className="hk-muted">{t("following.desc")}</p>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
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
    </>
  );
}
