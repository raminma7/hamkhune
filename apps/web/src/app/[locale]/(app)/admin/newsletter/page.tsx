"use client";

import Link from "next/link";
import { useState } from "react";

import { PlacePicker } from "@/components/groups";
import { FormDialog, OnOffBadge, TextArea, useAction } from "@/components/kit";
import { Alert, ConfirmDialog, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Named, type Page } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

type Status = { enabled: boolean; marketing_ready: boolean; email_enabled: boolean; weekday: number; hour: number; sponsorship_enabled: boolean; subscribers: number };
type Note = { id: string; week: string; country_id: string | null; city_id: string | null; title_en: string; title_fa: string; body_en: string; body_fa: string; updated_at: string };
type Edition = { id: string; week: string; status: "sending" | "sent" | "skipped"; recipients: number; sent_at: string | null; country: Named & { code: string }; city: (Named & { slug: string }) | null; counts: Record<string, number>; note: boolean };
type Row = [string, string, string];
type Preview = { has_content: boolean; subscribers: number; sections: Record<string, Row[]>; note: { title: string; body: string } | null };
type NoteDraft = Omit<Note, "id" | "updated_at" | "country_id" | "city_id"> & { id?: string; country: string; city: string };

const SECTIONS = ["events", "businesses", "offers", "collections", "sponsored"] as const;
const EDITION_TONE = { sending: "zafaran", sent: "firuzeh", skipped: "neutral" } as const;

function weekdayName(n: number, locale: string): string {
  // 1 January 2024 was a Monday, so day n of that week is weekday n (1 Monday … 7 Sunday).
  return new Intl.DateTimeFormat(locale === "fa" ? "fa-IR" : "en", { weekday: "long" }).format(new Date(2024, 0, n));
}

