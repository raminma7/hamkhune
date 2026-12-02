import type { Metadata } from "next";
import { Suspense } from "react";

import { SignInCodeForm } from "@/components/auth-forms";
import { isLocale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";

export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  return { title: makeT(isLocale(locale) ? locale : "en")("auth.code.title"), robots: { index: false } };
}

export default function Page() {
  return (
    <Suspense>
      <SignInCodeForm />
    </Suspense>
  );
}
