"use client";

import Link from "next/link";
import { DateRange } from "@/components/date-picker";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";

import { ResultRow, SearchBox } from "@/components/discovery";
import { SelectField } from "@/components/kit";
import { MapView } from "@/components/map-view";
import { Alert, Empty, Loading, Pager } from "@/components/states";
import { Button, Chip } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, type CategoryNode,
  type EventCategory, type PublicCityRow, type PublicCountry, type PublicCountryPage, type SearchResponse } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { languageName } from "@/lib/hours";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

const SIZE = 20;
const RADII = [5, 10, 25, 50, 100];
const SORTS = ["relevance", "newest", "name", "date", "distance"] as const;
// Business filters (only with kind=business): category, open now, verified, offers, language, in person or online.
const BIZ_KEYS = ["category", "open_now", "verified", "offers", "lang", "mode"];
// Event filters (only with kind=event): category, free or paid, a seasonal collection, verified organizers.
const EVENT_KEYS = ["category", "price", "collection", "verified"];
const KIND_KEYS = Array.from(new Set([...BIZ_KEYS, ...EVENT_KEYS]));
const LANGS = ["fa", "en"];
const MODES = ["physical", "online"];

export default function SearchPage() {
  return (
    <Suspense fallback={<Loading rows={4} />}>
      <Search />
    </Suspense>
  );
}

/* Search and filters. Everything lives in the address (q, kind, country, region, city, dates, distance, sort, page),
   so results can be shared and the back button works. Exploring a place here never changes the saved one. */
