# Measurement - 2026-12-06 19:26
git: 606c740 (uncommitted changes)

## Tests
| Suite | Result | PASS | FAIL | Time |
|---|---|---|---|---|
| engine | ok | 230 | 0 | 0.51s |
| content | ok | 59 | 0 | 0.55s |
| config | ok | 110 | 0 | 22.56s |
| rate_limit | ok | 10 | 0 | 0.09s |
| migrations | ok | 17 | 0 | 10.95s |
| smoke | ok | 239 | 0 | 15.11s |
| browser | ok | 45 | 0 | 63.38s |

## Coverage (backend, tests excluded)
```
Name                Stmts   Miss  Cover
---------------------------------------
app.py                749     87    88%
config.py             113      0   100%
content_loader.py     159      5    97%
content_schema.py     154      7    95%
game_engine.py        616     44    93%
logging_setup.py       64      7    89%
models.py              83      0   100%
rate_limit.py          56      3    95%
seed_db.py              8      8     0%
---------------------------------------
TOTAL                2002    161    92%
```

## Lint (pyflakes)
2 issue(s)
    backend\test_integration_smoke.py:94:47: f-string is missing placeholders
    backend\test_integration_smoke.py:631:19: f-string is missing placeholders

## Code size
| File | Lines | Bytes |
|---|---|---|
| backend\app.py | 1160 | 54679 |
| backend\config.py | 242 | 11534 |
| backend\content_loader.py | 230 | 9809 |
| backend\content_schema.py | 352 | 11414 |
| backend\game_engine.py | 1061 | 49840 |
| backend\gunicorn.conf.py | 35 | 1581 |
| backend\logging_setup.py | 126 | 5604 |
| backend\models.py | 155 | 6840 |
| backend\rate_limit.py | 82 | 2893 |
| backend\seed_db.py | 24 | 890 |
| backend\test_browser_e2e.py | 596 | 30414 |
| backend\test_config.py | 398 | 26053 |
| backend\test_content.py | 313 | 16392 |
| backend\test_game_engine.py | 1606 | 86323 |
| backend\test_integration_smoke.py | 1691 | 97817 |
| backend\test_migrations.py | 238 | 11422 |
| backend\test_postgres.py | 240 | 10888 |
| backend\test_rate_limit.py | 86 | 2912 |
| web\src\App.tsx | 30 | 1237 |
| web\src\components\KiCost.tsx | 26 | 1153 |
| web\src\features\auth\AuthPage.tsx | 60 | 2352 |
| web\src\features\battle\BattlePage.tsx | 325 | 15708 |
| web\src\features\lobby\LobbyPage.tsx | 180 | 7510 |
| web\src\game\ki.ts | 54 | 2545 |
| web\src\game\status.ts | 63 | 3653 |
| web\src\main.tsx | 13 | 343 |
| web\src\net\api.ts | 37 | 1436 |
| web\src\net\socket.ts | 48 | 2013 |
| web\src\session.tsx | 184 | 7322 |
| web\src\styles\app.css | 142 | 10575 |
| web\src\styles\tokens.css | 30 | 818 |
| web\src\types\game.ts | 89 | 2520 |
| **total** | **9916** | **496490** |

Interface first load (web/dist, all from our own server): 3 files, 327.0 KB, 102.0 KB gzip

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
update-state payload (sample 3v3): 11809 bytes
update-state payload actually sent per player (view_for): 8635 bytes

