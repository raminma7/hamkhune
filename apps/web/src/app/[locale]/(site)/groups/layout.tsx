import type { Metadata } from "next";
import type { ReactNode } from "react";

import { isLocale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";

/* The groups screens are rendered for the visitor (membership decides what they see), so they aren't indexed. */
export async function generateMetadata({ params }: { params: Promise<{ locale: string }> }): Promise<Metadata> {
  const { locale } = await params;
  return { title: makeT(isLocale(locale) ? locale : "en")("groups.title"), robots: { index: false } };
}

export default function GroupsLayout({ children }: { children: ReactNode }) {
  return children;
}
