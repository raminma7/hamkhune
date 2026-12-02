"use client";

import { EventsAndOrganizers } from "@/components/admin-events";

/** Organizer management: every organizer profile, its owner, status and verification. */
export default function OrganizersPage() {
  return <EventsAndOrganizers initial="organizers" />;
}
