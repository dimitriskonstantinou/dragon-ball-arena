# tests.py (full) -- 2026-12-06 14:24 -- git ac76c43 + uncommitted changes

## Suites
| Suite | Result | PASS | FAIL | SKIPPED | Time |
|---|---|---|---|---|---|
| engine | ok | 229 | 0 | 0 | 0.6s |
| content | ok | 59 | 0 | 0 | 0.8s |
| config | ok | 110 | 0 | 0 | 17.0s |
| rate_limit | ok | 10 | 0 | 0 | 0.3s |
| migrations | ok | 17 | 0 | 0 | 9.9s |
| smoke | ok | 240 | 0 | 0 | 15.1s |
| web | ok | 8 | 0 | 0 | 7.9s |
| browser | ok | 65 | 0 | 0 | 54.5s |
| postgres | ok | 17 | 0 | 0 | 15.4s |
| smoke_postgres | ok | 240 | 0 | 0 | 15.8s |
| container | ok | 37 | 0 | 0 | 106.9s |
| runner_gates | ok | 19 | 0 | 0 | |

## Measurements
update-state per player (fixed 3v3 sample): 8636 bytes (baseline 8636)
engine: 0.369 ms per turn with 18 ticking statuses (baseline 0.307)
exploit probe: 1 confirmed, 39 not reproduced (10.4s)
    [CONFIRMED] reflect ignores attacker's invulnerability/defense
coverage (backend, tests excluded): 92% (baseline 92.0%)
lint (pyflakes): 3 issue(s) (baseline 3)
    backend\test_integration_smoke.py:94:47: f-string is missing placeholders
    backend\test_integration_smoke.py:627:19: f-string is missing placeholders
    tools\probe_exploits.py:128:1: 'inspect' imported but unused
real backend/game.db untouched: yes

Baseline updated: tools\tests_baseline.json (commit it with the change)
## Verdict
ALL GREEN in 261s
