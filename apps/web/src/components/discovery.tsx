"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";

import { useI18n } from "@/i18n/client";
import { api, ApiError, type PublicCity, type PublicCityRow, type PublicConfig, type PublicCountry, type SearchItem, type Suggestion, type User } from "@/lib/api";
import { errorText } from "@/lib/errors";
import { localName } from "@/lib/names";
import { placeValue, type SavedPlace } from "@/lib/place";
import { readPlace, savePlace, writePlace } from "@/lib/place-client";

import { BusinessRow } from "./business";
import { EventRow, OrganizerRow } from "./events";
import { SelectField } from "./kit";
import { Alert } from "./states";
import { Button, Icon } from "./ui";

/* ---------- choosing a place ---------- */

type Picked = { country: PublicCountry; city: (PublicCityRow | PublicCity) | null };

/** Country, then city (optional). "save" keeps the choice on the device and the account; "explore" only opens the
 *  place's page. "Use my location" asks the browser only after the visitor presses it, and the IP option is offered
 *  only when the administrator has switched it on. */
export function PlacePicker({ open, onClose, mode = "save", onSaved }: { open: boolean; onClose: () => void; mode?: "save" | "explore"; onSaved?: () => void }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [countries, setCountries] = useState<PublicCountry[] | null>(null);
  const [cities, setCities] = useState<PublicCityRow[] | null>(null);
  const [country, setCountry] = useState("");
  const [city, setCity] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [note, setNote] = useState<ReactNode>(null);
  const [ipOffer, setIpOffer] = useState(false);
  const [config, setConfig] = useState<PublicConfig | null>(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    setError(null);
    setNote(null);
    setIpOffer(false);
    const saved = readPlace();
    api.get<PublicCountry[]>("/geo/countries").then(setCountries, setError);
    api.get<PublicConfig>("/config").then(setConfig, () => setConfig(null));
    if (saved && mode === "save") {
      setCountry(saved.country.toUpperCase());
    }
  }, [open, mode]);

  useEffect(() => {
    setCities(null);
    setCity("");
    if (!country) return;
    api.get<PublicCityRow[]>(`/geo/countries/${country}/cities`).then((rows) => {
      setCities(rows);
      const saved = readPlace();
      if (saved?.city && saved.country.toUpperCase() === country) setCity(rows.find((r) => r.slug === saved.city)?.id ?? "");
    }, setError);
  }, [country]);

  const finish = async (p: Picked) => {
    const code = p.country.code.toLowerCase();
    if (mode === "explore") {
      onClose();
      router.push(`/${locale}/places/${code}${p.city ? `/${p.city.slug}` : ""}`);
      return;
    }
    const saved: SavedPlace = { country: code, city: p.city?.slug ?? null };
    setBusy(true);
    try {
      await savePlace(saved, p.city?.id);
      onClose();
      onSaved?.();
      router.refresh();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const c = countries?.find((x) => x.code === country);
    if (!c) return;
    void finish({ country: c, city: cities?.find((x) => x.id === city) ?? null });
  };

  const useBrowserLocation = () => {
    setError(null);
    setNote(null);
    if (!("geolocation" in navigator)) {
      setNote(t("place.locate.unavailable"));
      setIpOffer(!!config?.ip_location);
      return;
    }
    setBusy(true);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const found = await api.get<PublicCity>(`/geo/nearest?lat=${pos.coords.latitude.toFixed(4)}&lng=${pos.coords.longitude.toFixed(4)}`);
          await finish({ country: { ...found.country, default_currency: null, default_timezone: null }, city: found });
        } catch (e) {
          if (e instanceof ApiError && e.code === "no_nearby_city") setNote(t("place.locate.none"));
          else setError(e);
        } finally {
          setBusy(false);
        }
      },
      () => {
        setBusy(false);
        setNote(t("place.locate.denied"));
        setIpOffer(!!config?.ip_location);
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 },
    );
  };

  const useIp = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ country: PublicCountry; city: PublicCity | null }>("/geo/locate");
      await finish({ country: r.country, city: r.city });
    } catch (e) {
      if (e instanceof ApiError && (e.code === "location_unknown" || e.code === "geoip_unavailable")) setNote(t("place.locate.none"));
      else setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <dialog ref={ref} className="hk-dialog hk-dialog-wide" onCancel={onClose} aria-labelledby={titleId}>
      {open ? (
        <form className="hk-dialog-body" onSubmit={submit} noValidate>
          <h2 id={titleId}>{mode === "save" ? t("place.picker.title") : t("place.picker.exploreTitle")}</h2>
          <p className="hk-muted">{mode === "save" ? t("place.picker.body") : t("place.picker.exploreBody")}</p>
          {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
          {countries && countries.length === 0 ? <Alert tone="info">{t("place.picker.noCountries")}</Alert> : null}
          <div className="hk-grid-2">
            <SelectField label={t("place.country")} value={country} onChange={setCountry} name="country">
              <option value="">{t("place.chooseCountry")}</option>
              {(countries ?? []).map((c) => (
                <option key={c.code} value={c.code}>
                  {localName(c, locale)}
                </option>
              ))}
            </SelectField>
            <SelectField label={t("place.city")} value={city} onChange={setCity} name="city">
              <option value="">{t("place.anyCity")}</option>
              {(cities ?? []).map((c) => (
                <option key={c.id} value={c.id}>
                  {localName(c, locale)}
                </option>
              ))}
            </SelectField>
          </div>
          {mode === "save" ? (
            <div className="hk-locate">
              <p>{t("place.locate.consent")}</p>
              <div className="hk-row">
                <Button variant="secondary" size="sm" icon="compass" onClick={useBrowserLocation} disabled={busy}>
                  {t("place.locate.button")}
                </Button>
                {ipOffer ? (
                  <Button variant="secondary" size="sm" icon="globe" onClick={useIp} disabled={busy}>
                    {t("place.locate.ip")}
                  </Button>
                ) : null}
              </div>
              {ipOffer ? <small className="hk-muted">{t("place.locate.ipNote")}</small> : null}
              {note ? (
                <p role="status" className="hk-muted">
                  {note}
                </p>
              ) : null}
            </div>
          ) : null}
          <div className="hk-dialog-actions">
            <Button variant="secondary" onClick={onClose}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" busy={busy} disabled={!country}>
              {mode === "save" ? t("place.picker.save") : t("place.picker.go")}
            </Button>
          </div>
        </form>
      ) : null}
    </dialog>
  );
}

