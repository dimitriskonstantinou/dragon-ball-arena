# Dragon Ball Arena — Project Audit

**Audit date:** 2026-11-20 · **Code audited:** `feature/step10-audit` = `0b0e465` (Steps 1–9 applied, not yet merged into `dev`)
**Baseline:** [measurements/2026-11-20-step10-audit-baseline.md](measurements/2026-11-20-step10-audit-baseline.md) + [probe](measurements/2026-11-20-step10-probe-baseline.txt)
**Roadmap built from this audit:** [MASTER_ROADMAP.md](MASTER_ROADMAP.md)

Every finding below is backed by code that was read or behavior that was run during this audit. Items marked
**(verified)** were reproduced by executing code. **(by reading)** means the conclusion comes from the source
alone. **(unverified)** means a plausible risk that could not be demonstrated.

Severity: **CRITICAL** (exploitable now / data loss) · **HIGH** (breaks core play, or blocks going online) ·
**MEDIUM** (real defect, limited impact) · **LOW** (minor) · **IMPROVEMENT** (not a defect).

---

## 1. What exists today

A working, server-authoritative, turn-based 3v3 PvP prototype:

- Account registration/login (session cookie), per-account win/loss/streak stats, match history rows.
- Lobby: pick 3 different unlocked characters → automatic 1v1 matchmaking.
- Battle: Ki dice (energy/martial/spirit/rage), one queued skill per character per turn, cost/target validation,
  payment modal for "any type" costs, statuses, cooldowns, win/lose, disconnect = forfeit.
- 5 characters (Goku, Piccolo, Raditz, Tien, Yamcha — all Saiyan Saga), 20 skills, all with icons.
- A data-driven effect engine with ~45 effect types (damage variants, heal/HoT/DoT, shields, invulnerability,
  stun/silence, dodge/counter/reflect, chakra manipulation, stacking transformations, skill priming, protect,
  delayed damage, counter-traps).
- 205 automated checks (162 engine + 43 full-stack), 86% backend coverage, a measurement tool and an exploit probe.

## 2. Architecture map

```
Browser (frontend/index.html + app.js + style.css, vanilla JS, socket.io client from CDN)
  │ HTTP  POST /api/register|login|logout, GET /api/me      → session cookie (Flask signed cookie)
  │ HTTP  GET /, /<file>, /photos/<path>                     → static files
  │ WS    socket.io events (same cookie authenticates the socket)
  ▼
backend/app.py  (Flask + Flask-SocketIO, async_mode=threading, single process)
  │ in-memory: GAMES{room→state} (live matches only, since Step 13), MATCHMAKING_QUEUE[], SID_ROOM_MAP{sid→room}
  │ handlers: connect, disconnect, find-match, queue-skill, cancel-skill, commit-turn
  │ → validate payload (require) → identify player (current_match, from request.sid)
  │ → call game_engine → broadcast_state (per-player view_for) / report_error
  ▼
backend/game_engine.py  (pure functions over plain dicts, no Flask/DB)
  start_turn → queue_move / cancel_move → resolve_turn (validate → snapshot → _apply_turn → check_winner)
  apply_effect (one if/elif over ~45 effect types) · tick_statuses · view_for
  ▲
backend/content/*.json ──content_loader (Pydantic)──▶ catalog() in memory ──▶ app/engine (teams)
                                                      └──startup sync──▶ SQLite characters table (id registry only)
(updated 2026-11-20, Steps 12a/12b; this diagram originally showed characters.py → DB skills blob)
backend/models.py  (SQLAlchemy: User, UserStats, Character, UserCharacter, Mission*, UserMissionProgress*, Match)
                    * schema only, unused
```

| # | Question | Answer |
|---|---|---|
| 1 | Frontend ↔ backend | Auth over JSON HTTP; everything in-match over Socket.IO. Client sends **intents** (`queue-skill {charId, skillId, targetPlayerKey, targetIndex}`, `cancel-skill {charId}`, `commit-turn {paymentList}`, `find-match [ids]`); server pushes `update-state` (per-player view), `message`, `error-msg`, `game-start`, `match-status`, `character-list`, `auth-required`. |
| 2 | Request processing | Each socket handler: `require()` validates shape → `current_match()` derives room+role from the connection → engine call → `broadcast_state()`. Errors: `GameError` → message to sender; anything else → logged traceback + generic message (`report_error`). |
| 3 | Game engine | Alternating turns. `start_turn` ticks all statuses (1 turn = 2 ticks), rolls Ki (1 die on the very first turn, then 1 per living character), decrements the active player's cooldowns. `queue_move` validates everything; `resolve_turn` validates payment, snapshots, applies moves in queue order, checks the winner, starts the next turn. |
| 4 | Characters/abilities | *(Since Steps 12a/12b: JSON files in `backend/content/`, validated by Pydantic, served from an in-memory catalog.)* Originally dicts in `characters.py`; a skill = `{id, name, description, cost, target_type, classes?, image, effects[], cooldown, currentCooldown, locked?}`. Effects are typed dicts interpreted by `apply_effect`. Skill ids are unique only within a kit. |
| 5 | Team creation | `find-match`: logged in, not already queued/in a match (per account), exactly 3 distinct ids, all unlocked for the account (every account currently unlocks everything). Teams are deep copies of DB rows. |
| 6 | Combat actions | Queue (validated: turn, actor alive, skill exists/unlocked, not stunned/silenced, off cooldown, legal target, Ki affordable together with the queue, not restricted) → commit (payment must match exactly) → all-or-nothing resolution. |
| 7 | State storage | Live matches: process memory only (lost on restart, never pruned). Accounts/stats/matches/roster: SQLite via SQLAlchemy. |
| 8 | Database use | Read roster on connect/find-match; write user on register; write Match + UserStats on game end. `db.create_all()` at import; no migrations. |
| 9 | Test validation | `test_game_engine.py`: engine unit + per-character kit tests (no DB). `test_integration_smoke.py`: full HTTP + Socket.IO + DB in-process. `tools/probe_exploits.py`: reproduces known bugs. `tools/measure.py`: metrics snapshot. |
| 10 | Status of parts | **Complete:** auth, matchmaking, core combat, validation/anti-cheat, per-player views. **Incomplete:** turn timer, surrender, reconnect, room cleanup, battle log, missions/unlocks, progression. **Fragile:** `apply_effect` size, tick-timing model, frontend (one file, innerHTML). **Disconnected:** Mission tables, `is_starter`, `opponent-left` listener, `onPaymentDieClick`. |

