/** Small formatting helpers shared across screens. No dependencies on purpose. */

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

/** Formats a number for display, keeping digits column friendly. */
export function num(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "no data";
  return value.toLocaleString("en-GB", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function pct(value: number): string {
  return `${Math.round(value * 100)}%`;
}

/** 1st, 2nd, 3rd, 38th. Percentiles read badly without the suffix. */
export function ordinal(n: number): string {
  const rounded = Math.round(n);
  const mod100 = rounded % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${rounded}th`;
  switch (rounded % 10) {
    case 1: return `${rounded}st`;
    case 2: return `${rounded}nd`;
    case 3: return `${rounded}rd`;
    default: return `${rounded}th`;
  }
}

export function daysLabel(days: number | null): string {
  if (days === null) return "never";
  if (days === 0) return "today";
  if (days === 1) return "yesterday";
  return `${days} days ago`;
}

/**
 * Staleness thresholds. Ninety days is a placeholder, not a decision: see the open question in
 * `docs/wireframes/02-coach-dashboard.html`. It probably differs between a youth academy and a
 * professional club.
 */
export const STALE_DAYS = 90;

export function isStale(days: number | null): boolean {
  return days === null || days >= STALE_DAYS;
}

/** Age from a date of birth, as "14y 2m". Returns null when the source hid the date. */
export function ageLabel(dateOfBirth: string | null | undefined, now = new Date()): string | null {
  if (!dateOfBirth) return null;
  const dob = new Date(dateOfBirth);
  if (Number.isNaN(dob.getTime())) return null;
  let months = (now.getFullYear() - dob.getFullYear()) * 12 + (now.getMonth() - dob.getMonth());
  if (now.getDate() < dob.getDate()) months -= 1;
  if (months < 0) return null;
  return `${Math.floor(months / 12)}y ${months % 12}m`;
}

/** True when the player is under 18 today. The API is authoritative; this is for the entry form. */
export function isMinorFrom(dateOfBirth: string, now = new Date()): boolean | null {
  const dob = new Date(dateOfBirth);
  if (Number.isNaN(dob.getTime())) return null;
  const eighteenth = new Date(dob);
  eighteenth.setFullYear(eighteenth.getFullYear() + 18);
  return now < eighteenth;
}

/** Today where the person is, as yyyy-mm-dd. toISOString alone gives the UTC date, which in Cairo is
 * still yesterday for the first hours after midnight. */
export function today(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

export function shortDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { month: "short", year: "numeric" });
}

/**
 * Flags grouped by type, one chip each, with how many cases. A record can be in several
 * duplicate cases at once (one per other record it matches), and a chip per case repeated
 * the same label and the same React key.
 */
export function flagsByType<F extends { type: string; label: string; confidence?: number | null }>(
  flags: F[],
): (F & { count: number })[] {
  const out = new Map<string, F & { count: number }>();
  for (const flag of flags) {
    const seen = out.get(flag.type);
    if (!seen) out.set(flag.type, { ...flag, count: 1 });
    else {
      seen.count += 1;
      // The highest confidence among the cases, when any has one.
      if ((flag.confidence ?? -1) > (seen.confidence ?? -1)) seen.confidence = flag.confidence;
    }
  }
  return [...out.values()];
}

/** " ×3" after a grouped chip's label, nothing for one. */
export function times(count: number): string {
  return count > 1 ? ` ×${count}` : "";
}

/** First letters of the first and last names. In Arabic a zero-width non-joiner keeps the two
 * letters apart, as initials, instead of joining them into a word. */
export function initials(name: string | null | undefined): string {
  const words = (name ?? "").trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return "";
  const first = Array.from(words[0])[0];
  const last = words.length > 1 ? Array.from(words[words.length - 1])[0] : "";
  const arabic = [first, last].some((c) => c && c.charCodeAt(0) >= 0x0600 && c.charCodeAt(0) <= 0x06ff);
  const zeroWidthNonJoiner = String.fromCharCode(0x200c);
  return arabic ? [first, last].filter(Boolean).join(zeroWidthNonJoiner) : (first + last).toUpperCase();
}