/** The current place in the header (or "Choose your city"), opening the picker. */
export function PlaceChip({ label }: { label: string | null }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="hk-place-chip" onClick={() => setOpen(true)} aria-label={label ? t("place.change", { place: label }) : t("place.choose")}>
        <Icon name="pin" size={16} />
        <span>{label ?? t("place.choose")}</span>
      </button>
      <PlacePicker open={open} onClose={() => setOpen(false)} />
    </>
  );
}

/** Adopts the account's saved place on this device (the account wins, like the language). `rendered` is the place
    cookie the server rendered this page with: the page refreshes whenever the account's place differs from it, even
    if another page already wrote the cookie after this page's request had left. */
export function PlaceSync({ signedIn, rendered }: { signedIn: boolean; rendered: string }) {
  const router = useRouter();
  useEffect(() => {
    if (!signedIn) return;
    let gone = false;
    api.get<User>("/me").then(
      (me) => {
        if (gone || !me.home_place) return;
        const want: SavedPlace = { country: me.home_place.country.code.toLowerCase(), city: me.home_place.city?.slug ?? null };
        const have = readPlace();
        if (have?.country !== want.country || have?.city !== want.city) writePlace(want);
        if (placeValue(want) !== rendered) router.refresh();
      },
      () => {},
    );
    return () => {
      gone = true;
    };
  }, [signedIn, rendered, router]);
  return null;
}

/** "Make this my city" on a city or country page: saves it, without the picker. */
export function MakeMyPlace({ country, city, cityId, current }: { country: string; city: string | null; cityId: string | null; current: boolean }) {
  const { t } = useI18n();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(current);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => setSaved(current), [current]);
  if (saved)
    return (
      <span className="hk-badge hk-badge-firuzeh" role="status">
        <Icon name="check" size={13} />
        {city ? t("place.isMyCity") : t("place.isMyCountry")}
      </span>
    );
  return (
    <>
      <Button
        variant="light"
        icon="pin"
        busy={busy}
        onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            await savePlace({ country: country.toLowerCase(), city }, cityId);
            setSaved(true);
            router.refresh();
          } catch (e) {
            setError(e);
          } finally {
            setBusy(false);
          }
        }}
      >
        {city ? t("place.makeMyCity") : t("place.makeMyCountry")}
      </Button>
      {error ? <Alert tone="danger">{errorText(error, t)}</Alert> : null}
    </>
  );
}

