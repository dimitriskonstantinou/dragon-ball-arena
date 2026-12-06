// The interface's Ki rules must give the server's answers (FE-3). Cases: tools/ki_vectors.py (server functions).
// Run: npm test (Node 24 runs TypeScript directly).
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { canAfford, paymentMatchesCosts, splitPayment, type Cost } from '../src/game/ki.ts';
import type { KiType } from '../src/types/game.ts';

interface Vectors {
  afford: { pool: KiType[]; costs: Cost[]; expected: boolean }[];
  payments: { payment: KiType[]; costs: Cost[]; expected: boolean }[];
}
const vectors = JSON.parse(readFileSync(new URL('./ki-vectors.json', import.meta.url), 'utf-8')) as Vectors;

test('canAfford agrees with the server on every case', () => {
  assert.ok(vectors.afford.length >= 300);
  const wrong = vectors.afford.filter((c) => canAfford(c.pool, c.costs) !== c.expected);
  assert.deepEqual(wrong, []);
});

test('paymentMatchesCosts agrees with the server on every case', () => {
  const wrong = vectors.payments.filter((c) => paymentMatchesCosts(c.payment, c.costs) !== c.expected);
  assert.deepEqual(wrong, []);
});

test('the automatic part plus any random dice is a payment the server accepts', () => {
  for (const c of vectors.afford.filter((x) => x.expected)) {
    const { automatic, rest, random } = splitPayment(c.pool, c.costs);
    assert.ok(paymentMatchesCosts([...automatic, ...rest.slice(0, random)], c.costs), JSON.stringify(c));
  }
});

test('the old interface got cases wrong that the new one gets right (FE-3)', () => {
  // The old client took random costs from the front of the pool, one skill at a time.
  const oldWay = (pool: string[], costs: Cost[]) => {
    let rest = [...pool];
    for (const cost of costs) {
      for (const [kind, n] of Object.entries(cost)) {
        if (kind === 'random') continue;
        for (let i = 0; i < (n ?? 0); i++) {
          const at = rest.indexOf(kind);
          if (at < 0) return false;
          rest.splice(at, 1);
        }
      }
      for (let i = 0; i < (cost.random ?? 0); i++) {
        if (rest.length === 0) return false;
        rest.shift();
      }
    }
    return true;
  };
  const disagree = vectors.afford.filter((c) => oldWay(c.pool, c.costs) !== c.expected).length;
  console.log(`  old way disagreed with the server in ${disagree} of ${vectors.afford.length} cases`);
  assert.ok(disagree > 0);
});
