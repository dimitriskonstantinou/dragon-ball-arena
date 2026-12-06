// Ki rules as the SERVER applies them (backend/game_engine.py: total_cost, can_afford, payment_matches_costs).
// web/tests/ki.test.ts checks this file against cases computed by the server's own functions (FE-3).
import type { CostKind, KiType, Skill } from '../types/game';

export type Cost = Skill['cost'];
export const KI_TYPES: KiType[] = ['energy', 'martial', 'spirit', 'rage'];

/** Sums cost dicts into (specific counts, random count). */
export function totalCost(costs: Cost[]): { specific: Partial<Record<KiType, number>>; random: number } {
  const specific: Partial<Record<KiType, number>> = {};
  let random = 0;
  for (const cost of costs) {
    for (const [kind, amount] of Object.entries(cost) as [CostKind, number][]) {
      if (kind === 'random') random += amount;
      else specific[kind] = (specific[kind] ?? 0) + amount;
    }
  }
  return { specific, random };
}

const count = (pool: readonly string[], kind: string) => pool.filter((d) => d === kind).length;

/** Can `pool` pay all `costs` at once? Specific types from their own dice, the rest covers random. */
export function canAfford(pool: readonly string[], costs: Cost[]): boolean {
  const { specific, random } = totalCost(costs);
  let used = 0;
  for (const [kind, amount] of Object.entries(specific) as [KiType, number][]) {
    if (count(pool, kind) < amount) return false;
    used += amount;
  }
  return pool.length - used >= random;
}

/** Does `payment` pay `costs` exactly (no die short or extra; specific needs paid with their type)? */
export function paymentMatchesCosts(payment: readonly string[], costs: Cost[]): boolean {
  const { specific, random } = totalCost(costs);
  const needed = Object.values(specific).reduce((a, b) => a + (b ?? 0), 0) + random;
  if (payment.length !== needed) return false;
  return (Object.entries(specific) as [KiType, number][]).every(([kind, amount]) => count(payment, kind) >= amount);
}

/** The dice the specific costs of `costs` take from `pool` (paid automatically), and what remains for random ones. */
export function splitPayment(pool: readonly KiType[], costs: Cost[]): { automatic: KiType[]; rest: KiType[]; random: number } {
  const { specific, random } = totalCost(costs);
  const rest = [...pool];
  const automatic: KiType[] = [];
  for (const [kind, amount] of Object.entries(specific) as [KiType, number][]) {
    for (let i = 0; i < amount; i++) {
      const at = rest.indexOf(kind);
      if (at >= 0) automatic.push(...rest.splice(at, 1));
    }
  }
  return { automatic, rest, random };
}
