import type { ReactNode } from "react";

import { ArchImage, GirihPattern } from "@/components/ui";
import { isLocale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";

export default async function AuthLayout({ children, params }: { children: ReactNode; params: Promise<{ locale: string }> }) {
  const { locale } = await params;
  const t = makeT(isLocale(locale) ? locale : "en");
  return (
    <div className="hk-auth">
      <aside className="hk-auth-art" aria-hidden="true">
        <GirihPattern opacity={0.12} />
        <ArchImage tone="brand" height={300} />
        <p className="hk-display" style={{ fontSize: 40 }}>
          {t("auth.art.title")}
        </p>
        <p style={{ color: "var(--on-night-muted)", maxWidth: 420, lineHeight: 1.8 }}>{t("auth.art.body")}</p>
      </aside>
      <div className="hk-auth-main">
        <div className="hk-auth-card">{children}</div>
      </div>
    </div>
  );
}