/* ---------- search ---------- */

export type SearchScope = { country: string | null; cityId: string | null; label: string | null };

/** What (with suggestions as you type) + where (the saved or explored place) + Search. Submits to the search page. */
export function SearchBox({ size, defaultValue = "", scope, canChangePlace = true }: { size?: "md" | "lg"; defaultValue?: string; scope: SearchScope; canChangePlace?: boolean }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const listId = useId();
  const [q, setQ] = useState(defaultValue);
  const [items, setItems] = useState<Suggestion[]>([]);
  const [active, setActive] = useState(-1);
  const [open, setOpen] = useState(false);
  const [picker, setPicker] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const seq = useRef(0);

  useEffect(() => setQ(defaultValue), [defaultValue]);

  const fetchSuggestions = (value: string) => {
    if (timer.current) clearTimeout(timer.current);
    if (!value.trim()) {
      setItems([]);
      setOpen(false);
      return;
    }
    timer.current = setTimeout(async () => {
      const n = ++seq.current;
      const params = new URLSearchParams({ q: value.trim().slice(0, 120) });
      if (scope.country) params.set("country", scope.country);
      if (scope.cityId) params.set("city", scope.cityId);
      try {
        const r = await api.get<{ items: Suggestion[] }>(`/search/suggest?${params}`);
        if (n !== seq.current) return;
        setItems(r.items);
        setActive(-1);
        setOpen(r.items.length > 0);
      } catch {
        if (n === seq.current) setOpen(false);
      }
    }, 180);
  };

  const go = (value: string) => {
    const params = new URLSearchParams();
    if (value.trim()) params.set("q", value.trim().slice(0, 120));
    if (scope.country) params.set("country", scope.country);
    if (scope.cityId) params.set("city", scope.cityId);
    setOpen(false);
    router.push(`/${locale}/search${params.size ? `?${params}` : ""}`);
  };

  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown" && items.length) {
      e.preventDefault();
      setOpen(true);
      setActive((a) => (a + 1) % items.length);
    } else if (e.key === "ArrowUp" && items.length) {
      e.preventDefault();
      setOpen(true);
      setActive((a) => (a <= 0 ? items.length - 1 : a - 1));
    } else if (e.key === "Escape") {
      setOpen(false);
      setActive(-1);
    } else if (e.key === "Enter" && open && active >= 0) {
      e.preventDefault();
      setOpen(false);
      router.push(`/${locale}${items[active].path}`);
    }
  };

  return (
    <>
      <form
        className={`hk-search${size === "lg" ? " hk-search-lg" : ""}`}
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          go(q);
        }}
      >
        <div className="hk-search-q hk-combo">
          <Icon name="search" size={20} />
          <input
            name="q"
            value={q}
            maxLength={120}
            autoComplete="off"
            placeholder={t("search.placeholder")}
            aria-label={t("search.placeholder")}
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={open}
            aria-controls={listId}
            aria-activedescendant={open && active >= 0 ? `${listId}-${active}` : undefined}
            onChange={(e) => {
              setQ(e.target.value);
              fetchSuggestions(e.target.value);
            }}
            onKeyDown={onKey}
            onBlur={() => setTimeout(() => setOpen(false), 150)}
            onFocus={() => items.length && setOpen(true)}
          />
          <ul id={listId} role="listbox" className="hk-suggest" hidden={!open} aria-label={t("search.suggestions")}>
            {items.map((s, i) => (
              <li
                key={`${s.kind}:${s.id}`}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                className={i === active ? "is-active" : undefined}
                onMouseDown={(e) => {
                  e.preventDefault();
                  setOpen(false);
                  router.push(`/${locale}${s.path}`);
                }}
              >
                <Icon name={kindIcon(s.kind)} size={16} />
                <span className="hk-suggest-main">
                  <bdi>{localTitle(s, locale)}</bdi>
                  {localSubtitle(s, locale) ? <small>{localSubtitle(s, locale)}</small> : null}
                </span>
                <span className="hk-suggest-kind">{t(`search.kind.${s.kind}`)}</span>
              </li>
            ))}
          </ul>
        </div>
        {canChangePlace ? (
          <button type="button" className="hk-search-city" onClick={() => setPicker(true)} aria-label={scope.label ? t("place.change", { place: scope.label }) : t("place.choose")}>
            <Icon name="pin" size={18} />
            <span>{scope.label ?? t("place.everywhere")}</span>
            <Icon name="down" size={16} />
          </button>
        ) : null}
        <button type="submit" className={`hk-btn hk-btn-primary ${size === "lg" ? "hk-btn-lg" : "hk-btn-md"}`}>
          <span>{t("search.button")}</span>
        </button>
      </form>
      {canChangePlace ? <PlacePicker open={picker} onClose={() => setPicker(false)} /> : null}
    </>
  );
}

