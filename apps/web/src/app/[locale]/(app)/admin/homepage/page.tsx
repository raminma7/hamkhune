"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { OnOffBadge, SelectField, useAction } from "@/components/kit";
import { Alert, Empty, Loading } from "@/components/states";
import { Badge, Button, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type HomepageAdmin, type PublicCityRow, type PublicCountry, type SearchStatus, type SectionRow } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";

/* The home page's sections (on/off and order), the cities in "Popular cities", and the search index. The sections
   themselves only ever show real, published content. */
export default function HomepageAdminPage() {
  const { t, locale } = useI18n();
  const { can } = useSession();
  const data = useData<HomepageAdmin>(can("homepage.manage") ? "/admin/homepage" : null);
  const [rows, setRows] = useState<SectionRow[] | null>(null);
  const [cities, setCities] = useState<HomepageAdmin["cities"] | null>(null);
  const sections = useAction();
  const cityAct = useAction();

  useEffect(() => {
    if (data.data) {
      setRows(data.data.sections.filter((s) => !s.fixed));
      setCities(data.data.cities);
    }
  }, [data.data]);

  const move = (i: number, by: -1 | 1) => {
    if (!rows) return;
    const next = [...rows];
    const j = i + by;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    setRows(next);
  };
  const saveSections = async () => {
    if (!rows) return;
    const ok = await sections.run(() => api.put<HomepageAdmin>("/admin/homepage/sections", { sections: rows.map((r) => ({ key: r.key, enabled: r.enabled })) }).then(data.setData), t("homepage.saved"));
    if (!ok) await data.reload();
  };
  const saveCities = async (ids: string[]) => {
    await cityAct.run(() => api.put<HomepageAdmin>("/admin/homepage/cities", { city_ids: ids }).then(data.setData), t("homepage.citiesSaved"));
  };

  if (!can("homepage.manage")) return <SearchIndex />;
  return (
    <>
      <SectionHead as="h1" eyebrow={t("admin.title")} title={t("homepage.title")} />
      <p className="hk-muted">
        {t("homepage.desc")}{" "}
        <Link className="hk-textlink" href={`/${locale}`} target="_blank">
          {t("homepage.view")}
        </Link>
      </p>
      {data.error ? <Alert tone="danger">{errorText(data.error, t)}</Alert> : null}
      {!rows && !data.error ? <Loading rows={5} /> : null}

      {rows ? (
        <section className="hk-panel" aria-labelledby="hp-sections">
          <h2 id="hp-sections">{t("homepage.sections")}</h2>
          <p className="hk-panel-desc">{t("homepage.sectionsDesc")}</p>
          {sections.notice ? <Alert tone="success">{sections.notice}</Alert> : null}
          {sections.error ? <Alert tone="danger">{errorText(sections.error, t)}</Alert> : null}
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("homepage.position")}</th>
                  <th scope="col">{t("homepage.section")}</th>
                  <th scope="col">{t("common.status")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>—</td>
                  <td>
                    <strong>{t("home.section.places")}</strong>
                    <span className="hk-cell-sub">{t("homepage.fixed")}</span>
                  </td>
                  <td>
                    <OnOffBadge on onLabel={t("homepage.shown")} />
                  </td>
                  <td />
                </tr>
                {rows.map((r, i) => {
                  const name = t(`home.section.${r.key}`);
                  return (
                    <tr key={r.key} data-section={r.key}>
                      <td>{i + 1}</td>
                      <td>
                        <strong>{name}</strong>
                        {r.feature ? <span className="hk-cell-sub">{t("homepage.belongsTo", { feature: t(`feature.${r.feature}`) })}</span> : null}
                      </td>
                      <td>
                        <OnOffBadge on={r.enabled} onLabel={t("homepage.shown")} offLabel={t("homepage.hidden")} />
                      </td>
                      <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                        <Button variant="ghost" size="sm" icon="down" className="hk-flip-v" disabled={i === 0} onClick={() => move(i, -1)} aria-label={t("homepage.moveUp", { name })}>
                          <span className="hk-sr">{t("homepage.moveUp", { name })}</span>
                        </Button>
                        <Button variant="ghost" size="sm" icon="down" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label={t("homepage.moveDown", { name })}>
                          <span className="hk-sr">{t("homepage.moveDown", { name })}</span>
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setRows(rows.map((x) => (x.key === r.key ? { ...x, enabled: !x.enabled } : x)))}
                          aria-label={`${r.enabled ? t("homepage.hide") : t("homepage.show")}: ${name}`}
                        >
                          {r.enabled ? t("homepage.hide") : t("homepage.show")}
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="hk-row">
            <Button busy={sections.busy} onClick={() => void saveSections()}>
              {t("homepage.saveSections")}
            </Button>
            <Button variant="ghost" onClick={() => data.data && setRows(data.data.sections.filter((s) => !s.fixed))}>
              {t("homepage.undo")}
            </Button>
          </div>
        </section>
      ) : null}

      {cities ? <CityPicker cities={cities} busy={cityAct.busy} notice={cityAct.notice} error={cityAct.error} onSave={saveCities} /> : null}
      {can("search.manage") ? <SearchIndex /> : null}
    </>
  );
}

function CityPicker({ cities, busy, notice, error, onSave }: { cities: HomepageAdmin["cities"]; busy: boolean; notice: string | null; error: unknown; onSave: (ids: string[]) => Promise<void> }) {
  const { t, locale } = useI18n();
  const countries = useData<PublicCountry[]>("/geo/countries");
  const [country, setCountry] = useState("");
  const [city, setCity] = useState("");
  const options = useData<PublicCityRow[]>(country ? `/geo/countries/${country}/cities` : null);
  const ids = cities.map((c) => c.id);
  const move = (i: number, by: -1 | 1) => {
    const next = [...ids];
    const j = i + by;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j], next[i]];
    void onSave(next);
  };
  return (
    <section className="hk-panel" aria-labelledby="hp-cities">
      <h2 id="hp-cities">{t("home.section.popular_cities")}</h2>
      <p className="hk-panel-desc">{t("homepage.citiesDesc")}</p>
      {notice ? <Alert tone="success">{notice}</Alert> : null}
      {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
      {cities.length ? (
        <ol className="hk-orderlist">
          {cities.map((c, i) => {
            const name = localName(c, locale);
            return (
              <li key={c.id}>
                <span>
                  <strong>{name}</strong> <span className="hk-muted">{localName({ name_en: c.country_name_en, name_fa: c.country_name_fa }, locale)}</span>{" "}
                  {!c.visible ? (
                    <Badge tone="danger" dot>
                      {t("homepage.cityHidden")}
                    </Badge>
                  ) : null}
                </span>
                <span className="hk-row" style={{ gap: 4 }}>
                  <Button variant="ghost" size="sm" icon="down" className="hk-flip-v" disabled={i === 0 || busy} onClick={() => move(i, -1)} aria-label={t("homepage.moveUp", { name })}>
                    <span className="hk-sr">{t("homepage.moveUp", { name })}</span>
                  </Button>
                  <Button variant="ghost" size="sm" icon="down" disabled={i === cities.length - 1 || busy} onClick={() => move(i, 1)} aria-label={t("homepage.moveDown", { name })}>
                    <span className="hk-sr">{t("homepage.moveDown", { name })}</span>
                  </Button>
                  <Button variant="secondary" size="sm" disabled={busy} onClick={() => void onSave(ids.filter((x) => x !== c.id))} aria-label={`${t("common.remove")}: ${name}`}>
                    {t("common.remove")}
                  </Button>
                </span>
              </li>
            );
          })}
        </ol>
      ) : (
        <Empty title={t("homepage.noCities")} tone="lajvard" />
      )}
      <div className="hk-row" style={{ alignItems: "flex-end" }}>
        <SelectField label={t("place.country")} value={country} onChange={(v) => (setCountry(v), setCity(""))}>
          <option value="">{t("place.chooseCountry")}</option>
          {(countries.data ?? []).map((c) => (
            <option key={c.code} value={c.code}>
              {localName(c, locale)}
            </option>
          ))}
        </SelectField>
        <SelectField label={t("place.city")} value={city} onChange={setCity}>
          <option value="">{t("place.chooseCity")}</option>
          {(options.data ?? [])
            .filter((c) => !ids.includes(c.id))
            .map((c) => (
              <option key={c.id} value={c.id}>
                {localName(c, locale)}
              </option>
            ))}
        </SelectField>
        <Button icon="plus" variant="secondary" disabled={!city || busy} onClick={() => void onSave([...ids, city]).then(() => setCity(""))}>
          {t("homepage.addCity")}
        </Button>
      </div>
    </section>
  );
}

function SearchIndex() {
  const { t, dateTime } = useI18n();
  const status = useData<SearchStatus>("/admin/search");
  const act = useAction();
  return (
    <section className="hk-panel" aria-labelledby="hp-search">
      <h2 id="hp-search">{t("homepage.search")}</h2>
      <p className="hk-panel-desc">{t("homepage.searchDesc")}</p>
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      {act.error ? <Alert tone="danger">{errorText(act.error, t)}</Alert> : null}
      {status.data ? (
        <dl className="hk-dl">
          {status.data.kinds.map((k) => (
            <div key={k.kind} style={{ display: "contents" }}>
              <dt>{t(`search.kind.${k.kind}`)}</dt>
              <dd>{t("homepage.documents", { count: k.documents })}</dd>
            </div>
          ))}
          <dt>{t("homepage.updated")}</dt>
          <dd>{status.data.updated_at ? dateTime(status.data.updated_at) : "—"}</dd>
        </dl>
      ) : (
        <Loading rows={2} />
      )}
      <div className="hk-row">
        <Button variant="secondary" icon="search" busy={act.busy} onClick={() => void act.run(() => api.post<SearchStatus>("/admin/search/reindex").then(status.setData), t("homepage.reindexed"))}>
          {t("homepage.reindex")}
        </Button>
      </div>
    </section>
  );
}
