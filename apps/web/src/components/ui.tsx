/* Typed React ports of the Hamkhuneh design system components (components/bundle.js in the design system artifact).
   Same markup and `hk-` classes, so hamkhuneh.css styles them unchanged. Direction comes from the nearest dir. */
import Link from "next/link";
import { useId, type ComponentProps, type ReactNode } from "react";

function cx(...c: (string | false | null | undefined)[]) {
  return c.filter(Boolean).join(" ");
}

/* ---------- Icon: 1.8px stroke on a 24 grid, round caps ---------- */
const PATHS = {
  search: "M11 18a7 7 0 1 1 0-14 7 7 0 0 1 0 14zM16.5 16.5L21 21",
  pin: "M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21zM12 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  calendar: "M4 6h16v15H4zM4 10h16M8 3v4M16 3v4",
  ticket: "M3 9a3 3 0 0 0 0 6v4h18v-4a3 3 0 0 1 0-6V5H3zM15 5v2M15 11v2M15 17v2",
  check: "M5 12.5l4.5 4.5L19 7",
  heart: "M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z",
  share: "M12 3v13M7 8l5-5 5 5M5 14v6h14v-6",
  arrow: "M5 12h14M13 6l6 6-6 6",
  chevron: "M9 6l6 6-6 6",
  back: "M15 6l-6 6 6 6",
  down: "M6 9l6 6 6-6",
  globe: "M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18zM3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18",
  phone: "M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2",
  clock: "M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18zM12 7v5l3 2",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  home: "M4 10.5L12 4l8 6.5V20H4zM10 20v-6h4v6",
  compass: "M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18zM15.5 8.5l-2 5-5 2 2-5z",
  plus: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  filter: "M4 6h16M7 12h10M10 18h4",
  map: "M9 4L3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14",
  bell: "M6 9a6 6 0 1 1 12 0c0 6 3 8 3 8H3s3-2 3-8M10 21h4",
  store: "M4 9l1.5-5h13L20 9M4 9v11h16V9M4 9a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0 2.7 2.7 0 0 0 5.3 0M10 20v-5h4v5",
  music: "M9 18V5l11-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM20 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z",
  briefcase: "M4 8h16v12H4zM9 8V5h6v3M4 13h16",
  chart: "M5 20V11M11 20V5M17 20v-8M3 20h18",
  x: "M6 6l12 12M18 6L6 18",
  menu: "M4 7h16M4 12h16M4 17h10",
  qr: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 14h2v2M14 18h2v2M18 18h2v2h-2z",
  chat: "M4 5h16v11H9l-5 4z",
  food: "M7 3v8M5 3v5a2 2 0 0 0 4 0V3M7 11v10M17 21V3c-2.5 1-4 4-4 9h4",
  health: "M3 12h4l2-4 3 8 2-4h7",
  law: "M12 4v16M6 20h12M5 8h14M7 8l-3 6a3 3 0 0 0 6 0zM17 8l-3 6a3 3 0 0 0 6 0z",
  sparkle: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z",
  dots: "M5 12h.01M12 12h.01M19 12h.01",
  eye: "M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  edit: "M4 20h4L19 9l-4-4L4 16zM13 7l4 4",
  star: "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1-4.4-4.3 6.1-.9z",
} as const;
export type IconName = keyof typeof PATHS;
const FLIP: Partial<Record<IconName, true>> = { arrow: true, chevron: true, back: true };

