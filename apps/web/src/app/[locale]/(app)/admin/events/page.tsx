"use client";

import Link from "next/link";
import { useState } from "react";

import { DatePicker } from "@/components/date-picker";
import { Check, FilterTabs, FormDialog, OnOffBadge, SelectField, useAction } from "@/components/kit";
import { MediaPicker } from "@/components/media-picker";
import { Alert, ConfirmDialog, Empty, Loading } from "@/components/states";
import { Badge, Button, Field, Icon, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { formatEventDate } from "@/i18n/format";
import { api, type EventCategory, type EventCollection } from "@/lib/api";
import { categoryIcon } from "@/lib/biz";
import { errorText, fieldError } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

/** Event categories and seasonal collections: created, translated, ordered and switched off by administrators.
 *  Nothing is predefined. */
export default function EventsAdmin() {
  const { t } = useI18n();
  const [tab, setTab] = useState<"categories" | "collections">("categories");
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("ev.admin.title")} />
      <div className="hk-row">
        <FilterTabs label={t("ev.admin.title")} value={tab} onChange={setTab} options={(["categories", "collections"] as const).map((k) => ({ key: k, label: t(`ev.admin.tab.${k}`) }))} />
        <Link className="hk-textlink" href="events/list">
          {t("ev.admin.allEvents")}
        </Link>
      </div>
      {tab === "categories" ? <Categories /> : <Collections />}
    </>
  );
}

type CatDraft = { id?: string; key: string; name_en: string; name_fa: string; description_en: string; description_fa: string; icon: string; enabled: boolean };

