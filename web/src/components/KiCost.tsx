import type { CostKind, Skill } from '../types/game';

// Symbol + color, so the four Ki types can be told apart without color (UI_PLAN "Visual language").
export const KI: Record<CostKind, { symbol: string; label: string }> = {
  energy: { symbol: '⚡', label: 'Energy' },
  martial: { symbol: '✊', label: 'Martial' },
  spirit: { symbol: '✦', label: 'Spirit' },
  rage: { symbol: '🔥', label: 'Rage' },
  random: { symbol: '?', label: 'any type' },
};
const ORDER: CostKind[] = ['energy', 'martial', 'spirit', 'rage', 'random'];

export function KiCost({ cost }: { cost: Skill['cost'] }) {
  const parts = ORDER.flatMap((kind) => Array.from({ length: cost[kind] ?? 0 }, () => kind));
  if (parts.length === 0) return <span className="ki-cost ki-free">Free</span>;
  const label = ORDER.filter((k) => cost[k]).map((k) => `${cost[k]} ${KI[k].label}`).join(', ');
  return (
    <span className="ki-cost" role="img" aria-label={`Cost: ${label}`} title={`Cost: ${label}`}>
      {parts.map((kind, i) => (
        <span key={i} className={`ki ki-${kind}`} aria-hidden="true">
          {KI[kind].symbol}
        </span>
      ))}
    </span>
  );
}
