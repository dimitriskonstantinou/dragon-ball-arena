import type { Skill, Status } from '../types/game';

type Kind = 'buff' | 'debuff' | 'stun';

/** Every status the engine creates (game_engine.add_status), with a player-facing label (FE-9: no internal names). */
export const STATUS_META: Record<string, { icon: string; label: string; kind: Kind }> = {
  stun: { icon: '⚡', label: 'Stunned', kind: 'stun' },
  silence: { icon: '🔇', label: 'Silenced', kind: 'debuff' },
  dot: { icon: '☠️', label: 'Bleeding', kind: 'debuff' },
  hot: { icon: '💚', label: 'Regenerating', kind: 'buff' },
  heal_block: { icon: '🚫', label: 'Healing blocked', kind: 'debuff' },
  invulnerable: { icon: '🛡️', label: 'Invulnerable', kind: 'buff' },
  physical_invulnerable: { icon: '🛡️', label: 'Immune to physical', kind: 'buff' },
  chakra_invulnerable: { icon: '🛡️', label: 'Immune to Ki', kind: 'buff' },
  mental_invulnerable: { icon: '🛡️', label: 'Immune to mental', kind: 'buff' },
  dodge: { icon: '💨', label: 'Dodge ready', kind: 'buff' },
  counter: { icon: '🔁', label: 'Counter ready', kind: 'buff' },
  reflect: { icon: '🪞', label: 'Reflect ready', kind: 'buff' },
  chakra_restrict: { icon: '🔒', label: 'Ki locked', kind: 'debuff' },
  chakra_drain_over_time: { icon: '🌀', label: 'Ki drain', kind: 'debuff' },
  protected: { icon: '🙏', label: 'Protected', kind: 'buff' },
  delayed_damage: { icon: '💥', label: 'Charging hit', kind: 'debuff' },
  expiring_defense: { icon: '🛡️', label: 'Shield (fades)', kind: 'buff' },
  primed_mark: { icon: '✨', label: 'Powered up', kind: 'buff' },
  marked_for_counter: { icon: '🎯', label: 'Trap set', kind: 'debuff' },
};

const PERCENT: Record<string, { icon: string; what: string; goodWhenNegative: boolean }> = {
  damage_taken_mod: { icon: '🎯', what: 'damage taken', goodWhenNegative: true },
  damage_dealt_mod: { icon: '⚔️', what: 'damage dealt', goodWhenNegative: false },
  heal_received_mod: { icon: '💉', what: 'healing received', goodWhenNegative: false },
  heal_dealt_mod: { icon: '💉', what: 'healing dealt', goodWhenNegative: false },
};

export function describeStatus(s: Status): { icon: string; label: string; kind: Kind } {
  const pct = PERCENT[s.type];
  if (pct) {
    const value = Math.round((s.value ?? 0) * 100);
    const good = pct.goodWhenNegative ? value < 0 : value >= 0;
    return { icon: pct.icon, label: `${value >= 0 ? '+' : ''}${value}% ${pct.what}`, kind: good ? 'buff' : 'debuff' };
  }
  return STATUS_META[s.type] ?? { icon: '❔', label: s.type.replace(/_/g, ' '), kind: 'debuff' };
}

/** Durations are ticks: 2 per turn; 1 left = it ends after this turn. */
export function turnsLeft(duration: number): string {
  if (duration <= 1) return 'ends after this turn';
  const turns = Math.ceil(duration / 2);
  return `${turns} turn${turns === 1 ? '' : 's'}`;
}

const has = (statuses: Status[], type: string, classes: string[] = []) =>
  statuses.some((s) => s.type === type && (!s.classes || s.classes.length === 0 || s.classes.some((c) => classes.includes(c))));

/** game_engine.is_invulnerable / is_targetable_by: may `skill` pick this enemy? (The server decides; this is the cue.) */
export function canTarget(statuses: Status[], skill: Skill): boolean {
  if (skill.ignores_invulnerable) return true;
  const types = statuses.map((s) => s.type);
  return !types.includes('invulnerable') && !(skill.classes ?? []).some((c) => types.includes(`${c}_invulnerable`));
}

export const isStunned = (statuses: Status[]) => has(statuses, 'stun');
export const isSilencedFor = (statuses: Status[], skill: Skill) => has(statuses, 'silence', skill.classes ?? []);
