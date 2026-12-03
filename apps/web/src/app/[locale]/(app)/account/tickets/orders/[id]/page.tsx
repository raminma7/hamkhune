"use client";

import { Suspense, use } from "react";

import { Loading } from "@/components/states";
import { OrderView } from "@/components/tickets";

/** One ticket order: its tickets with their QR codes, the receipt and refund requests. */
export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return (
    <Suspense fallback={<Loading rows={4} />}>
      <OrderView id={id} />
    </Suspense>
  );
}
