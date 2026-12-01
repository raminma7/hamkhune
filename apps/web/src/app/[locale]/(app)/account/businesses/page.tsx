"use client";

import Link from "next/link";

import { StatusBadge } from "@/components/kit";
import { Alert, Empty, Loading } from "@/components/states";
import { ArchImage, Badge, ButtonLink, Icon, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type BusinessSummary, type Claim } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

/** The businesses this account owns or manages, and its open requests to claim listings. */
export default function MyBusinesses() {
  const { t, locale, number } = useI18n();
  const list = useData<{ items: BusinessSummary[]; can_create: boolean }>("/me/businesses");
  const claims = useData<{ items: Claim[] }>("/me/claims");
  const open = (claims.data?.items ?? []).filter((c) => c.kind === "claim" && (c.status === "pending" || c.status === "code_sent" || c.status === "rejected"));
  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("owner.myBusinesses")} />
      <p className="hk-muted">{t("owner.myBusinessesDesc")}</p>
      <div className="hk-row">
        <ButtonLink href={`/${locale}/account/businesses/new`} variant="firuzeh" icon="plus">
          {t("owner.listBusiness")}
        </ButtonLink>
        <Link className="hk-textlink" href={`/${locale}/businesses`}>
          {t("owner.findToClaim")}
        </Link>
      </div>
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? (
        <Empty title={t("owner.none")} tone="firuzeh">
          <p>{t("owner.noneHint")}</p>
        </Empty>
      ) : null}
      {list.data?.items.length ? (
        <div className="hk-result-list">
          {list.data.items.map((b) => (
            <Link key={b.id} href={`/${locale}/account/businesses/${b.id}`} className="hk-card hk-bizrow hk-result">
              {b.logo ? (
                <ArchImage tone="firuzeh" height={84} src={b.logo.url} alt="" />
              ) : (
                <span className="hk-arch hk-tone-firuzeh hk-result-arch" aria-hidden="true">
                  <Icon name="store" size={24} />
                </span>
              )}
              <span className="hk-bizrow-main">
                <span className="hk-card-title">
                  <bdi>{b.name}</bdi>
                </span>
                <span className="hk-meta">
                  {locale === "fa" ? b.city_fa || b.city_en : b.city_en || b.city_fa}
                  {b.completeness != null ? <span>· {t("owner.completeShort", { n: number(b.completeness) })}</span> : null}
                </span>
                <span className="hk-badges">
                  <StatusBadge status={b.status} />
                  {b.verification === "verified" ? (
                    <Badge tone="firuzeh" icon="check">
                      {t("search.verified")}
                    </Badge>
                  ) : null}
                  {b.role ? <Badge tone="neutral">{t(`owner.role.${b.role}`)}</Badge> : null}
                </span>
              </span>
              <Icon name="chevron" size={18} className="hk-bizrow-go" />
            </Link>
          ))}
        </div>
      ) : null}
      {open.length ? (
        <section className="hk-panel">
          <h2>{t("owner.myClaims")}</h2>
          <ul className="hk-team">
            {open.map((c) => (
              <li key={c.id}>
                <Link href={`/${locale}/businesses/${c.business?.slug}`}>
                  <bdi>{c.business?.name}</bdi>
                </Link>
                <Badge tone={c.status === "rejected" ? "danger" : "zafaran"} dot>
                  {t(`claim.status.${c.status}`)}
                </Badge>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}
