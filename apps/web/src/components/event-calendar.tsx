"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { useI18n } from "@/i18n/client";
import { formatEventDate, formatEventTime } from "@/i18n/format";
import { api, type CalendarResponse, type EventCategory } from "@/lib/api";
import { addDays, faDigits, gregorianMonthLength, isoOf, monthLength, toGregorian, toJalali, weekdayOf, type Ymd } from "@/lib/jalali";
import { localName } from "@/lib/names";

import { localTitle } from "./discovery";
import { SelectField } from "./kit";
import { Alert, Loading } from "./states";
import { Button, Chip } from "./ui";

/* A month of events. Persian shows a Solar Hijri month (the week starts on Saturday) with Gregorian days beside the
   Persian ones; English shows a Gregorian month (the week starts on Monday). Each event sits on its own city's local
   day; an event over several days shows on each. On phones the month becomes a list of days with events. */

type Month = { y: number; m: number };

function today(): Ymd {
  const n = new Date();
  return { y: n.getFullYear(), m: n.getMonth() + 1, d: n.getDate() };
}

/** The month to show from the address: an ISO day ("2027-01-15") or month ("2027-01"), always Gregorian so links
    work in both languages; Persian shows the Solar Hijri month that contains it. */
function parseMonth(s: string, fa: boolean): Month {
  const x = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(s);
  const g: Ymd = x ? { y: Number(x[1]), m: Math.min(12, Math.max(1, Number(x[2]))), d: x[3] ? Math.max(1, Math.min(28, Number(x[3]))) : 1 } : today();
  if (fa) {
    const j = toJalali(g);
    return { y: j.y, m: j.m };
  }
  return { y: g.y, m: g.m };
}

