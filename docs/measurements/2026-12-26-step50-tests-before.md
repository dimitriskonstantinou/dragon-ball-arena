# tests.py (full) -- 2026-12-26 13:07 -- git 4fb0071

## Suites
| Suite | Result | PASS | FAIL | SKIPPED | Time |
|---|---|---|---|---|---|
| engine | ok | 230 | 0 | 0 | 0.6s |
| content | ok | 59 | 0 | 0 | 0.8s |
| config | ok | 110 | 0 | 0 | 15.1s |
| rate_limit | ok | 10 | 0 | 0 | 0.3s |
| migrations | ok | 17 | 0 | 0 | 8.4s |
| smoke | ok | 239 | 0 | 0 | 13.5s |
| web | ok | 9 | 0 | 0 | 9.4s |
| browser | ok | 45 | 0 | 0 | 63.5s |
| runner_gates | ok | 19 | 0 | 0 | |

## Measurements
update-state per player (fixed 3v3 sample): 8636 bytes (baseline 8636)
engine: 0.292 ms per turn with 18 ticking statuses (baseline 0.36)
exploit probe: 1 confirmed, 39 not reproduced (9.1s)
    [CONFIRMED] reflect ignores attacker's invulnerability/defense
coverage (backend, tests excluded): 92% (baseline 92.0%)
lint (pyflakes): 3 issue(s) (baseline 3)
    backend\test_integration_smoke.py:94:47: f-string is missing placeholders
    backend\test_integration_smoke.py:631:19: f-string is missing placeholders
    tools\probe_exploits.py:128:1: 'inspect' imported but unused
real backend/game.db untouched: yes

## Verdict
  WARN  PostgreSQL suites not run: Docker is not running (start Docker Desktop)
ALL GREEN in 131s