function Categories() {
  const { t, locale, number } = useI18n();
  const list = useData<{ items: EventCategory[]; icons: string[] }>("/admin/events/categories");
  const [edit, setEdit] = useState<CatDraft | null>(null);
  const [del, setDel] = useState<EventCategory | null>(null);
  const act = useAction();
  const dialog = useAction();
  const items = list.data?.items ?? [];
  const move = async (i: number, d: -1 | 1) => {
    const ids = items.map((c) => c.id);
    const j = i + d;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    await act.run(async () => list.setData(await api.put("/admin/events/categories/order", { ids })), t("dir.admin.reordered"));
  };
  const save = async () => {
    if (!edit) return;
    const { id, ...rest } = edit;
    if (await dialog.run(() => (id ? api.patch(`/admin/events/categories/${id}`, rest) : api.post("/admin/events/categories", rest)))) {
      setEdit(null);
      act.setNotice(t("dir.admin.saved"));
      await list.reload();
    }
  };
  return (
    <>
      <p className="hk-muted">{t("ev.admin.categoriesDesc")}</p>
      <div className="hk-row">
        <Button icon="plus" onClick={() => setEdit({ key: "", name_en: "", name_fa: "", description_en: "", description_fa: "", icon: "calendar", enabled: true })}>
          {t("dir.admin.newCategory")}
        </Button>
      </div>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !items.length ? <Empty title={t("dir.admin.noCategories")} tone="brand" /> : null}
      {items.length ? (
        <section className="hk-panel">
          <ul className="hk-orderlist hk-cat-admin">
            {items.map((c, i) => (
              <li key={c.id}>
                <span className="hk-row" style={{ gap: 8 }}>
                  <Icon name={categoryIcon(c.icon)} size={18} />
                  <b>{localName(c, locale)}</b>
                  <span className="hk-muted hk-small">
                    <bdi>{locale === "fa" ? c.name_en : c.name_fa}</bdi> · <span className="hk-ltr">{c.key}</span> · {t("ev.admin.inUse", { count: c.events ?? 0, n: number(c.events ?? 0) })}
                  </span>
                  <OnOffBadge on={c.enabled} />
                </span>
                <span className="hk-row" style={{ gap: 4 }}>
                  <Button size="sm" variant="ghost" icon="down" className="hk-flip-v" aria-label={t("dir.admin.up")} disabled={i === 0} onClick={() => void move(i, -1)} />
                  <Button size="sm" variant="ghost" icon="down" aria-label={t("dir.admin.down")} disabled={i === items.length - 1} onClick={() => void move(i, 1)} />
                  <Button size="sm" variant="secondary" icon="edit" onClick={() => setEdit({ ...c })}>
                    {t("common.edit")}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => void act.run(async () => (await api.patch(`/admin/events/categories/${c.id}`, { enabled: !c.enabled }), await list.reload()))}>
                    {c.enabled ? t("dir.admin.disable") : t("dir.admin.enable")}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setDel(c)}>
                    {t("common.delete")}
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <FormDialog open={!!edit} title={edit?.id ? t("dir.admin.editCategory") : t("dir.admin.newCategory")} submit={t("common.save")} busy={dialog.busy} onClose={() => (setEdit(null), dialog.setError(null))} onSubmit={() => void save()}>
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {edit ? (
          <>
            <div className="hk-grid-2">
              <Field label={t("field.name_fa")} lang="fa" dir="rtl" value={edit.name_fa} maxLength={120} onChange={(e) => setEdit({ ...edit, name_fa: e.target.value })} error={fieldError(dialog.error, "name_fa", t)} />
              <Field label={t("field.name_en")} lang="en" dir="ltr" value={edit.name_en} maxLength={120} onChange={(e) => setEdit({ ...edit, name_en: e.target.value })} error={fieldError(dialog.error, "name_en", t)} />
              <Field label={t("dir.admin.key")} help={t("dir.admin.keyHelp")} dir="ltr" value={edit.key} maxLength={64} onChange={(e) => setEdit({ ...edit, key: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "") })} error={fieldError(dialog.error, "key", t)} />
              <SelectField label={t("dir.admin.icon")} value={edit.icon} onChange={(v) => setEdit({ ...edit, icon: v })}>
                {(list.data?.icons ?? []).map((i) => (
                  <option key={i} value={i}>
                    {t(`dir.icon.${i}`)}
                  </option>
                ))}
              </SelectField>
            </div>
            <Field label={t("dir.admin.descFa")} lang="fa" dir="rtl" value={edit.description_fa} maxLength={500} onChange={(e) => setEdit({ ...edit, description_fa: e.target.value })} />
            <Field label={t("dir.admin.descEn")} lang="en" dir="ltr" value={edit.description_en} maxLength={500} onChange={(e) => setEdit({ ...edit, description_en: e.target.value })} />
            <Check label={t("common.enabled")} checked={edit.enabled} onChange={(v) => setEdit({ ...edit, enabled: v })} />
          </>
        ) : null}
      </FormDialog>
      <ConfirmDialog
        open={!!del}
        title={t("dir.admin.deleteTitle", { name: del ? localName(del, locale) : "" })}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setDel(null)}
        onConfirm={async () => {
          if (!del) return;
          await act.run(async () => (await api.del(`/admin/events/categories/${del.id}`), await list.reload()), t("dir.admin.deleted"));
          setDel(null);
        }}
      >
        <p>{t("ev.admin.deleteCategoryBody")}</p>
      </ConfirmDialog>
    </>
  );
}

type ColDraft = {
  id?: string;
  slug: string;
  name_en: string;
  name_fa: string;
  description_en: string;
  description_fa: string;
  cover_id: string | null;
  display_from: string;
  display_to: string;
  events_from: string;
  events_to: string;
  category_ids: string[];
  accept_tags: boolean;
  tags_need_approval: boolean;
  enabled: boolean;
};

const blankCol = (): ColDraft => ({
  slug: "",
  name_en: "",
  name_fa: "",
  description_en: "",
  description_fa: "",
  cover_id: null,
  display_from: "",
  display_to: "",
  events_from: "",
  events_to: "",
  category_ids: [],
  accept_tags: true,
  tags_need_approval: true,
  enabled: true,
});

