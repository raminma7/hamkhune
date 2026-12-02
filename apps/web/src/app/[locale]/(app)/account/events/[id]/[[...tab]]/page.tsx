"use client";

import { use } from "react";

import { EVENT_TABS, EventEditor, type EventTab } from "@/components/event-editor";

/** One event's editor; the section is the next part of the address (/account/events/<id>/schedule). */
export default function EventEditorPage({ params }: { params: Promise<{ id: string; tab?: string[] }> }) {
  const { id, tab } = use(params);
  const t = (tab?.[0] ?? "details") as EventTab;
  return <EventEditor id={id} tab={(EVENT_TABS as readonly string[]).includes(t) ? t : "details"} />;
}
