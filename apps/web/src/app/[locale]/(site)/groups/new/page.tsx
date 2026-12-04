"use client";

import Link from "next/link";
import { useState } from "react";

import { useAction, TextArea } from "@/components/kit";
import { LoadProblem, PlacePicker, type Group, type Privacy } from "@/components/groups";
import { Alert } from "@/components/states";
import { Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";

const PRIVACY: Privacy[] = ["public", "closed", "private"];

/** A member proposes a country or city group; a moderator approves it before anyone else can see it. */
export default function NewGroupPage() {
  const { t, locale } = useI18n();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [rules, setRules] = useState("");
  const [country, setCountry] = useState("");
  const [city, setCity] = useState("");
  const [privacy, setPrivacy] = useState<Privacy>("public");
  const [posting, setPosting] = useState<"members" | "admins">("members");
  const [done, setDone] = useState<Group | null>(null);
  const act = useAction();
  const submit = () =>
    act.run(async () => {
      const g = await api.post<Group>("/groups", { name, description, rules, country_id: country || null, city_id: city || null, privacy, posting });
      setDone(g);
    });
  if (done)
    return (
      <div className="hk-wrap hk-home-section hk-stack">
        <SectionHead as="h1" eyebrow={t("groups.eyebrow")} title={t("groups.proposeTitle")} />
        <Alert tone="success">{done.status === "published" ? t("groups.proposedLive") : t("groups.proposedPending")}</Alert>
        <div className="hk-row">
          <Link className="hk-btn hk-btn-primary" href={`/${locale}/groups/${done.slug}`}>
            {t("groups.open")}
          </Link>
          <Link className="hk-btn hk-btn-secondary" href={`/${locale}/account/groups`}>
            {t("groups.mine")}
          </Link>
        </div>
      </div>
    );
  const unauth = act.error instanceof ApiError && (act.error.status === 401 || act.error.code === "feature_disabled");
  return (
    <div className="hk-wrap hk-home-section hk-stack">
      <SectionHead as="h1" eyebrow={t("groups.eyebrow")} title={t("groups.proposeTitle")} />
      <p className="hk-muted">{t("groups.proposeDesc")}</p>
      <form
        className="hk-panel"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        {unauth ? <LoadProblem error={act.error} /> : act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
        <Field label={t("groups.name")} value={name} maxLength={120} required onChange={(e) => setName(e.target.value)} error={fieldError(act.error, "name", t)} help={t("groups.nameHelp")} />
        <TextArea label={t("groups.description")} value={description} maxLength={2000} onChange={setDescription} error={fieldError(act.error, "description", t)} />
        <TextArea label={t("groups.rules")} value={rules} maxLength={3000} onChange={setRules} error={fieldError(act.error, "rules", t)} />
        <PlacePicker countryId={country} cityId={city} anyLabel={t("groups.chooseCountry")} onChange={(c, ci) => (setCountry(c), setCity(ci))} />
        {fieldError(act.error, "country_id", t) ? <span className="hk-help is-error">{fieldError(act.error, "country_id", t)}</span> : null}
        <fieldset className="hk-fieldset">
          <legend className="hk-field-label">{t("groups.privacy")}</legend>
          <div className="hk-checks" role="radiogroup">
            {PRIVACY.map((p) => (
              <label key={p} className="hk-check">
                <input type="radio" name="privacy" checked={privacy === p} onChange={() => setPrivacy(p)} />
                <span>
                  {t(`group.privacy.${p}`)}
                  <small>{t(`group.privacyHelp.${p}`)}</small>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset className="hk-fieldset">
          <legend className="hk-field-label">{t("groups.posting")}</legend>
          <div className="hk-checks" role="radiogroup">
            {(["members", "admins"] as const).map((p) => (
              <label key={p} className="hk-check">
                <input type="radio" name="posting" checked={posting === p} onChange={() => setPosting(p)} />
                <span>{t(`group.posting.${p}`)}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <p className="hk-muted hk-small">{t("groups.reviewNote")}</p>
        <div className="hk-row">
          <Button type="submit" busy={act.busy} disabled={!name.trim() || !country}>
            {t("groups.send")}
          </Button>
        </div>
      </form>
    </div>
  );
}
