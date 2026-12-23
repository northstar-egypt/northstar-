/** The words a case is shown in, shared by the player's file and the worklists. */

import type { CaseEntry, CaseVerdict, ScoutCase } from "./types";

export const VERDICT: Record<CaseVerdict, { action: string; done: string; tone: "good" | "warn" | "bad" }> = {
  sign: { action: "Sign", done: "Decided to sign", tone: "good" },
  watch: { action: "Keep watching", done: "Decided to keep watching", tone: "warn" },
  drop: { action: "Drop", done: "Decided to drop", tone: "bad" },
};

export const reportsOf = (c: ScoutCase): CaseEntry[] => c.entries.filter((e) => e.kind === "report");
export const lastDecision = (c: ScoutCase): CaseEntry | undefined =>
  c.entries.filter((e) => e.kind === "decision").at(-1);

export const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;

/** How the player came to be scouted. */
export function foundLine(c: ScoutCase): string {
  if (c.foundVia === "overlooked") return `On the overlooked talent list. ${c.foundReason}`;
  if (c.foundVia === "breakout") return `Stepped up this season. ${c.foundReason}${/[.!?]$/.test(c.foundReason) ? "" : "."}`;
  return "Found by a scout.";
}

/** What the case is waiting for, in one line. */
export function nextLine(c: ScoutCase): string {
  const reports = reportsOf(c).length;
  const last = lastDecision(c);
  if (c.step === "decided" && last?.verdict) return `${VERDICT[last.verdict].done} on ${last.writtenOn}.`;
  if (c.step === "watch") {
    if (reports >= c.reportsWanted) return "Kept under watch. Needs a new match report.";
    return `${reports} of ${c.reportsWanted} match reports.`;
  }
  if (c.step === "check") {
    const open = c.checks.filter((k) => k.state === "open");
    return open.map((k) => k.label).join(" ");
  }
  return "Watched and checked. Ready for a decision.";
}
