"use client";

import { use } from "react";

import { CommerceInvoice } from "@/components/admin-billing";

export default function Page({ params }: { params: Promise<{ id: string }> }) {
  return <CommerceInvoice id={use(params).id} />;
}