export function Icon({ name, size = 18, filled, className }: { name: IconName; size?: number; filled?: boolean; className?: string }) {
  const fill = name === "star" && filled !== false;
  return (
    <svg
      className={cx("hk-icon", FLIP[name] && "hk-flip", className)}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill={fill ? "currentColor" : "none"}
      stroke={fill ? "none" : "currentColor"}
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

/* ---------- Logo: the Taq door with a saffron girih star ---------- */
export function Mark({ size = 40, onNight }: { size?: number; onNight?: boolean }) {
  return (
    <svg className={cx("hk-mark", onNight && "is-night")} width={size * 0.84} height={size} viewBox="0 0 42 50" role="img" aria-label="Hamkhuneh">
      <path className="hk-mark-door" d="M3 50V23C3 11.5 11 4 21 0c10 4 18 11.5 18 23v27z" />
      <path className="hk-mark-in" d="M11 50V27c0-6.5 4-11 10-14 6 3 10 7.5 10 14v23z" />
      <rect className="hk-mark-star" x={16} y={25} width={10} height={10} rx={1} />
      <rect className="hk-mark-star" x={16} y={25} width={10} height={10} rx={1} transform="rotate(45 21 30)" />
    </svg>
  );
}

export function Logo({ lang = "both", size = 40, onNight, markOnly, className }: { lang?: "both" | "fa" | "en"; size?: number; onNight?: boolean; markOnly?: boolean; className?: string }) {
  return (
    <span className={cx("hk-logo", onNight && "is-night", className)}>
      <Mark size={size} onNight={onNight} />
      {markOnly ? null : (
        <span className="hk-logo-words">
          {lang !== "en" ? (
            <span className="hk-logo-fa" lang="fa" style={{ fontSize: size * 0.78 }}>
              هم‌خونه
            </span>
          ) : null}
          {lang !== "fa" ? (
            <span className="hk-logo-en" lang="en" style={{ fontSize: lang === "both" ? size * 0.36 : size * 0.62 }}>
              Hamkhuneh
            </span>
          ) : null}
        </span>
      )}
    </span>
  );
}

/* ---------- Actions ---------- */
type ButtonVariant = "primary" | "night" | "secondary" | "ghost" | "firuzeh" | "zafaran" | "light" | "danger";
type ButtonOwn = { variant?: ButtonVariant; size?: "sm" | "md" | "lg"; icon?: IconName; iconEnd?: IconName; block?: boolean; busy?: boolean };

function buttonClass(p: ButtonOwn & { className?: string; hasChildren: boolean }) {
  const size = p.size ?? "md";
  return cx("hk-btn", `hk-btn-${p.variant ?? "primary"}`, `hk-btn-${size}`, !p.hasChildren && "hk-btn-icon", p.block && "hk-btn-block", p.busy && "is-busy", p.className);
}

function ButtonInner({ icon, iconEnd, size, children }: ButtonOwn & { children?: ReactNode }) {
  const s = size === "sm" ? 16 : 18;
  return (
    <>
      {icon ? <Icon name={icon} size={s} /> : null}
      {children ? <span>{children}</span> : null}
      {iconEnd ? <Icon name={iconEnd} size={s} /> : null}
    </>
  );
}

export function Button({ variant, size, icon, iconEnd, block, busy, className, children, type = "button", disabled, ...rest }: ButtonOwn & ComponentProps<"button">) {
  return (
    <button
      type={type}
      className={buttonClass({ variant, size, block, busy, className, hasChildren: !!children })}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      <ButtonInner icon={icon} iconEnd={iconEnd} size={size}>
        {children}
      </ButtonInner>
    </button>
  );
}

export function ButtonLink({ variant, size, icon, iconEnd, block, className, children, href, ...rest }: ButtonOwn & ComponentProps<typeof Link>) {
  return (
    <Link href={href} className={buttonClass({ variant, size, block, className, hasChildren: !!children })} {...rest}>
      <ButtonInner icon={icon} iconEnd={iconEnd} size={size}>
        {children}
      </ButtonInner>
    </Link>
  );
}

export type Tone = "neutral" | "brand" | "firuzeh" | "zafaran" | "lajvard" | "night" | "danger";

export function Badge({ tone = "neutral", icon, dot, children, className }: { tone?: Tone; icon?: IconName; dot?: boolean; children?: ReactNode; className?: string }) {
  return (
    <span className={cx("hk-badge", `hk-badge-${tone}`, className)}>
      {icon ? <Icon name={icon} size={13} /> : dot ? <span className="hk-badge-dot" aria-hidden="true" /> : null}
      {children}
    </span>
  );
}

export function Chip({ active, icon, count, onClick, children }: { active?: boolean; icon?: IconName; count?: ReactNode; onClick?: () => void; children?: ReactNode }) {
  return (
    <button type="button" className={cx("hk-chip", active && "is-on")} aria-pressed={!!active} onClick={onClick}>
      {icon ? <Icon name={icon} size={16} /> : null}
      <span>{children}</span>
      {count != null ? <span className="hk-chip-count">{count}</span> : null}
    </button>
  );
}

/* ---------- Forms ---------- */
export function Field({
  label,
  help,
  error,
  icon,
  className,
  id,
  ...input
}: { label?: ReactNode; help?: ReactNode; error?: ReactNode; icon?: IconName } & ComponentProps<"input">) {
  const auto = useId();
  const inputId = id ?? auto;
  const noteId = `${inputId}-note`;
  return (
    <div className={cx("hk-field", className)}>
      {label ? (
        <label className="hk-field-label" htmlFor={inputId}>
          {label}
        </label>
      ) : null}
      <span className={cx("hk-input", !!error && "is-error")}>
        {icon ? <Icon name={icon} /> : null}
        <input id={inputId} type="text" aria-invalid={error ? true : undefined} aria-describedby={error || help ? noteId : undefined} {...input} />
      </span>
      {error ? (
        <span id={noteId} className="hk-help is-error" role="alert">
          {error}
        </span>
      ) : help ? (
        <span id={noteId} className="hk-help">
          {help}
        </span>
      ) : null}
    </div>
  );
}

export function SearchBar({ placeholder, city, button, size, defaultValue, onSubmit, name = "q" }: { placeholder?: string; city?: string; button: string; size?: "md" | "lg"; defaultValue?: string; onSubmit?: (q: string) => void; name?: string }) {
  return (
    <form
      className={cx("hk-search", size === "lg" && "hk-search-lg")}
      role="search"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit?.(String(new FormData(e.currentTarget).get(name) ?? ""));
      }}
    >
      <label className="hk-search-q">
        <Icon name="search" size={20} />
        <input name={name} defaultValue={defaultValue} placeholder={placeholder} aria-label={placeholder} />
      </label>
      {city ? (
        <button type="button" className="hk-search-city">
          <Icon name="pin" size={18} />
          <span>{city}</span>
          <Icon name="down" size={16} />
        </button>
      ) : null}
      <button type="submit" className={cx("hk-btn hk-btn-primary", size === "lg" ? "hk-btn-lg" : "hk-btn-md")}>
        <span>{button}</span>
      </button>
    </form>
  );
}

