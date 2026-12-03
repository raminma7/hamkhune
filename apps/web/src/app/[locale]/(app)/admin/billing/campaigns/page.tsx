"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { CommerceCampaigns } from "@/components/admin-billing";

function Inner() {
  return <CommerceCampaigns initialState={useSearchParams().get("state") ?? undefined} />;
}

export default function Page() {
  return (
    <Suspense>
      <Inner />
    </Suspense>
  );
}
