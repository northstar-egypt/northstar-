/**
 * The scout allocation result, worked out ahead of time: how many future professionals each plan
 * finds, for every budget of scout-days, governorate by governorate. Written by
 * `python -m ml.scouting_map`, which refuses to write unless it equals the two tables in
 * ml/README.md "Where scouts should go". Read by the public map and the federation's simulator.
 */

export interface PlanAtBudget {
  /** Future professionals seen, mean of the simulated countries. */
  seen: number;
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
  if (!response.ok) throw new Error("The simulation's saved results are missing. Run python -m ml.scouting_map.");
  return response.json();
}

/** A mean to one decimal, without a needless ".0". */
export const one = (x: number) => (Math.abs(x - Math.round(x)) < 0.05 ? Math.round(x).toString() : x.toFixed(1));