function Search() {
  const { t, locale, number } = useI18n();
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const q = sp.get("q") ?? "";
  const country = sp.get("country")?.toUpperCase() ?? "";
  const region = sp.get("region") ?? "";
  const city = sp.get("city") ?? "";
  const kind = sp.get("kind") ?? "";
  const sort = (SORTS as readonly string[]).includes(sp.get("sort") ?? "") ? (sp.get("sort") as string) : "relevance";
  const page = Math.max(1, Number(sp.get("page")) || 1);
  const lat = sp.get("lat");
  const lng = sp.get("lng");
  const radius = sp.get("radius_km") ?? "";
  const dateFrom = sp.get("date_from") ?? "";
  const dateTo = sp.get("date_to") ?? "";
  const [showMap, setShowMap] = useState(false);
  const [locating, setLocating] = useState(false);
  const [locError, setLocError] = useState<string | null>(null);

  const set = (changes: Record<string, string | null>, keepPage = false) => {
    const next = new URLSearchParams(sp.toString());
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!keepPage) next.delete("page");
    router.push(`${pathname}${next.size ? `?${next}` : ""}`, { scroll: false });
  };

  const apiQuery = useMemo(() => {
    const p = new URLSearchParams({ locale, size: String(SIZE), page: String(page), sort });
    for (const k of ["q", "kind", "country", "region", "city", "date_from", "date_to", "lat", "lng", "radius_km", ...KIND_KEYS]) {
      const v = sp.get(k);
      if (v) p.set(k, k === "country" ? v.toUpperCase() : v);
    }
    return p.toString();
  }, [sp, locale, page, sort]);

  const res = useData<SearchResponse>(`/search?${apiQuery}&track=1`);
  const biz = kind === "business";
  const categories = useData<{ items: CategoryNode[] }>(biz ? "/directory/categories" : null);
  const evt = kind === "event";
  const eventCats = useData<{ items: EventCategory[] }>(evt ? "/events/categories" : null);
  const flag = (k: string) => sp.get(k) === "true";
  const countries = useData<PublicCountry[]>("/geo/countries");
  const countryPage = useData<PublicCountryPage>(country ? `/geo/countries/${country}` : null);
  const cities = useData<PublicCityRow[]>(country ? `/geo/countries/${country}/cities${region ? `?region=${region}` : ""}` : null);

  const countryRow = countries.data?.find((c) => c.code === country) ?? null;
  const cityRow = cities.data?.find((c) => c.id === city) ?? null;
  const placeLabel = cityRow ? localName(cityRow, locale) : countryRow ? localName(countryRow, locale) : null;
  const kinds = res.data?.kinds ?? [];
  const dated = kinds.includes("event");
  const near = !!(lat && lng);

  // "Near me": only after the visitor presses the button; the position stays in this address, nowhere else.
  const nearMe = () => {
    setLocError(null);
    if (!("geolocation" in navigator)) return setLocError(t("place.locate.unavailable"));
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false);
        set({ lat: pos.coords.latitude.toFixed(4), lng: pos.coords.longitude.toFixed(4), radius_km: radius || "25", sort: "distance" });
      },
      () => {
        setLocating(false);
        setLocError(t("place.locate.denied"));
      },
      { timeout: 10000, maximumAge: 600000 },
    );
  };

  const mapQuery = useMemo(() => {
    const p = new URLSearchParams();
    if (country) p.set("country", country);
    if (city) p.set("city", city);
    if (kind) p.set("kind", kind);
    return p.toString();
  }, [country, city, kind]);

  const title = q ? t("search.titleFor", { q }) : placeLabel ? t("search.titleIn", { place: placeLabel }) : t("search.title");

  return (
    <div className="hk-searchpage">
      <div className="hk-searchbar-band">
        <div className="hk-wrap">
          <SearchBox defaultValue={q} scope={{ country: country || null, cityId: city || null, label: placeLabel }} canChangePlace={false} />
        </div>
      </div>
      <div className="hk-wrap hk-results-layout">
        <aside className="hk-filters" aria-label={t("search.filters")}>
          <div className="hk-filters-head">
            <h2>{t("search.filters")}</h2>
            <button type="button" className="hk-textlink" onClick={() => router.push(`${pathname}${q ? `?q=${encodeURIComponent(q)}` : ""}`)}>
              {t("search.clear")}
            </button>
          </div>

          <fieldset className="hk-filter">
            <legend>{t("search.filter.kind")}</legend>
            <div className="hk-row" style={{ gap: 6 }}>
              <Chip active={!kind} onClick={() => set({ kind: null, ...Object.fromEntries(KIND_KEYS.map((b) => [b, null])) })}>
                {t("search.kind.all")}
              </Chip>
              {kinds.map((k) => (
                <Chip key={k} active={kind === k} count={res.data ? number(res.data.facets[k] ?? 0) : undefined} onClick={() => set({ kind: kind === k ? null : k, ...Object.fromEntries(KIND_KEYS.map((b) => [b, null])) })}>
                  {t(`search.kind.${k}`)}
                </Chip>
              ))}
            </div>
          </fieldset>

          <fieldset className="hk-filter">
            <legend>{t("search.filter.place")}</legend>
            <SelectField label={t("place.country")} value={country} onChange={(v) => set({ country: v || null, region: null, city: null })}>
              <option value="">{t("place.anyCountry")}</option>
              {(countries.data ?? []).map((c) => (
                <option key={c.code} value={c.code}>
                  {localName(c, locale)}
                </option>
              ))}
            </SelectField>
            {country && (countryPage.data?.regions.length ?? 0) > 0 ? (
              <SelectField label={t("place.region")} value={region} onChange={(v) => set({ region: v || null, city: null })}>
                <option value="">{t("place.anyRegion")}</option>
                {countryPage.data!.regions.map((r) => (
                  <option key={r.id} value={r.id}>
                    {localName(r, locale)}
                  </option>
                ))}
              </SelectField>
            ) : null}
            {country ? (
              <SelectField label={t("place.city")} value={city} onChange={(v) => set({ city: v || null })}>
                <option value="">{t("place.anyCity")}</option>
                {(cities.data ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {localName(c, locale)}
                  </option>
                ))}
              </SelectField>
            ) : null}
          </fieldset>

          <fieldset className="hk-filter">
            <legend>{t("search.filter.distance")}</legend>
            {near ? (
              <>
                <div className="hk-row" style={{ gap: 6 }}>
                  {RADII.map((r) => (
                    <Chip key={r} active={radius === String(r)} onClick={() => set({ radius_km: String(r) })}>
                      {t("search.km", { n: r })}
                    </Chip>
                  ))}
                </div>
                <button type="button" className="hk-textlink" onClick={() => set({ lat: null, lng: null, radius_km: null, sort: sort === "distance" ? null : sort })}>
                  {t("search.nearOff")}
                </button>
              </>
            ) : (
              <>
                <p className="hk-muted hk-small">{t("search.nearNote")}</p>
                <Button variant="secondary" size="sm" icon="compass" busy={locating} onClick={nearMe}>
                  {t("search.nearMe")}
                </Button>
              </>
            )}
            {locError ? <p className="hk-muted hk-small" role="status">{locError}</p> : null}
          </fieldset>

          {biz ? (
            <>
              <fieldset className="hk-filter">
                <legend>{t("search.filter.category")}</legend>
                <SelectField label={t("search.filter.category")} value={sp.get("category") ?? ""} onChange={(v) => set({ category: v || null })}>
                  <option value="">{t("search.anyCategory")}</option>
                  {(categories.data?.items ?? []).map((c) => (
                    <optgroup key={c.id} label={localName(c, locale)}>
                      <option value={c.key}>{t("search.allIn", { category: localName(c, locale) })}</option>
                      {c.children.map((x) => (
                        <option key={x.id} value={x.key}>
                          {localName(x, locale)}
                        </option>
                      ))}
                    </optgroup>
                  ))}
                </SelectField>
              </fieldset>
              <fieldset className="hk-filter">
                <legend>{t("search.filter.language")}</legend>
                <div className="hk-row" style={{ gap: 6 }}>
                  {LANGS.map((x) => (
                    <Chip key={x} active={sp.get("lang") === x} onClick={() => set({ lang: sp.get("lang") === x ? null : x })}>
                      {x === "fa" ? t("biz.persianSpeaking") : languageName(x, locale)}
                    </Chip>
                  ))}
                </div>
              </fieldset>
              <fieldset className="hk-filter">
                <legend>{t("search.filter.business")}</legend>
                <div className="hk-row" style={{ gap: 6 }}>
                  <Chip active={flag("open_now")} icon="clock" onClick={() => set({ open_now: flag("open_now") ? null : "true" })}>
                    {t("biz.openNow")}
                  </Chip>
                  <Chip active={flag("verified")} icon="check" onClick={() => set({ verified: flag("verified") ? null : "true" })}>
                    {t("search.verified")}
                  </Chip>
                  <Chip active={flag("offers")} icon="sparkle" onClick={() => set({ offers: flag("offers") ? null : "true" })}>
                    {t("biz.hasOffer")}
                  </Chip>
                  {MODES.map((m) => (
                    <Chip key={m} active={sp.get("mode") === m} onClick={() => set({ mode: sp.get("mode") === m ? null : m })}>
                      {t(`search.mode.${m}`)}
                    </Chip>
                  ))}
                </div>
              </fieldset>
            </>
          ) : null}

          {evt ? (
            <>
              <fieldset className="hk-filter">
                <legend>{t("search.filter.category")}</legend>
                <SelectField label={t("search.filter.category")} value={sp.get("category") ?? ""} onChange={(v) => set({ category: v || null })}>
                  <option value="">{t("search.anyCategory")}</option>
                  {(eventCats.data?.items ?? []).map((c) => (
                    <option key={c.id} value={c.key}>
                      {localName(c, locale)}
                    </option>
                  ))}
                </SelectField>
              </fieldset>
              <fieldset className="hk-filter">
                <legend>{t("search.filter.price")}</legend>
                <div className="hk-row" style={{ gap: 6 }}>
                  {(["free", "paid"] as const).map((x) => (
                    <Chip key={x} active={sp.get("price") === x} onClick={() => set({ price: sp.get("price") === x ? null : x })}>
                      {t(`search.price.${x}`)}
                    </Chip>
                  ))}
                  <Chip active={flag("verified")} icon="check" onClick={() => set({ verified: flag("verified") ? null : "true" })}>
                    {t("event.verifiedOrganizer")}
                  </Chip>
                </div>
                {sp.get("collection") ? (
                  <button type="button" className="hk-textlink" onClick={() => set({ collection: null })}>
                    {t("search.collectionOff")}
                  </button>
                ) : null}
              </fieldset>
            </>
          ) : null}

          {dated ? (
            <fieldset className="hk-filter">
              <legend>{t("search.filter.dates")}</legend>
              <DateRange
                from={dateFrom}
                to={dateTo}
                labels={{ from: t("search.dateFrom"), to: t("search.dateTo") }}
                onChange={(f, x) => set({ date_from: f || null, date_to: x || null })}
              />
            </fieldset>
          ) : null}
        </aside>

        <section className="hk-results" aria-labelledby="results-title">
          <div className="hk-results-head">
            <div>
              <h1 id="results-title" className="hk-shead-title">
                {title}
              </h1>
              {res.data ? (
                <span className="hk-muted" role="status">
                  {t("search.count", { count: res.data.total })}
                </span>
              ) : null}
            </div>
            <div className="hk-row">
              <SelectField label={t("search.sort")} value={sort} onChange={(v) => set({ sort: v === "relevance" ? null : v })}>
                {SORTS.filter((s) => (s === "distance" ? near : s === "date" ? dated : true)).map((s) => (
                  <option key={s} value={s}>
                    {t(`search.sort.${s}`)}
                  </option>
                ))}
              </SelectField>
              <Button variant="secondary" size="sm" icon="map" aria-pressed={showMap} onClick={() => setShowMap((v) => !v)}>
                {showMap ? t("search.hideMap") : t("search.showMap")}
              </Button>
            </div>
          </div>

          {showMap ? <MapView query={mapQuery} height={360} list={false} /> : null}

          {res.error ? <Alert tone="danger">{errorText(res.error, t)}</Alert> : null}
          {res.loading && !res.data ? <Loading rows={4} /> : null}

          {res.data && res.data.sponsored.length ? (
            <div className="hk-sponsored" aria-label={t("search.sponsoredTitle")}>
              <span className="hk-sponsored-label">{t("search.sponsoredTitle")}</span>
              {res.data.sponsored.map((it) => (
                <ResultRow key={`s:${it.kind}:${it.id}`} item={it} locale={locale} kindLabel={t(`search.kind.${it.kind}`)} sponsoredLabel={t("search.sponsored")} verifiedLabel={t("search.verified")} />
              ))}
            </div>
          ) : null}

          {res.data && res.data.results.length ? (
            <div className="hk-result-list" aria-busy={res.loading}>
              {res.data.results.map((it) => (
                <div key={`${it.kind}:${it.id}`} onClickCapture={() => searchClick(res.data?.sid, it)} onAuxClick={() => searchClick(res.data?.sid, it)}>
                  <ResultRow
                    item={it}
                    locale={locale}
                    kindLabel={t(`search.kind.${it.kind}`)}
                    sponsoredLabel={t("search.sponsored")}
                    verifiedLabel={t("search.verified")}
                    distance={it.distance_km != null ? t("search.distance", { km: number(it.distance_km) }) : null}
                  />
                </div>
              ))}
            </div>
          ) : null}

          {res.data && !res.data.results.length ? <NoResults q={q} filtered={!!(kind || country || city || near || dateFrom || dateTo || BIZ_KEYS.some((k) => sp.get(k)))} onClear={() => router.push(`${pathname}${q ? `?q=${encodeURIComponent(q)}` : ""}`)} /> : null}

          {res.data ? <Pager page={page} size={SIZE} total={res.data.total} onPage={(p) => set({ page: String(p) }, true)} /> : null}
        </section>
      </div>
    </div>
  );
}

