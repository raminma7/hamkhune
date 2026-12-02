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
          { href: `${base}/moderation`, label: t("admin.nav.moderation"), icon: "eye", perm: "moderation.review" },
          { href: `${base}/reports`, label: t("admin.nav.reports"), icon: "chat", perm: "reports.manage" },
          { href: `${base}/media`, label: t("admin.nav.media"), icon: "sparkle", perm: "media.manage" },
          { href: `${base}/businesses`, label: t("admin.nav.businesses"), icon: "store", perm: "directory.manage" },
          { href: `${base}/businesses/claims`, label: t("admin.nav.claims"), icon: "check", perm: "businesses.verify" },
          { href: `${base}/directory`, label: t("admin.nav.categories"), icon: "sparkle", perm: "directory.manage" },
          { href: `${base}/events`, label: t("admin.nav.events"), icon: "calendar", perm: "events.manage" },
          { href: `${base}/events/verification`, label: t("admin.nav.organizerVerification"), icon: "check", perm: "organizers.verify" },
          { href: `${base}/homepage`, label: t("admin.nav.homepage"), icon: "home", perm: "homepage.manage" },
          { href: `${base}/geography`, label: t("admin.nav.geography"), icon: "map", perm: "geo.manage" },
          { href: `${base}/currencies`, label: t("admin.nav.currencies"), icon: "ticket", perm: "currencies.manage" },
          { href: `${base}/timezones`, label: t("admin.nav.timezones"), icon: "clock", perm: "timezones.manage" },
          { href: `${base}/settings`, label: t("admin.nav.settings"), icon: "filter", perm: "settings.manage" },
          { href: `${base}/features`, label: t("admin.nav.features"), icon: "star", perm: "features.manage" },
          { href: `${base}/notifications`, label: t("admin.nav.notifications"), icon: "bell", perm: "notifications.send" },
          { href: `${base}/audit`, label: t("admin.nav.audit"), icon: "dots", perm: "audit.read" },
          { href: `/${locale}/account`, label: t("account.title"), icon: "home" },
        ]}
      >
        {children}
      </Shell>
    </SessionProvider>
  );
}