---

## 3. What is already done well — do not change

- **Pure engine.** `game_engine.py` has no Flask/DB imports, so a full turn runs in ~0.5 ms and is testable in isolation. Keep this boundary.
- **Server-authoritative play (Steps 1–9).** Costs, payment, targets, turn order, identity and payload shape are all validated server-side. Each player gets a filtered view (no opponent queue, hidden traps, ids or skill internals).
- **All-or-nothing turns.** `resolve_turn` validates first and rolls back in place on any crash.
- **Clean error contract.** `GameError` for rules vs logged bugs.
- **Data-driven skills.** Most mechanics are reusable effect types; characters need no engine code.
- **Tests with intent.** Every fixed bug has a regression test; the kit tests use real character data; the probe documents what is still exploitable.
- **Safe seeding.** `seed_db.py` never touches accounts/stats/matches.
- **Pinned dependencies, no known vulnerabilities** (pip-audit, 2026-11-20). No raw SQL anywhere (ORM only).
- **Comments that explain *why*** (tick model, prime durations, rollback-in-place).

---

## 4. Findings

Format: **ID — Severity — Title** · *Where* · Problem / Why it matters · **Fix** · Safe now? · Depends on.

### 4.1 Game engine

**ENG-1 — HIGH — No winner when a team dies from a start-of-turn tick (verified) — ✅ FIXED in Step 11**
*Where:* `start_turn` → `tick_statuses` (game_engine.py); `check_winner` only runs inside `_apply_turn` / counter path.
Delayed damage, DoT or Ki drain resolving at turn start can wipe a team, and the game carries on. Reproduced:
Piccolo's Special Beam Cannon detonated on Raditz (30 HP) → Raditz at 0 HP, `winner = None`, game continues.
If the wiped team's owner has the turn, they can simply never commit; with no turn timer the winner can only
leave, and leaving counts as a loss.
**Fix:** call `check_winner` after `tick_statuses` in `start_turn`; app ends the game when `start_turn` produces a winner. Safe now: yes. Depends on: —.

**ENG-2 — MEDIUM — Mutual KO is always awarded to p2 (verified)** — *decided 2026-11-20: draw (Step 27); **changed by the user 2026-11-21: no draws -- the team wiped out first loses*** — ✅ FIXED in Step 29 (every HP loss goes through `lose_health`, which stamps the KO moment; moves stop the moment a team is wiped (nothing after it applies, e.g. Tri-Beam's recoil after the killing blow); start-of-turn ticks run in cast order across both teams (`cast_seq` on every status); `check_winner` never returns a draw. Step 27's draw columns are dropped by a new migration).
*Where:* `check_winner` checks p1's team first. Tien (10 HP) killing Raditz with Tri-Beam (15 self-damage) → winner `p2`
although p1 acted. Also reachable with Kaioken self-damage and reflect.
**Fix:** ~~needs a rule decision~~ decided by the user: resolution order decides (see above).

**ENG-3 — MEDIUM (latent) — Dodge/counter/reflect protect against one *effect*, not one *skill* (verified)** — *decided: per skill* — ✅ FIXED in Step 31 (`react()` decides each target's reaction once per skill application and `_apply_turn` keeps it for every effect of that skill: dodge/counter = the whole skill misses that target, reflect = all its damage goes back to the attacker and its harmful extras are blocked; effects that ignore reactive defenses (affliction) still land; team skills react per target; helpful skills never use up a defense; counter now also blocks a skill's harmful extras, not only its damage). Reflect's own semantics (raw damage ignoring the attacker's defenses, extras not reflected) stay open as ENG-5.
*Where:* `apply_damage` / `is_harmful_blocked`. Knee Attack (damage + stun) vs Dodge: the damage was dodged, the stun still landed.
No current character grants dodge/counter/reflect, so this is latent until one does.
**Fix:** resolve reactive defenses once per skill application. Safe now: yes, with tests. Depends on: decision on intended semantics (proposed: one dodge = whole skill).

**ENG-4 — MEDIUM — Invulnerable characters can still be targeted (verified)** — *decided: untargetable, except skills that ignore invulnerability* — ✅ FIXED in Step 28 (`resolve_target` refuses with "X is invulnerable and can't be targeted by Y!", so no Ki/cooldown is wasted; skills with `affliction_damage`/`damage_ignore_invuln`/`delayed_damage` in their *current* effects still can; class invulnerability respected; helpful skills on allies unaffected; random-target hits skip untargetable enemies; the client greys those portraits out via an `ignores_invulnerable` display flag).
*Where:* `resolve_target`. The attacker's Ki and cooldown are spent for nothing. Every "Afterimage/Block" text says "Untargetable".
**Fix (decision):** either reject targeting invulnerable enemies (Naruto-Arena-like, needs a UI cue), or change the text to "immune". Recommended: untargetable, except skills that explicitly ignore invulnerability (Spirit Ball, affliction).

**ENG-5 — LOW — Reflect/counter semantics are thin (by reading)** — *decided by the user 2026-12-24, not built yet* (GAME_RULES §6: the whole skill bounces -- damage and extras -- onto a character the reflecting player chooses; the bounced damage includes the attacker's boosts; the receiver's own shield/invulnerability apply. Open: when the choice is made -- proposed: when casting the reflect skill. Build it with the first character that has reflect.)
Reflect returns raw damage ignoring the attacker's invulnerability/defense/modifiers; "counter" only negates (no damage back). Unused by current content. **Fix:** define the rules when the first character uses them.

