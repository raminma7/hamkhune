"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { CommerceSubscriptions } from "@/components/admin-billing";

function Inner() {
  return <CommerceSubscriptions initialStatus={useSearchParams().get("status") ?? undefined} />;
}

export default function Page() {
  return (
    <Suspense>
      <Inner />
    </Suspense>
  );
}
