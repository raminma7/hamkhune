"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { pushOnThisDevice, pushSupported, subscribePush, unsubscribePush } from "@/components/engagement";
import { Check, SelectField, useAction } from "@/components/kit";
import { Alert, Loading } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type PreferenceRow } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";

const CHANNELS = ["in_app", "email", "push"] as const;
const FREQUENCIES = ["instant", "daily", "weekly"] as const;
type ConsentState = "none" | "pending" | "on";

type MemberSettings = {
  country_ids: string[];
  city_ids: string[];
  business_category_ids: string[];
  event_category_ids: string[];
  frequency: (typeof FREQUENCIES)[number];
  reminder_day: boolean;
  reminder_week: boolean;
  newsletter: ConsentState;
  marketing: ConsentState;
  history: boolean;
  analytics: boolean;
  privacy_signal: boolean;
  push: { available: boolean; public_key: string | null };
  marketing_available: boolean;
  newsletter_available: boolean;
  history_days: number;
  texts: Record<"newsletter" | "marketing" | "history", string>;
  text_versions: Record<string, string>;
};
type Named = { id: string; name_en: string; name_fa: string };
type ConsentRecordRow = { purpose: string; action: string; text: string; version: string; locale: string; created_at: string };

export default function NotificationSettingsPage() {
  const { t, locale, dateTime } = useI18n();
  const session = useSession();
  const prefs = useData<PreferenceRow[]>("/me/notification-preferences");
  const st = useData<MemberSettings>("/me/settings");
  const records = useData<{ items: ConsentRecordRow[] }>("/me/consent/records");
  const countries = useData<(Named & { code: string })[]>("/geo/countries");
  const bizCats = useData<{ items: (Named & { children: Named[] })[] }>("/directory/categories");
  const evCats = useData<{ items: Named[] }>("/events/categories");
  const [cities, setCities] = useState<Record<string, Named[]>>({});
  const [device, setDevice] = useState<boolean | null>(null);
  const act = useAction();
  const name = (x: Named) => (locale === "fa" ? x.name_fa || x.name_en : x.name_en || x.name_fa);

  useEffect(() => {
    void pushOnThisDevice().then(setDevice);
  }, []);
  useEffect(() => {
    for (const c of countries.data ?? [])
      api.get<Named[]>(`/geo/countries/${c.code}/cities`).then(
        (rows) => setCities((cur) => ({ ...cur, [c.id]: rows })),
        () => undefined,
      );
  }, [countries.data]);

  const setPref = async (category: string, channel: (typeof CHANNELS)[number], enabled: boolean) => {
    const before = prefs.data;
    prefs.setData((before ?? []).map((p) => (p.category === category ? { ...p, channels: { ...p.channels, [channel]: enabled } } : p)));
    const ok = await act.run(async () => prefs.setData(await api.put<PreferenceRow[]>("/me/notification-preferences", { items: [{ category, channel, enabled }] })), t("notifications.prefsSaved"));
    if (!ok) prefs.setData(before);
  };
  const save = (body: Partial<MemberSettings>, done = t("notifications.prefsSaved")) => act.run(async () => st.setData(await api.put<MemberSettings>("/me/settings", body)), done);
  const toggleIn = (list: string[], id: string, on: boolean) => (on ? [...new Set([...list, id])] : list.filter((x) => x !== id));
  const giveConsent = (purpose: "newsletter" | "marketing") =>
    act.run(async () => {
      st.setData(await api.post<MemberSettings>("/me/consent", { purposes: [purpose], versions: { [purpose]: st.data?.text_versions[purpose] } }));
      await records.reload();
    }, t("consent.checkEmail"));
  const withdraw = (purpose: "newsletter" | "marketing") =>
    act.run(async () => {
      st.setData(await api.del<MemberSettings>(`/me/consent/${purpose}`));
      await records.reload();
    }, t("consent.withdrawn"));

  const s = st.data;
  return (
    <>
      <SectionHead
        as="h1"
        eyebrow={
          <Link className="hk-textlink" href={`/${locale}/account/notifications`}>
            {t("notifications.title")}
          </Link>
        }
        title={t("notifications.settings")}
      />
      <p className="hk-muted">{t("notifications.prefsDesc")}</p>
      <div aria-live="polite">
        {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
        {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      </div>
      {prefs.error ? <Alert tone="danger">{errorText(prefs.error, t)}</Alert> : null}
      {!prefs.data && !prefs.error ? <Loading rows={4} /> : null}
      {prefs.data ? (
        <div className="hk-table-wrap">
          <table className="hk-table hk-prefs">
            <thead>
              <tr>
                <th scope="col">{t("notifications.category")}</th>
                {CHANNELS.map((c) => (
                  <th key={c} scope="col">
                    {t(`notifications.channel.${c}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {prefs.data.map((p) => (
                <tr key={p.category}>
                  <td>
                    <strong>{t(`notification.category.${p.category}`)}</strong>
                    <span className="hk-cell-sub">{p.mandatory ? t("notifications.mandatory") : t(`notification.category.${p.category}.desc`)}</span>
                  </td>
                  {CHANNELS.map((c) => (
                    <td key={c}>
                      <input
                        type="checkbox"
                        style={{ width: 18, height: 18, accentColor: "var(--brand)" }}
                        checked={!!p.channels[c]}
                        disabled={(p.locked ?? []).includes(c) || (c === "push" && !s?.push.available)}
                        aria-label={`${t(`notification.category.${p.category}`)}: ${t(`notifications.channel.${c}`)}`}
                        onChange={(e) => void setPref(p.category, c, e.target.checked)}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {s ? (
        <>
          <div className="hk-panel">
            <h2 className="hk-card-title">{t("push.title")}</h2>
            {!s.push.available ? (
              <p className="hk-muted">
                <Badge tone="neutral">{t("common.notAvailable")}</Badge> {t("push.unavailable")}
              </p>
            ) : !pushSupported() ? (
              <p className="hk-muted">{t("push.unsupported")}</p>
            ) : (
              <>
                <p className="hk-muted">{device ? t("push.onHere") : t("push.offHere")}</p>
                <div className="hk-row">
                  {device ? (
                    <>
                      <Button size="sm" variant="secondary" busy={act.busy} onClick={() => void act.run(() => api.post("/me/push/test", {}), t("push.testSent"))}>
                        {t("push.test")}
                      </Button>
                      <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void act.run(async () => (await unsubscribePush(), setDevice(false)), t("push.turnedOff"))}>
                        {t("push.turnOff")}
                      </Button>
                    </>
                  ) : (
                    <Button size="sm" variant="primary" icon="bell" busy={act.busy} onClick={() => void act.run(async () => (await subscribePush(s.push.public_key ?? ""), setDevice(true)), t("push.turnedOn"))}>
                      {t("push.turnOn")}
                    </Button>
                  )}
                </div>
              </>
            )}
          </div>

          <div className="hk-panel">
            <h2 className="hk-card-title">{t("notifications.frequencyTitle")}</h2>
            <div className="hk-checks" role="radiogroup" aria-label={t("notifications.frequencyTitle")}>
              {FREQUENCIES.map((f) => (
                <label key={f} className="hk-check">
                  <input type="radio" name="frequency" checked={s.frequency === f} onChange={() => void save({ frequency: f })} />
                  <span>
                    {t(`notifications.frequency.${f}`)}
                    <small>{t(`notifications.frequencyHelp.${f}`)}</small>
                  </span>
                </label>
              ))}
            </div>
          </div>

          <div className="hk-panel">
            <h2 className="hk-card-title">{t("reminders.title")}</h2>
            <Check label={t("reminders.day")} hint={t("reminders.dayHint")} checked={s.reminder_day} onChange={(v) => void save({ reminder_day: v })} />
            <Check label={t("reminders.week")} hint={t("reminders.weekHint")} checked={s.reminder_week} onChange={(v) => void save({ reminder_week: v })} />
          </div>

          <div className="hk-panel">
            <h2 className="hk-card-title">{t("prefs.language")}</h2>
            <SelectField
              label={t("prefs.languageHelp")}
              value={session.user.locale ?? locale}
              onChange={(v) =>
                void act.run(async () => {
                  await api.patch("/me", { locale: v });
                  // Emails and notifications follow this language; the page switches to it too.
                  if (v !== locale) window.location.assign(window.location.pathname.replace(`/${locale}/`, `/${v}/`));
                  else await session.refresh();
                })
              }
            >
              <option value="fa">فارسی</option>
              <option value="en">English</option>
            </SelectField>
          </div>

          <div className="hk-panel">
            <h2 className="hk-card-title">{t("prefs.places")}</h2>
            <p className="hk-muted">{t("prefs.placesHelp")}</p>
            {(countries.data ?? []).map((c) => (
              <fieldset key={c.id} className="hk-fieldset">
                <legend>
                  <Check label={name(c)} checked={s.country_ids.includes(c.id)} onChange={(v) => void save({ country_ids: toggleIn(s.country_ids, c.id, v) })} />
                </legend>
                <div className="hk-checks">
                  {(cities[c.id] ?? []).map((x) => (
                    <Check key={x.id} label={name(x)} checked={s.city_ids.includes(x.id)} onChange={(v) => void save({ city_ids: toggleIn(s.city_ids, x.id, v) })} />
                  ))}
                </div>
              </fieldset>
            ))}
          </div>

          <div className="hk-panel">
            <h2 className="hk-card-title">{t("prefs.categories")}</h2>
            <p className="hk-muted">{t("prefs.categoriesHelp")}</p>
            {bizCats.data?.items.length ? (
              <fieldset className="hk-fieldset">
                <legend>{t("prefs.businessCategories")}</legend>
                <div className="hk-checks">
                  {bizCats.data.items.map((c) => (
                    <Check key={c.id} label={name(c)} checked={s.business_category_ids.includes(c.id)} onChange={(v) => void save({ business_category_ids: toggleIn(s.business_category_ids, c.id, v) })} />
                  ))}
                </div>
              </fieldset>
            ) : null}
            {evCats.data?.items.length ? (
              <fieldset className="hk-fieldset">
                <legend>{t("prefs.eventCategories")}</legend>
                <div className="hk-checks">
                  {evCats.data.items.map((c) => (
                    <Check key={c.id} label={name(c)} checked={s.event_category_ids.includes(c.id)} onChange={(v) => void save({ event_category_ids: toggleIn(s.event_category_ids, c.id, v) })} />
                  ))}
                </div>
              </fieldset>
            ) : null}
          </div>

          <div className="hk-panel" id="consent">
            <h2 className="hk-card-title">{t("consent.title")}</h2>
            <p className="hk-muted">{t("consent.desc")}</p>
            {(["newsletter", "marketing"] as const).map((purpose) => {
              const state = s[purpose];
              const available = purpose === "newsletter" ? s.newsletter_available : s.marketing_available;
              return (
                <div key={purpose} className="hk-card hk-card-body hk-stack">
                  <div className="hk-row">
                    <strong>{t(`consent.purpose.${purpose}`)}</strong>
                    <Badge tone={state === "on" ? "firuzeh" : state === "pending" ? "zafaran" : "neutral"} dot>
                      {t(`consent.state.${state}`)}
                    </Badge>
                  </div>
                  <p className="hk-small">
                    <bdi>{s.texts[purpose]}</bdi>
                  </p>
                  {!available && state === "none" ? (
                    <p className="hk-muted hk-small">
                      <Badge tone="neutral">{t("common.notAvailable")}</Badge> {t(`consent.unavailable.${purpose}`)}
                    </p>
                  ) : state === "none" ? (
                    <Button size="sm" variant="secondary" busy={act.busy} onClick={() => void giveConsent(purpose)}>
                      {t("consent.agree")}
                    </Button>
                  ) : (
                    <div className="hk-row">
                      {state === "pending" ? <span className="hk-muted hk-small">{t("consent.pendingHint")}</span> : null}
                      <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void withdraw(purpose)}>
                        {state === "pending" ? t("consent.cancel") : t("consent.withdraw")}
                      </Button>
                    </div>
                  )}
                </div>
              );
            })}
            {records.data?.items.length ? (
              <details>
                <summary>{t("consent.records")}</summary>
                <ul className="hk-plainlist">
                  {records.data.items.map((r, i) => (
                    <li key={i}>
                      <strong>{t(`consent.purpose.${r.purpose}`)}</strong> · {t(`consent.action.${r.action}`)} · <span className="hk-cell-sub">{dateTime(r.created_at)}</span>
                      <p className="hk-small hk-muted" lang={r.locale}>
                        <bdi>{r.text}</bdi>
                      </p>
                    </li>
                  ))}
                </ul>
              </details>
            ) : null}
          </div>

          <div className="hk-panel" id="statistics">
            <h2 className="hk-card-title">{t("privacyStats.title")}</h2>
            <p className="hk-small">{t("privacyStats.desc")}</p>
            <Check label={t("privacyStats.toggle")} checked={s.analytics && !s.privacy_signal} disabled={s.privacy_signal} onChange={(v) => void save({ analytics: v })} />
            {s.privacy_signal ? <Alert tone="info">{t("privacyStats.signal")}</Alert> : null}
          </div>

          <div className="hk-panel" id="history">
            <h2 className="hk-card-title">{t("history.title")}</h2>
            <p className="hk-small">
              <bdi>{s.texts.history}</bdi>
            </p>
            <div className="hk-row">
              <Check label={t("history.toggle")} checked={s.history} onChange={(v) => void act.run(async () => (await api.put("/me/history", { enabled: v }), await st.reload()), t("notifications.prefsSaved"))} />
              <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void act.run(() => api.del("/me/history"), t("history.cleared"))}>
                {t("history.clear")}
              </Button>
            </div>
          </div>
        </>
      ) : st.error ? (
        <Alert tone="danger">{errorText(st.error, t)}</Alert>
      ) : (
        <Loading rows={3} />
      )}
    </>
  );
}
