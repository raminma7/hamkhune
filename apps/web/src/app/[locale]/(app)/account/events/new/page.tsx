"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { NewEvent } from "@/components/event-editor";
import { Loading } from "@/components/states";
import { SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";

function Inner() {
  const sp = useSearchParams();
  return <NewEvent organizerId={sp.get("organizer")} />;
}

/** Create an event as a draft; everything else is added in the editor. */
export default function NewEventPage() {
  const { t } = useI18n();
  return (
    <>
      <SectionHead as="h1" eyebrow={t("org.mine")} title={t("org.createEvent")} />
      <Suspense fallback={<Loading rows={3} />}>
        <Inner />
      </Suspense>
    </>
  );
}