/* ---------- Shapes ---------- */
export function GirihPattern({ size = 48, opacity = 0.18, className }: { size?: number; opacity?: number; className?: string }) {
  const id = `hk-girih-${useId().replace(/:/g, "")}`;
  const c = size / 2;
  const q = size * 0.21;
  return (
    <svg className={cx("hk-girih", className)} aria-hidden="true" style={{ opacity }}>
      <defs>
        <pattern id={id} width={size} height={size} patternUnits="userSpaceOnUse">
          <g fill="none" stroke="currentColor" strokeWidth={1.2}>
            <rect x={c - q} y={c - q} width={q * 2} height={q * 2} />
            <rect x={c - q} y={c - q} width={q * 2} height={q * 2} transform={`rotate(45 ${c} ${c})`} />
            <path d={`M${c} 0V${c - q * 1.41}M${c} ${size}V${c + q * 1.41}M0 ${c}H${c - q * 1.41}M${size} ${c}H${c + q * 1.41}`} />
          </g>
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill={`url(#${id})`} />
    </svg>
  );
}

export type ArchTone = "brand" | "firuzeh" | "zafaran" | "lajvard" | "night";

export function ArchImage({ tone = "brand", height = 200, src, alt = "", label, children }: { tone?: ArchTone; height?: number; src?: string; alt?: string; label?: ReactNode; children?: ReactNode }) {
  return (
    <div className={cx("hk-arch", `hk-tone-${tone}`)} style={{ height }}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={alt} />
      ) : (
        <>
          <GirihPattern opacity={0.22} />
          {label ? <span className="hk-arch-label">{label}</span> : null}
        </>
      )}
      {children ? <div className="hk-arch-over">{children}</div> : null}
    </div>
  );
}

