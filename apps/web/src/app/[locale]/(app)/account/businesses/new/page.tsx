"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { SelectField, TextArea, useAction } from "@/components/kit";
import { CategoryChecks, CityPicker, LanguageChecks } from "@/components/owner";
import { Alert } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type OwnedBusiness, type Similar } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";

/** "List your business": the essentials first, with a check for listings that may already exist (claim those
 *  instead). The business starts as a draft; the dashboard completes it and sends it for review. */
export default function NewBusiness() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const [name, setName] = useState("");
  const [nameAlt, setNameAlt] = useState("");
  const [city, setCity] = useState("");
  const [address, setAddress] = useState("");
  const [mode, setMode] = useState("physical");
  const [phone, setPhone] = useState("");
  const [website, setWebsite] = useState("");
  const [descFa, setDescFa] = useState("");
  const [descEn, setDescEn] = useState("");
  const [cats, setCats] = useState<string[]>([]);
  const [langs, setLangs] = useState<string[]>(["fa"]);
  const [similar, setSimilar] = useState<Similar[]>([]);
  const act = useAction();

  useEffect(() => {
    if (name.trim().length < 3 || !city) return setSimilar([]);
    const id = setTimeout(() => {
      const q = new URLSearchParams({ name: name.trim(), city });
      if (phone.trim()) q.set("phone", phone.trim());
      if (website.trim()) q.set("website", website.trim());
      api.get<{ items: Similar[] }>(`/businesses/similar?${q}`).then((r) => setSimilar(r.items), () => setSimilar([]));
    }, 400);
    return () => clearTimeout(id);
  }, [name, city, phone, website]);

  const submit = async () => {
    let made: OwnedBusiness | null = null;
    const ok = await act.run(async () => {
      made = await api.post<OwnedBusiness>("/me/businesses", {
        name,
        name_alt: nameAlt,
        mode,
        phone,
        website,
        description_fa: descFa,
        description_en: descEn,
        languages: langs,
        category_ids: cats,
        location: city ? { city_id: city, address } : null,
      });
    });
    if (ok && made) router.push(`/${locale}/account/businesses/${(made as OwnedBusiness).id}`);
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("owner.myBusinesses")} title={t("owner.listBusiness")} />
      <p className="hk-muted">{t("owner.newDesc")}</p>
      <form
        className="hk-form"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
        noValidate
      >
        {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
        <section className="hk-panel">
          <h2>{t("owner.step.basics")}</h2>
          <div className="hk-grid-2">
            <Field label={t("owner.name")} help={t("owner.nameHelp")} value={name} maxLength={150} required onChange={(e) => setName(e.target.value)} error={fieldError(act.error, "name", t)} />
            <Field label={t("owner.nameAlt")} help={t("owner.nameAltHelp")} value={nameAlt} maxLength={150} onChange={(e) => setNameAlt(e.target.value)} />
          </div>
          <CityPicker value={city} onChange={setCity} error={fieldError(act.error, "city_id", t)} />
          <div className="hk-grid-2">
            <Field label={t("owner.address")} dir="auto" value={address} maxLength={300} onChange={(e) => setAddress(e.target.value)} />
            <SelectField label={t("owner.mode")} value={mode} onChange={setMode}>
              {["physical", "online", "hybrid"].map((m) => (
                <option key={m} value={m}>
                  {t(`biz.mode.${m}`)}
                </option>
              ))}
            </SelectField>
            <Field label={t("biz.phone")} dir="ltr" inputMode="tel" value={phone} maxLength={32} onChange={(e) => setPhone(e.target.value)} error={fieldError(act.error, "phone", t)} />
            <Field label={t("biz.website")} dir="ltr" type="url" placeholder="https://" value={website} onChange={(e) => setWebsite(e.target.value)} error={fieldError(act.error, "website", t)} />
          </div>
        </section>
        {similar.length ? (
          <section className="hk-panel hk-similar" aria-live="polite">
            <h2>{t("owner.similarTitle")}</h2>
            <p className="hk-panel-desc">{t("owner.similarBody")}</p>
            <ul className="hk-team">
              {similar.map((s) => (
                <li key={s.id}>
                  <Link href={`/${locale}/businesses/${s.slug}`} target="_blank">
                    <bdi>{s.name}</bdi>
                  </Link>
                  <span className="hk-muted hk-small">{locale === "fa" ? s.city_fa : s.city_en}</span>
                  <Badge tone={s.claimed ? "neutral" : "zafaran"}>{s.claimed ? t("owner.similarClaimed") : t("owner.similarClaimable")}</Badge>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
        <section className="hk-panel">
          <h2>{t("owner.step.about")}</h2>
          <TextArea label={t("owner.descFa")} value={descFa} onChange={setDescFa} maxLength={5000} lang="fa" dir="rtl" />
          <TextArea label={t("owner.descEn")} value={descEn} onChange={setDescEn} maxLength={5000} lang="en" dir="ltr" />
          <CategoryChecks value={cats} onChange={setCats} />
          <LanguageChecks value={langs} onChange={setLangs} />
        </section>
        <p className="hk-muted hk-small">{t("owner.newNote")}</p>
        <div className="hk-row">
          <Button type="submit" variant="firuzeh" busy={act.busy} disabled={!name.trim()}>
            {t("owner.createDraft")}
          </Button>
        </div>
      </form>
    </>
  );
}