**IP-1 — DECISION — Dragon Ball names and art.** The game uses the original character names and the user's art. *User, 2026-12-24: keep them for now*; to be decided again before a public PROD launch (DEPLOY_PLAN).

**ENG-6 — IMPROVEMENT (MEDIUM for scale) — `apply_effect` is one 280-line branch chain (measured)**
Cyclomatic complexity 131 (radon grade F); `game_engine.py` maintainability index 0/100; also `tick_statuses` D(27), `queue_move` D(23).
Every new mechanic grows the chain, and the content test keeps its own hand-copied list of known types.
**Fix:** effect registry (`EFFECTS = {'damage': fn, ...}`), one function per effect, content test uses `EFFECTS.keys()`. Safe: yes, behavior-preserving refactor covered by the existing 162 checks. Do it before the roster grows.

**ENG-7 — LOW — Engine randomness is global and unseeded (by reading)** — ✅ FIXED in Step 32 (`seed_match()` gives every match a secret 64-bit `rng_seed` + an `rng_draws` counter; draw n uses `random.Random(f"{seed}:{n}")`, so the same seed + the same moves replay identically (tested on a real 12-turn scenario, incl. a crashed-and-rolled-back turn); both fields are server-only (`PRIVATE_GAME_FIELDS`); the seed is logged at match start. Replays still need the moves recorded -- later, with battle events (2.7)).
`roll_dice`, `remove_dice`, `random_multi_damage` use the module-level `random`. Matches can't be replayed, and random bugs can't be reproduced.
**Fix:** a per-game `random.Random(seed)` with the seed stored in the game state. Prepares replays and anti-cheat audits.

**ENG-8 — LOW — Duplicate code / dead paths (by reading)**
Primed-skill restore is written twice (`unprime_skill` and `tick_statuses`); the legacy single-`effect` fallback and `aoe_damage` are unused by content.

**ENG-9 — LOW — Move order rule is invisible to players (by reading)** — *decided 2026-11-21 (user): a "timeline" in the Ki selector shows the queued skills' icons in cast order and lets the player drag them into a different order before committing, like the original game (Phase 6).*
Moves resolve in queue order, and re-queuing a character moves its skill to the end. This is a real tactical rule (e.g. remove defense before piercing) that the UI never shows.

### 4.2 Backend & multiplayer

**BE-1 — HIGH — No turn timer (by reading)** — ✅ FIXED in Step 16 (60 s turns, auto-pass, 3 timeouts in a row = forfeit; verified in a real browser against the real ticker)
A player can stall a match forever; the opponent's only exit is disconnecting, which records *their* loss. Blocks going online.
**Fix:** server-side deadline per turn (background task), auto-pass on expiry, deadline in the state. Depends on: BE-3 (clean end-of-match path).

**BE-2 — HIGH — Refresh or disconnect = instant forfeit, no reconnect (by reading)** — ✅ FIXED in Step 17 (30 s grace window, same account rejoins from any tab; verified with a real page reload in the browser tests)
`handle_disconnect` ends the match immediately. A page reload or a phone switching networks loses the match. Blocks going online.
**Fix:** grace window keyed by `user_id`, re-attach the new socket, re-send state. Depends on: BE-3.

**BE-3 — HIGH — Finished matches are never removed from memory (verified)** — ✅ FIXED in Step 13
`GAMES` and `ENDED_ROOMS` only grow. Measured ~27 KB retained per finished match: about 270 MB/day at 10k matches/day.
*Step 13:* a third copy was found, Socket.IO's room membership (players stayed in every old match room while
connected). Re-measured with 200 real matches through the handlers: ~30 KB/match retained, 220/220 matches kept.
After the fix: 0 rooms left after 1,020 matches; memory growth flat (161 KB fixed cache warm-up, not per match).
**Fix:** remove the room after the final broadcast; handle late events cleanly. Safe now: yes.

**BE-4 — MEDIUM — No surrender (by reading).** Fix: `surrender` event → `end_game`. — ✅ FIXED in Step 18 (any turn, confirm dialog in the UI, verified in a real browser)

**BE-5 — MEDIUM (unverified) — No per-room locking under `async_mode=threading`** — ✅ FIXED in Step 15; **was HIGH (verified exploit)**
Handlers mutate shared dicts. Two near-simultaneous `commit-turn` events could interleave. Not demonstrated.
*Step 15 findings:* the server runs **every** Socket.IO event in its own thread (`async_handlers=True`; the test
client turns that off, which is why no test saw it). Reproduced with parallel threads: (1) a double commit resolved
**two** turns -- the opponent's turn was skipped and the same player moved again; (2) two tabs of one account searching
at the same instant were matched against each other (bypassing Step 9). Also latent: `user_in_active_match` iterated
`GAMES` while other threads changed it (RuntimeError risk); `MATCHMAKING_QUEUE.pop(0)` twice could race.
Fixed with a lock per match (`locked_match()`, re-checks the match after waiting) and a matchmaking lock.
**Fix:** per-room `threading.Lock` around engine calls (cheap insurance), revisit with gevent in deployment.

**BE-6 — MEDIUM — End-of-match persistence errors are unhandled (by reading)** — ✅ FIXED in Step 14 (reproduced first: 0/2 players saw the end; now 2/2, error logged with room/winner/user ids)
`end_game` → `persist_match_result` → `db.session.commit()` with no error handling; on failure the room is already marked ended but stats are lost, and the error escapes the disconnect handler.
**Fix:** wrap and log; keep the game result regardless.

**BE-7 — LOW — Messages use roles, not names (by reading)**
"GAME OVER! P1 WINS!" while players never see which role they are.

