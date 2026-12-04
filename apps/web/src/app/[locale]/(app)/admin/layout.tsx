"use client";

import type { ReactNode } from "react";

import { StepUpDialog } from "@/components/security";
import { NoAccess, Shell, ShellLoading } from "@/components/shell";
import { useI18n } from "@/i18n/client";
import { SessionProvider } from "@/lib/session";

export default function AdminLayout({ children }: { children: ReactNode }) {
  const { t, locale } = useI18n();
  const base = `/${locale}/admin`;
  const people = t("admin.group.people");
  const content = t("admin.group.content");
  const trust = t("admin.group.trust");
  const platform = t("admin.group.platform");
  const commerce = t("admin.group.commerce");
  const analytics = t("admin.group.analytics");
  return (
    <SessionProvider need="admin.access" loading={<ShellLoading />} denied={<NoAccess />}>
      <Shell
        title={t("admin.title")}
        items={[
          { href: base, label: t("admin.nav.overview"), icon: "chart", exact: true },
          { href: `${base}/users`, label: t("admin.nav.users"), icon: "user", perm: "users.read", group: people },
          { href: `${base}/suspensions`, label: t("admin.nav.suspensions"), icon: "x", perm: "users.read", group: people },
          { href: `${base}/roles`, label: t("admin.nav.roles"), icon: "briefcase", group: people },
          { href: `${base}/businesses`, label: t("admin.nav.businesses"), icon: "store", perm: "directory.manage", group: content },
          { href: `${base}/events/list`, label: t("admin.nav.allEvents"), icon: "calendar", perm: "events.manage", group: content },
          { href: `${base}/organizers`, label: t("admin.nav.organizers"), icon: "music", perm: "events.manage", group: content },
          { href: `${base}/reviews`, label: t("admin.nav.reviews"), icon: "star", perm: "moderation.review", group: content },
          { href: `${base}/media`, label: t("admin.nav.media"), icon: "sparkle", perm: "media.manage", group: content },
          { href: `${base}/directory`, label: t("admin.nav.categories"), icon: "filter", perm: "directory.manage", group: content },
          { href: `${base}/events`, label: t("admin.nav.eventCategories"), icon: "sparkle", exact: true, perm: "events.manage", group: content },
          { href: `${base}/community`, label: t("admin.nav.community"), icon: "chat", perm: "community.manage", group: content },
          { href: `${base}/moderation`, label: t("admin.nav.moderation"), icon: "eye", perm: "moderation.review", group: trust },
          { href: `${base}/reports`, label: t("admin.nav.reports"), icon: "chat", perm: "reports.manage", group: trust },
          { href: `${base}/appeals`, label: t("admin.nav.appeals"), icon: "back", perm: "appeals.review", group: trust },
          { href: `${base}/signals`, label: t("admin.nav.signals"), icon: "bell", perm: "signals.review", group: trust },
          { href: `${base}/businesses/claims`, label: t("admin.nav.claims"), icon: "check", perm: "businesses.verify", group: trust },
          { href: `${base}/events/verification`, label: t("admin.nav.organizerVerification"), icon: "check", perm: "organizers.verify", group: trust },
          { href: `${base}/businesses/duplicates`, label: t("admin.nav.duplicates"), icon: "dots", perm: "directory.manage", group: trust },
          { href: `${base}/moderation/rules`, label: t("admin.nav.moderationRules"), icon: "edit", perm: "moderation.configure", group: trust },
          { href: `${base}/billing`, label: t("admin.nav.commerceOverview"), icon: "chart", exact: true, perm: "billing.read", group: commerce },
          { href: `${base}/billing/plans`, label: t("admin.nav.plans"), icon: "star", perm: "billing.read", group: commerce },
          { href: `${base}/billing/promotions`, label: t("admin.nav.promotions"), icon: "sparkle", perm: "billing.read", group: commerce },
          { href: `${base}/billing/campaigns`, label: t("admin.nav.campaigns"), icon: "eye", perm: "billing.read", group: commerce },
          { href: `${base}/billing/subscriptions`, label: t("admin.nav.subscriptions"), icon: "user", perm: "billing.read", group: commerce },
          { href: `${base}/billing/ticketing`, label: t("admin.nav.ticketing"), icon: "qr", perm: "ticketing.read", group: commerce },
          { href: `${base}/billing/payments`, label: t("admin.nav.payments"), icon: "ticket", perm: "billing.read", group: commerce },
          { href: `${base}/billing/disputes`, label: t("admin.nav.disputes"), icon: "bell", perm: "billing.read", group: commerce },
          { href: `${base}/billing/discounts`, label: t("admin.nav.discounts"), icon: "filter", perm: "billing.read", group: commerce },
          { href: `${base}/billing/tax`, label: t("admin.nav.tax"), icon: "briefcase", perm: "billing.read", group: commerce },
          { href: `${base}/analytics`, label: t("admin.nav.analytics"), icon: "chart", exact: true, perm: "analytics.read", group: analytics },
          { href: `${base}/analytics/users`, label: t("admin.nav.analyticsUsers"), icon: "user", perm: "analytics.read", group: analytics },
          { href: `${base}/analytics/content`, label: t("admin.nav.analyticsContent"), icon: "sparkle", perm: "analytics.read", group: analytics },
          { href: `${base}/analytics/places`, label: t("admin.nav.analyticsPlaces"), icon: "map", perm: "analytics.read", group: analytics },
          { href: `${base}/analytics/search`, label: t("admin.nav.analyticsSearch"), icon: "search", perm: "analytics.read", group: analytics },
          { href: `${base}/analytics/finance`, label: t("admin.nav.analyticsFinance"), icon: "ticket", perm: "analytics.financial", group: analytics },
          { href: `${base}/analytics/items`, label: t("admin.nav.analyticsItems"), icon: "store", perm: "analytics.read", group: analytics },
          { href: `${base}/homepage`, label: t("admin.nav.homepage"), icon: "home", perm: "homepage.manage", group: platform },
          { href: `${base}/geography`, label: t("admin.nav.geography"), icon: "map", perm: "geo.manage", group: platform },
          { href: `${base}/currencies`, label: t("admin.nav.currencies"), icon: "ticket", perm: "currencies.manage", group: platform },
          { href: `${base}/timezones`, label: t("admin.nav.timezones"), icon: "clock", perm: "timezones.manage", group: platform },
          { href: `${base}/settings`, label: t("admin.nav.settings"), icon: "filter", perm: "settings.manage", group: platform },
          { href: `${base}/features`, label: t("admin.nav.features"), icon: "star", perm: "features.manage", group: platform },
          { href: `${base}/translations`, label: t("admin.nav.translations"), icon: "globe", perm: "translations.manage", group: platform },
          { href: `${base}/newsletter`, label: t("admin.nav.newsletter"), icon: "bell", perm: "newsletter.manage", group: platform },
          { href: `${base}/referrals`, label: t("admin.nav.referrals"), icon: "share", perm: "referrals.read", group: platform },
          { href: `${base}/notifications`, label: t("admin.nav.notifications"), icon: "bell", perm: "notifications.send", group: platform },
          { href: `${base}/audit`, label: t("admin.nav.audit"), icon: "dots", perm: "audit.read", group: t("admin.group.records") },
          { href: `/${locale}/account`, label: t("account.title"), icon: "home", group: t("admin.group.records") },
        ]}
      >
        {children}
        <StepUpDialog />
      </Shell>
    </SessionProvider>
  );
}
