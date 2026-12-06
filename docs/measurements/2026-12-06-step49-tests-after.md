# tests.py (full) -- 2026-12-06 19:16 -- git 606c740 + uncommitted changes

## Suites
| Suite | Result | PASS | FAIL | SKIPPED | Time |
|---|---|---|---|---|---|
| engine | ok | 230 | 0 | 0 | 0.7s |
| content | ok | 59 | 0 | 0 | 0.9s |
| config | ok | 110 | 0 | 0 | 19.8s |
| rate_limit | ok | 10 | 0 | 0 | 0.4s |
| migrations | ok | 17 | 0 | 0 | 11.5s |
| smoke | ok | 239 | 0 | 0 | 15.7s |
| web | ok | 9 | 0 | 0 | 9.1s |
| browser | ok | 45 | 0 | 0 | 62.7s |
| postgres | ok | 17 | 0 | 0 | 17.7s |
| smoke_postgres | ok | 239 | 0 | 0 | 17.2s |
| container | ok | 36 | 0 | 0 | 145.1s |
| runner_gates | ok | 19 | 0 | 0 | |

## Measurements
update-state per player (fixed 3v3 sample): 8636 bytes (baseline 8636)
engine: 0.400 ms per turn with 18 ticking statuses (baseline 0.36)
exploit probe: 1 confirmed, 39 not reproduced (13.0s)
    [CONFIRMED] reflect ignores attacker's invulnerability/defense
coverage (backend, tests excluded): 92% (baseline 92.0%)
lint (pyflakes): 3 issue(s) (baseline 3)
    backend\test_integration_smoke.py:94:47: f-string is missing placeholders
    backend\test_integration_smoke.py:631:19: f-string is missing placeholders
    tools\probe_exploits.py:128:1: 'inspect' imported but unused
real backend/game.db untouched: yes

## Verdict
  PROBLEM  smoke: only 239 checks passed, the baseline has 240 (a test was removed or stopped running?)
  PROBLEM  browser: only 45 checks passed, the baseline has 80 (a test was removed or stopped running?)
  PROBLEM  smoke_postgres: only 239 checks passed, the baseline has 240 (a test was removed or stopped running?)
  PROBLEM  container: only 36 checks passed, the baseline has 37 (a test was removed or stopped running?)
4 PROBLEM(S) in 322s
