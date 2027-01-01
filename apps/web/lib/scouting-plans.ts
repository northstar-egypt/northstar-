/**
 * The scout allocation result, worked out ahead of time: how many future professionals each plan
 * finds, for every budget of scout-days, governorate by governorate. Written by
 * `python -m ml.scouting_map`, which refuses to write unless it equals the two tables in
 * ml/README.md "Where scouts should go". Read by the public map and the federation's simulator.
 */

export interface PlanAtBudget {
  /** Future professionals seen, mean of the simulated countries. */
  seen: number;
  /** The same count in each simulated country, in the order of `seeds`. */
  seenBySeed: number[];
  /** Governorates with at least one visit, mean of the simulated countries. */
  governorates: number;
  /** Academies visited, mean of the simulated countries. */
  visits: number;
  /** governorate: [future pros seen, academies visited], means over the seeds. */
  byGovernorate: Record<string, [number, number]>;
}

export interface Academy {
  governorate: string;
  players: number;
  pros: number;
}

export interface ScoutingPlans {
  seeds: number[];
  players: number;
  academies: number;
  base: string;
  budgets: number[];
  /** `days` is what a visit costs, worked out from the `capital`, [latitude, longitude]. */
  governorates: Record<string, { name: string; academies: number; days: number; pros: number; capital: [number, number] }>;
  plans: Record<string, Record<string, PlanAtBudget>>;
  dots: { seed: number; academies: Academy[]; visits: Record<string, Record<string, number[]>> };
}

/** NorthStar's two plans: cover every governorate first, or chase the most future pros. */
export const FAIR = "NorthStar, every governorate";
export const GREEDY = "NorthStar, most pros";
export const NEAREST = "Nearest academies first";
export const PERFECT = "Perfect knowledge";

export async function getScoutingPlans(): Promise<ScoutingPlans> {
  const response = await fetch("/story/scouting-map.sample.json");
  if (!response.ok) throw new Error("The simulation's results could not be loaded.");
  return response.json();
}

/** How one plan's count compares with another's: the mean difference, and the lowest and highest of
 * it in one simulated country, all in whole players. */
export function difference(a: PlanAtBudget, b: PlanAtBudget): { mean: number; low: number; high: number } {
  const each = a.seenBySeed.map((n, i) => n - b.seenBySeed[i]);
  return { mean: Math.round(each.reduce((sum, d) => sum + d, 0) / each.length), low: Math.min(...each), high: Math.max(...each) };
}

/** "6 fewer", "14 more", "the same number". */
export const moreOrFewer = (d: number) => (d === 0 ? "the same number" : `${Math.abs(d)} ${d > 0 ? "more" : "fewer"}`);

/** How far a difference moved between the simulated countries. */
export function spreadWords({ low, high }: { low: number; high: number }, countries: number): string {
  if (low === high) return `It was the same in all ${countries} simulated countries.`;
  const words = `Across the ${countries} simulated countries it ran from ${moreOrFewer(low)} to ${moreOrFewer(high)}`;
  return low < 0 && high > 0 ? `${words}, so neither is clearly better.` : `${words}.`;
}

/** A mean to one decimal, without a needless ".0". */
export const one = (x: number) => (Math.abs(x - Math.round(x)) < 0.05 ? Math.round(x).toString() : x.toFixed(1));
