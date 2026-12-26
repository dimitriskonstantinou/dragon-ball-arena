# Game rules — Dragon Ball Arena

How the game works, in one place: every rule the server enforces, with an example, and every design decision with
its date. **This is the reference:** when a step changes a rule, it changes this file in the same pull request.
Planned rules are marked **(planned)**, rules that still need a decision **(open)**.

How each effect type is written in a character file is in the [README](../README.md#authoring-characters-and-skills)
(authoring reference); the code is `backend/game_engine.py`. This file says what happens in the game, not how it's coded.

## 1. The match

- **1 vs 1, online only**, no bots. Each player brings a team of **3 different characters** (100 HP each today).
- Players are paired by the matchmaking queue (first come, first matched). One account can be in only one search or match at a time.
- **Turns alternate:** player 1 plays a turn, then player 2, and so on. Who starts is decided when the match is created.
- A match ends when one team is completely knocked out, when a player surrenders, after 3 missed turns in a row, or
  when a player leaves and doesn't come back in time (section 7). **There are no draws** (section 6).

## 2. Ki (the dice)

- There are 4 Ki types: **Energy ⚡, Martial ✊, Spirit ✦, Rage 🔥.** Skills cost specific types and/or
  **"any type"** (shown as ?), which any die can pay.
- **At the start of your turn you roll 1 die per living character** (3, 2 or 1). Exception: the very first turn of
  the match gives **1 die**, so the player who starts doesn't get a big head start.
- **Unspent dice stay** in your pool for later turns.
- **Paying:** when you end your turn, you pay exactly what your queued skills cost: each specific cost with its own
  type, the "any type" costs with dice you choose. The interface pays the specific costs automatically and asks you
  to pick dice for the rest. Example: queued costs ⚡ + ⚡? with a pool of ⚡ ⚡ 🔥 ✊ → both ⚡ are paid automatically;
  you pick 🔥 or ✊ for the "any type".
- **A skill can only be queued if your pool covers it together with everything already queued.** The server checks
  this; the interface uses the exact same rule (checked against 600 shared examples).
- Some effects lock a Ki type (`chakra_restrict`): skills that need that specific type can't be queued meanwhile.

## 3. A turn

1. **Start of the turn:** every timed effect on the board counts down (section 5), damage/healing over time is
   applied, cooldowns of the active player's skills go down by 1, then the active player rolls their dice.
2. **Queue skills:** at most **one skill per character per turn**. Clicking another skill for the same character
   replaces its queued one. You can take a queued skill back (cancel) until you end the turn.
3. **End the turn:** pay the Ki (section 2). Then the skills resolve **in the order you queued them**, and each
   skill's effects resolve **in the order they're listed** on the skill.
4. **Timer:** every turn has **60 seconds**. If time runs out, your queued skills are dropped, no Ki is spent and
   the turn passes. **3 missed turns in a row lose the match** (a real turn in between resets the count).
   *(Decided by the user, Step 16.)*
5. **(planned, Step 52)** Before ending the turn you'll be able to drag your queued skills into the order you want
   (the "timeline"). *(Decided by the user 2026-11-21.)*

**Why a character can't act** (the interface shows the reason under the skill):
defeated · stunned · silenced (for that kind of skill) · the skill is on cooldown · the skill is locked (unlocked by
another skill, e.g. a transformation) · not enough Ki · its Ki type is locked · no valid target.

## 4. Skills and targets

- Every character has **4 skills**. The 4th is always the shared **Afterimage**: invulnerable for 1 turn, cooldown
  4, costs 1 "any type". Its name and picture may differ per character; what it does is identical.
- **Targets:** one enemy · one ally · yourself · the whole enemy team · your whole team. Skills on yourself or a whole
  team need no aiming: one click queues them.
- **Cooldown:** after a skill is used, it can't be used again for its cooldown in turns (cooldown 2 = usable again on
  your 3rd turn after).
- **Classes:** a skill can carry classes (the engine knows physical, chakra and mental). Some effects only work against,
  or only protect from, certain classes (e.g. "invulnerable to physical skills"). No current skill has a class yet; the
  tagging rule is open (audit CON-3).
- **Flat numbers only:** effects add or remove fixed amounts (e.g. +10 damage), never percentages of HP.
  *(Design rule, 2026-11-20.)* (Damage modifiers on statuses are written as fractions, e.g. +0.25 = 25% more.)

## 5. Effects over time (statuses)

- Stun, silence, damage/heal over time, damage and healing modifiers, invulnerability, shields and the reactive
  defenses (section 6) are **statuses**: they show on the character with their remaining turns.
