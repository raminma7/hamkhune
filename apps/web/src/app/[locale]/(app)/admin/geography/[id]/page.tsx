"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { CountryFields, countryBody, type CountryDraft } from "@/components/geo";
import { Check, FormDialog, OnOffBadge, SelectField, useAction } from "@/components/kit";
import { Alert, ConfirmDialog, Loading, Pager } from "@/components/states";
import { Button, Field, SearchBar, SectionHead } from "@/components/ui";
import { useI18n } from "@/i18n/client";
import { api, ApiError, type City, type Country, type Page, type Region, type Timezone } from "@/lib/api";
import { errorText, fieldError } from "@/lib/errors";
import { localName } from "@/lib/names";
import { useData } from "@/lib/use-data";

type RegionDraft = { id?: string; code: string; name_en: string; name_fa: string; enabled: boolean; sort_order: string };
type CityDraft = {
  id?: string;
  slug: string;
  name_en: string;
  name_fa: string;
  region_id: string;
  timezone: string;
  latitude: string;
  longitude: string;
  enabled: boolean;
  sort_order: string;
};
type Deleting = { kind: "country" | "region" | "city"; id: string; name: string };

const num = (v: string) => (v.trim() === "" ? null : Number(v));

function FormError({ error }: { error: unknown }) {
  const { t } = useI18n();
  if (!error || (error instanceof ApiError && error.field)) return null;
  return <Alert tone="danger">{errorText(error, t)}</Alert>;
}