export function Avatar({ name, tone = "zafaran", size = 40 }: { name: string; tone?: ArchTone; size?: number }) {
  return (
    <span className={cx("hk-avatar", `hk-tone-${tone}`)} style={{ width: size, height: size, fontSize: size * 0.42 }} aria-hidden="true">
      {Array.from(String(name || "?").trim())[0] ?? "?"}
    </span>
  );
}

/* ---------- Dashboards ---------- */
export function StatCard({ label, icon, value, delta, trend, bars = [], tone = "brand" }: { label: ReactNode; icon?: IconName; value: ReactNode; delta?: ReactNode; trend?: "up" | "down"; bars?: number[]; tone?: ArchTone }) {
  const max = Math.max(1, ...bars);
  return (
    <div className="hk-stat">
      <span className="hk-stat-label">
        {icon ? <Icon name={icon} size={16} /> : null}
        {label}
      </span>
      <span className="hk-stat-value">{value}</span>
      <div className="hk-stat-foot">
        {delta ? <Badge tone={trend === "down" ? "danger" : "firuzeh"}>{delta}</Badge> : null}
        {bars.length ? (
          <span className={cx("hk-bars", `hk-tone-${tone}`)} aria-hidden="true">
            {bars.map((b, i) => (
              <i key={i} style={{ height: `${Math.max(8, Math.round((b / max) * 100))}%` }} />
            ))}
          </span>
        ) : null}
      </div>
    </div>
  );
}

export function SectionHead({ title, eyebrow, action, href, display, as: As = "h2" }: { title: ReactNode; eyebrow?: ReactNode; action?: ReactNode; href?: string; display?: boolean; as?: "h1" | "h2" }) {
  return (
    <div className="hk-shead">
      <div>
        {eyebrow ? <span className="hk-shead-eyebrow">{eyebrow}</span> : null}
        <As className={cx("hk-shead-title", display && "hk-display")}>{title}</As>
      </div>
      {action && href ? (
        <Link className="hk-link" href={href}>
          {action}
          <Icon name="arrow" size={16} />
        </Link>
      ) : null}
    </div>
  );
}

/* ---------- Events ---------- */
export function DateTile({ month, day, sub, tone }: { month: ReactNode; day: ReactNode; sub?: ReactNode; tone?: "night" }) {
  return (
    <span className={cx("hk-date", tone && `hk-date-${tone}`)}>
      <span className="hk-date-m">{month}</span>
      <span className="hk-date-d">{day}</span>
      {sub ? <span className="hk-date-s">{sub}</span> : null}
    </span>
  );
}

/** An event in a feed: arched poster with the DateTile, kind, title, place and price. The whole card links to the
    event (the design's Buy button becomes the card's label, since nothing is sold here). */
