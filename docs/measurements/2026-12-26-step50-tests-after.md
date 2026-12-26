# tests.py (full) -- 2026-12-26 13:31 -- git 4fb0071 + uncommitted changes

## Suites
| Suite | Result | PASS | FAIL | SKIPPED | Time |
|---|---|---|---|---|---|
| engine | ok | 240 | 0 | 0 | 0.6s |
| content | ok | 59 | 0 | 0 | 0.7s |
| config | ok | 110 | 0 | 0 | 20.6s |
| rate_limit | ok | 10 | 0 | 0 | 0.6s |
| migrations | ok | 17 | 0 | 0 | 9.6s |
| smoke | ok | 241 | 0 | 0 | 14.2s |
| web | ok | 9 | 0 | 0 | 7.5s |
| browser | ok | 47 | 0 | 0 | 58.8s |
| postgres | ok | 17 | 0 | 0 | 15.3s |
| smoke_postgres | ok | 241 | 0 | 0 | 15.5s |
| container | ok | 36 | 0 | 0 | 122.8s |
| runner_gates | ok | 19 | 0 | 0 | |

## Measurements
update-state per player (fixed 3v3 sample): 8636 bytes (baseline 8636)
engine: 0.364 ms per turn with 18 ticking statuses (baseline 0.36)
exploit probe: 1 confirmed, 39 not reproduced (10.6s)
    [CONFIRMED] reflect ignores attacker's invulnerability/defense
coverage (backend, tests excluded): 92% (baseline 92.0%)
lint (pyflakes): 3 issue(s) (baseline 3)
    backend\test_integration_smoke.py:94:47: f-string is missing placeholders
    backend\test_integration_smoke.py:639:19: f-string is missing placeholders
    tools\probe_exploits.py:128:1: 'inspect' imported but unused
real backend/game.db untouched: yes

Baseline updated: tools\tests_baseline.json (commit it with the change)
## Verdict
ALL GREEN in 285s
