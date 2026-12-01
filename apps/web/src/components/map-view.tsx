"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { useI18n } from "@/i18n/client";
import { api, type MapResponse, type PublicConfig } from "@/lib/api";

import { kindIcon, localSubtitle, localTitle } from "./discovery";
import { Empty, Loading } from "./states";
import { Icon } from "./ui";

/** A map of public items with coordinates (cities now; businesses and events when they exist), on the tile style the
 *  administrator configured (setting `map.style_url`). MapLibre loads only in the browser, only on pages with a map.
 *  Without a style the map says so and the places stay listed below it, so nothing depends on the map. */
export function MapView({ query, height = 420, list = true }: { query: string; height?: number; list?: boolean }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const box = useRef<HTMLDivElement>(null);
  const [style, setStyle] = useState<string | null | undefined>(undefined);
  const [data, setData] = useState<MapResponse | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api.get<PublicConfig>("/config").then(
      (c) => setStyle(typeof c.settings["map.style_url"] === "string" && c.settings["map.style_url"] ? String(c.settings["map.style_url"]) : null),
      () => setStyle(null),
    );
  }, []);
  useEffect(() => {
    api.get<MapResponse>(`/discover/map${query ? `?${query}` : ""}`).then(setData, () => setFailed(true));
  }, [query]);

  useEffect(() => {
    if (!style || !data || !box.current) return;
    let map: import("maplibre-gl").Map | null = null;
    let cancelled = false;
    void import("maplibre-gl").then((ml) => {
      if (cancelled || !box.current) return;
      // Persian and Arabic labels on vector tiles need the right-to-left shaping plugin. It is served by this app
      // (public/vendor, BSD-2-Clause) and loaded lazily, only when a label needs it.
      if (ml.getRTLTextPluginStatus() === "unavailable") {
        void ml.setRTLTextPlugin("/vendor/mapbox-gl-rtl-text-0.3.0.js", true).catch(() => {});
      }
      const pins = data.pins.filter((p) => p.latitude != null && p.longitude != null);
      map = new ml.Map({
        container: box.current,
        style,
        center: data.center ? [data.center.longitude, data.center.latitude] : pins[0] ? [pins[0].longitude!, pins[0].latitude!] : [0, 20],
        zoom: data.center?.zoom ?? (pins.length ? 3 : 1),
        attributionControl: { compact: true },
      });
      map.addControl(new ml.NavigationControl({ showCompass: false }), locale === "fa" ? "top-left" : "top-right");
      for (const p of pins) {
        const el = document.createElement("button");
        el.type = "button";
        el.className = `hk-pin hk-tone-${p.kind === "event" ? "brand" : p.kind === "country" ? "lajvard" : "firuzeh"}`;
        el.setAttribute("aria-label", localTitle(p, locale));
        el.title = localTitle(p, locale);
        el.addEventListener("click", () => router.push(`/${locale}${p.path}`));
        new ml.Marker({ element: el, anchor: "bottom" }).setLngLat([p.longitude!, p.latitude!]).addTo(map);
      }
      if (!data.center && pins.length > 1) {
        const b = new ml.LngLatBounds();
        for (const p of pins) b.extend([p.longitude!, p.latitude!]);
        map.fitBounds(b, { padding: 48, maxZoom: 11, animate: false });
      }
    });
    return () => {
      cancelled = true;
      map?.remove();
    };
  }, [style, data, locale, router]);

  const pins = data?.pins ?? [];
  return (
    <div className="hk-mapwrap">
      {style === undefined || (!data && !failed) ? (
        <Loading rows={2} />
      ) : style ? (
        <div ref={box} className="hk-map" style={{ height }} role="region" aria-label={t("map.label")} />
      ) : (
        <div className="hk-map hk-map-off" style={{ minHeight: Math.min(height, 260) }}>
          <Empty title={t("map.off.title")} tone="firuzeh">
            {list ? <p>{t("map.off.body")}</p> : null}
          </Empty>
        </div>
      )}
      {list && data ? (
        pins.length ? (
          <ul className="hk-pinlist" aria-label={t("map.list")}>
            {pins.map((p) => (
              <li key={`${p.kind}:${p.id}`}>
                <Link href={`/${locale}${p.path}`}>
                  <Icon name={kindIcon(p.kind)} size={16} />
                  <bdi>{localTitle(p, locale)}</bdi>
                  {localSubtitle(p, locale) ? <small>{localSubtitle(p, locale)}</small> : null}
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className="hk-muted">{t("map.noPins")}</p>
        )
      ) : null}
    </div>
  );
}
