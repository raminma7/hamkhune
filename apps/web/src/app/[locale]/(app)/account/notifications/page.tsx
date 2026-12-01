"use client";

import Link from "next/link";
import { useState } from "react";

import { useAction } from "@/components/kit";
import { notificationsChanged, useNotificationText } from "@/components/notifications";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type AppNotification, type NotificationPage } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { useData } from "@/lib/use-data";

export default function NotificationsPage() {
  const { t, locale, dateTime } = useI18n();
  const [page, setPage] = useState(1);
  const list = useData<NotificationPage>(`/me/notifications?page=${page}&size=20`);
  const text = useNotificationText();
  const act = useAction();

  const markRead = async (n: AppNotification) => {
    if (n.read_at) return;
    const ok = await act.run(() => api.post(`/me/notifications/${n.id}/read`));
    if (ok) {
      await list.reload();
      notificationsChanged();
    }
  };
  const readAll = async () => {
    const ok = await act.run(() => api.post("/me/notifications/read-all"), t("notifications.allRead"));
    if (ok) {
      await list.reload();
      notificationsChanged();
    }
  };

  return (
    <>
      <SectionHead
        as="h1"
        eyebrow={t("account.title")}
        title={t("notifications.title")}
        action={t("notifications.settings")}
        href={`/${locale}/account/notifications/settings`}
      />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {list.error ? <Alert tone="danger">{errorText(list.error, t)}</Alert> : null}
      {list.loading && !list.data ? <Loading rows={4} /> : null}
      {list.data && list.data.unread > 0 ? (
        <div className="hk-row">
          <span className="hk-muted">{t("notifications.unreadCount", { count: list.data.unread })}</span>
          <Button className="hk-row-end" size="sm" variant="secondary" icon="check" busy={act.busy} onClick={() => void readAll()}>
            {t("notifications.markAll")}
          </Button>
        </div>
      ) : null}
      {list.data && list.data.items.length === 0 ? (
        <Empty title={t("notifications.empty")} tone="lajvard">
          <p>{t("notifications.emptyHint")}</p>
        </Empty>
      ) : null}
      {list.data && list.data.items.length > 0 ? (
        <ul className="hk-notes">
          {list.data.items.map((n) => {
            const { title, body } = text(n);
            return (
              <li key={n.id} className={`hk-note${n.read_at ? "" : " is-unread"}`}>
                <div className="hk-note-body">
                  <div className="hk-row">
                    <strong>
                      <bdi>{title}</bdi>
                    </strong>
                    {!n.read_at ? <Badge tone="brand">{t("notifications.new")}</Badge> : null}
                  </div>
                  <p>
                    <bdi>{body}</bdi>
                  </p>
                  <span className="hk-cell-sub">{dateTime(n.created_at)}</span>
                  <div className="hk-row">
                    {n.link ? (
                      <Link className="hk-textlink" href={`/${locale}${n.link}`} onClick={() => void markRead(n)}>
                        {t("notifications.open")}
                      </Link>
                    ) : null}
                    {!n.read_at ? (
                      <Button size="sm" variant="ghost" onClick={() => void markRead(n)}>
                        {t("notifications.markRead")}
                      </Button>
                    ) : null}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}
      {list.data ? <Pager page={page} size={list.data.size} total={list.data.total} onPage={setPage} /> : null}
    </>
  );
}