export function EventCalendar({ country, cityId, categories, initialCategory, initialMonth }: { country: string | null; cityId: string | null; categories: EventCategory[]; initialCategory: string; initialMonth: string }) {
  const { t, locale } = useI18n();
  const fa = locale === "fa";
  const router = useRouter();
  const pathname = usePathname();
  const [month, setMonth] = useState<Month>(() => parseMonth(initialMonth, fa));
  const [category, setCategory] = useState(initialCategory);
  const [price, setPrice] = useState<"" | "free" | "paid">("");
  const [data, setData] = useState<CalendarResponse | null>(null);
  const [error, setError] = useState(false);

  const first: Ymd = useMemo(() => (fa ? toGregorian({ y: month.y, m: month.m, d: 1 }) : { y: month.y, m: month.m, d: 1 }), [fa, month.y, month.m]);
  const len = fa ? monthLength(month.y, month.m) : gregorianMonthLength(month.y, month.m);
  const from = isoOf(first);
  const to = isoOf(addDays(first, len - 1));

  useEffect(() => {
    const q = new URLSearchParams({ from, to });
    if (country) q.set("country", country);
    if (cityId) q.set("city", cityId);
    if (category) q.set("category", category);
    if (price) q.set("price", price);
    setError(false);
    setData(null);
    api.get<CalendarResponse>(`/events/calendar?${q}`).then(setData, () => setError(true));
    const url = new URLSearchParams();
    if (country) url.set("country", country);
    if (cityId) url.set("city", cityId);
    if (category) url.set("category", category);
    url.set("month", from); // the first day of the month shown, as a Gregorian ISO day
    router.replace(`${pathname}?${url}`, { scroll: false });
  }, [from, to, country, cityId, category, price, month, pathname, router]);

  const step = (n: number) => {
    let { y, m } = month;
    m += n;
    if (m > 12) {
      m = 1;
      y += 1;
    }
    if (m < 1) {
      m = 12;
      y -= 1;
    }
    setMonth({ y, m });
  };

  const title = useMemo(() => {
    const mid = addDays(first, 14);
    const d = new Date(Date.UTC(mid.y, mid.m - 1, mid.d));
    return fa
      ? `${new Intl.DateTimeFormat("fa-IR-u-ca-persian", { month: "long", timeZone: "UTC" }).format(d)} ${faDigits(month.y)}`
      : new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }).format(d);
  }, [fa, first, month.y]);

  const firstCol = fa ? 5 : 0; // Saturday or Monday
  const weekdays = useMemo(() => {
    const f = new Intl.DateTimeFormat(fa ? "fa-IR" : "en-GB", { weekday: "short", timeZone: "UTC" });
    return Array.from({ length: 7 }, (_, i) => f.format(new Date(Date.UTC(2024, 0, 1 + ((firstCol + i) % 7)))));
  }, [fa, firstCol]);
  const lead = (weekdayOf(first) - firstCol + 7) % 7;
  const cells: (Ymd | null)[] = [...Array.from({ length: lead }, () => null), ...Array.from({ length: len }, (_, i) => addDays(first, i))];
  while (cells.length % 7) cells.push(null);
  const todayIso = isoOf(today());
  const days = data?.days ?? {};
  const withEvents = Object.keys(days).sort();

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="hk-cal-head">
        <div className="hk-row">
          <Button variant="ghost" size="sm" icon="back" aria-label={t("datepicker.prev")} onClick={() => step(-1)} />
          <h2 aria-live="polite">{title}</h2>
          <Button variant="ghost" size="sm" icon="chevron" aria-label={t("datepicker.next")} onClick={() => step(1)} />
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              const now = fa ? toJalali(today()) : today();
              setMonth({ y: now.y, m: now.m });
            }}
          >
            {t("datepicker.today")}
          </Button>
        </div>
        <div className="hk-row" role="group" aria-label={t("search.filter.price")}>
          {(["", "free", "paid"] as const).map((p) => (
            <Chip key={p || "all"} active={price === p} onClick={() => setPrice(p)}>
              {t(p ? `search.price.${p}` : "search.price.all")}
            </Chip>
          ))}
        </div>
        {categories.length ? (
          <div style={{ minWidth: 200 }}>
            <SelectField label={t("search.filter.category")} value={category} onChange={setCategory}>
              <option value="">{t("search.anyCategory")}</option>
              {categories.map((c) => (
                <option key={c.key} value={c.key}>
                  {localName(c, locale)}
                </option>
              ))}
            </SelectField>
          </div>
        ) : null}
      </div>
      {error ? <Alert tone="danger">{t("errors.network")}</Alert> : null}
      {!data && !error ? <Loading rows={3} /> : null}
      <div className="hk-cal" aria-label={title}>
        {weekdays.map((w) => (
          <span key={w} className="hk-cal-wd" aria-hidden="true">
            {w}
          </span>
        ))}
        {cells.map((c, i) => {
          if (!c) return <span key={`e${i}`} className="hk-cal-day is-out" aria-hidden="true" />;
          const iso = isoOf(c);
          const evs = days[iso] ?? [];
          const j = toJalali(c);
          return (
            <div key={iso} className={`hk-cal-day${iso === todayIso ? " is-today" : ""}`}>
              <span className="hk-cal-n" aria-label={formatEventDate(`${iso}T12:00:00Z`, "UTC", locale)}>
                {fa ? faDigits(j.d) : c.d}
                {fa ? <small className="hk-ltr">{c.d}</small> : null}
              </span>
              {evs.slice(0, 3).map((e) => (
                <Link key={e.id} dir="auto" href={`/${locale}${e.path}`} className={`hk-cal-ev${e.data.schedule === "cancelled" ? " is-cancelled" : ""}`} title={localTitle(e, locale)}>
                  {!e.continues && e.starts_at ? `${formatEventTime(e.starts_at, e.data.tz as string, locale)} ` : ""}
                  <bdi>{localTitle(e, locale)}</bdi>
                </Link>
              ))}
              {evs.length > 3 ? <span className="hk-small hk-muted">{t("events.more", { n: fa ? faDigits(evs.length - 3) : String(evs.length - 3) })}</span> : null}
            </div>
          );
        })}
      </div>
      <div className="hk-cal-list">
        {withEvents.map((iso) => (
          <section key={iso}>
            <h3>{formatEventDate(`${iso}T12:00:00Z`, "UTC", locale)}</h3>
            <div className="hk-shelf">
              {days[iso].map((e) => (
                <Link key={e.id} href={`/${locale}${e.path}`} className="hk-card hk-result" style={{ padding: 12 }}>
                  <b>
                    <bdi>{localTitle(e, locale)}</bdi>
                  </b>
                  <span className="hk-small hk-muted">
                    {e.starts_at ? formatEventTime(e.starts_at, e.data.tz as string, locale) : ""}
                    {e.data.schedule && e.data.schedule !== "scheduled" ? ` · ${t(`event.schedule.${e.data.schedule as string}`)}` : ""}
                  </span>
                </Link>
              ))}
            </div>
          </section>
        ))}
      </div>
      {data && withEvents.length === 0 ? (
        <p className="hk-muted" aria-live="polite">
          {t("events.calendarEmpty")}
        </p>
      ) : null}
    </div>
  );
}
