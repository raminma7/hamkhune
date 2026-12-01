"use client";

import { useRef, useState } from "react";

import { useI18n } from "@/i18n/client";
import { api, type Media, type MyMedia } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

import { FormDialog, StatusBadge, useAction } from "./kit";
import { ItemPreview } from "./moderation";
import { Alert, Loading } from "./states";
import { Button } from "./ui";

/** Choose files from "My files" or upload new ones, for a business's logo, cover and gallery (images) or for a claim
 *  (documents, always private). Calls `onPick` with the chosen files. */
export function MediaPicker({
  open,
  kind,
  multiple,
  title,
  initial = [],
  onPick,
  onClose,
}: {
  open: boolean;
  kind: "image" | "document";
  multiple?: boolean;
  title: string;
  initial?: string[];
  onPick: (files: Media[]) => void;
  onClose: () => void;
}) {
  const { t, locale } = useI18n();
  const list = useData<MyMedia>(open ? "/me/media?size=100" : null);
  const input = useRef<HTMLInputElement>(null);
  const [chosen, setChosen] = useState<string[]>(initial);
  const up = useAction();

  const items = (list.data?.items ?? []).filter((m) => m.kind === kind && !["rejected", "suspended", "archived"].includes(m.status) && (kind === "document" || m.visibility === "public"));

  const upload = async (file: File | undefined) => {
    if (!file) return;
    const form = new FormData();
    form.append("file", file);
    if (kind === "document") form.append("visibility", "private");
    let made: Media | null = null;
    const ok = await up.run(async () => {
      made = await api.upload<Media>("/media", form);
    }, t("media.uploaded"));
    if (input.current) input.current.value = "";
    if (ok && made) {
      await list.reload();
      const id = (made as Media).id;
      setChosen((c) => (multiple ? [...c, id] : [id]));
    }
  };

  const toggle = (id: string) => setChosen((c) => (c.includes(id) ? c.filter((x) => x !== id) : multiple ? [...c, id] : [id]));

  return (
    <FormDialog
      open={open}
      title={title}
      submit={t("picker.use")}
      onClose={onClose}
      onSubmit={() => {
        const all = list.data?.items ?? [];
        onPick(chosen.map((id) => all.find((m) => m.id === id)).filter((m): m is Media => !!m));
      }}
    >
      <div className="hk-upload">
        <input
          ref={input}
          type="file"
          className="hk-sr"
          aria-label={t("media.upload")}
          accept={kind === "image" ? "image/jpeg,image/png,image/webp" : "image/jpeg,image/png,image/webp,application/pdf"}
          onChange={(e) => void upload(e.target.files?.[0])}
        />
        <Button icon="plus" variant="secondary" busy={up.busy} onClick={() => input.current?.click()}>
          {t("media.upload")}
        </Button>
        <span className="hk-muted hk-small">{kind === "image" ? t("picker.imageHelp") : t("picker.documentHelp")}</span>
      </div>
      {up.error ? <Alert tone="danger">{errorText(up.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={2} /> : null}
      {list.data && !items.length ? <p className="hk-muted">{t("picker.none")}</p> : null}
      {items.length ? (
        <div className="hk-pick-grid" role="group" aria-label={title}>
          {items.map((m) => {
            const on = chosen.includes(m.id);
            const label = (locale === "fa" ? m.alt_fa || m.alt_en : m.alt_en || m.alt_fa) || m.original_name || t("media.untitled");
            return (
              <button key={m.id} type="button" className={`hk-pick${on ? " is-on" : ""}`} aria-pressed={on} onClick={() => toggle(m.id)}>
                <ItemPreview kind={m.kind} url={m.url} label={label} height={96} />
                <span className="hk-pick-name">
                  <bdi>{m.original_name || t("media.untitled")}</bdi>
                </span>
                {m.status !== "published" ? <StatusBadge status={m.status} /> : null}
              </button>
            );
          })}
        </div>
      ) : null}
    </FormDialog>
  );
}