export default function CountryPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { t, locale, number } = useI18n();
  const country = useData<Country>(`/admin/geo/countries/${id}`);
  const regions = useData<Region[]>(`/admin/geo/countries/${id}/regions`);
  const timezones = useData<Timezone[]>("/timezones");
  const [q, setQ] = useState("");
  const [regionFilter, setRegionFilter] = useState("");
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ page: String(page), size: "50" });
  if (q) params.set("q", q);
  if (regionFilter) params.set("region", regionFilter);
  const cities = useData<Page<City>>(`/admin/geo/countries/${id}/cities?${params}`);

  const [edit, setEdit] = useState<CountryDraft | null>(null);
  const [region, setRegion] = useState<RegionDraft | null>(null);
  const [city, setCity] = useState<CityDraft | null>(null);
  const [deleting, setDeleting] = useState<Deleting | null>(null);
  const act = useAction();
  const dialogAct = useAction();

  useEffect(() => {
    const c = country.data;
    if (c && !edit)
      setEdit({
        code: c.code,
        name_en: c.name_en,
        name_fa: c.name_fa,
        enabled: c.enabled,
        sort_order: String(c.sort_order),
        default_currency_id: c.default_currency_id ?? "",
        default_timezone: c.default_timezone ?? "",
      });
  }, [country.data, edit]);

  const saveCountry = async () => {
    if (!edit) return;
    const ok = await act.run(async () => country.setData(await api.patch<Country>(`/admin/geo/countries/${id}`, countryBody(edit))), t("geo.countrySaved"));
    if (ok) await regions.reload();
  };

  const saveRegion = async () => {
    if (!region) return;
    const body = { code: region.code, name_en: region.name_en, name_fa: region.name_fa, enabled: region.enabled, sort_order: Number(region.sort_order) || 0 };
    const ok = await dialogAct.run(() => (region.id ? api.patch(`/admin/geo/regions/${region.id}`, body) : api.post(`/admin/geo/countries/${id}/regions`, body)));
    if (ok) {
      act.setNotice(region.id ? t("geo.regionSaved") : t("geo.regionCreated"));
      setRegion(null);
      await Promise.all([regions.reload(), cities.reload(), country.reload()]);
    }
  };

  const saveCity = async () => {
    if (!city) return;
    const body = {
      slug: city.slug,
      name_en: city.name_en,
      name_fa: city.name_fa,
      region_id: city.region_id || null,
      timezone: city.timezone || null,
      latitude: num(city.latitude),
      longitude: num(city.longitude),
      enabled: city.enabled,
      sort_order: Number(city.sort_order) || 0,
    };
    const ok = await dialogAct.run(() => (city.id ? api.patch(`/admin/geo/cities/${city.id}`, body) : api.post(`/admin/geo/countries/${id}/cities`, body)));
    if (ok) {
      act.setNotice(city.id ? t("geo.citySaved") : t("geo.cityCreated"));
      setCity(null);
      await Promise.all([regions.reload(), cities.reload(), country.reload()]);
    }
  };

  const remove = async () => {
    if (!deleting) return;
    const path = deleting.kind === "country" ? `/admin/geo/countries/${deleting.id}` : deleting.kind === "region" ? `/admin/geo/regions/${deleting.id}` : `/admin/geo/cities/${deleting.id}`;
    const ok = await act.run(() => api.del(path), t("geo.deleted"));
    setDeleting(null);
    if (!ok) return;
    if (deleting.kind === "country") router.push(`/${locale}/admin/geography`);
    else await Promise.all([regions.reload(), cities.reload(), country.reload()]);
  };

  const regionName = (rid: string | null) => localName((regions.data ?? []).find((r) => r.id === rid), locale);

  if (country.error) return <Alert tone="danger">{errorText(country.error, t)}</Alert>;
  if (!country.data || !edit) return <Loading rows={4} />;
  const c = country.data;

  return (
    <>
      <SectionHead
        as="h1"
        eyebrow={
          <Link className="hk-textlink" href={`/${locale}/admin/geography`}>
            {t("geo.title")}
          </Link>
        }
        title={<bdi>{localName(c, locale)}</bdi>}
      />
      {act.notice ? <Alert tone="success">{act.notice}</Alert> : null}
      <FormError error={act.error} />
      {!c.enabled ? <Alert tone="info">{t("geo.hiddenBody")}</Alert> : null}

      <form
        className="hk-panel"
        noValidate
        aria-labelledby="country-h"
        onSubmit={(e) => {
          e.preventDefault();
          void saveCountry();
        }}
      >
        <div className="hk-row">
          <h2 id="country-h">{t("geo.countryDetails")}</h2>
          <span className="hk-mono">{c.code}</span>
          <span className="hk-row-end">
            <OnOffBadge on={c.enabled} />
          </span>
        </div>
        <CountryFields draft={edit} setDraft={setEdit} error={act.error} isNew={false} />
        <div className="hk-row">
          <Button type="submit" busy={act.busy}>
            {t("common.save")}
          </Button>
          <Button variant="ghost" icon="x" onClick={() => setDeleting({ kind: "country", id: c.id, name: localName(c, locale) })}>
            {t("common.delete")}
          </Button>
        </div>
      </form>

      <section className="hk-panel" aria-labelledby="regions-h">
        <div className="hk-row">
          <h2 id="regions-h">{t("geo.regions")}</h2>
          <Button className="hk-row-end" size="sm" variant="secondary" icon="plus" onClick={() => (dialogAct.setError(null), setRegion({ code: "", name_en: "", name_fa: "", enabled: true, sort_order: "0" }))}>
            {t("geo.newRegion")}
          </Button>
        </div>
        <p className="hk-panel-desc">{t("geo.regionsDesc")}</p>
        {regions.data && regions.data.length === 0 ? <p className="hk-muted">{t("geo.noRegions")}</p> : null}
        {regions.data && regions.data.length > 0 ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("geo.region")}</th>
                  <th scope="col">{t("geo.code")}</th>
                  <th scope="col">{t("geo.cities")}</th>
                  <th scope="col">{t("common.status")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {regions.data.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <bdi>{localName(r, locale)}</bdi>
                    </td>
                    <td className="hk-mono">{r.code || "—"}</td>
                    <td>{number(r.cities)}</td>
                    <td>
                      <OnOffBadge on={r.enabled} />
                    </td>
                    <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                      <Button
                        variant="ghost"
                        size="sm"
                        icon="edit"
                        onClick={() => (dialogAct.setError(null), setRegion({ id: r.id, code: r.code, name_en: r.name_en, name_fa: r.name_fa, enabled: r.enabled, sort_order: String(r.sort_order) }))}
                      >
                        {t("common.edit")}
                      </Button>
                      <Button variant="ghost" size="sm" icon="x" onClick={() => setDeleting({ kind: "region", id: r.id, name: localName(r, locale) })}>
                        {t("common.delete")}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

      <section className="hk-panel" aria-labelledby="cities-h">
        <div className="hk-row">
          <h2 id="cities-h">{t("geo.cities")}</h2>
          <Button
            className="hk-row-end"
            size="sm"
            variant="secondary"
            icon="plus"
            onClick={() => (dialogAct.setError(null), setCity({ slug: "", name_en: "", name_fa: "", region_id: regionFilter, timezone: c.default_timezone ?? "", latitude: "", longitude: "", enabled: true, sort_order: "0" }))}
          >
            {t("geo.newCity")}
          </Button>
        </div>
        <div className="hk-row" style={{ alignItems: "flex-end" }}>
          <div style={{ flex: "1 1 260px" }}>
            <SearchBar placeholder={t("geo.searchCities")} button={t("common.search")} onSubmit={(v) => (setQ(v.trim()), setPage(1))} />
          </div>
          {regions.data && regions.data.length > 0 ? (
            <SelectField label={t("geo.region")} value={regionFilter} onChange={(v) => (setRegionFilter(v), setPage(1))}>
              <option value="">{t("common.all")}</option>
              {regions.data.map((r) => (
                <option key={r.id} value={r.id}>
                  {localName(r, locale)}
                </option>
              ))}
            </SelectField>
          ) : null}
        </div>
        {cities.error ? <Alert tone="danger">{errorText(cities.error, t)}</Alert> : null}
        {cities.loading && !cities.data ? <Loading rows={3} /> : null}
        {cities.data && cities.data.items.length === 0 ? <p className="hk-muted">{q ? t("common.noResults") : t("geo.noCities")}</p> : null}
        {cities.data && cities.data.items.length > 0 ? (
          <div className="hk-table-wrap">
            <table className="hk-table">
              <thead>
                <tr>
                  <th scope="col">{t("geo.city")}</th>
                  <th scope="col">{t("geo.region")}</th>
                  <th scope="col">{t("geo.slug")}</th>
                  <th scope="col">{t("geo.timezone")}</th>
                  <th scope="col">{t("common.status")}</th>
                  <th scope="col">
                    <span className="hk-sr">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {cities.data.items.map((x) => (
                  <tr key={x.id}>
                    <td>
                      <bdi>{localName(x, locale)}</bdi>
                      <span className="hk-cell-sub">
                        <bdi>{locale === "fa" ? x.name_en : x.name_fa}</bdi>
                      </span>
                    </td>
                    <td>{x.region_id ? <bdi>{regionName(x.region_id)}</bdi> : "—"}</td>
                    <td className="hk-mono">{x.slug}</td>
                    <td className="hk-mono">{x.timezone ?? "—"}</td>
                    <td>
                      <OnOffBadge on={x.enabled} />
                    </td>
                    <td style={{ textAlign: "end", whiteSpace: "nowrap" }}>
                      <Button
                        variant="ghost"
                        size="sm"
                        icon="edit"
                        onClick={() => (
                          dialogAct.setError(null),
                          setCity({
                            id: x.id,
                            slug: x.slug,
                            name_en: x.name_en,
                            name_fa: x.name_fa,
                            region_id: x.region_id ?? "",
                            timezone: x.timezone ?? "",
                            latitude: x.latitude == null ? "" : String(x.latitude),
                            longitude: x.longitude == null ? "" : String(x.longitude),
                            enabled: x.enabled,
                            sort_order: String(x.sort_order),
                          })
                        )}
                      >
                        {t("common.edit")}
                      </Button>
                      <Button variant="ghost" size="sm" icon="x" onClick={() => setDeleting({ kind: "city", id: x.id, name: localName(x, locale) })}>
                        {t("common.delete")}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {cities.data ? <Pager page={page} size={cities.data.size} total={cities.data.total} onPage={setPage} /> : null}
      </section>

      <FormDialog open={!!region} title={region?.id ? t("geo.editRegion") : t("geo.newRegion")} submit={t("common.save")} busy={dialogAct.busy} onSubmit={() => void saveRegion()} onClose={() => setRegion(null)}>
        <FormError error={dialogAct.error} />
        {region ? (
          <>
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("common.nameFa")} lang="fa" dir="rtl" value={region.name_fa} required maxLength={120} onChange={(e) => setRegion({ ...region, name_fa: e.target.value })} error={fieldError(dialogAct.error, "name_fa", t)} />
              <Field label={t("common.nameEn")} lang="en" dir="ltr" value={region.name_en} required maxLength={120} onChange={(e) => setRegion({ ...region, name_en: e.target.value })} error={fieldError(dialogAct.error, "name_en", t)} />
            </div>
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("geo.regionCode")} help={t("common.optional")} dir="ltr" value={region.code} maxLength={16} onChange={(e) => setRegion({ ...region, code: e.target.value })} error={fieldError(dialogAct.error, "code", t)} />
              <Field label={t("geo.sortOrder")} type="number" dir="ltr" value={region.sort_order} onChange={(e) => setRegion({ ...region, sort_order: e.target.value })} />
            </div>
            <Check label={t("geo.enabledLabel")} checked={region.enabled} onChange={(v) => setRegion({ ...region, enabled: v })} />
          </>
        ) : null}
      </FormDialog>

      <FormDialog open={!!city} title={city?.id ? t("geo.editCity") : t("geo.newCity")} submit={t("common.save")} busy={dialogAct.busy} onSubmit={() => void saveCity()} onClose={() => setCity(null)}>
        <FormError error={dialogAct.error} />
        {city ? (
          <>
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("common.nameFa")} lang="fa" dir="rtl" value={city.name_fa} required maxLength={120} onChange={(e) => setCity({ ...city, name_fa: e.target.value })} error={fieldError(dialogAct.error, "name_fa", t)} />
              <Field label={t("common.nameEn")} lang="en" dir="ltr" value={city.name_en} required maxLength={120} onChange={(e) => setCity({ ...city, name_en: e.target.value })} error={fieldError(dialogAct.error, "name_en", t)} />
            </div>
            <Field
              label={t("geo.slug")}
              help={t("geo.slugHelp")}
              dir="ltr"
              value={city.slug}
              required
              maxLength={80}
              onChange={(e) => setCity({ ...city, slug: e.target.value.toLowerCase() })}
              error={fieldError(dialogAct.error, "slug", t)}
            />
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <SelectField label={t("geo.region")} value={city.region_id} onChange={(v) => setCity({ ...city, region_id: v })} error={fieldError(dialogAct.error, "region_id", t)}>
                <option value="">{t("common.none")}</option>
                {(regions.data ?? []).map((r) => (
                  <option key={r.id} value={r.id}>
                    {localName(r, locale)}
                  </option>
                ))}
              </SelectField>
              <SelectField label={t("geo.timezone")} value={city.timezone} onChange={(v) => setCity({ ...city, timezone: v })} error={fieldError(dialogAct.error, "timezone", t)}>
                <option value="">{t("common.none")}</option>
                {(timezones.data ?? []).map((z) => (
                  <option key={z.name} value={z.name}>
                    {z.name}
                  </option>
                ))}
              </SelectField>
            </div>
            <div className="hk-row" style={{ alignItems: "flex-start" }}>
              <Field label={t("geo.latitude")} help={t("common.optional")} type="number" step="any" dir="ltr" value={city.latitude} onChange={(e) => setCity({ ...city, latitude: e.target.value })} error={fieldError(dialogAct.error, "latitude", t)} />
              <Field label={t("geo.longitude")} help={t("common.optional")} type="number" step="any" dir="ltr" value={city.longitude} onChange={(e) => setCity({ ...city, longitude: e.target.value })} error={fieldError(dialogAct.error, "longitude", t)} />
              <Field label={t("geo.sortOrder")} type="number" dir="ltr" value={city.sort_order} onChange={(e) => setCity({ ...city, sort_order: e.target.value })} />
            </div>
            <Check label={t("geo.enabledLabel")} checked={city.enabled} onChange={(v) => setCity({ ...city, enabled: v })} />
          </>
        ) : null}
      </FormDialog>

      <ConfirmDialog open={!!deleting} title={t("geo.deleteTitle")} confirm={t("common.delete")} busy={act.busy} onConfirm={() => void remove()} onCancel={() => setDeleting(null)}>
        <p>{deleting ? t("geo.deleteBody", { name: deleting.name }) : null}</p>
      </ConfirmDialog>
    </>
  );
}
