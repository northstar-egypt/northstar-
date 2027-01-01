/**
 * The scout's job in four steps: find a player, watch them, check them, decide. The scout's menu
 * shows the steps, and each step's pages are tabs under it, so the screens read as one process.
 * Watch, Check and Decide open on a worklist: the cases waiting at that step, which the API works
 * out from the reports and the player's record (apps/api/app/services/cases.py).
 * Which role may open a page is not decided here: that is ROUTE_ROLES in lib/auth.tsx.
 */

import type { CaseStep } from "./types";

export interface ScoutStep {
  /** The cases on this step's worklist; null for Find, which has none. */
  waiting: CaseStep | null;
  label: string;
  /** Where the step opens: its first page. */
  href: string;
  hint: string;
  pages: { href: string; label: string }[];
}

export const SCOUT_STEPS: ScoutStep[] = [
  {
    waiting: null,
    label: "Find",
    href: "/search",
    hint: "Search, or start from what a team is missing",
    pages: [
      { href: "/search", label: "Search" },
      { href: "/ask", label: "Ask" },
      { href: "/explore", label: "Explore" },
      { href: "/club", label: "Clubs" },
      { href: "/gaps", label: "Team gaps" },
      { href: "/submissions", label: "Players abroad" },
      { href: "/shortlist", label: "Your shortlist" },
    ],
  },
  {
    waiting: "watch",
    label: "Watch",
    href: "/watch",
    hint: "Players who need a match report",
    pages: [
      { href: "/watch", label: "To watch" },
      { href: "/video", label: "Match video" },
      { href: "/insights", label: "Match insights" },
    ],
  },
  {
    waiting: "check",
    label: "Check",
    href: "/check",
    hint: "Players with an open question",
    pages: [
      { href: "/check", label: "To check" },
      { href: "/compare", label: "Compare" },
      { href: "/explore/finishing", label: "Finishing" },
    ],
  },
  {
    waiting: "decide",
    label: "Decide",
    href: "/decide",
    hint: "Players ready for a decision",
    pages: [{ href: "/decide", label: "To decide" }],
  },
];

const under = (path: string, href: string) => path === href || path.startsWith(`${href}/`);

/**
 * The step a path belongs to, and its page. The longest address wins, because
 * /explore/finishing (Check) sits under /explore (Find). A player's file is Check, with no page.
 */
export function scoutStepFor(path: string): { step: ScoutStep; page: string | null } | null {
  let best: { step: ScoutStep; page: string } | null = null;
  for (const step of SCOUT_STEPS) {
    for (const { href } of step.pages) {
      if (under(path, href) && href.length > (best?.page.length ?? 0)) best = { step, page: href };
    }
  }
  if (best) return best;
  return under(path, "/players") ? { step: SCOUT_STEPS[2], page: null } : null;
}