/* ---------- results ---------- */

type Titled = { title_en: string; title_fa: string; subtitle_en: string; subtitle_fa: string };

export function localTitle(x: Titled, locale: string): string {
  return locale === "fa" ? x.title_fa || x.title_en : x.title_en || x.title_fa;
}

export function localSubtitle(x: Titled, locale: string): string {
  return locale === "fa" ? x.subtitle_fa || x.subtitle_en : x.subtitle_en || x.subtitle_fa;
}

const ICONS: Record<string, "pin" | "globe" | "store" | "calendar" | "user" | "sparkle"> = {
  city: "pin",
  country: "globe",
  business: "store",
  event: "calendar",
  organizer: "user",
  category: "sparkle",
};
export function kindIcon(kind: string) {
  return ICONS[kind] ?? "search";
}

const TONES: Record<string, string> = { city: "firuzeh", country: "lajvard", business: "firuzeh", event: "brand", organizer: "brand", category: "zafaran" };

/** One search result: a row card with its kind, place and, when known, distance. Sponsored rows say so in words. */
export function ResultRow({ item, locale, kindLabel, sponsoredLabel, distance, verifiedLabel }: { item: { kind: string; path: string; verified: boolean; sponsored: boolean } & Titled; locale: string; kindLabel: string; sponsoredLabel: string; distance?: string | null; verifiedLabel?: string }) {
  // Businesses use the design system's BusinessCard row (logo, rating, open now, badges).
  if (item.kind === "business" && "data" in item) return <BusinessRow item={item as SearchItem} distance={distance} />;
  // Events show their date tile, local time, place, price and status; organizers their counts.
  if (item.kind === "event" && "data" in item) return <EventRow item={item as SearchItem} />;
  if (item.kind === "organizer" && "data" in item) return <OrganizerRow item={item as SearchItem} />;
  const tone = TONES[item.kind] ?? "lajvard";
  return (
    <Link href={`/${locale}${item.path}`} className="hk-card hk-bizrow hk-result">
      <span className={`hk-arch hk-tone-${tone} hk-result-arch`} aria-hidden="true">
        <Icon name={kindIcon(item.kind)} size={24} />
      </span>
      <span className="hk-bizrow-main">
        <span className="hk-row" style={{ gap: 6 }}>
          <span className="hk-badge hk-badge-neutral">{kindLabel}</span>
          {item.sponsored ? <span className="hk-badge hk-badge-zafaran">{sponsoredLabel}</span> : null}
          {item.verified && verifiedLabel ? <span className="hk-badge hk-badge-firuzeh">{verifiedLabel}</span> : null}
        </span>
        <span className="hk-card-title">
          <bdi>{localTitle(item, locale)}</bdi>
        </span>
        {localSubtitle(item, locale) || distance ? (
          <span className="hk-meta">
            {localSubtitle(item, locale) ? <bdi>{localSubtitle(item, locale)}</bdi> : null}
            {distance ? <span>{distance}</span> : null}
          </span>
        ) : null}
      </span>
      <Icon name="chevron" size={18} className="hk-bizrow-go" />
    </Link>
  );
}
