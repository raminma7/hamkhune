"use client";

import { EventsAndOrganizers } from "@/components/admin-events";

/** Every event and organizer, whatever their status, with what waits for a moderator. */
export default function EventsList() {
  return <EventsAndOrganizers initial="events" />;
}
