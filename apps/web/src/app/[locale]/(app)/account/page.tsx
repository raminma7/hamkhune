"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Alert } from "@/components/states";
import { rememberLocale } from "@/components/switches";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { type Locale } from "@/i18n/config";
import { api, ApiError, type User } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { roleName, useSession } from "@/lib/session";

export default function ProfilePage() {
  const { t, locale, date } = useI18n();
  const { user, setUser } = useSession();
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const [error, setError] = useState<{ form: string; e: unknown } | null>(null);
  const [lang, setLang] = useState<Locale>(user.locale);

  const run = async (form: string, fn: () => Promise<void>) => {
    setBusy(form);
    setSaved(null);
    setError(null);
    try {
      await fn();
      setSaved(form);
    } catch (e) {
      setError({ form, e });
    } finally {
      setBusy(null);
    }
  };

  const saveProfile = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const name = String(new FormData(e.currentTarget).get("display_name") ?? "");
    void run("profile", async () => {
      const u = await api.patch<User>("/me", { display_name: name, locale: lang });
      setUser(u);
      rememberLocale(u.locale);
      if (u.locale !== locale) {
        router.push(`/${u.locale}/account`);
        router.refresh();
      }
    });
  };

  const changeEmail = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    void run("email", async () => {
      await api.post("/me/email", { new_email: data.get("new_email"), password: data.get("password") });
      form.reset();
    });
  };

  const err = (form: string, field?: string) => {
    if (error?.form !== form) return undefined;
    const e = error.e;
    if (field) return e instanceof ApiError && e.field === field ? (e.code === "invalid_input" ? t(`field.invalid.${field}`) : errorText(e, t)) : undefined;
    return e instanceof ApiError && e.field ? undefined : errorText(e, t);
  };

  return (
    <>
      <SectionHead as="h1" eyebrow={t("account.title")} title={t("account.profile.title")} />

      <section className="hk-panel" aria-labelledby="p-h">
        <h2 id="p-h">{t("account.profile.details")}</h2>
        {saved === "profile" ? <Alert tone="success">{t("common.saved")}</Alert> : null}
        {err("profile") ? <Alert tone="danger">{err("profile")}</Alert> : null}
        <form className="hk-form" onSubmit={saveProfile} noValidate>
          <Field label={t("field.displayName")} name="display_name" defaultValue={user.display_name} required maxLength={80} error={err("profile", "display_name")} />
          <div className="hk-field">
            <span className="hk-field-label" id="lang-label">
              {t("account.profile.language")}
            </span>
            <div className="hk-lang" role="radiogroup" aria-labelledby="lang-label" style={{ width: "fit-content" }}>
              {(["fa", "en"] as const).map((l) => (
                <button key={l} type="button" role="radio" lang={l} aria-checked={lang === l} className={lang === l ? "is-on" : ""} onClick={() => setLang(l)}>
                  {l === "fa" ? "فارسی" : "English"}
                </button>
              ))}
            </div>
            <span className="hk-help">{t("account.profile.languageHelp")}</span>
          </div>
          <div>
            <Button type="submit" busy={busy === "profile"}>
              {t("common.save")}
            </Button>
          </div>
        </form>
      </section>

      <section className="hk-panel" aria-labelledby="e-h">
        <h2 id="e-h">{t("account.email.title")}</h2>
        <p className="hk-panel-desc">
          {t("account.email.current")} <bdi className="hk-ltr">{user.email}</bdi>
        </p>
        {saved === "email" ? <Alert tone="success">{t("account.email.sent")}</Alert> : null}
        {err("email") ? <Alert tone="danger">{err("email")}</Alert> : null}
        <form className="hk-form" onSubmit={changeEmail} noValidate>
          <Field label={t("field.newEmail")} name="new_email" type="email" dir="ltr" autoComplete="email" required error={err("email", "new_email")} />
          <Field label={t("field.password")} name="password" type="password" dir="ltr" autoComplete="current-password" required error={err("email", "password")} />
          <div>
            <Button type="submit" variant="secondary" busy={busy === "email"}>
              {t("account.email.submit")}
            </Button>
          </div>
        </form>
      </section>

      <section className="hk-panel" aria-labelledby="r-h">
        <h2 id="r-h">{t("account.roles.title")}</h2>
        <div className="hk-badges">
          {user.roles.map((r) => (
            <Badge key={r.id} tone={r.key === "member" ? "neutral" : "lajvard"}>
              {roleName(r, locale, t)}
            </Badge>
          ))}
        </div>
        <p className="hk-help">{t("account.roles.since", { date: date(user.created_at) })}</p>
      </section>
    </>
  );
}
