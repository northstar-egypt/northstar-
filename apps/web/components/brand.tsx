/**
 * NorthStar's own marks, drawn rather than borrowed.
 *
 *   Star    the five-pointed star of ancient Egyptian tomb ceilings: a star over the Nile, which
 *           is the name of the product
 *   Ripple  the water zigzag, the hieroglyph for the letter N, used as the hem of a kit
 *   Shirt   how a player appears. There are no photos of players (minors' photos are not
 *           collected), and a shirt says "footballer" where initials in a circle say "account"
 *
 * The three kits: home red, away white, third black and gold. See globals.css, "The three strips".
 */

import { cx, initials } from "@/lib/format";

export type Kit = "home" | "away" | "third";

/** Five slender arms around a centre, as painted. `size` is the drawn width in pixels. */
export function Star({ size = 24, className, heart }: { size?: number; className?: string; heart?: string }) {
  return (
    <svg width={size} height={size} viewBox="-50 -50 100 100" className={className} aria-hidden="true" focusable="false">
      <path d={STAR} fill="currentColor" />
      <circle r="8" fill={heart ?? "transparent"} />
    </svg>
  );
}

const point = (radius: number, turn: number) => {
  const a = (turn * Math.PI) / 180;
  return `${(radius * Math.sin(a)).toFixed(1)} ${(-radius * Math.cos(a)).toFixed(1)}`;
};
/** Each arm ends blunt, about a sixth of its length wide, like the brush strokes on a ceiling. */
export const STAR = `M${[0, 72, 144, 216, 288].map((t) => `${point(49, t - 5)} L${point(49, t + 5)} L${point(14, t + 36)}`).join(" L")}Z`;

export function Wordmark({ className, size = 28 }: { className?: string; size?: number }) {
  return (
    <span className={cx("display inline-flex items-center gap-2 leading-none", className)} style={{ fontSize: size }}>
      <Star size={size * 1.05} className="text-brand-500" />
      <span>NorthStar</span>
    </span>
  );
}

export function Ripple({ className }: { className?: string }) {
  return <div className={cx("ripple", className)} aria-hidden="true" />;
}

const SHIRT_COLOURS: Record<Kit, { body: string; trim: string; ink: string }> = {
  home: { body: "#c8102e", trim: "#0a0a0b", ink: "#ffffff" },
  away: { body: "#f4f4f5", trim: "#c8102e", ink: "#0a0a0b" },
  third: { body: "#0a0a0b", trim: "#f0c75e", ink: "#f0c75e" },
};

/** Which strip a player wears: academy players the home red, professionals the away white, and
 * players abroad the third kit. The tier is always written beside it as well. */
export function kitFor(tier: string | null | undefined): Kit {
  return tier === "pro" ? "away" : tier === "diaspora" ? "third" : "home";
}

/** The back of a shirt: a name or initials, and a position large where the number goes. */
export function Shirt({ size = 40, kit = "home", big, small, className }: {
  size?: number; kit?: Kit; /** Letters where the number goes. Empty draws the star instead. */
  big: string; small?: string; className?: string;
}) {
  const c = SHIRT_COLOURS[kit];
  const letters = Array.from(big.replace(/\u200c/g, "")).length;
  const detailed = size >= 90;
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" className={cx("flex-none select-none", className)} aria-hidden="true" focusable="false">
      <path d="M34 7 L18 13 L2 39 L19 49 L24 41 V95 H76 V41 L81 49 L98 39 L82 13 L66 7 C61 16 39 16 34 7Z" fill={c.body} stroke={kit === "third" ? c.trim : "none"} strokeWidth="2.500" />
      <path d="M34 7 C39 16 61 16 66 7 L61.5 5.5 C57 11 43 11 38.500 5.5Z" fill={c.trim} />
      <path d="M2.900 37.600 L19.900 47.600 M97.100 37.600 L80.100 47.600" stroke={c.trim} strokeWidth="4" />
      {detailed ? <path d="M24 92 l4.333 -4 l4.333 4 l4.333 -4 l4.333 4 l4.333 -4 l4.333 4 l4.333 -4 l4.333 4 l4.333 -4 l4.333 4 l4.333 -4 l4.333 4" fill="none" stroke={c.trim} strokeWidth="1.800" /> : null}
      {small ? (
        <text x="50" y="33" textAnchor="middle" fill={c.ink} className="font-display" fontStyle="italic" fontWeight="700" fontSize={Math.min(9, 84 / Math.max(6, small.length))}>{small}</text>
      ) : null}
      {letters === 0 ? <path d={STAR} transform="translate(50 60) scale(.34)" fill={c.ink} /> : null}
      <text x="49" y={small ? 72 : 69} textAnchor="middle" fill={c.ink} className="font-display" fontStyle="italic" fontWeight="800"
        fontSize={small ? (letters > 2 ? 32 : 44) : letters > 2 ? 26 : 34}>{big}</text>
    </svg>
  );
}

