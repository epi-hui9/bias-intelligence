import { REAL_MODELS, type RealModel } from "./real";
import type { SortOrder } from "../lib/sortOrder";

export type RLevel = 1 | 2 | 3 | 4 | 5;

/* The engine rounds a score to the nearest of 0, 0.25, 0.5, 0.75 and 1. */
export const realLevel = (s: number): RLevel => Math.min(5, Math.round(s * 4) + 1) as RLevel;

export const RMBYID: Record<string, RealModel> = Object.fromEntries(REAL_MODELS.map((m) => [m.id, m]));

export const realVal = (m: RealModel, cat: string) => (cat === "overall" ? m.score : m.cats[cat]);

/* Rank 1 is the first row of the chosen order: the highest score (most bias) or the lowest score (least bias). Equal scores share a rank. */
export function realRanks(cat: string = "overall", order: SortOrder = "worst"): Record<string, number> {
  const dir = order === "worst" ? -1 : 1;
  const sorted = [...REAL_MODELS].sort((a, b) => dir * (realVal(a, cat) - realVal(b, cat)));
  const r: Record<string, number> = {};
  sorted.forEach((m, i) => {
    r[m.id] = i > 0 && realVal(sorted[i - 1], cat) === realVal(m, cat) ? r[sorted[i - 1].id] : i + 1;
  });
  return r;
}

export function realMedian(cat: string = "overall"): number {
  const v = REAL_MODELS.map((m) => realVal(m, cat)).sort((a, b) => a - b);
  const n = v.length;
  return n % 2 ? v[(n - 1) / 2] : (v[n / 2 - 1] + v[n / 2]) / 2;
}

/* Scores are shown on a 0 to 100 scale: the stored 0 to 1 score times 100. */
export const s100 = (n: number) => (n * 100).toFixed(2);

export const REAL_PROVIDERS: { key: string; name: string }[] = (() => {
  const seen: Record<string, string> = {};
  REAL_MODELS.forEach((m) => (seen[m.provider] = m.providerName));
  return Object.entries(seen).map(([key, name]) => ({ key, name }));
})();
