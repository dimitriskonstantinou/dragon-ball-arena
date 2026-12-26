import { useEffect, useRef, useState } from 'react';
import { KI, KiCost } from '../../components/KiCost';
import { canAfford, splitPayment, type Cost } from '../../game/ki';
import { canTarget, describeStatus, isSilencedFor, isStunned, turnsLeft } from '../../game/status';
import { useSession, type Match } from '../../session';
import type { Character, GameView, KiType, PlayerView, Role, Skill } from '../../types/game';

const other = (role: Role): Role => (role === 'p1' ? 'p2' : 'p1');

/** Why `skill` can't be queued right now, or null. Same checks and order as game_engine.queue_move. */
function blockedReason(view: GameView, role: Role, fighter: Character, skill: Skill): string | null {
  const me = view.players[role];
  if (view.winner) return 'The match is over.';
  if (view.turn !== role) return "It's your opponent's turn.";
  if (fighter.health <= 0) return `${fighter.name} has been defeated.`;
  if (skill.locked) return skill.locked_reason || 'Locked.';
  if (isStunned(fighter.status)) return 'Stunned: cannot act this turn.';
  if (isSilencedFor(fighter.status, skill)) return 'Silenced: this skill is blocked.';
  if (skill.currentCooldown > 0) return `Cooldown: ${skill.currentCooldown} more turn${skill.currentCooldown === 1 ? '' : 's'}.`;
  const restricted = Object.keys(skill.cost).find((kind) => kind !== 'random' && me.status.some(
    (s) => s.type === 'chakra_restrict' && (s.chakra_type ?? kind) === kind));
  if (restricted) return `${KI[restricted as KiType].label} Ki is locked.`;
  const others: Cost[] = view.pending_moves.filter((m) => m.charId !== fighter.id).map((m) => m.cost);
  if (!canAfford(me.resources, [...others, skill.cost])) return 'Not enough Ki (counting what is already queued).';
  return null;
}

function Countdown({ match }: { match: Match }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(timer);
  }, []);
  const view = match.state;
  if (!view || view.turn_seconds_left == null || view.winner) return null;
  const left = Math.max(0, Math.ceil(view.turn_seconds_left - (now - match.receivedAt) / 1000));
  const mine = view.turn === match.role;
  return (
    <div className={`timer${left <= 10 ? ' urgent' : ''}`} data-testid="timer" role="timer">
      {mine ? 'Your' : "Opponent's"} turn ends in {left}s
      <span className="timer-bar" style={{ width: `${Math.min(100, (left / 60) * 100)}%` }} />
    </div>
  );
}

function Statuses({ fighter }: { fighter: Character }) {
  if (fighter.status.length === 0) return null;
  return (
    <ul className="statuses" aria-label={`${fighter.name}'s effects`}>
      {fighter.status.map((s, i) => {
        const d = describeStatus(s);
        return (
          <li key={i} className={`status ${d.kind}`} title={`${d.label}, ${turnsLeft(s.duration)}`}>
            <span aria-hidden="true">{d.icon}</span> {d.label} <span className="muted">· {turnsLeft(s.duration)}</span>
          </li>
        );
      })}
    </ul>
  );
}

function HealthBar({ fighter }: { fighter: Character }) {
  const pct = Math.max(0, Math.round((fighter.health / fighter.maxHealth) * 100));
  const tone = pct > 50 ? 'high' : pct > 25 ? 'mid' : 'low';
  return (
    <div className="hp" role="meter" aria-label={`${fighter.name} health`} aria-valuemin={0}
         aria-valuemax={fighter.maxHealth} aria-valuenow={fighter.health}>
      <span className={`hp-fill ${tone}`} style={{ width: `${pct}%` }} />
      <span className="hp-text">{fighter.health}/{fighter.maxHealth}{fighter.defense > 0 ? ` · 🛡️ ${fighter.defense}` : ''}</span>
    </div>
  );
}

interface Selection { charId: string; skill: Skill }