**BE-8 — LOW — Logging is only configured under `__main__`; `print()` still used (by reading).** — ✅ FIXED in Step 26, **extended in Step 35** (asked by the user: logs for bugs, deploys and everything else -- 9 log calls → every request, account/security event, connection, match/turn/end, error with context, periodic stats, startup with version; one format for app + gunicorn + libraries, text or JSON; secrets/emails provably never logged) (`configure_logging()` at import, one format `time level logger: message` for every runner, `LOG_LEVEL` in `config.py`; a host's own logging config is left alone). The server has no `print()` left; `seed_db.py` keeps one as CLI output.

**BE-9 — IMPROVEMENT — `app.py` mixes auth, static serving, matchmaking and match handlers (414 lines)**
Fine today. Split (`auth.py`, `matchmaking.py`, `match_handlers.py`) when the timer/reconnect work lands.

**BE-10 — LOW — Lobby `character-list` still sends skill `effects` (measured)** — ✅ FIXED in Step 12b (10,343 → 7,437 B)
10,343 B for 5 characters, of which 2,646 B are `effects` the client never reads (Step 7 stripped them only from match updates).
**Fix:** reuse the same display-field stripping for the lobby list.

**BE-11 — HIGH (deploy) — A misconfigured production container restarted forever instead of failing (verified, Step 34)** — ✅ FIXED in Step 34.
Under gunicorn a `ConfigError` (e.g. no `SECRET_KEY`) killed the worker with exit code 1, which gunicorn treats as a crash and restarts -- every second, forever, with the server never answering: a silent crash loop instead of a failed deploy. Fix: configuration errors exit with code 3 (gunicorn's "worker failed to boot"), so gunicorn stops with the message as the last log line; `test_config.py` pins the code and `tools/check_container.py` proves the container exits. Same step: staging/production refuse to start without `DATABASE_URL` (no silent SQLite file inside a container), and the image needed `packaging` (imported by gunicorn's gevent worker, not declared by gunicorn).

**BE-12 — HIGH — Pairing with a player whose connection is already gone leaves a broken match (verified, Step 37)** — ✅ FIXED in Step 38
Every event runs in its own thread, so a `find-match` can be handled *after* its player's disconnect was cleaned up. The
dead connection was then queued for good, and pairing it made `join_room` raise `KeyError` halfway through
`start_match`: a match without a turn or a deadline that never ended, the opponent "already in a match" on every search.
(Step 37's note of a second ordering that the 30 s forfeit would clean up was wrong: until `handle_disconnect` has
finished, the library still knows the connection, so nothing raises.) Fix: `is_connected(sid)`, checked under
`MATCHMAKING_LOCK` before queueing and before pairing (the library marks a closing connection *before* calling our
handler, and the handler takes the same lock, so a check that passes is always followed by the cleanup);
`start_match` is all-or-nothing (undo + both players told). 17 smoke checks + probe 37. A/B on a real server (12 rounds
of 30 players searching and dropping at once): find-match errors 40 -> 0, matches that never ended 14 -> 0, honest
searches left without a match 8 -> 0 of 72.

**BE-13 — MEDIUM — A connection that dies while rejoining its match leaves an empty seat (verified, Step 38)** — ✅ FIXED in Step 39
Same idea as BE-12, in `rejoin_match`: if the new connection was closed while the connect handler ran (e.g. logging out
in another tab at that moment), the seat counted as back (`disconnected_at` cleared, no `DISCONNECTED_USERS` entry) but
belonged to nobody: no reconnect forfeit, no way back in, and in one timing the opponent was told "RECONNECTED". Fix: set
`SID_ROOM_MAP` first, **then** check `is_connected`, and only then give the seat; a connection closing after the check
waits for the match's lock and counts as leaving again. 14 smoke checks (a wrong order makes the suite fail) + probe 38.
Real server, connect slowed by 80 ms, logging out while coming back: old code 10 of 10 players locked out (16 returns),
new code 0 in 150 returns (60 dying reconnects dropped). Without the slowdown neither version hit it in 150 returns: the
window is about a millisecond.

**BE-14 — HIGH (as measured in Step 44) — Registration holds a database connection while hashing the password (verified, Step 40)** — ✅ FIXED in Step 44 (the cause was bigger)
`register` first checks for a taken name (which takes a connection from the pool: 5 + 10), then hashes the password
(slow on purpose, ~1 s on 0.1 CPU) with the connection still checked out. 32 registrations at once on Render's free size:
9-11 of 100 answered 500 after 30 s (`QueuePool limit ... reached`). More CPU makes it far less likely (Step 37: 4,000 on
1 CPU, 0 failures). **Measured in Step 44 (Render's free size in Docker, 100 sign-ups then 100 logins, 32 at a time, 20 players in matches):** the
hashing ran IN the single gevent loop, so it also froze every match: moves answered after 2.4 s typical / 13 s at worst,
16 of 20 players dropped, 9 sign-ups and 2 logins failed. Releasing the connection alone did not help (one run: 18 + 6
failed). Fix: release the connection before hashing (sign-up and login) **and** hash in real threads beside the loop, 2 at a
time (`beside_the_loop`; hashlib releases the GIL). After: 0 failures, moves 183 ms typical / 1.2 s at worst, 0 dropped, 114
turns instead of 48. The work itself stays: in that burst a sign-up waits ~43 s typical on 0.1 CPU (more CPU shortens it).

**BE-15 — CRITICAL (online) — Reloading the page or a short network drop loses the match (verified live, 2026-11-24)** — ✅ FIXED in Step 41, confirmed live
On Render the server hears that a connection closed exactly 10.07 s late, i.e. after the new one arrived. `rejoin_match` only
puts a player back whose seat is already marked as disconnected, so the new connection stays outside ("You are not in a
match."); then the late goodbye starts the 30 s countdown and the player loses while connected. Reload: 0 of 3 came back;
network drop: the same. A silently lost network (noticed by the ping after up to 45 s) has the same shape. Local tests
missed it: there the goodbye always arrives first. Fix: each page sends an id (`sessionStorage`); a new connection of the
same account with the seat's page id takes the seat at once (`rejoin_match`), and when a seat's connection closes, another
open page of the account gets it (`handle_disconnect`) -- the countdown only starts when nobody is left. The replaced
connection is told and closed. `pagehide` goodbye for closed tabs. A second tab still can't take a connected seat. 23 smoke
checks (incl. 20 rounds of both events at once, which found a bug in the first version of the fix), a browser test through a
proxy that reports closed connections late (also run against the production container), probe 39, 9 deliberately broken
versions: 8 caught, 1 without any observable effect. Live (24c6f93): reload 10 of 10 back and able to play in 0.4-0.9 s,
network drop 10 of 10 able to play, opponent told nothing; closed tab noticed after 0.1 s. Desktop Chromium only.

**BE-16 — MEDIUM — gunicorn's access log is on although we turn it off (verified, 2026-11-24)** — ✅ FIXED in Step 43, confirmed live
`logconfig_dict` switches it on again, whatever `accesslog` says. Full connection ids of polling requests get into the logs
(our own rule forbids it), plus a line per health check (every 5 s). A refused foreign origin is logged at ERROR (false alarm).
The container test never looked for access lines. Found on the way: engineio also logged `Invalid session <id>` as ERROR with the visitor's raw text (full id, any length).
Fix: `gunicorn.access` silenced in `gunicorn_logconfig`; `logging_setup.ClientMistakes` turns engineio's client errors into
WARNINGs with a safe length and shortened ids (real crashes stay ERROR); the startup line shows `ip_header=`. Container checks:
no access log, one line per API request, no full connection id, not one ERROR line in a whole run.

### 4.3 Security & fair play

**SEC-1 — HIGH (deploy blocker; CRITICAL once online) — Hardcoded fallback `SECRET_KEY` (verified)** — ✅ FIXED in Step 19 (`config.py`: staging/production refuse to start without a strong key; no key in the code; dev uses a random per-machine key file)
`app.py:23`. If deployed without the env var, anyone knowing the default can sign a session cookie for any `user_id`, which is full account takeover.
**Fix:** refuse to start without `SECRET_KEY` outside development.

**SEC-2 — HIGH (deploy blocker) — Socket.IO accepts any origin with cookie auth (verified)** — ✅ FIXED in Step 20 (foreign-origin handshake 200 → 400; `ALLOWED_ORIGINS`, same-origin by default, https-only list required in staging/production; cookie `HttpOnly` + `SameSite=Lax`, `Secure` when deployed)
`cors_allowed_origins="*"` and no explicit `SameSite`, so a cross-site page can open an authenticated socket in browsers that send the cookie.
**Fix:** allowed origins from env; `SESSION_COOKIE_SAMESITE='Lax'`, `Secure` in production.

**SEC-3 — MEDIUM — No rate limiting on login/register (by reading).** Enables password guessing and account spam. Fix: per-IP limits (Flask-Limiter or a small in-process counter). — ✅ FIXED in Step 22 (in-process sliding window, no new dependency: 5 failed logins / 5 min and 5 accounts / hour per IP → 429 + Retry-After; `TRUSTED_PROXIES` for real client IPs behind a proxy). Not covered yet: many IPs guessing one account (per-account limits / CAPTCHA, later if needed).

**SEC-4 — MEDIUM — Sessions can't be revoked or expire (by reading)** — ✅ FIXED in Step 24 (users.session_version via the first real migration; logout invalidates every copy of the account's cookie and closes its sockets; logins expire after `SESSION_DAYS` without a visit). Not yet: per-device logout, password change (doesn't exist yet -- must bump the version when added).
Signed client-side cookie with only `user_id`; logout just clears that browser. A stolen cookie works forever.
**Fix:** session version/nonce stored per user (bump on logout/password change) + lifetime.

**SEC-5 — MEDIUM — Username/email rules (by reading)** — ✅ FIXED in Step 25 (`users.username_key` = lower-cased name with a unique index, the second real migration, which refuses to run if look-alike names already exist; login by any capitalization; new names limited to letters/digits/`_`/`-`; basic email shape check; a simultaneous duplicate registration gets a clean 409). Not yet: email verification (needs a mail service), the 2 existing local accounts with non-email "emails" keep working (login is by username).
Usernames are case-sensitive ("Goku" and "goku" can coexist, which allows impersonation); email format isn't checked; a concurrent duplicate register would hit the unique index and return a 500.
**Fix:** case-insensitive uniqueness, simple email check, catch `IntegrityError`.

**SEC-6 — LOW — Account enumeration (by reading; timing measured live 2026-11-27).** A wrong password takes ~0.9 s, an unknown name
~0.2 s (only known accounts are hashed), which also reveals whether an account exists. Register says "username already taken"/"email already registered"; login only hashes when the user exists (timing).

**SEC-7 — LOW (becomes HIGH with user text) — Frontend builds HTML from strings (measured)** — ✅ FIXED in Step 49 (the old interface is deleted; the new one renders text through React, 0 `innerHTML` / `dangerouslySetInnerHTML`)
12 `innerHTML` uses, inline `onclick="...'${id}'..."`. Today only authored content flows through it; the first chat, username display or custom name makes it XSS. Fix in the frontend rewrite (DOM APIs / `textContent`).

**SEC-8 — LOW — socket.io client loaded from a third-party CDN without SRI (by reading).** Self-host it. — ✅ FIXED in Step 21 (vendored npm build, integrity-verified, pinned sha256)

**Cheating vectors checked and closed (Steps 1–9, probe-verified):** free skills, unaffordable queues,
illegal targets, dead actors, hidden-info leaks (opponent queue, traps, ids, skill internals), spoofed player slot,
malformed payloads, opponent cancelling your move, duplicate-character teams, self-matching.
**Still open:** stalling (BE-1), forced-forfeit by connection drop (BE-2).

**SEC-9 — HIGH (online) — On Render the rate limits count Render's internal addresses, not players (verified live, 2026-11-24)** — ✅ FIXED in Step 42b, confirmed live from one network
`TRUSTED_PROXIES=1` takes the last `X-Forwarded-For` entry; on Render that is one of about 3 internal machines
(`10.193.x`). So 15 wrong logins by anybody block logins for **everyone** behind them for 5 minutes, about 15 new accounts
per hour are possible for the whole world, and a single attacker isn't limited individually. Socket.IO lines log
`ip=127.0.0.1` (Socket.IO bypasses ProxyFix). The assumption came from another project of the user and was not measured here.
Measured with 42a's temporary probe (live, 2026-11-25): pages get `X-Forwarded-For = [faked..., visitor, Cloudflare, internal]`,
websockets `[faked..., visitor]`, so no fixed position works; `CF-Connecting-IP` (and `True-Client-IP`) were the visitor in all
19 requests; a faked `CF-Connecting-IP` is refused with 403, `CF_Connecting_IP` is dropped. Fix: `CLIENT_IP_HEADER` (config; Render:
`CF-Connecting-IP`), one `client_ip()` for HTTP and Socket.IO, limits per `visitor_key()` (IPv6 per /64), a warning once if the
header is missing. Not measured: IPv6 and mobile visitors (neither was available).

### 4.4 Characters & abilities

**CON-1 — MEDIUM — All 20 descriptions hardcode the cost text (measured)**
"… | 1 Eng, 1 Rand" duplicates `cost`, and it already drifted once (Kaioken, fixed in Step 6). The UI draws cost boxes from `cost` anyway.
**Fix:** strip cost suffixes from descriptions.

**CON-2 — MEDIUM — Afterimage/Block text overpromises (by reading)** — ✅ FIXED in Step 28 (Afterimage is now really untargetable; its text names the exception: "Untargetable & immune to harm for 1 turn, except skills that ignore invulnerability").
"Untargetable/immune to all damage & harmful effects", yet Special Beam Cannon (delayed/affliction) and Spirit Ball (ignores invulnerability) go through it, and it doesn't make anyone untargetable. Tied to ENG-4.

**CON-3 — LOW — Skill `classes` are tagged inconsistently (by reading)**
Knee Attack, Double Sunday and Goku's Kamehameha have no class; Yamcha's Kamehameha is `chakra`; Kaioken Attack and Arm Attack are `physical`. Class-based silence/invulnerability will behave arbitrarily once a character uses them.
**Fix:** a tagging rule (physical/energy/mental/…) applied to every skill and checked by the content test.

**CON-4 — IMPROVEMENT — Balance is unmeasured (by reading; no telemetry)**
Observations to verify by playtesting, not conclusions:
- Tien's Arm Attack: 20 piercing for 1 Ki, no cooldown. That's the best damage per Ki in the roster.
- Goku's post-Kaioken Kamehameha: 45 for 2 Ki, no cooldown.
- Raditz's Knee Attack: 25 damage + stun for 2 Ki.

There's no per-skill usage or win-rate data. **Fix:** log per-match skill usage and outcome, plus a balance sheet doc.

**CON-5 — LOW — No character metadata** (role, short bio, saga label) for a roster/details screen.

**CON-6 — MEDIUM (local only) — Local DB is stale (verified)** — ✅ FIXED in Steps 12a/12b: gameplay no longer reads the DB copy; the registry syncs at startup
`game.db` has 3 characters (Goku, Piccolo, Raditz); `characters.py` has 5. Tien and Yamcha can't be picked locally until `seed_db.py` runs.
Root cause: two sources of truth (file + DB). **Fix:** reseed now; in production the deploy release step syncs automatically (DEPLOY_PLAN).

**Verified OK:** every character has the universal 4th skill with identical mechanics; no missing or unreferenced images; every effect type in content is known to the engine.

### 4.5 Frontend

Full detail in [UI_PLAN.md](UI_PLAN.md). Re-verified on 2026-11-20:

**FE-1 — HIGH (UX) — You can't see what the opponent did.** — ✅ FIXED (Step 50: the server records each turn's events -- who used what on whom, damage, shields, statuses, dodges, KOs, Ki -- and sends them to both players, hidden statuses filtered like `view_for`; the interface shows a battle log line per skill + floating numbers on the portraits) No battle events from the server; HP just changes.
**FE-2 — MEDIUM — Game over is a dead end and hides the final hit (verified by reading)** — ✅ FIXED in the new interface (Step 48: final board + Back to lobby / Play again)
`update-state` returns before redrawing when `game.winner` is set (app.js ~L167), so the board keeps the pre-finish HP. There's also no "back to lobby"; the player must reload.
*Seen in the browser tests (2026-11-20):* after a lethal counter-trap, the loser's board still showed the dead character at 5 HP with an enabled skill button next to "YOU LOSE!".
**FE-3 — MEDIUM — Client affordability math differs from the server's** — ✅ FIXED in the new interface (Step 48: `web/src/game/ki.ts` = the server's rule; 300 + 300 shared cases from `tools/ki_vectors.py`; the old method disagreed in 3 of 300) (`calculateRemainingDice` spends random costs with `pool.shift()`), so a skill can look usable and then be rejected, or the reverse.
**FE-4 — MEDIUM — Not responsive, not accessible (measured):** — partly fixed by Step 49 (the new interface: media queries, labels, Ki symbols + colors; Lighthouse accessibility login 100, lobby 96); the rest is Step 53 0 media queries, 0 ARIA attributes, click-only `div`s, color-only Ki dice (red/green).
**FE-5 — MEDIUM — Manual dice picking for every "any type" cost**, every turn (~11 clicks per typical turn).
**FE-6 — LOW — Dead/incorrect code:** — ✅ gone with the old interface (Step 49)
- `opponent-left` listener (never emitted);
- `onPaymentDieClick` (undefined);
- `animation: pulse` with no `@keyframes`;
- "Earth (P1)/Saiyan (P2)" title;
- "both players' queued moves resolve" (wrong);
- `alert()` for a payment mismatch.
**FE-7 — LOW — One 638-line file, string-built HTML**; see SEC-7. — ✅ gone with the old interface (Step 49)

*Found by the Playwright browser tests (Step 12a, 2026-11-20):*
**FE-8 — MEDIUM — Spirit Ball's icon never loaded (verified, ✅ FIXED in Step 12a).** `primed_image` was sent as a
bare filename (`GET /Yamcha_SpiritBall.png` → 404); `characters_for_user` now converts it like other skill images.
**FE-9 — LOW — Internal status names shown to players (verified):** — ✅ FIXED in the new interface (Step 48: a label for every status the engine creates) "? EXPIRING_DEFENSE", "? PRIMED_MARK" (no
`STATUS_META` entries for newer status types).
**FE-10 — LOW — Self-targeting needs a precise click (verified):** — ✅ FIXED in the new interface (Step 48: self and team skills queue with one click; aiming uses a button over the whole portrait) your own card is mostly skill buttons and status
badges cover the portrait's top-right, so "click self" only works on part of the portrait (UI_PLAN #8).
**FE-11 — LOW — Normal "logged out" check shows as a browser console error:** `/api/me` answers 401 when logged out.
**DEV-1 — LOW (dev only) — Werkzeug dev server logs "Invalid frame header" WebSocket errors on reload/logout**
(teardown only; never observed during play). Production uses gunicorn + gevent.
**DEV-2 — LOW → MEDIUM — First page load waits on cdn.socket.io** (observed in browser tests); supports SEC-8. — ✅ FIXED in Step 21 (third-party requests per page load 1 → 0; browser tests now fail on any third-party request)
*Step 20:* the CDN once took >10 s while our own server answered in under a second, failing a browser run. For
players it means the game can't load at all if that third-party server is slow or down. Fix = self-host (roadmap 3.6).

**DEP-2 — LOW — Supply chain: a new advisory turns the `web` suite red without any change of ours (2026-12-06)** — handled
GHSA-37g9-w4hg-h9qr (`ws` < 8.23.0, memory exhaustion via automatic pongs) reached socket.io-client's Node-only dependency. The
browser build doesn't contain `ws` (checked: none of its handshake code in `web/dist`), so players were never exposed. Pinned
`ws` 8.23.0 via `overrides` in Step 47. Expect this again: `check_web.py` fails on any known advisory, by design. Follow-up: npm 10 (GitHub runner, Node 22) refuses a lock file
with `overrides` written by npm 11, so the web suite builds only with Node/npm 24/11 (local or `node:24.11.1-slim`).

**DEV-3 — LOW (dev machine) — `tests.py` says "psycopg is not installed" when Windows blocks it (verified, Step 38)**
On 2026-11-24 an Application Control policy started blocking `psycopg-binary`'s DLL on the dev PC ("DLL load failed"), so
the PostgreSQL + container suites can't run locally (they run in CI). `tests.py` reports every import error as "not
installed". Fix: show the real reason. The policy itself is the user's decision. *Later on 2026-11-24 the driver loaded again and
the full local run incl. container was green; the misleading message is still open.*

**PERF-1 — LOW (future) — One server process = one CPU core; ~5 ms of CPU per turn (measured, Step 37)**
One core is full at ~185-190 turns/s (details + limits of the numbers: DEPLOY_PLAN Stage 5; planning figure ~2,000
concurrent players). The rules engine is only ~0.3 ms of that; the rest was not profiled (candidates: Socket.IO and
websocket overhead, building + encoding two 8.6 KB player views per event, logging). Not needed before launch. When it
is: profile under load, then smaller updates, then several processes + Redis (Stage 10).

**PERF-2 — HIGH (deploy) — Player 1,001 could not connect, and `/healthz` stopped answering (verified, Step 37)** — ✅ FIXED in Step 37
gunicorn's gevent worker accepts 1,000 connections by default and every player holds one websocket. A/B on the
production image with 1,200 real websockets: default -> 1,000 open, `/healthz` timed out (a host would restart the
server and end every match); raised -> 1,200 open, `/healthz` 200. Fix: `worker_connections = 5000`
(`gunicorn.conf.py`); `tools/check_container.py` opens 1,200 websockets on every container run.

### 4.6 Database

**DB-1 — HIGH (deploy blocker) — No migrations** (`db.create_all()` never alters tables). The first schema change after launch breaks production. Fix: Flask-Migrate. — ✅ FIXED in Step 23 (Flask-Migrate/Alembic; baseline migration = the old schema; pre-migration databases adopted automatically, rehearsed on a copy of the real game.db: every row identical, zero schema diff)
**DB-2 — MEDIUM — SQLite unsuitable for hosted production** (ephemeral disks, single writer). Postgres planned (DEPLOY_PLAN). — ✅ *Ready in Step 33:* `psycopg[binary]==3.3.9` pinned (pip-audit clean); every migration, the downgrade/upgrade round trip, data carried through each schema change, the look-alike-name refusal (fully rolled back -- Postgres has transactional DDL), the release step `seed_db.py` and the **whole smoke suite** pass on PostgreSQL 16 (`test_postgres.py`, `python tests.py` runs them whenever Docker is up). Postgres found no bug in the app; it did expose a smoke test that only worked on a fresh database (fixed). Still to do at deploy time: a managed Postgres + `DATABASE_URL` (Stage 6); existing local SQLite accounts are not migrated (production starts empty).
**DB-3 — LOW — `matches` has no index on player ids**; needed once match history is shown.
**DB-4 — LOW — Throwaway test accounts in the real `game.db` (verified):** 2 of 4 users are `@test.local` from early smoke runs. Harmless locally; never ship this file.
**Unused schema:** `missions`, `user_mission_progress`, `characters.is_starter`. Intentional groundwork for unlocks; keep until that design is decided.

### 4.7 Testing

**TST-1 — MEDIUM — The documented smoke command writes to the real `game.db`** unless `DATABASE_URL` is set (source of DB-4). Fix: default to a temp DB.
**TST-2 — MEDIUM — No CI.** Tests only run when someone remembers. — *Partly addressed in Step 30:* `python tests.py` runs everything in one command and fails on regressions against `tools/tests_baseline.json` (lost tests, new exploits, payload growth, coverage/lint drops, real-DB writes). ✅ *Step 36:* GitHub Actions runs `python tests.py --container` on every push and pull request (`.github/workflows/tests.yml`). Remaining: the repo owner enables branch protection so a red run can't be merged.
**TST-3 — MEDIUM — Frontend has no automated tests, and Steps 3/7/8 (state shape and protocol changes) have not been played in a real browser (unverified).** Checked only by reading `app.js`.
— *✅ Addressed in Step 12a:* `test_browser_e2e.py` (Playwright) plays full matches, sessions and disconnects through the real UI.
**TST-4 — LOW — `seed_db.py` 0% covered**; 2 lint warnings (empty f-strings in the smoke test).
**IMPROVEMENT:** tests are custom scripts. That's fine, but you can't run a single test and there are no fixtures. Making them pytest-compatible is cheap.

### 4.8 Assets

**AST-1 — MEDIUM — All 26 images have the wrong extension (JPEG/WEBP named `.png`); 21 skill icons are >256 px (up to 1919×1079), 1,840 KB, rendered at 32 px (measured).** *(Step 46: the .webp files went out as `application/octet-stream` from the Linux image: fixed, `image/webp`.)* Each match downloads ~1–1.5 MB of icons. Fix: normalize + resize (≈100–150 KB total). — ✅ FIXED in Step 45: `tools/optimize_images.py` (Pillow) made all 26 real WebP at display size
(portraits <= 480 px, icons <= 96 px): 2,037 KB -> 130 KB; `content_loader.check_image` refuses a wrong type or an oversized file
(80 KB / 16 KB) with a hint to the tool; image URLs carry `?v=<content hash>` and are cached for a year (immutable).

### 4.9 Deployment

Nothing deployable exists yet, which is expected. Plan: [DEPLOY_PLAN.md](DEPLOY_PLAN.md). Blockers found in code:
SEC-1, SEC-2, DB-1, BE-1, BE-2, BE-3, ~~dev server only~~ (✅ Step 34: gunicorn + gevent Docker image), ~~absolute image URLs built from `request.host_url` (mixed
content behind an HTTPS proxy)~~ (✅ Step 26: site-relative `/photos/...`), ~~socket.io from CDN~~ (✅ Step 21),
~~no health endpoint~~ (✅ Step 26: `GET /healthz`), no CI, no monitoring.
**Cost:** none incurred yet. **Scalability:** single process by design (in-memory games); measured CPU cost is tiny
(0.5 ms/turn, 0.23 ms per player view), so one instance should go far. Real capacity is unmeasured until the load test (DEPLOY_PLAN Stage 5).

---

## 5. Measurements (baseline for this audit)

| Metric | Value | Source |
|---|---|---|
| Engine tests | 42 functions / 162 checks, 0 fail, 0.08 s | measure.py |
| Smoke test | 43 checks, 0 fail, 1.75 s | measure.py |
| Coverage | 86% (app 81%, engine 90%, models 100%, seed_db 0%) | coverage |
| Lint | 2 pyflakes warnings | pyflakes |
| Complexity | `apply_effect` CC 131 (F); 8 more functions ≥ C; engine MI 0 | radon (scratch install) |
| Dependency vulnerabilities | 0 known (6 pinned packages) | pip-audit (scratch install) |
| Code | 4,195 lines (backend 2,966 incl. tests, frontend 887) | measure.py |
| Frontend first load | 37.5 KB (+ socket.io CDN) | measure.py |
| Assets | 26 files, 2,037 KB; 26 misnamed; 21 oversized (1,840 KB) | measure.py |
| Payload per player (`update-state`) | 8,416 B | measure.py |
| Lobby `character-list` | 10,343 B (2,646 B unused effects) | ad-hoc script |
| Engine speed | 0.48 ms per queue×2+resolve turn; 0.23 ms per `view_for` | ad-hoc timing |
| Memory retained per finished match | ~27 KB (never freed) | tracemalloc |
| Local DB | 69,632 B; 4 users (2 test), 2 matches, 3/5 characters | read-only sqlite |
| Probe | 4 confirmed (secret key, CORS, room pruning, reflect design) | probe_exploits.py |

**Not measured (no tooling or no data yet):** real browser load/render times, Lighthouse accessibility,
concurrent-player capacity, memory under real load, DB queries per request, skill usage/win rates.

---

## 6. Multiplayer: now vs. preparation vs. later

| Now (before anyone else plays) | Prepare now (cheap, avoids rewrites) | Later |
|---|---|---|
| ENG-1 winner on tick, BE-3 room cleanup, BE-1 turn timer, BE-2 reconnect, BE-4 surrender, BE-5 room lock, SEC-1/2 | Per-game seeded RNG (ENG-7); structured battle events (FE-1); keep `view_for` the only state path; key matches by `user_id` (needed by reconnect) | Redis-backed state + multi-instance, private matches, ranking/ladder, replays, spectating |

## 7. What should NOT be changed

- The engine/transport/content split and the engine's purity.
- `view_for` / `broadcast_state` as the only way state reaches clients; `GameError` + `report_error` contract.
- Snapshot + in-place rollback in `resolve_turn`; mutate module state in place.
- The data-driven skill format (extend it; don't add per-character code paths).
- Saga-versioned ids and the universal 4th skill convention.
- `seed_db.py` never touching account tables.
- Vanilla JS without a build step (restructure into modules instead; no framework needed at this size).
- Python/Flask/Socket.IO stack (see DEPLOY_PLAN §1 for why it fits).
