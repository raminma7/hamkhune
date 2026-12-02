"use client";

import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";

import { useI18n } from "@/i18n/client";
import { formatEventDate } from "@/i18n/format";
import {
  addDays,
  faDigits,
  gregorianMonthLength,
  isoOf,
  monthLength,
  parseIso,
  toGregorian,
  toJalali,
  weekdayOf,
  type Ymd,
} from "@/lib/jalali";

import { Icon } from "./ui";

/* A date field with a month calendar. In Persian the calendar is Solar Hijri (the week starts on Saturday, Persian
   digits, the Gregorian day beside each date); in English it is Gregorian (the week starts on Monday). The value is
   always an ISO calendar day ("2026-12-21"), so forms and the API stay the same in both languages.

   Controlled (`value` + `onChange`) or uncontrolled (`defaultValue`, with a hidden input named `name` for forms). */

type Props = {
  label: string;
  value?: string;
  defaultValue?: string;
  onChange?: (iso: string) => void;
  name?: string;
  min?: string;
  max?: string;
  error?: string;
  help?: string;
  clearable?: boolean;
  id?: string;
};

type View = { y: number; m: number }; // a month in the calendar shown (Solar Hijri in Persian, Gregorian in English)

function todayIso(): string {
  const n = new Date();
  return isoOf({ y: n.getFullYear(), m: n.getMonth() + 1, d: n.getDate() });
}

