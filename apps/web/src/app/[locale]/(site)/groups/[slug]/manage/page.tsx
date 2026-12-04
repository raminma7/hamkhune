"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";

import { SelectField, TextArea, useAction } from "@/components/kit";
import { LoadProblem, type Group, type GroupRole, type Privacy } from "@/components/groups";
import { Alert, ConfirmDialog, Loading } from "@/components/states";
import { Badge, Button, Field, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { useData } from "@/lib/use-data";

type Person = { user_id: string; name: string; role: GroupRole; status: string; since: string };
type Manage = { group: Group; requests: Person[]; members: Person[]; banned: Person[]; invites: { id: string; email: string; expires_at: string }[]; my_role: GroupRole };
type Pending = { title: string; help: string; path: string; body?: unknown; done: string; danger?: boolean };

/** The group's own admins: join requests, members and roles, bans, invitations and the group's settings. The owner
 *  alone makes admins and hands the group over. */
export default function ManageGroupPage() {
  const { slug } = useParams<{ slug: string }>();
  const { t, locale, date, number } = useI18n();
  const base = `/groups/${encodeURIComponent(slug)}`;
  const data = useData<Manage>(`${base}/manage`);
  const act = useAction();
  const [email, setEmail] = useState("");
  const [confirm, setConfirm] = useState<Pending | null>(null);
  const [form, setForm] = useState<{ name: string; description: string; rules: string; privacy: Privacy; posting: "members" | "admins" } | null>(null);
  const d = data.data;
  useEffect(() => {
    if (d && !form) setForm({ name: d.group.name, description: d.group.description, rules: d.group.rules, privacy: d.group.privacy, posting: d.group.posting });
  }, [d, form]);
  if (data.error)
    return (
      <div className="hk-wrap hk-home-section">
        <LoadProblem error={data.error} />
      </div>
    );
  if (!d || !form)
    return (
      <div className="hk-wrap hk-home-section">
        <Loading rows={4} />
      </div>
    );
  const owner = d.my_role === "owner";
  const run = async (path: string, body: unknown, done: string, method: "post" | "del" = "post") => {
    const ok = await act.run(() => (method === "del" ? api.del(path) : api.post(path, body)), done);
    if (ok) await data.reload();
    return ok;
  };
  const person = (x: Person, actions: React.ReactNode) => (
    <div key={x.user_id} className="hk-person">
      <span className="hk-person-main">
        <b>
          <bdi>{x.name}</bdi>
        </b>
        <span className="hk-cell-sub">{t("group.since", { date: date(x.since) })}</span>
      </span>
      <Badge tone={x.role === "member" ? "neutral" : "brand"}>{t(`group.role.${x.role}`)}</Badge>
      <div className="hk-row">{actions}</div>
    </div>
  );
  return (
    <div className="hk-wrap hk-home-section hk-stack">
      <nav className="hk-crumbs" aria-label={t("place.breadcrumbs")}>
        <ol>
          <li><Link href={`/${locale}/groups`}>{t("groups.title")}</Link></li>
          <li>
            <Link href={`/${locale}/groups/${d.group.slug}`}>
              <bdi>{d.group.name}</bdi>
            </Link>
          </li>
        </ol>
      </nav>
      <SectionHead as="h1" eyebrow={<bdi>{d.group.name}</bdi>} title={t("group.manage")} />
      <div aria-live="polite">
        {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
        {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      </div>

      <section className="hk-panel" aria-labelledby="req-title">
        <h2 id="req-title">{t("group.requests", { n: number(d.requests.length) })}</h2>
        {!d.requests.length ? <p className="hk-muted">{t("group.noRequests")}</p> : null}
        <div className="hk-people">
          {d.requests.map((x) =>
            person(
              x,
              <>
                <Button size="sm" busy={act.busy} onClick={() => void run(`${base}/requests/${x.user_id}/approve`, {}, t("group.approved"))}>
                  {t("group.approve")}
                </Button>
                <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void run(`${base}/requests/${x.user_id}/decline`, {}, t("group.declined"))}>
                  {t("group.decline")}
                </Button>
              </>,
            ),
          )}
        </div>
      </section>

      <section className="hk-panel" aria-labelledby="members-title">
        <h2 id="members-title">{t("group.members", { count: d.members.length, n: number(d.members.length) })}</h2>
        <div className="hk-people">
          {d.members.map((x) =>
            person(
              x,
              x.role === "owner" || (x.role === "admin" && !owner) ? null : (
                <>
                  {owner ? (
                    <Button size="sm" variant="secondary" busy={act.busy} onClick={() => void run(`${base}/members/${x.user_id}/role`, { role: x.role === "admin" ? "member" : "admin" }, t("common.saved"))}>
                      {x.role === "admin" ? t("group.makeMember") : t("group.makeAdmin")}
                    </Button>
                  ) : null}
                  {owner ? (
                    <Button size="sm" variant="ghost" onClick={() => setConfirm({ title: t("group.transferTitle", { name: x.name }), help: t("group.transferHelp"), path: `${base}/transfer`, body: { user_id: x.user_id }, done: t("group.transferred") })}>
                      {t("group.transfer")}
                    </Button>
                  ) : null}
                  <Button size="sm" variant="ghost" onClick={() => setConfirm({ title: t("group.memberAction.remove"), help: t("group.removeHelp", { name: x.name }), path: `${base}/members/${x.user_id}/remove`, done: t("group.removed"), danger: true })}>
                    {t("group.memberAction.remove")}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => setConfirm({ title: t("group.memberAction.ban"), help: t("group.banHelp", { name: x.name }), path: `${base}/members/${x.user_id}/ban`, done: t("group.banned"), danger: true })}>
                    {t("group.memberAction.ban")}
                  </Button>
                </>
              ),
            ),
          )}
        </div>
      </section>

      {d.banned.length ? (
        <section className="hk-panel" aria-labelledby="banned-title">
          <h2 id="banned-title">{t("group.bannedTitle")}</h2>
          <div className="hk-people">
            {d.banned.map((x) =>
              person(
                x,
                <Button size="sm" variant="secondary" busy={act.busy} onClick={() => void run(`${base}/members/${x.user_id}/unban`, {}, t("group.unbanned"))}>
                  {t("group.memberAction.unban")}
                </Button>,
              ),
            )}
          </div>
        </section>
      ) : null}

      <section className="hk-panel" aria-labelledby="inv-title">
        <h2 id="inv-title">{t("group.invitesTitle")}</h2>
        <p className="hk-panel-desc">{t("group.invitesDesc")}</p>
        <form
          className="hk-row"
          noValidate
          onSubmit={async (e) => {
            e.preventDefault();
            if (await run(`${base}/invites`, { email }, t("group.inviteSent"))) setEmail("");
          }}
        >
          <Field label={t("group.inviteEmail")} type="email" dir="ltr" className="hk-grow" value={email} onChange={(e) => setEmail(e.target.value)} error={fieldError(act.error, "email", t)} />
          <Button type="submit" busy={act.busy} disabled={!email.includes("@") || d.group.status !== "published"}>
            {t("group.invite")}
          </Button>
        </form>
        <div className="hk-people">
          {d.invites.map((i) => (
            <div key={i.id} className="hk-person">
              <span className="hk-person-main">
                <b className="hk-ltr hk-masked">{i.email}</b>
                <span className="hk-cell-sub">{t("group.inviteUntil", { date: date(i.expires_at) })}</span>
              </span>
              <Button size="sm" variant="ghost" busy={act.busy} onClick={() => void run(`${base}/invites/${i.id}`, null, t("group.inviteCancelled"), "del")}>
                {t("group.cancelInvite")}
              </Button>
            </div>
          ))}
        </div>
      </section>

      <form
        className="hk-panel"
        noValidate
        onSubmit={async (e) => {
          e.preventDefault();
          if (await act.run(() => api.patch(base, form), t("common.saved"))) await data.reload();
        }}
      >
        <h2>{t("group.settingsTitle")}</h2>
        <Field label={t("groups.name")} value={form.name} maxLength={120} onChange={(e) => setForm({ ...form, name: e.target.value })} error={fieldError(act.error, "name", t)} />
        <TextArea label={t("groups.description")} value={form.description} maxLength={2000} onChange={(v) => setForm({ ...form, description: v })} error={fieldError(act.error, "description", t)} />
        <TextArea label={t("groups.rules")} value={form.rules} maxLength={3000} onChange={(v) => setForm({ ...form, rules: v })} error={fieldError(act.error, "rules", t)} />
        <SelectField label={t("groups.privacy")} value={form.privacy} onChange={(v) => setForm({ ...form, privacy: v as Privacy })}>
          {(["public", "closed", "private"] as const).map((p) => (
            <option key={p} value={p}>
              {t(`group.privacy.${p}`)}
            </option>
          ))}
        </SelectField>
        <p className="hk-muted hk-small">{t(`group.privacyHelp.${form.privacy}`)}</p>
        <SelectField label={t("groups.posting")} value={form.posting} onChange={(v) => setForm({ ...form, posting: v as "members" | "admins" })}>
          {(["members", "admins"] as const).map((p) => (
            <option key={p} value={p}>
              {t(`group.posting.${p}`)}
            </option>
          ))}
        </SelectField>
        <div className="hk-row">
          <Button type="submit" busy={act.busy}>
            {t("common.save")}
          </Button>
        </div>
      </form>

      <ConfirmDialog
        open={!!confirm}
        title={confirm?.title ?? ""}
        confirm={confirm?.title ?? ""}
        busy={act.busy}
        onCancel={() => setConfirm(null)}
        onConfirm={async () => {
          if (confirm) await run(confirm.path, confirm.body ?? {}, confirm.done);
          setConfirm(null);
        }}
      >
        <p>{confirm?.help}</p>
      </ConfirmDialog>
    </div>
  );
}
