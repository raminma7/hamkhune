"use client";

import type { ReactNode } from "react";

import { StepUpDialog } from "@/components/security";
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
          { href: `${base}/for-you`, label: t("account.nav.forYou"), icon: "sparkle" },
          { href: `${base}/security`, label: t("account.nav.security"), icon: "eye" },
          { href: `${base}/notifications`, label: t("account.nav.notifications"), icon: "bell" },
          { href: `${base}/media`, label: t("account.nav.media"), icon: "sparkle", perm: "media.upload" },
          { href: `${base}/businesses`, label: t("account.nav.businesses"), icon: "store", perm: "business.create" },
          { href: `${base}/reviews`, label: t("account.nav.reviews"), icon: "star", perm: "review.write" },
          { href: `${base}/organizers`, label: t("account.nav.organizers"), icon: "calendar", perm: "organizer.create" },
          { href: `${base}/tickets`, label: t("account.nav.tickets"), icon: "ticket" },
          { href: `${base}/saved-events`, label: t("account.nav.savedEvents"), icon: "heart" },
          { href: `${base}/favorites`, label: t("account.nav.favorites"), icon: "heart" },
          { href: `${base}/following`, label: t("account.nav.following"), icon: "user" },
          { href: `${base}/groups`, label: t("account.nav.groups"), icon: "chat" },
          { href: `${base}/referrals`, label: t("account.nav.referrals"), icon: "share" },
          { href: `${base}/billing`, label: t("account.nav.billing"), icon: "briefcase" },
          { href: `${base}/appeals`, label: t("account.nav.appeals"), icon: "back" },
          { href: `/${locale}/admin`, label: t("admin.title"), icon: "chart", perm: "admin.access" },
        ]}
      >
        {children}
        <StepUpDialog />
      </Shell>
    </SessionProvider>
  );
}
