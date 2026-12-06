import { useEffect, useMemo, useState } from 'react';
import { KiCost } from '../../components/KiCost';
import { useSession } from '../../session';
import type { Character } from '../../types/game';

const TEAM_SIZE = 3;
const TEAM_KEY = 'lastTeam';

function savedTeam(): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(TEAM_KEY) ?? '[]');
    return Array.isArray(value) ? value.filter((id): id is string => typeof id === 'string').slice(0, TEAM_SIZE) : [];
  } catch {
    return [];
  }
}

function saveTeam(team: string[]) {
  try {
    localStorage.setItem(TEAM_KEY, JSON.stringify(team));
  } catch {
    // storage blocked: the team just isn't remembered
  }
}

const TARGETS: Record<string, string> = {
  enemy: 'one enemy', enemy_team: 'all enemies', self: 'itself', ally: 'one ally', ally_team: 'your whole team',
};

function CharacterDetails({ character }: { character: Character }) {
  return (
    <section className="panel details" aria-labelledby="details-title">
      <h2 id="details-title">{character.name}</h2>
      <p className="muted">{character.health} HP</p>
      <ul className="skills">
        {character.skills.map((skill) => (
          <li key={skill.id} className="skill">
            {skill.image ? <img src={skill.image} alt="" width={40} height={40} /> : <span className="skill-noimg" />}
            <div>
              <div className="skill-head">
                <strong>{skill.name}</strong>
                <KiCost cost={skill.cost} />
                {skill.cooldown > 0 && <span className="muted">Cooldown {skill.cooldown}</span>}
              </div>
              <p>{skill.description}</p>
              <p className="muted small">
                Targets {TARGETS[skill.target_type] ?? skill.target_type}
                {skill.locked ? ` · Locked${skill.locked_reason ? `: ${skill.locked_reason}` : ''}` : ''}
              </p>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Searching({ since, onCancel }: { since: number; onCancel: () => void }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const seconds = Math.max(0, Math.floor((now - since) / 1000));
  return (
    <div className="searching" role="status">
      <span>
        Searching for an opponent... {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}
      </span>
      <button type="button" onClick={onCancel}>Cancel</button>
    </div>
  );
}

export function LobbyPage() {
  const session = useSession();
  const { characters, user, search } = session;
  const [team, setTeam] = useState<string[]>(savedTeam);
  const [viewing, setViewing] = useState<string | null>(null);
  const byId = useMemo(() => new Map(characters.map((c) => [c.id, c])), [characters]);

  // Characters that left the roster drop out of a remembered team.
  const validTeam = team.filter((id) => byId.has(id));
  const shown = byId.get(viewing ?? '') ?? byId.get(validTeam[validTeam.length - 1] ?? '') ?? characters[0];
  const searching = search.kind !== 'idle';

  function choose(id: string) {
    setViewing(id);
    if (searching) return;
    const next = validTeam.includes(id)
      ? validTeam.filter((x) => x !== id)
      : validTeam.length < TEAM_SIZE ? [...validTeam, id] : validTeam;
    setTeam(next);
    saveTeam(next);
  }

  return (
    <div className="lobby">
      <header className="topbar">
        <span className="brand small-brand">Dragon Ball Arena</span>
        <span className="who">
          {user?.username} · {user?.stats.total_wins ?? 0}W {user?.stats.total_losses ?? 0}L
          {user && user.stats.current_win_streak > 1 ? ` · streak ${user.stats.current_win_streak}` : ''}
        </span>
        <span className={session.connected ? 'dot online' : 'dot'} title={session.connected ? 'Connected' : 'Connecting'} />
        <button type="button" className="link" onClick={() => session.logout()}>Log out</button>
      </header>

      {session.notice && (
        <div className="notice" role="alert">
          {session.notice} <button type="button" className="link" onClick={session.dismissNotice}>Dismiss</button>
        </div>
      )}

      <main className="lobby-main">
        <section className="panel" aria-labelledby="team-title">
          <h2 id="team-title">Your team ({validTeam.length}/{TEAM_SIZE})</h2>
          <ol className="slots">
            {Array.from({ length: TEAM_SIZE }, (_, i) => {
              const member = byId.get(validTeam[i] ?? '');
              return (
                <li key={i}>
                  {member ? (
                    <button type="button" className="slot filled" onClick={() => choose(member.id)} disabled={searching}
                            aria-label={`Remove ${member.name} from the team`}>
                      <img src={member.image} alt="" />
                      <span>{member.name}</span>
                    </button>
                  ) : (
                    <div className="slot empty">Empty slot</div>
                  )}
                </li>
              );
            })}
          </ol>
          {search.kind === 'searching' ? (
            <Searching since={search.since} onCancel={session.cancelSearch} />
          ) : search.kind === 'matched' ? (
            <p role="status">Match found! Opening the battle...</p>
          ) : (
            <button type="button" className="primary find" disabled={validTeam.length !== TEAM_SIZE || !session.connected}
                    onClick={() => session.findMatch(validTeam as [string, string, string])}>
              {validTeam.length === TEAM_SIZE ? 'Find a match' : `Pick ${TEAM_SIZE - validTeam.length} more`}
            </button>
          )}
        </section>

        <section className="panel" aria-labelledby="roster-title">
          <h2 id="roster-title">Characters</h2>
          <p className="muted small">Click a character to add it to your team or take it out, and to see its skills.</p>
          <div className="roster">
            {characters.map((c) => {
              const inTeam = validTeam.includes(c.id);
              return (
                <button key={c.id} type="button" className={`card${inTeam ? ' in-team' : ''}`} aria-pressed={inTeam}
                        onClick={() => choose(c.id)}>
                  <img src={c.image} alt="" />
                  <span>{c.name}</span>
                </button>
              );
            })}
          </div>
        </section>

        {shown && <CharacterDetails character={shown} />}

        <section className="panel how" aria-labelledby="how-title">
          <h2 id="how-title">How to play</h2>
          <ul>
            <li>Turns alternate. On your turn you get Ki (1 die per living character; 1 on the very first turn).</li>
            <li>Queue at most one skill per character, pay its Ki, then end your turn. Your moves happen in the order you queued them.</li>
            <li>A team is out when all three of its characters are down. The team that falls first loses: there are no draws.</li>
            <li>Ki types: <KiCost cost={{ energy: 1 }} /> Energy, <KiCost cost={{ martial: 1 }} /> Martial, <KiCost cost={{ spirit: 1 }} /> Spirit,
              {' '}<KiCost cost={{ rage: 1 }} /> Rage; <KiCost cost={{ random: 1 }} /> = any type.</li>
          </ul>
        </section>
      </main>
    </div>
  );
}
