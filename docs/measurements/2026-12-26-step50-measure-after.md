# Measurement - 2026-12-26 13:36
git: 4fb0071 (uncommitted changes)

## Tests
| Suite | Result | PASS | FAIL | Time |
|---|---|---|---|---|
| engine | ok | 240 | 0 | 0.33s |
| content | ok | 59 | 0 | 0.59s |
| config | ok | 110 | 0 | 17.04s |
| rate_limit | ok | 10 | 0 | 0.08s |
| migrations | ok | 17 | 0 | 9.97s |
| smoke | ok | 241 | 0 | 14.01s |
| browser | ok | 47 | 0 | 64.02s |

## Coverage (backend, tests excluded)
```
Name                Stmts   Miss  Cover
---------------------------------------
app.py                751     86    89%
config.py             113      0   100%
content_loader.py     159      5    97%
content_schema.py     154      7    95%
game_engine.py        691     43    94%
logging_setup.py       64      7    89%
models.py              83      0   100%
rate_limit.py          56      3    95%
seed_db.py              8      8     0%
---------------------------------------
TOTAL                2079    159    92%
```

## Lint (pyflakes)
2 issue(s)
    backend\test_integration_smoke.py:94:47: f-string is missing placeholders
    backend\test_integration_smoke.py:639:19: f-string is missing placeholders

## Code size
| File | Lines | Bytes |
|---|---|---|
| backend\app.py | 1164 | 55037 |
| backend\config.py | 242 | 11534 |
| backend\content_loader.py | 230 | 9809 |
| backend\content_schema.py | 352 | 11414 |
| backend\game_engine.py | 1164 | 55808 |
| backend\gunicorn.conf.py | 35 | 1581 |
| backend\logging_setup.py | 126 | 5604 |
| backend\models.py | 155 | 6840 |
| backend\rate_limit.py | 82 | 2893 |
| backend\seed_db.py | 24 | 890 |
| backend\test_browser_e2e.py | 606 | 31370 |
| backend\test_config.py | 398 | 26053 |
| backend\test_content.py | 313 | 16392 |
| backend\test_game_engine.py | 1675 | 90860 |
| backend\test_integration_smoke.py | 1699 | 98637 |
| backend\test_migrations.py | 238 | 11422 |
| backend\test_postgres.py | 240 | 10888 |
| backend\test_rate_limit.py | 86 | 2912 |
| web\src\App.tsx | 30 | 1237 |
| web\src\components\KiCost.tsx | 26 | 1153 |
| web\src\features\auth\AuthPage.tsx | 60 | 2352 |
| web\src\features\battle\BattlePage.tsx | 333 | 16249 |
| web\src\features\lobby\LobbyPage.tsx | 180 | 7510 |
| web\src\game\events.ts | 104 | 4779 |
| web\src\game\ki.ts | 54 | 2545 |
| web\src\game\status.ts | 63 | 3653 |
| web\src\main.tsx | 13 | 343 |
| web\src\net\api.ts | 37 | 1436 |
| web\src\net\socket.ts | 48 | 2013 |
| web\src\session.tsx | 203 | 8434 |
| web\src\styles\app.css | 154 | 11631 |
| web\src\styles\tokens.css | 30 | 818 |
| web\src\types\game.ts | 102 | 3348 |
| **total** | **10266** | **517445** |

Interface first load (web/dist, all from our own server): 3 files, 330.8 KB, 103.2 KB gzip

## Assets (backend/photos)
26 files, 130 KB total
extension != real format: 0
skill icons > 256px (rendered at 32px): 0, 0 KB

## Roster / content integrity
5 characters, 20 skills
content files: 5 characters in backend/content/ (loaded + validated: 5)
images referenced but missing: 0 
images on disk but unreferenced: 0 
descriptions with hardcoded cost text: 20
update-state payload (sample 3v3): 11806 bytes
update-state payload actually sent per player (view_for): 8632 bytes