/** The weekly newsletter: whether it can go out (and why not), editors' notes, sent and skipped editions, a preview. */
export default function AdminNewsletterPage() {
  const { t, locale, date, dateTime, number } = useI18n();
  const status = useData<Status>("/admin/newsletter/status");
  const [notesPage, setNotesPage] = useState(1);
  const notes = useData<Page<Note>>(`/admin/newsletter/notes?page=${notesPage}`);
  const [edPage, setEdPage] = useState(1);
  const editions = useData<Page<Edition>>(`/admin/newsletter/editions?page=${edPage}`);
  const [draft, setDraft] = useState<NoteDraft | null>(null);
  const [deleting, setDeleting] = useState<Note | null>(null);
  const [place, setPlace] = useState({ country: "", city: "", lang: locale as "fa" | "en" });
  const [preview, setPreview] = useState<Preview | null>(null);
  const act = useAction();
  const s = status.data;
  const ready = !!s && s.enabled && s.marketing_ready && s.email_enabled;
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("newsletter.title")} />
      <p className="hk-muted">{t("newsletter.desc")}</p>
      <div aria-live="polite">
        {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
        {act.error && !draft ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      </div>

      <section className="hk-panel" aria-labelledby="nl-status">
        <h2 id="nl-status">{t("newsletter.statusTitle")}</h2>
        {status.error ? <Alert tone="danger">{errorText(status.error, t)}</Alert> : null}
        {!s && !status.error ? <Loading rows={2} /> : null}
        {s ? (
          <>
            <Alert tone={ready ? "success" : "warn"}>{ready ? t("newsletter.ready", { day: weekdayName(s.weekday, locale), hour: number(s.hour) }) : t("newsletter.notReady")}</Alert>
            <dl className="hk-dl">
              <dt>{t("newsletter.switch")}</dt>
              <dd>
                <OnOffBadge on={s.enabled} />
              </dd>
              <dt>{t("newsletter.sender")}</dt>
              <dd>
                <OnOffBadge on={s.marketing_ready} onLabel={t("newsletter.senderSet")} offLabel={t("newsletter.senderMissing")} />
              </dd>
              <dt>{t("newsletter.email")}</dt>
              <dd>
                <OnOffBadge on={s.email_enabled} />
              </dd>
              <dt>{t("newsletter.sponsorship")}</dt>
              <dd>
                <OnOffBadge on={s.sponsorship_enabled} />
              </dd>
              <dt>{t("newsletter.subscribers")}</dt>
              <dd>{number(s.subscribers)}</dd>
            </dl>
            <p className="hk-help">
              {t("newsletter.settingsHint")}{" "}
              <Link className="hk-textlink" href={`/${locale}/admin/settings`}>
                {t("admin.nav.settings")}
              </Link>
              {" · "}
              <Link className="hk-textlink" href={`/${locale}/admin/billing/promotions`}>
                {t("admin.nav.promotions")}
              </Link>
            </p>
          </>
        ) : null}
      </section>

      <section className="hk-panel" aria-labelledby="nl-notes">
        <h2 id="nl-notes">{t("newsletter.notesTitle")}</h2>
        <p className="hk-panel-desc">{t("newsletter.notesDesc")}</p>
        <div>
          <Button icon="plus" onClick={() => (act.setError(null), setDraft({ week: new Date().toISOString().slice(0, 10), country: "", city: "", title_en: "", title_fa: "", body_en: "", body_fa: "" }))}>
            {t("newsletter.addNote")}
          </Button>
        </div>
        {notes.data && !notes.data.items.length ? <p className="hk-muted">{t("newsletter.noNotes")}</p> : null}
        {notes.data?.items.length ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("newsletter.week")}</th>
                  <th scope="col">{t("newsletter.noteTitle")}</th>
                  <th scope="col">{t("common.actions")}</th>
                </tr>
              </thead>
              <tbody>
                {notes.data.items.map((n) => (
                  <tr key={n.id}>
                    <td style={{ whiteSpace: "nowrap" }}>{date(n.week)}</td>
                    <td>
                      <bdi>{locale === "fa" ? n.title_fa : n.title_en}</bdi>
                      <span className="hk-cell-sub">{n.city_id ? t("announce.oneCity") : n.country_id ? t("announce.oneCountry") : t("announce.everywhere")}</span>
                    </td>
                    <td>
                      <div className="hk-row">
                        <Button size="sm" variant="secondary" onClick={() => (act.setError(null), setDraft({ ...n, country: n.country_id ?? "", city: n.city_id ?? "" }))}>
                          {t("common.edit")}
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setDeleting(n)}>
                          {t("common.delete")}
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {notes.data ? <Pager page={notesPage} size={notes.data.size} total={notes.data.total} onPage={setNotesPage} /> : null}
      </section>

      <section className="hk-panel" aria-labelledby="nl-preview">
        <h2 id="nl-preview">{t("newsletter.previewTitle")}</h2>
        <p className="hk-panel-desc">{t("newsletter.previewDesc")}</p>
        <PlacePicker countryId={place.country} cityId={place.city} anyLabel={t("groups.chooseCountry")} onChange={(c, ci) => setPlace({ ...place, country: c, city: ci })} />
        <div className="hk-row">
          {(["fa", "en"] as const).map((l) => (
            <label key={l} className="hk-check">
              <input type="radio" name="nl-lang" checked={place.lang === l} onChange={() => setPlace({ ...place, lang: l })} />
              <span>{t(`announce.locale.${l}`)}</span>
            </label>
          ))}
          <Button
            variant="secondary"
            disabled={!place.country}
            busy={act.busy}
            onClick={() =>
              void act.run(async () => {
                const q = new URLSearchParams({ lang: place.lang });
                if (place.city) q.set("city_id", place.city);
                else q.set("country_id", place.country);
                setPreview(await api.get<Preview>(`/admin/newsletter/preview?${q}`));
              })
            }
          >
            {t("newsletter.showPreview")}
          </Button>
        </div>
        {preview ? (
          <div className="hk-preview" lang={place.lang} dir={place.lang === "fa" ? "rtl" : "ltr"}>
            <p>
              <Badge tone={preview.has_content ? "firuzeh" : "neutral"} dot>
                {preview.has_content ? t("newsletter.wouldSend", { n: number(preview.subscribers) }) : t("newsletter.wouldSkip")}
              </Badge>
            </p>
            {preview.note ? (
              <>
                <strong>{preview.note.title}</strong>
                <p>{preview.note.body}</p>
              </>
            ) : null}
            {SECTIONS.filter((k) => preview.sections[k]?.length).map((k) => (
              <div key={k}>
                <strong>{t(`newsletter.section.${k}`)}</strong>
                <ul className="hk-plainlist">
                  {preview.sections[k].map(([title, detail, url]) => (
                    <li key={url + title}>
                      <a className="hk-textlink" href={url}>
                        <bdi>{title}</bdi>
                      </a>
                      {detail ? <span className="hk-cell-sub">{detail}</span> : null}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        ) : null}
      </section>

      <section className="hk-panel" aria-labelledby="nl-editions">
        <h2 id="nl-editions">{t("newsletter.editionsTitle")}</h2>
        {editions.error ? <Alert tone="danger">{errorText(editions.error, t)}</Alert> : null}
        {editions.data && !editions.data.items.length ? <Empty title={t("newsletter.noEditions")} tone="lajvard" /> : null}
        {editions.data?.items.length ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("newsletter.week")}</th>
                  <th scope="col">{t("newsletter.place")}</th>
                  <th scope="col">{t("common.status")}</th>
                  <th scope="col">{t("newsletter.contents")}</th>
                </tr>
              </thead>
              <tbody>
                {editions.data.items.map((e) => (
                  <tr key={e.id}>
                    <td style={{ whiteSpace: "nowrap" }}>{date(e.week)}</td>
                    <td>{e.city ? `${localName(e.city, locale)}, ${localName(e.country, locale)}` : localName(e.country, locale)}</td>
                    <td>
                      <Badge tone={EDITION_TONE[e.status]} dot>
                        {t(`newsletter.status.${e.status}`)}
                      </Badge>
                      {e.status === "sent" ? <span className="hk-cell-sub">{t("newsletter.sentTo", { n: number(e.recipients) })}</span> : null}
                      {e.sent_at ? <span className="hk-cell-sub">{dateTime(e.sent_at)}</span> : null}
                    </td>
                    <td>
                      {SECTIONS.filter((k) => e.counts[k])
                        .map((k) => `${t(`newsletter.section.${k}`)} ${number(e.counts[k])}`)
                        .join(t("common.listSep")) || t("common.none")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {editions.data ? <Pager page={edPage} size={editions.data.size} total={editions.data.total} onPage={setEdPage} /> : null}
      </section>

      <FormDialog
        open={!!draft}
        title={draft?.id ? t("newsletter.editNote") : t("newsletter.addNote")}
        submit={t("common.save")}
        busy={act.busy}
        onClose={() => setDraft(null)}
        onSubmit={async () => {
          if (!draft) return;
          const { id, country, city, ...rest } = draft;
          const body = { ...rest, country_id: country || null, city_id: city || null };
          const ok = await act.run(() => (id ? api.put(`/admin/newsletter/notes/${id}`, body) : api.post("/admin/newsletter/notes", body)), t("common.saved"));
          if (ok) {
            setDraft(null);
            await notes.reload();
          }
        }}
      >
        {draft ? (
          <>
            {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
            <Field label={t("newsletter.week")} type="date" value={draft.week} onChange={(e) => setDraft({ ...draft, week: e.target.value })} help={t("newsletter.weekHelp")} error={fieldError(act.error, "week", t)} />
            <PlacePicker countryId={draft.country} cityId={draft.city} anyLabel={t("announce.everywhere")} onChange={(c, ci) => setDraft({ ...draft, country: c, city: ci })} />
            <div className="hk-grid-2">
              <div className="hk-form">
                <Field label={t("announce.titleFa")} lang="fa" dir="rtl" value={draft.title_fa} maxLength={150} onChange={(e) => setDraft({ ...draft, title_fa: e.target.value })} error={fieldError(act.error, "title_fa", t)} />
                <TextArea label={t("announce.bodyFa")} lang="fa" dir="rtl" value={draft.body_fa} maxLength={3000} onChange={(v) => setDraft({ ...draft, body_fa: v })} error={fieldError(act.error, "body_fa", t)} />
              </div>
              <div className="hk-form">
                <Field label={t("announce.titleEn")} lang="en" dir="ltr" value={draft.title_en} maxLength={150} onChange={(e) => setDraft({ ...draft, title_en: e.target.value })} error={fieldError(act.error, "title_en", t)} />
                <TextArea label={t("announce.bodyEn")} lang="en" dir="ltr" value={draft.body_en} maxLength={3000} onChange={(v) => setDraft({ ...draft, body_en: v })} error={fieldError(act.error, "body_en", t)} />
              </div>
            </div>
          </>
        ) : null}
      </FormDialog>
      <ConfirmDialog
        open={!!deleting}
        title={t("newsletter.deleteNote")}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setDeleting(null)}
        onConfirm={async () => {
          if (deleting && (await act.run(() => api.del(`/admin/newsletter/notes/${deleting.id}`), t("common.saved")))) await notes.reload();
          setDeleting(null);
        }}
      />
    </>
  );
}
