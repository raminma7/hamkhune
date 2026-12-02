"use client";

import { use } from "react";

import { ORG_TABS, OrganizerDashboard, type OrgTab } from "@/components/organizer";

/** One organizer's dashboard; the section is the next part of the address (/account/organizers/<id>/events). */
export default function OrganizerDashboardPage({ params }: { params: Promise<{ id: string; tab?: string[] }> }) {
  const { id, tab } = use(params);
  const t = (tab?.[0] ?? "overview") as OrgTab;
  return <OrganizerDashboard id={id} tab={(ORG_TABS as readonly string[]).includes(t) ? t : "overview"} />;
}
