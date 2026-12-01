import { ArchImage, ButtonLink, GirihPattern, SectionHead } from "@/components/ui";
import { isLocale } from "@/i18n/config";
import { makeT } from "@/i18n/translate";

/* The public home is built in Phase 2 (city selector, search, featured businesses and events). Until then it says
   what Hamkhuneh is and lets people join. No invented businesses, events or numbers. */
export default async function Home({ params }: { params: Promise<{ locale: string }> }) {
  const { locale: l } = await params;
  const locale = isLocale(l) ? l : "en";
  const t = makeT(locale);
  const doors = [
    { tone: "firuzeh" as const, title: t("home.door.businesses.title"), body: t("home.door.businesses.body") },
    { tone: "lajvard" as const, title: t("home.door.pros.title"), body: t("home.door.pros.body") },
    { tone: "brand" as const, title: t("home.door.events.title"), body: t("home.door.events.body") },
  ];
  return (
    <>
      <section className="hk-home-hero">
        <GirihPattern opacity={0.12} />
        <div className="hk-wrap" style={{ position: "relative" }}>
          <h1 className="hk-display">{t("home.hero.title")}</h1>
          <p>{t("home.hero.body")}</p>
          <div className="hk-home-cta">
            <ButtonLink href={`/${locale}/sign-up`} variant="primary" size="lg">
              {t("home.hero.join")}
            </ButtonLink>
            <ButtonLink href={`/${locale}/sign-in`} variant="light" size="lg">
              {t("chrome.signIn")}
            </ButtonLink>
          </div>
        </div>
      </section>
      <section className="hk-wrap hk-home-section">
        <SectionHead eyebrow={t("home.doors.eyebrow")} title={t("home.doors.title")} />
        <div className="hk-doors">
          {doors.map((d) => (
            <article key={d.tone} className="hk-card hk-door">
              <ArchImage tone={d.tone} height={150} />
              <div className="hk-card-body">
                <h3 className="hk-card-title">{d.title}</h3>
                <p>{d.body}</p>
                <span className="hk-soon">{t("home.door.soon")}</span>
              </div>
            </article>
          ))}
        </div>
      </section>
      <section className="hk-hero" aria-labelledby="slogan">
        <GirihPattern opacity={0.1} />
        <div className="hk-wrap" style={{ position: "relative", paddingBlock: 56, textAlign: "center" }}>
          <div className="hk-row" style={{ justifyContent: "center", gap: 16, marginBottom: 24 }} aria-hidden="true">
            {(["brand", "firuzeh", "zafaran", "lajvard"] as const).map((tone) => (
              <div key={tone} style={{ width: 64 }}>
                <ArchImage tone={tone} height={84} />
              </div>
            ))}
          </div>
          <p id="slogan" className="hk-slogan" lang="fa" dir="rtl" style={{ fontSize: "clamp(26px, 4vw, 40px)" }}>
            ایران خونه‌ی ماست و ما همه <em>هم‌خونه‌ایم!</em>
          </p>
          {locale === "en" ? (
            <p className="hk-slogan-en" style={{ fontSize: 16, marginTop: 8 }}>
              Iran is our home, and we are all housemates.
            </p>
          ) : null}
        </div>
      </section>
    </>
  );
}
