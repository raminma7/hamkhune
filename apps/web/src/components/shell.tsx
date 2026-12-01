"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { useI18n } from "@/i18n/client";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

import { Empty, Loading } from "./states";
import { Button, Icon, type IconName } from "./ui";

export type NavItem = { href: string; label: string; icon: IconName; exact?: boolean; perm?: string };

/** Sidebar (248px, surface) and content column, as the design system's dashboards. */
export function Shell({ title, items, children }: { title: string; items: NavItem[]; children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { t, locale } = useI18n();
  const { can } = useSession();
  const signOut = async () => {
    await api.post("/auth/logout").catch(() => {});
    router.push(`/${locale}`);
    router.refresh();
  };
  return (
    <div className="hk-shell">
      <nav className="hk-side" aria-label={title}>
        <span className="hk-side-title">{title}</span>
        {items
          .filter((i) => !i.perm || can(i.perm))
          .map((i) => {
            const on = i.exact ? pathname === i.href : pathname === i.href || pathname.startsWith(i.href + "/");
            return (
              <Link key={i.href} href={i.href} aria-current={on ? "page" : undefined}>
                <Icon name={i.icon} size={18} />
                {i.label}
              </Link>
            );
          })}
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
