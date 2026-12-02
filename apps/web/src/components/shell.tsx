"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Fragment, useState, type ReactNode } from "react";

import { useI18n } from "@/i18n/client";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

import { Empty, Loading } from "./states";
import { Button, Icon, type IconName } from "./ui";

export type NavItem = { href: string; label: string; icon: IconName; exact?: boolean; perm?: string; group?: string };

/** Sidebar (248px, surface) and content column, as the design system's dashboards. */
export function Shell({ title, items, children }: { title: string; items: NavItem[]; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { t, locale } = useI18n();
  const { can, user } = useSession();
  const [menu, setMenu] = useState(false);
  // An administrator who hasn't entered the emailed code yet still sees the way in (it asks for the code).
  const visible = items.filter((i) => !i.perm || can(i.perm) || (i.perm === "admin.access" && !!user.mfa_pending));
  // The most specific link wins (Businesses and Businesses › Claims are both prefixes of the claims page).
  const matches = visible.filter((i) => (i.exact ? pathname === i.href : pathname === i.href || pathname.startsWith(i.href + "/")));
  const current = matches.sort((a, b) => b.href.length - a.href.length)[0];
  const signOut = async () => {
    await api.post("/auth/logout").catch(() => {});
    router.push(`/${locale}`);
    router.refresh();
  };
  return (
    <div className="hk-shell">
      <nav className="hk-side" aria-label={title} data-open={menu ? "" : undefined}>
        <span className="hk-side-title">{title}</span>
        <button type="button" className="hk-side-toggle" aria-expanded={menu} onClick={() => setMenu((m) => !m)}>
          <Icon name="menu" size={18} />
          {current ? current.label : t("chrome.menu")}
        </button>
        {visible.map((i, n) => (
          <Fragment key={i.href}>
            {i.group && i.group !== visible[n - 1]?.group ? <span className="hk-side-group">{i.group}</span> : null}
            <Link href={i.href} aria-current={i === current ? "page" : undefined} onClick={() => setMenu(false)}>
              <Icon name={i.icon} size={18} />
              {i.label}
            </Link>
          </Fragment>
        ))}
        <div style={{ flex: 1 }} />
        <Button variant="ghost" icon="back" onClick={signOut}>
          {t("chrome.signOut")}
        </Button>
      </nav>
      <main id="main" className="hk-content">
        {children}
      </main>
    </div>
  );
}

export function ShellLoading() {
  return (
    <div className="hk-shell">
      <div className="hk-side" />
      <main id="main" className="hk-content">
        <Loading rows={4} />
      </main>
    </div>
  );
}

export function NoAccess() {
  const { t, locale } = useI18n();
  return (
    <main id="main" className="hk-wrap" style={{ paddingBlock: 64 }}>
      <Empty title={t("errors.forbidden")} tone="zafaran">
        <Link className="hk-textlink" href={`/${locale}/account`}>
          {t("chrome.myAccount")}
        </Link>
      </Empty>
    </main>
  );
}