/** A click on a search result (for search conversion and the item's clicks from search). The search id is random and
    expires after 30 minutes; nothing about the visitor is sent. */
function searchClick(sid: string | null | undefined, it: { kind: string; id: string }) {
  if (!sid) return;
  void fetch("/api/search/click", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ sid, kind: it.kind, id: it.id }), keepalive: true }).catch(() => undefined);
}

function NoResults({ q, filtered, onClear }: { q: string; filtered: boolean; onClear: () => void }) {
  const { t, locale } = useI18n();
  const [sample, setSample] = useState<number | null>(null);
  useEffect(() => {
    // Is there anything at all yet? Then the advice is about the query; otherwise it says the platform is new.
    api.get<SearchResponse>("/search?size=1").then((r) => setSample(r.total), () => setSample(null));
  }, []);
  return (
    <Empty title={q ? t("search.empty.title", { q }) : t("search.empty.browse")} tone="lajvard">
      <p>{sample === 0 ? t("search.empty.new") : filtered ? t("search.empty.filtered") : t("search.empty.tips")}</p>
      <div className="hk-row" style={{ justifyContent: "center" }}>
        {filtered ? (
          <Button variant="secondary" size="sm" onClick={onClear}>
            {t("search.clear")}
          </Button>
        ) : null}
        <Link className="hk-textlink" href={`/${locale}/places`}>
          {t("home.allPlaces")}
        </Link>
      </div>
    </Empty>
  );
}
