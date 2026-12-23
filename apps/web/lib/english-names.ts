/**
 * Player, staff and club names in English letters.
 *
 * The records keep the name as it was written, usually in Arabic, because that is the name on the
 * birth certificate and the one the duplicate check compares. What people read on screen is the
 * English spelling, converted here as the data arrives (lib/api.ts), so no screen does it itself.
 *
 * Only whole names made of words in english-names.json are converted. Arabic leaves out short
 * vowels, so an unknown name cannot be spelled by rule: it stays as it was written. Add the word to
 * the JSON to cover it. The Arabic layout shows the names as recorded.
 */
import TABLE from "./english-names.json";

const ARABIC_RUN = /[\u0621-\u064a]+(?: +[\u0621-\u064a]+)*/g;

/** Spellings people mix up when typing: a missing hamza, or a final ya written without its dots. */
function plain(text: string): string {
  return text.replace(/[أإآ]/g, "ا").replace(/ؤ/g, "و").replace(/ى/g, "ي").replace(/ +/g, " ");
}

const PHRASES = new Map(Object.entries(TABLE.phrases).map(([ar, en]) => [plain(ar), en]));
const WORDS = new Map(Object.entries(TABLE.words).map(([ar, en]) => [plain(ar), en]));

function convert(run: string): string {
  const words = plain(run).split(" ");
  const out: string[] = [];
  for (let i = 0; i < words.length; ) {
    let taken = 0;
    for (let n = Math.min(5, words.length - i); n > 0 && !taken; n--) {
      const part = words.slice(i, i + n).join(" ");
      const english = PHRASES.get(part) ?? (n === 1 ? WORDS.get(part) : undefined);
      if (english) {
        out.push(english);
        taken = n;
      }
    }
    if (!taken) return run;
    i += taken;
  }
  return out.join(" ");
}

export function inEnglish(text: string): string {
  return text.replace(ARABIC_RUN, convert);
}

/** Left as recorded: the two spellings a duplicate case compares, and the reader's own query. */
const AS_WRITTEN = new Set(["fields", "chips"]);

function walk(value: unknown): unknown {
  if (typeof value === "string") return inEnglish(value);
  if (Array.isArray(value)) return value.map(walk);
  if (value && typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, AS_WRITTEN.has(k) ? v : walk(v)]));
  }
  return value;
}

/** The names in a response, in English letters, unless the reader chose the Arabic layout. */
export function withEnglishNames<T>(data: T): T {
  if (typeof window === "undefined") return data;
  try {
    if (localStorage.getItem("northstar-layout") === "rtl") return data;
  } catch {
    // Storage can be disabled; English is the default.
  }
  return walk(data) as T;
}
