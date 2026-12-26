import type { BattleEvent, GameView, Role, Spot } from '../types/game';
import { describeStatus } from './status.ts';

/** One battle-log entry: a skill and what it did, or the start-of-turn effects. `actor` colors it (you / opponent). */
export interface LogEntry { text: string; actor: 'me' | 'enemy' | 'none' }
/** A number (or word) that floats over a portrait for a moment. */
export interface Float { side: Role; char: number; text: string; kind: 'damage' | 'heal' | 'info' }

const DEFENDED = { dodge: 'dodged it', counter: 'countered it', reflect: 'reflected it' } as const;

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Turns the server's battle events into readable log entries for `role` ("your Goku" / "enemy Raditz"). */
export function describeEvents(view: GameView, role: Role, events: BattleEvent[]): LogEntry[] {
  const who = (s: Spot) => `${s.side === role ? 'your' : 'enemy'} ${view.players[s.side]?.team[s.char]?.name ?? '?'}`;
  const entries: { head: string; actor: LogEntry['actor']; results: string[] }[] = [];
  const current = () => {
    let last = entries[entries.length - 1];
    if (!last) entries.push(last = { head: '', actor: 'none', results: [] });
    return last;
  };
  for (const e of events) {
    switch (e.type) {
      case 'skill': {
        const t = e.target;
        const on = 'team' in t
          ? (t.side === role ? ' on your team' : ' on the enemy team')
          : t.side === e.side && t.char === e.char ? '' : ` on ${who(t)}`;
        entries.push({ head: `${capitalize(who(e))} used ${e.skill}${on}`, actor: e.side === role ? 'me' : 'enemy', results: [] });
        break;
      }
      case 'turn':
        entries.push({ head: e.side === role ? 'Start of your turn' : "Start of the opponent's turn", actor: 'none', results: [] });
        break;
      case 'damage':
        current().results.push(`${who(e)} −${e.amount}${e.tick ? ' (over time)' : ''}`);
        break;
      case 'heal':
        current().results.push(`${who(e)} +${e.amount} HP${e.tick ? ' (over time)' : ''}`);
        break;
      case 'absorbed':
        current().results.push(`${who(e)}'s shield took ${e.amount}`);
        break;
      case 'shield':
        current().results.push(`${who(e)} +${e.amount} shield`);
        break;
      case 'shield_faded':
        current().results.push(`${who(e)}'s shield faded (−${e.amount})`);
        break;
      case 'status': {
        const label = describeStatus({ type: e.status, value: e.value, duration: e.turns * 2 }).label;
        current().results.push(`${who(e)}: ${label} (${e.turns} turn${e.turns === 1 ? '' : 's'})`);
        break;
      }
      case 'removed':
        current().results.push(`${who(e)}: no longer ${describeStatus({ type: e.status, duration: 0 }).label}`);
        break;
      case 'defended':
        current().results.push(`${who(e)} ${DEFENDED[e.how]}`);
        break;
      case 'ko':
        current().results.push(`${who(e)} is knocked out`);
        break;
      case 'ki':
        current().results.push(e.side === role
          ? `you ${e.amount < 0 ? 'lose' : 'gain'} ${Math.abs(e.amount)} Ki`
          : `the opponent ${e.amount < 0 ? 'loses' : 'gains'} ${Math.abs(e.amount)} Ki`);
        break;
    }
  }
  return entries
    .filter((x) => x.head || x.results.length)
    .map((x) => ({
      actor: x.actor,
      text: x.head
        ? `${x.head}${x.results.length ? `: ${x.results.join(', ')}` : ''}.`
        : `${capitalize(x.results.join(', '))}.`,
    }));
}

/** What floats over each portrait: HP lost / gained (summed per character) and the defenses that answered. */
export function floatsFor(events: BattleEvent[]): Float[] {
  const totals = new Map<string, { side: Role; char: number; damage: number; heal: number; words: string[] }>();
  const at = (s: Spot) => {
    const key = `${s.side}:${s.char}`;
    if (!totals.has(key)) totals.set(key, { side: s.side, char: s.char, damage: 0, heal: 0, words: [] });
    return totals.get(key)!;
  };
  for (const e of events) {
    if (e.type === 'damage') at(e).damage += e.amount;
    else if (e.type === 'heal') at(e).heal += e.amount;
    else if (e.type === 'defended') at(e).words.push(capitalize(e.how === 'dodge' ? 'dodged' : e.how === 'counter' ? 'countered' : 'reflected'));
    else if (e.type === 'ko') at(e).words.push('KO');
  }
  const floats: Float[] = [];
  for (const t of totals.values()) {
    if (t.damage) floats.push({ side: t.side, char: t.char, text: `−${t.damage}`, kind: 'damage' });
    if (t.heal) floats.push({ side: t.side, char: t.char, text: `+${t.heal}`, kind: 'heal' });
    for (const w of t.words) floats.push({ side: t.side, char: t.char, text: w, kind: 'info' });
  }
  return floats;
}
