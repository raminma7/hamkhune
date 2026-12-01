"use client";

import Link from "next/link";

import { useAction } from "@/components/kit";
import { Alert, Loading } from "@/components/states";
import { SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type PreferenceRow } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

const CHANNELS = ["in_app", "email"] as const;

export default function NotificationSettingsPage() {
  const { t, locale } = useI18n();
  const prefs = useData<PreferenceRow[]>("/me/notification-preferences");
  const act = useAction();

  const set = async (category: string, channel: (typeof CHANNELS)[number], enabled: boolean) => {
    const before = prefs.data;
    // Show the change at once; the server's answer replaces it (or the old state comes back on error).
    prefs.setData((before ?? []).map((p) => (p.category === category ? { ...p, channels: { ...p.channels, [channel]: enabled } } : p)));
    const ok = await act.run(async () => prefs.setData(await api.put<PreferenceRow[]>("/me/notification-preferences", { items: [{ category, channel, enabled }] })), t("notifications.prefsSaved"));
    if (!ok) prefs.setData(before);
  };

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
                        checked={p.channels[c]}
                        disabled={p.mandatory}
                        aria-label={`${t(`notification.category.${p.category}`)}: ${t(`notifications.channel.${c}`)}`}
                        onChange={(e) => void set(p.category, c, e.target.checked)}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </>
  );
}