function Collections() {
  const { t, locale, number } = useI18n();
  const list = useData<{ items: EventCollection[] }>("/admin/events/collections");
  const cats = useData<{ items: EventCategory[] }>("/admin/events/categories");
  const [edit, setEdit] = useState<ColDraft | null>(null);
  const [del, setDel] = useState<EventCollection | null>(null);
  const [picking, setPicking] = useState(false);
  const act = useAction();
  const dialog = useAction();
  const day = (d: string | null) => (d ? formatEventDate(`${d}T12:00:00Z`, "UTC", locale, { weekday: false }) : "…");
  const save = async () => {
    if (!edit) return;
    const { id, ...rest } = edit;
    const body = { ...rest, display_from: rest.display_from || null, display_to: rest.display_to || null, events_from: rest.events_from || null, events_to: rest.events_to || null };
    if (await dialog.run(() => (id ? api.put(`/admin/events/collections/${id}`, body) : api.post("/admin/events/collections", body)))) {
      setEdit(null);
      act.setNotice(t("dir.admin.saved"));
      await list.reload();
    }
  };
  const items = list.data?.items ?? [];
  return (
    <>
      <p className="hk-muted">{t("ev.admin.collectionsDesc")}</p>
      <div className="hk-row">
        <Button icon="plus" onClick={() => setEdit(blankCol())}>
          {t("ev.admin.newCollection")}
        </Button>
      </div>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !items.length ? <Empty title={t("ev.admin.noCollections")} tone="zafaran" /> : null}
      {items.map((c) => (
        <section key={c.id} className="hk-panel">
          <div className="hk-row" style={{ justifyContent: "space-between" }}>
            <h2>
              <Link className="hk-textlink" href={`events/collections/${c.id}`}>
                {localName(c, locale)}
              </Link>
            </h2>
            <span className="hk-badges">
              <OnOffBadge on={c.enabled} />
              <Badge tone={c.visible ? "firuzeh" : "neutral"} dot>
                {c.visible ? t("ev.admin.showing") : t("ev.admin.notShowing")}
              </Badge>
              {c.counts?.pending ? <Badge tone="zafaran">{t("ev.admin.pendingTags", { count: c.counts.pending, n: number(c.counts.pending) })}</Badge> : null}
            </span>
          </div>
          <dl className="hk-dl">
            <dt>{t("ev.admin.displayWindow")}</dt>
            <dd>
              {day(c.display_from)} – {day(c.display_to)}
            </dd>
            <dt>{t("ev.admin.eventWindow")}</dt>
            <dd>
              {day(c.events_from)} – {day(c.events_to)}
            </dd>
            <dt>{t("ev.admin.rule")}</dt>
            <dd>
              {c.category_ids.length
                ? c.category_ids.map((id) => localName((cats.data?.items ?? []).find((x) => x.id === id), locale)).join(t("common.listSep"))
                : t("ev.admin.noRule")}
            </dd>
            <dt>{t("ev.admin.events")}</dt>
            <dd>{number(c.events ?? 0)}</dd>
          </dl>
          <div className="hk-row">
            <Button size="sm" variant="secondary" icon="edit" onClick={() => setEdit({ ...blankCol(), ...c, cover_id: c.cover?.id ?? null, display_from: c.display_from ?? "", display_to: c.display_to ?? "", events_from: c.events_from ?? "", events_to: c.events_to ?? "" })}>
              {t("common.edit")}
            </Button>
            <Link className="hk-btn hk-btn-ghost hk-btn-sm" href={`events/collections/${c.id}`}>
              <span>{t("ev.admin.manageEvents")}</span>
            </Link>
            <Button size="sm" variant="ghost" onClick={() => setDel(c)}>
              {t("common.delete")}
            </Button>
          </div>
        </section>
      ))}
      <FormDialog open={!!edit} title={edit?.id ? t("ev.admin.editCollection") : t("ev.admin.newCollection")} submit={t("common.save")} busy={dialog.busy} onClose={() => (setEdit(null), dialog.setError(null))} onSubmit={() => void save()}>
        {dialog.error ? <Alert tone="danger">{errorText(dialog.error, t)}</Alert> : null}
        {edit ? (
          <>
            <div className="hk-grid-2">
              <Field label={t("field.name_fa")} lang="fa" dir="rtl" value={edit.name_fa} maxLength={120} onChange={(e) => setEdit({ ...edit, name_fa: e.target.value })} error={fieldError(dialog.error, "name_fa", t)} />
              <Field label={t("field.name_en")} lang="en" dir="ltr" value={edit.name_en} maxLength={120} onChange={(e) => setEdit({ ...edit, name_en: e.target.value })} error={fieldError(dialog.error, "name_en", t)} />
              <Field label={t("ev.admin.slug")} help={t("ev.admin.slugHelp")} dir="ltr" value={edit.slug} maxLength={80} onChange={(e) => setEdit({ ...edit, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "") })} error={fieldError(dialog.error, "slug", t)} />
            </div>
            <Field label={t("dir.admin.descFa")} lang="fa" dir="rtl" value={edit.description_fa} maxLength={1000} onChange={(e) => setEdit({ ...edit, description_fa: e.target.value })} />
            <Field label={t("dir.admin.descEn")} lang="en" dir="ltr" value={edit.description_en} maxLength={1000} onChange={(e) => setEdit({ ...edit, description_en: e.target.value })} />
            <fieldset className="hk-filter">
              <legend>{t("ev.admin.displayWindow")}</legend>
              <p className="hk-muted hk-small">{t("ev.admin.displayHelp")}</p>
              <div className="hk-dp-range">
                <DatePicker label={t("ev.admin.from")} value={edit.display_from} onChange={(v) => setEdit({ ...edit, display_from: v })} />
                <DatePicker label={t("ev.admin.to")} value={edit.display_to} min={edit.display_from || undefined} onChange={(v) => setEdit({ ...edit, display_to: v })} />
              </div>
            </fieldset>
            <fieldset className="hk-filter">
              <legend>{t("ev.admin.eventWindow")}</legend>
              <p className="hk-muted hk-small">{t("ev.admin.eventWindowHelp")}</p>
              <div className="hk-dp-range">
                <DatePicker label={t("ev.admin.from")} value={edit.events_from} onChange={(v) => setEdit({ ...edit, events_from: v })} />
                <DatePicker label={t("ev.admin.to")} value={edit.events_to} min={edit.events_from || undefined} onChange={(v) => setEdit({ ...edit, events_to: v })} />
              </div>
            </fieldset>
            <fieldset className="hk-filter">
              <legend>{t("ev.admin.rule")}</legend>
              <p className="hk-muted hk-small">{t("ev.admin.ruleHelp")}</p>
              <div className="hk-checks">
                {(cats.data?.items ?? []).map((c) => (
                  <Check key={c.id} label={localName(c, locale)} checked={edit.category_ids.includes(c.id)} onChange={(v) => setEdit({ ...edit, category_ids: v ? [...edit.category_ids, c.id] : edit.category_ids.filter((x) => x !== c.id) })} />
                ))}
              </div>
            </fieldset>
            <Check label={t("ev.admin.acceptTags")} checked={edit.accept_tags} onChange={(v) => setEdit({ ...edit, accept_tags: v })} />
            <Check label={t("ev.admin.tagsNeedApproval")} checked={edit.tags_need_approval} disabled={!edit.accept_tags} onChange={(v) => setEdit({ ...edit, tags_need_approval: v })} />
            <Check label={t("common.enabled")} checked={edit.enabled} onChange={(v) => setEdit({ ...edit, enabled: v })} />
            <div className="hk-row">
              <Button size="sm" variant="secondary" onClick={() => setPicking(true)}>
                {edit.cover_id ? t("ev.admin.changeCover") : t("ev.admin.chooseCover")}
              </Button>
              {edit.cover_id ? (
                <Button size="sm" variant="ghost" onClick={() => setEdit({ ...edit, cover_id: null })}>
                  {t("common.remove")}
                </Button>
              ) : null}
            </div>
          </>
        ) : null}
      </FormDialog>
      {picking && edit ? (
        <MediaPicker open kind="image" title={t("ev.admin.chooseCover")} onClose={() => setPicking(false)} onPick={(f) => (setEdit({ ...edit, cover_id: f[0]?.id ?? null }), setPicking(false))} />
      ) : null}
      <ConfirmDialog
        open={!!del}
        title={t("ev.admin.deleteCollection", { name: del ? localName(del, locale) : "" })}
        confirm={t("common.delete")}
        busy={act.busy}
        onCancel={() => setDel(null)}
        onConfirm={async () => {
          if (!del) return;
          await act.run(async () => (await api.del(`/admin/events/collections/${del.id}`), await list.reload()), t("dir.admin.deleted"));
          setDel(null);
        }}
      >
        <p>{t("ev.admin.deleteCollectionBody")}</p>
      </ConfirmDialog>
    </>
  );
}