/** A painted ceiling: rows of stars, offset. Decoration for the front door and the login. */
export function StarCeiling({ className }: { className?: string }) {
  return (
    <svg className={className} aria-hidden="true" focusable="false">
      <defs>
        <pattern id="ceiling" width="92" height="92" patternUnits="userSpaceOnUse">
          <path d={STAR} transform="translate(23 23) scale(.34)" fill="currentColor" />
          <path d={STAR} transform="translate(69 69) scale(.34)" fill="currentColor" />
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill="url(#ceiling)" />
    </svg>
  );
}

/** What goes where the number would: a short position (ST, CDM), or initials when there is none. */
export function shirtText(position: string | null | undefined, name: string | null | undefined): string {
  return position && position.length <= 3 ? position : initials(name);
}

/** Pitch markings, cropped large behind a hero. Decoration only. */
export function PitchLines({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 560 460" preserveAspectRatio="xMaxYMid slice" className={className} aria-hidden="true" focusable="false">
      <g fill="none" stroke="var(--kit-lines)" strokeWidth="7" transform="translate(120 -60) skewX(-11)">
        <path d="M330 -80 V640" />
        <circle cx="330" cy="280" r="150" />
        <path d="M560 60 H760 M560 60 V500 H760" />
        <path d="M560 190 A120 120 0 0 0 560 370" />
      </g>
      <g transform="translate(120 -60) skewX(-11)"><circle cx="330" cy="280" r="12" fill="var(--kit-lines)" /></g>
    </svg>
  );
}

/** Spelled out so Tailwind keeps the classes. */
const KIT_CLASS: Record<Kit, string> = { home: "kit-home", away: "kit-away", third: "kit-third" };

const ARABIC = /[\u0600-\u06ff]/;

export interface HeroFigure {
  label: string;
  value: React.ReactNode;
  /** `mark` picks out the one figure that needs a person. */
  tone?: "plain" | "mark";
  hint?: string;
}

/** The top of a role's home, or of a player's file: a full-width block in one of the three kits. */
export function Hero({ kit, title, lead, meta, actions, figures, aside, children }: {
  kit: Kit;
  title: string;
  lead?: React.ReactNode;
  meta?: React.ReactNode;
  actions?: React.ReactNode;
  figures?: HeroFigure[];
  aside?: React.ReactNode;
  children?: React.ReactNode;
}) {
  // Arabic letters reach further below the line than capitals do, so a name needs more room.
  const arabic = ARABIC.test(title);
  return (
    <header className={cx("kit bleed -mt-[var(--main-top)]", KIT_CLASS[kit])}>
      <PitchLines className="absolute inset-y-0 end-0 -z-10 h-full w-full opacity-60 rtl:-scale-x-100 sm:w-[46rem] sm:opacity-100" />
      <div className="flex items-end justify-between gap-6 pt-9 sm:pt-12">
        <div className="min-w-0 flex-1 pb-8 sm:pb-10">
          {meta ? <div className="mb-3 font-medium text-[color:var(--kit-mark)]">{meta}</div> : null}
          <h1 className={cx("rise max-w-[16ch]", arabic && "leading-[1.3]")}><bdi>{title}</bdi></h1>
          {lead ? <p className="mt-3 max-w-xl text-lg text-[color:var(--kit-soft)]">{lead}</p> : null}
          {children}
          {actions ? <div className="mt-6 flex flex-wrap gap-x-4 gap-y-3 ps-1">{actions}</div> : null}
        </div>
        {aside ? <div className="hidden shrink-0 self-end md:block">{aside}</div> : null}
      </div>
      {figures?.length ? (
        <dl className="grid grid-cols-2 gap-x-6 gap-y-5 pb-9 sm:flex sm:flex-wrap sm:gap-x-12">
          {figures.map((f) => (
            <div key={f.label} className="flex min-w-0 flex-col-reverse justify-end sm:max-w-[13rem]">
              <dt className="mt-1 text-sm leading-snug text-[color:var(--kit-soft)]">{f.label}{f.hint ? <span className="block">{f.hint}</span> : null}</dt>
              <dd className={cx("display text-6xl tabular-nums", f.tone === "mark" && "text-[color:var(--kit-mark)]")}>{f.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <Ripple className="bleed mb-[-1px] text-[color:var(--kit-hem)]" />
    </header>
  );
}