export function DatePicker({ label, value, defaultValue = "", onChange, name, min, max, error, help, clearable = true, id }: Props) {
  const { locale, t } = useI18n();
  const fa = locale === "fa";
  const [inner, setInner] = useState(defaultValue);
  const current = value ?? inner;
  const [open, setOpen] = useState(false);
  const [focus, setFocus] = useState<string>(current || todayIso());
  const wrap = useRef<HTMLDivElement>(null);
  const grid = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const autoId = useId();
  const fieldId = id ?? autoId;

  const viewOf = (iso: string): View => {
    const g = parseIso(iso) ?? parseIso(todayIso())!;
    if (!fa) return { y: g.y, m: g.m };
    const j = toJalali(g);
    return { y: j.y, m: j.m };
  };
  const [view, setView] = useState<View>(() => viewOf(focus));

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  useEffect(() => {
    if (open) grid.current?.querySelector<HTMLButtonElement>(`[data-day="${focus}"]`)?.focus();
  }, [open, focus, view]);

  const set = (iso: string) => {
    setInner(iso);
    onChange?.(iso);
  };

  const outOfRange = (iso: string) => (min ? iso < min : false) || (max ? iso > max : false);

  const monthName = useMemo(() => {
    if (fa) {
      const f = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { month: "long", timeZone: "UTC" });
      return (y: number, m: number) => {
        const g = addDays(toGregorian({ y, m, d: 1 }), 14); // a day inside this Solar Hijri month
        return `${f.format(new Date(Date.UTC(g.y, g.m - 1, g.d)))} ${faDigits(y)}`;
      };
    }
    const f = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
    return (y: number, m: number) => f.format(new Date(Date.UTC(y, m - 1, 1)));
  }, [fa]);

  // Week columns: Saturday first in Persian, Monday first in English (weekdayOf: Monday = 0).
  const firstCol = fa ? 5 : 0;
  const weekdayLabels = useMemo(() => {
    const f = new Intl.DateTimeFormat(fa ? "fa-IR" : "en-GB", { weekday: "narrow", timeZone: "UTC" });
    const long = new Intl.DateTimeFormat(fa ? "fa-IR" : "en-GB", { weekday: "long", timeZone: "UTC" });
    return Array.from({ length: 7 }, (_, i) => {
      const day = new Date(Date.UTC(2024, 0, 1 + ((firstCol + i) % 7))); // 2024-01-01 is a Monday
      return { short: f.format(day), long: long.format(day) };
    });
  }, [fa, firstCol]);

  const cells = useMemo(() => {
    const first: Ymd = fa ? toGregorian({ y: view.y, m: view.m, d: 1 }) : { y: view.y, m: view.m, d: 1 };
    const len = fa ? monthLength(view.y, view.m) : gregorianMonthLength(view.y, view.m);
    const lead = (weekdayOf(first) - firstCol + 7) % 7;
    const out: ({ iso: string; label: string; hint: string } | null)[] = Array.from({ length: lead }, () => null);
    for (let i = 0; i < len; i++) {
      const g = addDays(first, i);
      out.push({ iso: isoOf(g), label: fa ? faDigits(i + 1) : String(i + 1), hint: fa ? String(g.d) : "" });
    }
    while (out.length % 7) out.push(null);
    return out;
  }, [fa, view, firstCol]);

  const step = (months: number) => {
    let { y, m } = view;
    m += months;
    while (m > 12) {
      m -= 12;
      y += 1;
    }
    while (m < 1) {
      m += 12;
      y -= 1;
    }
    setView({ y, m });
    // Keep the focused day inside the month shown.
    const len = fa ? monthLength(y, m) : gregorianMonthLength(y, m);
    const day = Math.min(fa ? toJalali(parseIso(focus)!).d : parseIso(focus)!.d, len);
    setFocus(isoOf(fa ? toGregorian({ y, m, d: day }) : { y, m, d: day }));
  };

  const moveFocus = (days: number) => {
    const next = isoOf(addDays(parseIso(focus)!, days));
    setFocus(next);
    const v = viewOf(next);
    if (v.y !== view.y || v.m !== view.m) setView(v);
  };

  const onKey = (e: KeyboardEvent) => {
    const rtl = fa;
    const keys: Record<string, () => void> = {
      ArrowLeft: () => moveFocus(rtl ? 1 : -1),
      ArrowRight: () => moveFocus(rtl ? -1 : 1),
      ArrowUp: () => moveFocus(-7),
      ArrowDown: () => moveFocus(7),
      PageUp: () => step(-1),
      PageDown: () => step(1),
      Home: () => moveFocus(-((weekdayOf(parseIso(focus)!) - firstCol + 7) % 7)),
      End: () => moveFocus(6 - ((weekdayOf(parseIso(focus)!) - firstCol + 7) % 7)),
      Escape: () => {
        setOpen(false);
        button.current?.focus();
      },
    };
    const fn = keys[e.key];
    if (fn) {
      e.preventDefault();
      fn();
    }
  };

  const pick = (iso: string) => {
    if (outOfRange(iso)) return;
    set(iso);
    setOpen(false);
    button.current?.focus();
  };

  const toggle = () => {
    if (!open) {
      const f = current || (min && todayIso() < min ? min : todayIso());
      setFocus(f);
      setView(viewOf(f));
    }
    setOpen(!open);
  };

  const shown = current ? formatEventDate(`${current}T12:00:00Z`, "UTC", locale) : "";

  return (
    <div className="hk-field hk-dp" ref={wrap}>
      <span className="hk-field-label" id={`${fieldId}-label`}>
        {label}
      </span>
      <span className={`hk-input hk-dp-input${error ? " is-error" : ""}`}>
        <button
          ref={button}
          type="button"
          id={fieldId}
          className="hk-dp-button"
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-labelledby={`${fieldId}-label ${fieldId}`}
          onClick={toggle}
        >
          <Icon name="calendar" />
          <span className={shown ? "" : "hk-dp-placeholder"}>{shown || t("datepicker.choose")}</span>
        </button>
        {clearable && current ? (
          <button type="button" className="hk-dp-clear" aria-label={t("datepicker.clear")} onClick={() => set("")}>
            <Icon name="x" size={16} />
          </button>
        ) : null}
      </span>
      {name ? <input type="hidden" name={name} value={current} /> : null}
      {error ? <span className="hk-help is-error">{error}</span> : help ? <span className="hk-help">{help}</span> : null}
      {open ? (
        <div className="hk-dp-pop" role="dialog" aria-modal="false" aria-label={label} onKeyDown={onKey}>
          <div className="hk-dp-head">
            <button type="button" className="hk-btn hk-btn-ghost hk-btn-sm hk-btn-icon" aria-label={t("datepicker.prev")} onClick={() => step(-1)}>
              <Icon name="back" size={16} />
            </button>
            <b aria-live="polite">{monthName(view.y, view.m)}</b>
            <button type="button" className="hk-btn hk-btn-ghost hk-btn-sm hk-btn-icon" aria-label={t("datepicker.next")} onClick={() => step(1)}>
              <Icon name="chevron" size={16} />
            </button>
          </div>
          <div className="hk-dp-grid" role="grid" ref={grid} aria-label={monthName(view.y, view.m)}>
            <div role="row" className="hk-dp-row">
              {weekdayLabels.map((w) => (
                <span role="columnheader" key={w.long} className="hk-dp-wd" title={w.long} aria-label={w.long}>
                  {w.short}
                </span>
              ))}
            </div>
            {Array.from({ length: cells.length / 7 }, (_, r) => (
              <div role="row" className="hk-dp-row" key={r}>
                {cells.slice(r * 7, r * 7 + 7).map((c, i) =>
                  c ? (
                    <button
                      key={c.iso}
                      type="button"
                      role="gridcell"
                      data-day={c.iso}
                      tabIndex={c.iso === focus ? 0 : -1}
                      aria-selected={c.iso === current}
                      aria-current={c.iso === todayIso() ? "date" : undefined}
                      aria-label={formatEventDate(`${c.iso}T12:00:00Z`, "UTC", locale)}
                      disabled={outOfRange(c.iso)}
                      className={`hk-dp-day${c.iso === current ? " is-on" : ""}${c.iso === todayIso() ? " is-today" : ""}`}
                      onClick={() => pick(c.iso)}
                      onFocus={() => setFocus(c.iso)}
                    >
                      <span>{c.label}</span>
                      {c.hint ? <small className="hk-ltr">{c.hint}</small> : null}
                    </button>
                  ) : (
                    <span key={`e${i}`} role="gridcell" className="hk-dp-empty" />
                  ),
                )}
              </div>
            ))}
          </div>
          <div className="hk-dp-foot">
            <button type="button" className="hk-linkbtn" onClick={() => pick(todayIso())} disabled={outOfRange(todayIso())}>
              {t("datepicker.today")}
            </button>
            <button type="button" className="hk-linkbtn" onClick={() => setOpen(false)}>
              {t("datepicker.close")}
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

/** Two date pickers for a range (from – to); the second can't be before the first. */
export function DateRange({
  from,
  to,
  onChange,
  labels,
}: {
  from: string;
  to: string;
  onChange: (from: string, to: string) => void;
  labels: { from: string; to: string };
}) {
  return (
    <div className="hk-dp-range">
      <DatePicker label={labels.from} value={from} max={to || undefined} onChange={(v) => onChange(v, to && v && to < v ? v : to)} />
      <DatePicker label={labels.to} value={to} min={from || undefined} onChange={(v) => onChange(from, v)} />
    </div>
  );
}
