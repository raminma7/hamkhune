"use client";

import type { ReactNode } from "react";

import { NoAccess, Shell, ShellLoading } from "@/components/shell";
import { useI18n } from "@/i18n/client";
import { SessionProvider } from "@/lib/session";

export default function AdminLayout({ children }: { children: ReactNode }) {
  const { t, locale } = useI18n();
  const base = `/${locale}/admin`;
  return (
    <SessionProvider need="admin.access" loading={<ShellLoading />} denied={<NoAccess />}>
      <Shell
        title={t("admin.title")}
        items={[
          { href: base, label: t("admin.nav.overview"), icon: "chart", exact: true },
          { href: `${base}/users`, label: t("admin.nav.users"), icon: "user", perm: "users.read" },
          { href: `${base}/roles`, label: t("admin.nav.roles"), icon: "briefcase" },
          { href: `${base}/audit`, label: t("admin.nav.audit"), icon: "clock", perm: "audit.read" },
          { href: `/${locale}/account`, label: t("account.title"), icon: "home" },
        ]}
      >
        {children}
      </Shell>
    </SessionProvider>
  );
}
