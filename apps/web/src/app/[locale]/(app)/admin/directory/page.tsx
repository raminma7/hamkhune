"use client";

import { useState } from "react";

import { categoryIcon } from "@/components/business";
import { Check, FormDialog, OnOffBadge, SelectField, useAction } from "@/components/kit";
import { Alert, ConfirmDialog, Empty, Loading } from "@/components/states";
import { Button, Field, Icon, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type Category, type CategoryNode } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

type Draft = { id?: string; parent_id: string | null; key: string; name_en: string; name_fa: string; description_en: string; description_fa: string; icon: string; enabled: boolean };

/** Directory categories and subcategories (two levels): created, translated, ordered and switched off by
 *  administrators. Nothing is predefined. */
export default function Categories() {
  const { t, locale, number } = useI18n();
  const list = useData<{ items: CategoryNode[]; icons: string[] }>("/admin/directory/categories");
  const [edit, setEdit] = useState<Draft | null>(null);
  const [del, setDel] = useState<Category | null>(null);
  const act = useAction();
  const dialog = useAction();
  const blank = (parent: string | null): Draft => ({ parent_id: parent, key: "", name_en: "", name_fa: "", description_en: "", description_fa: "", icon: "store", enabled: true });

  const move = async (level: Category[], i: number, d: -1 | 1, parent: string | null) => {
    const ids = level.map((c) => c.id);
    const j = i + d;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    await act.run(async () => list.setData(await api.put("/admin/directory/categories/order", { parent_id: parent, ids })), t("dir.admin.reordered"));
  };
  const save = async () => {
    if (!edit) return;
    const { id, parent_id, ...rest } = edit;
    const ok = await dialog.run(() => (id ? api.patch(`/admin/directory/categories/${id}`, rest) : api.post("/admin/directory/categories", { ...rest, parent_id })));
    if (ok) {
      setEdit(null);
      act.setNotice(t("dir.admin.saved"));
      await list.reload();
    }
  };

  const row = (c: Category, level: Category[], i: number, parent: string | null) => (
    <li key={c.id} className={parent ? "hk-cat-sub" : undefined}>
      <span className="hk-row" style={{ gap: 8 }}>
        <Icon name={categoryIcon(c.icon)} size={18} />
        <b>{localName(c, locale)}</b>
        <span className="hk-muted hk-small">
          <bdi>{locale === "fa" ? c.name_en : c.name_fa}</bdi> · <span className="hk-ltr">{c.key}</span> · {t("dir.admin.inUse", { count: c.businesses ?? 0 })}
        </span>
        <OnOffBadge on={c.enabled} />
      </span>
      <span className="hk-row" style={{ gap: 4 }}>
        <Button size="sm" variant="ghost" icon="down" className="hk-flip-v" aria-label={t("dir.admin.up")} disabled={i === 0} onClick={() => void move(level, i, -1, parent)} />
        <Button size="sm" variant="ghost" icon="down" aria-label={t("dir.admin.down")} disabled={i === level.length - 1} onClick={() => void move(level, i, 1, parent)} />
        <Button size="sm" variant="secondary" icon="edit" onClick={() => setEdit({ ...c, parent_id: c.parent_id })}>
          {t("common.edit")}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => void act.run(async () => (await api.patch(`/admin/directory/categories/${c.id}`, { enabled: !c.enabled }), await list.reload()))}>
          {c.enabled ? t("dir.admin.disable") : t("dir.admin.enable")}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setDel(c)}>
          {t("common.delete")}
        </Button>
      </span>
    </li>
  );

  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("dir.admin.categories")} />
      <p className="hk-muted">{t("dir.admin.categoriesDesc")}</p>
      <div className="hk-row">
        <Button icon="plus" onClick={() => setEdit(blank(null))}>
          {t("dir.admin.newCategory")}
        </Button>
      </div>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={3} /> : null}
      {list.data && !list.data.items.length ? <Empty title={t("dir.admin.noCategories")} tone="zafaran" /> : null}
      {list.data?.items.map((c, i) => (
        <section key={c.id} className="hk-panel">
          <ul className="hk-orderlist hk-cat-admin">
            {row(c, list.data!.items, i, null)}
            {c.children.map((x, j) => row(x, c.children, j, c.id))}
          </ul>
          <div className="hk-row">
            <Button size="sm" variant="secondary" icon="plus" onClick={() => setEdit(blank(c.id))}>
              {t("dir.admin.newSub", { parent: localName(c, locale) })}
            </Button>
            <span className="hk-muted hk-small">{t("dir.admin.subs", { count: c.children.length, n: number(c.children.length) })}</span>
          </div>
        </section>
      ))}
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
          await act.run(async () => (await api.del(`/admin/directory/categories/${del.id}`), await list.reload()), t("dir.admin.deleted"));
          setDel(null);
        }}
      >
        <p>{t("dir.admin.deleteBody")}</p>
      </ConfirmDialog>
    </>
  );
}