export function EventCard({
  href,
  title,
  kind,
  date,
  place,
  price,
  badge,
  tone = "brand",
  src,
  alt,
  imageLabel,
  imageHeight = 190,
}: {
  href: string;
  title: ReactNode;
  kind?: ReactNode;
  date?: { month: ReactNode; day: ReactNode; sub?: ReactNode };
  place?: ReactNode;
  price?: ReactNode;
  badge?: { tone?: Tone; label: ReactNode; icon?: IconName };
  tone?: ArchTone;
  src?: string;
  alt?: string;
  imageLabel?: ReactNode;
  imageHeight?: number;
}) {
  return (
    <Link href={href} className="hk-card hk-event">
      <ArchImage tone={tone} height={imageHeight} label={imageLabel} src={src} alt={alt}>
        {date ? <DateTile {...date} /> : null}
        {badge ? (
          <Badge tone={badge.tone ?? "zafaran"} icon={badge.icon}>
            {badge.label}
          </Badge>
        ) : null}
      </ArchImage>
      <div className="hk-card-body">
        {kind ? <span className="hk-kicker hk-kicker-brand">{kind}</span> : null}
        <h3 className="hk-card-title">{title}</h3>
        {place ? (
          <span className="hk-meta">
            <Icon name="pin" size={15} />
            {place}
          </span>
        ) : null}
        {price ? (
          <div className="hk-card-foot">
            <span className="hk-price">{price}</span>
          </div>
        ) : null}
      </div>
    </Link>
  );
}

/** One ticket price as the organizer entered it. Display only: the design's quantity stepper belongs to native
    ticketing (Phase 7), so it isn't shown. */
export function TicketTier({ name, desc, price, badge }: { name: ReactNode; desc?: ReactNode; price: ReactNode; badge?: ReactNode }) {
  return (
    <div className="hk-tier hk-tier-show">
      <div className="hk-tier-main">
        <span className="hk-tier-name">{name}</span>
        {desc ? <span className="hk-tier-desc">{desc}</span> : null}
      </div>
      <span className="hk-tier-price">
        {price}
        {badge}
      </span>
    </div>
  );
}

/** The quantity stepper of the design system (− count +), for choosing tickets. */
export function Stepper({ value, display, min = 0, max, onChange, label, less, more }: { value: number; display?: ReactNode; min?: number; max: number; onChange: (n: number) => void; label: string; less: string; more: string }) {
  return (
    <span className="hk-stepper" role="group" aria-label={label}>
      <button type="button" aria-label={less} disabled={value <= min} onClick={() => onChange(Math.max(min, value - 1))}>
        <Icon name="minus" size={16} />
      </button>
      <output aria-live="polite">{display ?? value}</output>
      <button type="button" aria-label={more} disabled={value >= max} onClick={() => onChange(Math.min(max, value + 1))}>
        <Icon name="plus" size={16} />
      </button>
    </span>
  );
}

/** A choosable ticket type (the design system's tier with a stepper): selected while its count is above zero. */
export function TicketTierPick({ name, desc, price, badge, out, on, children }: { name: ReactNode; desc?: ReactNode; price: ReactNode; badge?: ReactNode; out?: boolean; on?: boolean; children?: ReactNode }) {
  return (
    <div className={cx("hk-tier", on && "is-on", out && "is-out")}>
      <div className="hk-tier-main">
        <span className="hk-tier-name">{name}</span>
        {desc ? <span className="hk-tier-desc">{desc}</span> : null}
        <span className="hk-tier-price">
          {price}
          {badge}
        </span>
      </div>
      {children}
    </div>
  );
}

/** The design system's ticket: a night stub with the event, a cut, and the code with its QR. */
export function TicketStub({ kind, title, facts, qr, codeLabel, code, footer }: { kind: ReactNode; title: ReactNode; facts: { label: ReactNode; value: ReactNode }[]; qr?: ReactNode; codeLabel: ReactNode; code: ReactNode; footer?: ReactNode }) {
  return (
    <div className="hk-ticket">
      <div className="hk-ticket-top">
        <GirihPattern />
        <span className="hk-ticket-kind">{kind}</span>
        <h3 className="hk-ticket-title">{title}</h3>
        <div className="hk-ticket-grid">
          {facts.map((f, i) => (
            <span key={i}>
              <small>{f.label}</small>
              <b>{f.value}</b>
            </span>
          ))}
        </div>
      </div>
      <div className="hk-ticket-cut" aria-hidden="true" />
      <div className="hk-ticket-bottom">
        {qr}
        <span className="hk-ticket-code">
          <small>{codeLabel}</small>
          <b>{code}</b>
          {footer}
        </span>
      </div>
    </div>
  );
}
