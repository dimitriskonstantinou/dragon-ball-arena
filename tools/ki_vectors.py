"""
Shared test cases for "can these dice pay for these skills?" (FE-3): computed by the SERVER's own functions
(game_engine.can_afford / payment_matches_costs), so the new interface (web/src/game/ki.ts) can be tested against
exactly the same answers (web/tests/ki.test.ts). test_game_engine.py fails when the engine changes and this file
wasn't regenerated. From the repo root:

    python tools/ki_vectors.py            # rewrites web/tests/ki-vectors.json
"""
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'backend'))
import game_engine  # noqa: E402

OUT = os.path.join(ROOT, 'web', 'tests', 'ki-vectors.json')
TYPES = ['energy', 'martial', 'spirit', 'rage']


def cases():
    rng = random.Random(4807)   # fixed: the file only changes when the rules change
    afford, payments = [], []
    for _ in range(300):
        pool = [rng.choice(TYPES) for _ in range(rng.randint(0, 8))]
        costs = []
        for _ in range(rng.randint(1, 3)):
            cost = {}
            for kind in rng.sample(TYPES + ['random'], rng.randint(1, 2)):
                cost[kind] = rng.randint(1, 2)
            costs.append(cost)
        afford.append({'pool': pool, 'costs': costs, 'expected': game_engine.can_afford(pool, costs)})
        payment = [rng.choice(TYPES) for _ in range(rng.randint(0, 6))]
        payments.append({'payment': payment, 'costs': costs, 'expected': game_engine.payment_matches_costs(payment, costs)})
    return {'source': 'backend/game_engine.py (can_afford, payment_matches_costs)', 'afford': afford, 'payments': payments}


def text():
    return json.dumps(cases(), indent=1, sort_keys=True) + '\n'


if __name__ == '__main__':
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text())
    data = cases()
    print(f"wrote {OUT}: {len(data['afford'])} affordability cases ({sum(c['expected'] for c in data['afford'])} "
          f"affordable), {len(data['payments'])} payment cases ({sum(c['expected'] for c in data['payments'])} exact)")
