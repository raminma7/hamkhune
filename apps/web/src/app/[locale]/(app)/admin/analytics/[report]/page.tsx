"use client";

import { notFound } from "next/navigation";
import { use } from "react";

import { ADMIN_REPORTS, AdminAnalytics, type AdminReport } from "@/components/admin-analytics";

/** One platform report (/admin/analytics/users, …/finance, …/items). */
export default function AdminAnalyticsReportPage({ params }: { params: Promise<{ report: string }> }) {
  const { report } = use(params);
  if (report === "overview" || !(ADMIN_REPORTS as readonly string[]).includes(report)) notFound();
  return <AdminAnalytics report={report as AdminReport} />;
}
