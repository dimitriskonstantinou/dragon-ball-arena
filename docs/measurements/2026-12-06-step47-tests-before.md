# tests.py (full) -- 2026-12-06 14:03 -- git ac76c43

## Suites
| Suite | Result | PASS | FAIL | SKIPPED | Time |
|---|---|---|---|---|---|
| engine | ok | 229 | 0 | 0 | 1.2s |
| content | ok | 59 | 0 | 0 | 0.7s |
| config | ok | 110 | 0 | 0 | 19.8s |
| rate_limit | ok | 10 | 0 | 0 | 0.4s |
| migrations | ok | 17 | 0 | 0 | 10.6s |
| smoke | ok | 234 | 0 | 0 | 13.8s |
| web | FAILED | 7 | 1 | 0 | 8.0s |
| browser | ok | 50 | 0 | 0 | 50.8s |
| postgres | ok | 17 | 0 | 0 | 15.1s |
| smoke_postgres | ok | 234 | 0 | 0 | 14.2s |
| container | ok | 37 | 0 | 0 | 104.1s |
    web: FAIL: npm audit: 0 known vulnerabilities  {'info': 0, 'low': 0, 'moderate': 0, 'high': 3, 'critical': 0, 'total': 3}
| runner_gates | ok | 19 | 0 | 0 | |

## Measurements
update-state per player (fixed 3v3 sample): 8636 bytes (baseline 8636)
engine: 0.379 ms per turn with 18 ticking statuses (baseline 0.307)
exploit probe: 1 confirmed, 39 not reproduced (10.5s)
    [CONFIRMED] reflect ignores attacker's invulnerability/defense
coverage (backend, tests excluded): 92% (baseline 92.0%)
lint (pyflakes): 3 issue(s) (baseline 3)
    backend\test_integration_smoke.py:94:47: f-string is missing placeholders
    backend\test_integration_smoke.py:627:19: f-string is missing placeholders
    tools\probe_exploits.py:128:1: 'inspect' imported but unused
real backend/game.db untouched: yes

## Verdict
  PROBLEM  web: exited with code 1
  PROBLEM  web: 1 check(s) FAILED
  PROBLEM  web: only 7 checks passed, the baseline has 8 (a test was removed or stopped running?)
3 PROBLEM(S) in 269s
