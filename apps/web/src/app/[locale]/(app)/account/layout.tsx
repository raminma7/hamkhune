"use client";

import type { ReactNode } from "react";

import { NoAccess, Shell, ShellLoading } from "@/components/shell";
import { useI18n } from "@/i18n/client";
import { SessionProvider } from "@/lib/session";

export default function AccountLayout({ children }: { children: ReactNode }) {
  const { t, locale } = useI18n();
  const base = `/${locale}/account`;
  return (
    <SessionProvider loading={<ShellLoading />} denied={<NoAccess />}>
      <Shell
        title={t("account.title")}
        items={[
          { href: base, label: t("account.nav.profile"), icon: "user", exact: true },
          { href: `${base}/security`, label: t("account.nav.security"), icon: "eye" },
          { href: `/${locale}/admin`, label: t("admin.title"), icon: "chart", perm: "admin.access" },
        ]}
      >
        {children}
      </Shell>
    </SessionProvider>
  );
}
