"use client";

import { use } from "react";

import { TicketPage } from "@/components/tickets";

/** One printable ticket with a large QR code. */
export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <TicketPage id={id} />;
}
