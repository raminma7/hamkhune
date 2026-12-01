"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormDialog, StatusBadge, useAction } from "@/components/kit";
import { CategoryChecks, CityPicker } from "@/components/owner";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, ButtonLink, Field, SearchBar, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type BusinessSummary, type OwnedBusiness, type Page } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";
import { useSession } from "@/lib/session";

type List = Page<BusinessSummary> & { counts: { pending: number; claims: number; duplicates: number } };

/** Every business, for administrators: filter, open one to edit it (the same dashboard owners use), verify it, give an
 *  unclaimed listing to an owner, or create an unclaimed listing from public information. */
export default function AdminBusinesses() {
  const { t, locale, dateTime } = useI18n();
  const router = useRouter();
  const { can } = useSession();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [claimed, setClaimed] = useState("");
  const [page, setPage] = useState(1);
  const qs = new URLSearchParams({ page: String(page) });
  if (q) qs.set("q", q);
  if (status) qs.set("status", status);
  if (claimed) qs.set("claimed", claimed);
  const list = useData<List>(`/admin/directory/businesses?${qs}`);
  const [creating, setCreating] = useState(false);
  const [draft, setDraft] = useState({ name: "", name_alt: "", phone: "", website: "", description_en: "", description_fa: "", city: "", address: "", cats: [] as string[] });
  const [owner, setOwner] = useState<BusinessSummary | null>(null);
  const [ownerEmail, setOwnerEmail] = useState("");
  const act = useAction();
  const dialog = useAction();

  const create = async () => {
    let made: OwnedBusiness | null = null;
    const ok = await dialog.run(async () => {
      made = await api.post<OwnedBusiness>("/admin/directory/businesses", {
        name: draft.name,
        name_alt: draft.name_alt,
        phone: draft.phone,
        website: draft.website,
        description_en: draft.description_en,
        description_fa: draft.description_fa,
        category_ids: draft.cats,
        location: draft.city ? { city_id: draft.city, address: draft.address } : null,
      });
    });
    if (ok && made) router.push(`/${locale}/account/businesses/${(made as OwnedBusiness).id}`);
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("dir.admin.businesses")} />
      <p className="hk-muted">{t("dir.admin.businessesDesc")}</p>
      <div className="hk-row">
        <Button icon="plus" onClick={() => setCreating(true)}>
          {t("dir.admin.newUnclaimed")}
        </Button>
        {can("businesses.verify") ? (
          <ButtonLink href={`/${locale}/admin/businesses/claims`} variant="secondary">
            {t("dir.admin.claims")} {list.data ? `(${list.data.counts.claims})` : ""}
          </ButtonLink>
        ) : null}
        <ButtonLink href={`/${locale}/admin/businesses/duplicates`} variant="secondary">
          {t("dir.admin.duplicates")} {list.data ? `(${list.data.counts.duplicates})` : ""}
        </ButtonLink>
        <ButtonLink href={`/${locale}/admin/moderation?type=business`} variant="ghost">
          {t("dir.admin.toReview")} {list.data ? `(${list.data.counts.pending})` : ""}
        </ButtonLink>
      </div>
      <div className="hk-row">
        <SearchBar placeholder={t("dir.admin.searchPlaceholder")} button={t("search.button")} defaultValue={q} onSubmit={(v) => (setQ(v.trim()), setPage(1))} />
        <label className="hk-field">
          <span className="hk-field-label">{t("dir.admin.status")}</span>
          <select className="hk-select" value={status} onChange={(e) => (setStatus(e.target.value), setPage(1))}>
            <option value="">{t("common.all")}</option>
            {["draft", "pending", "published", "rejected", "suspended", "archived"].map((s) => (
              <option key={s} value={s}>
                {t(`moderation.status.${s}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="hk-field">
          <span className="hk-field-label">{t("dir.admin.claimed")}</span>
          <select className="hk-select" value={claimed} onChange={(e) => (setClaimed(e.target.value), setPage(1))}>
            <option value="">{t("common.all")}</option>
            <option value="true">{t("dir.admin.claimedYes")}</option>
            <option value="false">{t("dir.admin.claimedNo")}</option>
          </select>
        </label>
      </div>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={4} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("dir.admin.noBusinesses")} tone="firuzeh" /> : null}
      {list.data?.items.length ? (
        <div className="hk-table-wrap">
          <table className="hk-table">
            <thead>
              <tr>
                <th>{t("dir.admin.business")}</th>
                <th>{t("dir.admin.status")}</th>
                <th>{t("dir.admin.owner")}</th>
                <th>{t("dir.admin.updated")}</th>
                <th>
                  <span className="hk-sr">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((b) => (
                <tr key={b.id}>
                  <td>
                    <Link href={`/${locale}/account/businesses/${b.id}`}>
                      <bdi>{b.name}</bdi>
                    </Link>
                    <span className="hk-cell-sub">{locale === "fa" ? b.city_fa || b.city_en : b.city_en || b.city_fa}</span>
                  </td>
                  <td>
                    <span className="hk-badges">
                      <StatusBadge status={b.status} />
                      {b.verification === "verified" ? (
                        <Badge tone="firuzeh" icon="check">
                          {t("search.verified")}
                        </Badge>
                      ) : null}
                    </span>
                  </td>
                  <td>{b.owner_email ? <span className="hk-ltr">{b.owner_email}</span> : <Badge tone="zafaran">{t("dir.admin.unclaimed")}</Badge>}</td>
                  <td>{dateTime(b.updated_at)}</td>
                  <td>
                    <span className="hk-row" style={{ gap: 4 }}>
                      {can("businesses.verify") ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            void act.run(
                              async () => (await api.post(`/admin/directory/businesses/${b.id}/verification`, { verified: b.verification !== "verified" }), await list.reload()),
                              b.verification === "verified" ? t("dir.admin.unverifiedDone") : t("dir.admin.verifiedDone"),
                            )
                          }
                        >
                          {b.verification === "verified" ? t("dir.admin.unverify") : t("dir.admin.verify")}
                        </Button>
                      ) : null}
                      <Button size="sm" variant="ghost" onClick={() => (setOwner(b), setOwnerEmail(""))}>
                        {t("dir.admin.assignOwner")}
                      </Button>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}

      <FormDialog open={creating} title={t("dir.admin.newUnclaimed")} submit={t("dir.admin.createListing")} busy={dialog.busy} onClose={() => setCreating(false)} onSubmit={() => void create()}>
        <p className="hk-muted hk-small">{t("dir.admin.unclaimedHelp")}</p>
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        <div className="hk-grid-2">
          <Field label={t("owner.name")} value={draft.name} maxLength={150} onChange={(e) => setDraft({ ...draft, name: e.target.value })} error={fieldError(dialog.error, "name", t)} />
          <Field label={t("owner.nameAlt")} value={draft.name_alt} maxLength={150} onChange={(e) => setDraft({ ...draft, name_alt: e.target.value })} />
          <Field label={t("biz.phone")} help={t("dir.admin.phoneHelp")} dir="ltr" value={draft.phone} maxLength={32} onChange={(e) => setDraft({ ...draft, phone: e.target.value })} error={fieldError(dialog.error, "phone", t)} />
          <Field label={t("biz.website")} dir="ltr" placeholder="https://" value={draft.website} onChange={(e) => setDraft({ ...draft, website: e.target.value })} error={fieldError(dialog.error, "website", t)} />
        </div>
        <CityPicker value={draft.city} onChange={(v) => setDraft({ ...draft, city: v })} />
        <Field label={t("owner.address")} dir="auto" value={draft.address} maxLength={300} onChange={(e) => setDraft({ ...draft, address: e.target.value })} />
        <Field label={t("owner.descFa")} lang="fa" dir="rtl" value={draft.description_fa} onChange={(e) => setDraft({ ...draft, description_fa: e.target.value })} />
        <Field label={t("owner.descEn")} lang="en" dir="ltr" value={draft.description_en} onChange={(e) => setDraft({ ...draft, description_en: e.target.value })} />
        <CategoryChecks value={draft.cats} onChange={(cats) => setDraft({ ...draft, cats })} />
      </FormDialog>

      <FormDialog
        open={!!owner}
        title={t("dir.admin.assignOwner")}
        submit={t("dir.admin.assign")}
        busy={dialog.busy}
        onClose={() => setOwner(null)}
        onSubmit={async () => {
          if (!owner) return;
          const ok = await dialog.run(() => api.post(`/admin/directory/businesses/${owner.id}/owner`, { email: ownerEmail }));
          if (ok) {
            setOwner(null);
            act.setNotice(t("dir.admin.assigned"));
            await list.reload();
          }
        }}
      >
        <p className="hk-muted hk-small">{t("dir.admin.assignHelp", { name: owner?.name ?? "" })}</p>
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        <Field label={t("dir.admin.ownerEmail")} type="email" dir="ltr" value={ownerEmail} onChange={(e) => setOwnerEmail(e.target.value)} error={fieldError(dialog.error, "email", t)} />
      </FormDialog>
    </>
  );
}