- **Duration in turns:** a status lasting 1 turn, cast on your turn, lasts through the opponent's turn and ends at the
  start of your next turn. (Every status counts down at the start of *every* turn, both players'.)
- **Harmful vs helpful:** harmful statuses (stun, damage over time...) can be blocked by invulnerability or by a
  reactive defense; helpful ones (heals, buffs) always land.
- **Shield (defense):** absorbs damage before HP, until it's used up.
- **Hidden statuses:** a few are invisible to the opponent (e.g. a counter-trap), so they can't play around them.
- **Delayed damage** ("charging"): visible while it charges, hits when it runs out.

## 6. Combat rules

- **Damage:** base damage × the attacker's damage boosts × the target's damage-taken modifiers, rounded; then the
  target's shield absorbs what it can; the rest is HP lost.
- **Invulnerable = untargetable.** An invulnerable enemy can't be picked as a target, so you never waste Ki on it.
  Exception: skills that explicitly go through invulnerability (affliction damage, delayed damage). Whole-team attacks
  simply skip invulnerable characters. *(Decided 2026-11-20, done in Step 28.)*
- **Reactive defenses: dodge, counter, reflect.** Each one is used up by the **whole next harmful skill** that hits
  that character, not by a single effect of it: a dodged attack misses completely, including its stun.
  If a character has several, they're used in the order dodge → counter → reflect. Helpful skills never use them up.
  *(Decided 2026-11-20, done in Step 31.)*
  - **Dodge:** the skill misses this character.
  - **Counter:** the skill is cancelled on this character (today it doesn't hit back; a counter that also deals damage
    would be a new decision).
  - **Reflect — decided by the user 2026-12-24, (planned)**, built when the first character with reflect is made:
    - the **whole skill** bounces: its damage **and** its extras (e.g. a stun);
    - it bounces onto **a character the reflecting player chooses**;
    - the bounced damage **includes the attacker's power-ups** (a 30-damage attack with +10 boost bounces as 40);
    - the receiving character's **own defenses apply** (their shield absorbs, invulnerability blocks).
    - **(open)** when the reflecting player makes the choice. Turns alternate, so the game can't stop the attacker's
      turn to ask. Proposal: choose the target when casting the reflect skill ("Reflect, aimed at Nappa").
    - *Today's engine (until then):* raw damage straight back to the attacker, ignoring their defenses; extras cancelled.
      No current character has reflect.
- **Counter-trap:** a hidden mark on an enemy; if that enemy tries to use a skill, the skill is cancelled and the
  enemy takes piercing damage instead.
- **Protect:** a character can take the next single-target hit meant for an ally.
- **Transformations / stacks:** some skills grow stronger each use, unlock other skills or change costs for the rest
  of the match (e.g. Kaioken). Those changes are permanent for that match.

## 7. Winning and losing

- **No draws — the first team wiped out loses.** Everything resolves in order: skills in queue order, effects in listed
  order, start-of-turn damage in the order it was cast. The match ends **at the moment** a team is down; nothing
  after that applies. Example: a skill that kills the last enemy and then hurts its own user wins before the recoil
  lands. If both teams are somehow down, the team whose last character fell first loses.
  *(Decided by the user 2026-11-21; replaced "mutual knock-out = draw"; done in Step 29.)*
- **Surrender:** possible at any time, also during the opponent's turn, after a confirmation. It counts as a loss.
- **Missed turns:** 3 in a row lose (section 3).
- **Leaving:** a reload or a short connection loss is not a loss: you're put back into your match. If you leave and
  don't come back within **30 seconds**, you lose. Your opponent sees that you're away and when you're back.
- Every finished match is saved: wins, losses and streak show next to your name.

## 8. Fair play (what the server guarantees)

- The server decides everything: damage, Ki, cooldowns, targets, winners. The interface only shows and asks.
- Each player sees only what they may see: not the opponent's queued skills, not hidden statuses, not the dice seed.
- Dice are random per match but reproducible from the match's secret seed (for finding bugs), which is never sent.
- **You see everything the opponent did** (Step 50): after every turn both players get the same list of what happened
  -- who used which skill on whom, damage, shield hits, statuses gained or removed, dodges/counters, KOs, Ki lost,
  damage over time at the start of a turn -- shown as a battle log and as numbers over the portraits. The one
  exception follows the rule above: a hidden status (e.g. a counter-trap) placed on *your* character isn't in your
  list; its owner sees it.

## 9. Characters and progression

- Characters are versioned by saga: `goku_saiyan_saga`; a later version of the same character is a new character.
- Today **every account has every character** (temporary, until missions exist).
- **Missions — decided by the user 2026-12-24, (planned, Phase 9):** characters are unlocked by missions (e.g. "win 5
  matches with Goku"). Progress is **counted automatically** by the server and the character **unlocks by itself**:
  no "Claim" button.
- **Names and art:** the original Dragon Ball names and art are kept for now. *(User, 2026-12-24.)* To be looked at
  again before a public launch.

## Decision log

| Date | Decision | By | Where it's built |
|---|---|---|---|
| 2026-11-20 | Invulnerable = untargetable, except skills that go through invulnerability | delegated to Claude | Step 28 |
| 2026-11-20 | Dodge/counter/reflect protect against a whole skill, not one effect | delegated to Claude | Step 31 |
| 2026-11-20 | Flat numbers, no percentage upgrades | user | content rule |
| Step 16 | 60 s turns; time-out passes the turn; 3 in a row lose | user | Step 16 |
| Step 17 | Reconnect window 30 s, then the absent player loses | user | Step 17 |
| 2026-11-21 | No draws: the first team wiped out (in resolution order) loses | user | Step 29 |
| 2026-11-21 | Players order their queued skills on a timeline before ending the turn | user | Step 52 (planned) |
| 2026-12-24 | Reflect: whole skill, to a chosen character, with the attacker's boosts, receiver's defenses apply | user | when the first reflect character is made |
| 2026-12-24 | Missions count automatically and unlock by themselves (no claim button) | user | Phase 9 |
| 2026-12-24 | Keep the original Dragon Ball names and art for now | user | before public launch: revisit |
