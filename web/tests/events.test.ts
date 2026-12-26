// Step 50: the server's battle events become readable log lines and floating numbers.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { describeEvents, floatsFor } from '../src/game/events.ts';
import type { BattleEvent, GameView } from '../src/types/game.ts';

const fighter = (name: string) => ({ id: name.toLowerCase(), name, image: '', health: 100, maxHealth: 100, defense: 0, status: [], skills: [] });
const view = {
  players: {
    p1: { username: 'a', resources: [], status: [], connected: true, team: [fighter('Goku'), fighter('Piccolo')] },
    p2: { username: 'b', resources: [], status: [], connected: true, team: [fighter('Raditz')] },
  },
} as unknown as GameView;

const knee: BattleEvent[] = [
  { type: 'skill', side: 'p2', char: 0, skill: 'Knee Attack', target: { side: 'p1', char: 0 } },
  { type: 'absorbed', side: 'p1', char: 0, amount: 5 },
  { type: 'damage', side: 'p1', char: 0, amount: 20 },
  { type: 'status', side: 'p1', char: 0, status: 'stun', turns: 1 },
];

test('a skill and its results become one line, from the reader\'s side', () => {
  assert.deepEqual(describeEvents(view, 'p1', knee), [{
    actor: 'enemy',
    text: "Enemy Raditz used Knee Attack on your Goku: your Goku's shield took 5, your Goku −20, your Goku: Stunned (1 turn).",
  }]);
  assert.equal(describeEvents(view, 'p2', knee)[0]?.text.split(':')[0], 'Your Raditz used Knee Attack on enemy Goku');
  assert.equal(describeEvents(view, 'p2', knee)[0]?.actor, 'me');
});

test('self and team skills, defenses, knock-outs, Ki and start-of-turn effects', () => {
  const lines = describeEvents(view, 'p1', [
    { type: 'skill', side: 'p1', char: 1, skill: 'Afterimage', target: { side: 'p1', char: 1 } },
    { type: 'status', side: 'p1', char: 1, status: 'invulnerable', turns: 1 },
    { type: 'skill', side: 'p1', char: 0, skill: 'Kamehameha', target: { side: 'p2', team: true } },
    { type: 'defended', side: 'p2', char: 0, how: 'dodge' },
    { type: 'ki', side: 'p2', amount: -1 },
    { type: 'turn', side: 'p2' },
    { type: 'damage', side: 'p2', char: 0, amount: 5, tick: true },
    { type: 'ko', side: 'p2', char: 0 },
  ]).map((l) => l.text);
  assert.deepEqual(lines, [
    'Your Piccolo used Afterimage: your Piccolo: Invulnerable (1 turn).',
    'Your Goku used Kamehameha on the enemy team: enemy Raditz dodged it, the opponent loses 1 Ki.',
    "Start of the opponent's turn: enemy Raditz −5 (over time), enemy Raditz is knocked out.",
  ]);
});

test('a skill without visible results still shows who used it', () => {
  assert.deepEqual(describeEvents(view, 'p1', [{ type: 'skill', side: 'p2', char: 0, skill: 'Focus', target: { side: 'p2', char: 0 } }]),
    [{ actor: 'enemy', text: 'Enemy Raditz used Focus.' }]);
});

test('floating numbers: HP changes summed per character, plus defenses and knock-outs', () => {
  assert.deepEqual(floatsFor([
    ...knee,
    { type: 'damage', side: 'p1', char: 0, amount: 10 },
    { type: 'heal', side: 'p2', char: 0, amount: 7 },
    { type: 'defended', side: 'p1', char: 1, how: 'reflect' },
    { type: 'ko', side: 'p1', char: 0 },
  ]), [
    { side: 'p1', char: 0, text: '−30', kind: 'damage' },
    { side: 'p1', char: 0, text: 'KO', kind: 'info' },
    { side: 'p2', char: 0, text: '+7', kind: 'heal' },
    { side: 'p1', char: 1, text: 'Reflected', kind: 'info' },
  ]);
});
