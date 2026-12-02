"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { TextArea, useAction } from "@/components/kit";
import { Alert } from "@/components/states";
import { Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type OwnedOrganizer } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";

/** Create an organizer profile (a draft). Organizers with a very similar name are shown first, to join their team. */
export default function NewOrganizer() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const [f, setF] = useState({ name: "", name_alt: "", description_fa: "", description_en: "" });
  const [similar, setSimilar] = useState<{ id: string; slug: string; name: string }[]>([]);
  const act = useAction();
  useEffect(() => {
    const name = f.name.trim();
    if (name.length < 3) return setSimilar([]);
    const h = setTimeout(() => {
      api.get<{ items: { id: string; slug: string; name: string }[] }>(`/me/organizers/similar?name=${encodeURIComponent(name)}`).then(
        (r) => setSimilar(r.items),
        () => setSimilar([]),
      );
    }, 400);
    return () => clearTimeout(h);
  }, [f.name]);
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));
  return (
    <>
      <SectionHead as="h1" eyebrow={t("org.mine")} title={t("org.create")} />
      <p className="hk-muted">{t("org.createHelp")}</p>
      <form
        className="hk-form"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void act.run(async () => {
            const o = await api.post<OwnedOrganizer>("/me/organizers", f);
            router.push(`/${locale}/account/organizers/${o.id}`);
          });
        }}
      >
        {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
        <section className="hk-panel">
          <div className="hk-grid-2">
            <Field label={t("org.name")} help={t("org.nameHelp")} value={f.name} maxLength={150} onChange={(e) => set("name", e.target.value)} error={fieldError(act.error, "name", t)} />
            <Field label={t("owner.nameAlt")} help={t("owner.nameAltHelp")} value={f.name_alt} maxLength={150} onChange={(e) => set("name_alt", e.target.value)} />
          </div>
          {similar.length ? (
            <Alert tone="info">
              {t("org.similar")}{" "}
              {similar.map((s, i) => (
                <span key={s.id}>
                  {i ? t("common.listSep") : ""}
                  <Link className="hk-textlink" href={`/${locale}/organizers/${s.slug}`}>
                    <bdi>{s.name}</bdi>
                  </Link>
                </span>
              ))}
            </Alert>
          ) : null}
          <TextArea label={t("owner.descFa")} value={f.description_fa} onChange={(v) => set("description_fa", v)} maxLength={5000} lang="fa" dir="rtl" />
          <TextArea label={t("owner.descEn")} value={f.description_en} onChange={(v) => set("description_en", v)} maxLength={5000} lang="en" dir="ltr" />
        </section>
        <div className="hk-row">
          <Button type="submit" busy={act.busy} disabled={!f.name.trim()} icon="plus">
            {t("org.createDraft")}
          </Button>
        </div>
      </form>
    </>
  );
}