function Fighter(props: {
  fighter: Character; index: number; side: 'me' | 'enemy'; view: GameView; role: Role;
  selection: Selection | null; onSkill: (fighter: Character, skill: Skill) => void;
  onTarget: (side: 'me' | 'enemy', index: number) => void; onCancel: (charId: string) => void;
  floats: Match['floats'];
}) {
  const { fighter, index, side, view, role, selection } = props;
  const spot = side === 'me' ? role : other(role);
  const floats = props.floats?.list.filter((f) => f.side === spot && f.char === index) ?? [];
  const queued = side === 'me' ? view.pending_moves.find((m) => m.charId === fighter.id) : undefined;
  const wanted = selection && (selection.skill.target_type === 'enemy' ? 'enemy' : 'me');
  const targetable = !!selection && wanted === side && fighter.health > 0
    && (side === 'me' || canTarget(fighter.status, selection.skill));
  const blockedTarget = !!selection && wanted === side && fighter.health > 0 && !targetable;
  return (
    <article className={`fighter${fighter.health <= 0 ? ' down' : ''}`} data-side={side} aria-label={fighter.name}>
      <div className="portrait">
        <img src={fighter.image} alt="" />
        {floats.length > 0 && (
          <span className="floats" key={props.floats!.id} aria-hidden="true">
            {floats.map((f, i) => <span key={i} className={`float ${f.kind}`} style={{ animationDelay: `${i * 0.25}s` }}>{f.text}</span>)}
          </span>
        )}
        {targetable && (
          <button type="button" className="target" onClick={() => props.onTarget(side, index)}>
            Target {fighter.name}
          </button>
        )}
        {blockedTarget && <span className="target untargetable">Can't be targeted</span>}
      </div>
      <h3>{fighter.name}</h3>
      <HealthBar fighter={fighter} />
      <Statuses fighter={fighter} />
      {side === 'me' && fighter.health > 0 && (queued ? (
        <div className="queued">
          Queued: <strong>{queued.skillName}</strong>
          {view.turn === role && <button type="button" onClick={() => props.onCancel(fighter.id)}>Cancel</button>}
        </div>
      ) : (
        <ul className="skill-list">
          {fighter.skills.map((skill) => {
            const reason = blockedReason(view, role, fighter, skill);
            const chosen = selection?.charId === fighter.id && selection.skill.id === skill.id;
            return (
              <li key={skill.id}>
                <button type="button" className={`skill-button${chosen ? ' chosen' : ''}`} disabled={!!reason}
                        aria-pressed={chosen} onClick={() => props.onSkill(fighter, skill)}>
                  {skill.image ? <img src={skill.image} alt="" /> : <span className="noimg" />}
                  <span className="skill-text">
                    <span className="skill-name">{skill.name}{skill.locked ? ' 🔒' : ''}</span>
                    <span className="skill-desc">{skill.description}</span>
                    {reason && view.turn === role && !view.winner && <span className="reason">{reason}</span>}
                  </span>
                  <KiCost cost={skill.cost} />
                </button>
              </li>
            );
          })}
        </ul>
      ))}
    </article>
  );
}

function KiPool({ player, reserved }: { player: PlayerView; reserved: KiType[] }) {
  const left = [...reserved];
  return (
    <div className="ki-pool" aria-label="Your Ki">
      {[...player.resources].sort().map((kind, i) => {
        const at = left.indexOf(kind);
        const isReserved = at >= 0;
        if (isReserved) left.splice(at, 1);
        return (
          <span key={i} className={`ki ki-${kind}${isReserved ? ' reserved' : ''}`}
                title={`${KI[kind].label}${isReserved ? ' (reserved for a queued skill)' : ''}`}>
            {KI[kind].symbol}
          </span>
        );
      })}
      {player.resources.length === 0 && <span className="muted">No Ki</span>}
    </div>
  );
}

function PaymentDialog({ view, role, onPay, onClose }: {
  view: GameView; role: Role; onPay: (payment: KiType[]) => void; onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const { automatic, rest, random } = splitPayment(view.players[role].resources, view.pending_moves.map((m) => m.cost));
  const [picked, setPicked] = useState<number[]>([]);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  const toggle = (i: number) =>
    setPicked((p) => (p.includes(i) ? p.filter((x) => x !== i) : p.length < random ? [...p, i] : p));
  return (
    <dialog ref={ref} className="pay" aria-labelledby="pay-title" onClose={onClose}>
      <h2 id="pay-title">Pay your Ki</h2>
      <p>Paid automatically: {automatic.length ? automatic.map((k, i) => <span key={i} className={`ki ki-${k}`}>{KI[k].symbol}</span>) : 'nothing'}</p>
      <p>Choose {random} die{random === 1 ? '' : 's'} for the "any type" costs ({picked.length}/{random}):</p>
      <div className="pay-choices">
        {rest.map((kind, i) => (
          <button key={i} type="button" className={`ki ki-${kind} die-choice${picked.includes(i) ? ' picked' : ''}`}
                  aria-pressed={picked.includes(i)} aria-label={`${KI[kind].label} Ki`} onClick={() => toggle(i)}>
            {KI[kind].symbol}
          </button>
        ))}
      </div>
      <div className="dialog-buttons">
        <button type="button" onClick={() => ref.current?.close()}>Back</button>
        <button type="button" className="primary" disabled={picked.length !== random}
                onClick={() => onPay([...automatic, ...picked.map((i) => rest[i] as KiType)])}>
          Pay and end turn
        </button>
      </div>
    </dialog>
  );
}

function ConfirmSurrender({ onYes, onClose }: { onYes: () => void; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog ref={ref} className="confirm" aria-labelledby="surrender-title" onClose={onClose}>
      <h2 id="surrender-title">Surrender this match?</h2>
      <p>It counts as a loss.</p>
      <div className="dialog-buttons">
        <button type="button" onClick={() => ref.current?.close()}>Keep playing</button>
        <button type="button" className="danger" onClick={onYes}>Surrender</button>
      </div>
    </dialog>
  );
}

export function BattlePage() {
  const session = useSession();
  const { match, user } = session;
  const [selection, setSelection] = useState<Selection | null>(null);
  const [paying, setPaying] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const view = match?.state ?? null;
  const logRef = useRef<HTMLOListElement>(null);

  useEffect(() => {
    setSelection(null);   // every new state may have changed what is possible
    setPaying(false);
  }, [view]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setSelection(null);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  useEffect(() => {
    logRef.current?.lastElementChild?.scrollIntoView({ block: 'nearest' });
  }, [match?.log.length]);

  if (!match || !view) return <p className="loading" role="status">Connecting to your match...</p>;
  const role = match.role;
  const me = view.players[role];
  const enemy = view.players[other(role)];
  const myTurn = view.turn === role && !view.winner;
  const reserved = splitPayment(me.resources, view.pending_moves.map((m) => m.cost)).automatic;

  function onSkill(fighter: Character, skill: Skill) {
    const index = me.team.findIndex((c) => c.id === fighter.id);
    if (skill.target_type === 'self' || skill.target_type === 'ally_team') {
      session.queueSkill(fighter.id, skill.id, role, index);       // the server picks the target itself
    } else if (skill.target_type === 'enemy_team') {
      session.queueSkill(fighter.id, skill.id, other(role), 0);
    } else {
      setSelection((s) => (s?.charId === fighter.id && s.skill.id === skill.id ? null : { charId: fighter.id, skill }));
    }
  }
  function onTarget(side: 'me' | 'enemy', index: number) {
    if (!selection) return;
    session.queueSkill(selection.charId, selection.skill.id, side === 'me' ? role : other(role), index);
    setSelection(null);
  }
  function endTurn() {
    const { automatic, random } = splitPayment(me.resources, view!.pending_moves.map((m) => m.cost));
    if (random === 0) session.commitTurn(automatic);
    else setPaying(true);
  }

  const result = view.winner ? (view.winner === role ? 'win' : 'lose') : null;
  const lastEvent = [...match.log].reverse().find((l) => l.kind === 'event')?.text;
  return (
    <div className="battle" data-testid="battle">
      <header className="battle-top">
        <span className="side-name">{user?.username ?? 'You'}</span>
        <span className={`turn-flag${myTurn ? ' mine' : ''}`} data-testid="status-line" role="status">
          {result ? (result === 'win' ? 'You win!' : 'You lose!') : myTurn ? 'Your turn' : "Opponent's turn"}
        </span>
        <span className="side-name">{enemy.username}{!enemy.connected && <em className="away"> (disconnected)</em>}</span>
        <Countdown match={match} />
      </header>

      {!enemy.connected && !view.winner && (
        <p className="notice" role="status">Your opponent lost the connection. They have a short time to come back.</p>
      )}

      <section className="team enemy-team" aria-label="Enemy team">
        {enemy.team.map((f, i) => (
          <Fighter key={f.id + i} fighter={f} index={i} side="enemy" view={view} role={role} selection={selection}
                   onSkill={onSkill} onTarget={onTarget} onCancel={session.cancelSkill} floats={match.floats} />
        ))}
      </section>

      <div className="instruction" role="status">
        {selection
          ? `Choose ${selection.skill.target_type === 'enemy' ? 'an enemy' : 'an ally'} for ${selection.skill.name} (Esc to cancel).`
          : myTurn ? 'Pick skills for your characters, then end your turn.' : ''}
      </div>

      <section className="team my-team" aria-label="Your team">
        {me.team.map((f, i) => (
          <Fighter key={f.id + i} fighter={f} index={i} side="me" view={view} role={role} selection={selection}
                   onSkill={onSkill} onTarget={onTarget} onCancel={session.cancelSkill} floats={match.floats} />
        ))}
      </section>

      <footer className="battle-bottom">
        <KiPool player={me} reserved={reserved} />
        <span className="muted small">Opponent's Ki: {enemy.resources.length}</span>
        <div className="actions">
          <button type="button" className="primary" data-testid="end-turn" disabled={!myTurn} onClick={endTurn}>
            End turn
          </button>
          {!view.winner && <button type="button" className="danger-outline" onClick={() => setConfirming(true)}>Surrender</button>}
        </div>
      </footer>

      <ol className="log" ref={logRef} aria-live="polite" aria-label="Battle log">
        {match.log.map((l) => <li key={l.id} className={`${l.kind}${l.actor ? ` by-${l.actor}` : ''}`}>{l.text}</li>)}
      </ol>

      {paying && <PaymentDialog view={view} role={role} onPay={session.commitTurn} onClose={() => setPaying(false)} />}
      {confirming && <ConfirmSurrender onYes={() => { setConfirming(false); session.surrender(); }}
                                       onClose={() => setConfirming(false)} />}
      {result && (
        <section className={`end ${result}`} data-testid="end-screen" aria-labelledby="end-title">
          <h2 id="end-title">{result === 'win' ? 'Victory!' : 'Defeat'}</h2>
          {lastEvent && <p>{lastEvent}</p>}
          <div className="dialog-buttons">
            <button type="button" onClick={session.leaveMatch}>Back to lobby</button>
            <button type="button" className="primary" onClick={() => {
              const team = me.team.map((c) => c.id) as [string, string, string];
              session.leaveMatch();
              session.findMatch(team);
            }}>Play again</button>
          </div>
        </section>
      )}
    </div>
  );
}
