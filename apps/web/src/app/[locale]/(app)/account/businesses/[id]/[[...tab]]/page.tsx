"use client";

import { use } from "react";

import { BusinessDashboard, TABS, type Tab } from "@/components/owner";

/** One business's dashboard; the section is the next part of the address (/account/businesses/<id>/reviews). */
export default function BusinessDashboardPage({ params }: { params: Promise<{ id: string; tab?: string[] }> }) {
  const { id, tab } = use(params);
  const t = (tab?.[0] ?? "overview") as Tab;
  return <BusinessDashboard id={id} tab={(TABS as readonly string[]).includes(t) ? t : "overview"} />;
}
