import { useEffect, useState } from "react";
import { api, type PlayerProfile, type PublicGame } from "./api";
import { ProfileActivityView } from "./ProfileActivity";
import { PrivateProfileCommunity } from "./ProfileCommunity";

type OnGame = (gameId: string, roomId?: string) => void;

const profileFormatLabels: Readonly<Record<string, string>> = {
  commander_duel: "Commander duel",
  commander_multiplayer: "Commander pod",
};

function counted(value: number, unit: string, plural = unit + "s"): string {
  return value + " " + (value === 1 ? unit : plural);
}

function statusLabel(status: string): string {
  if (status === "active") return "Playing";
  if (status === "paused") return "Paused";
  if (status === "complete") return "Complete";
  return "Ended";
}

export function PublicTables({ gameId, onGame }: { gameId?: string; onGame: OnGame }) {
  const [games, setGames] = useState<PublicGame[] | null>(null);
  const [problem, setProblem] = useState("");
  const [opening, setOpening] = useState("");
  useEffect(() => {
    let current = true;
    void api.publicGames(gameId).then((result) => { if (current) setGames(result.games); }).catch((caught) => {
      if (current) setProblem(caught instanceof Error ? caught.message : "Couldn’t load public games.");
    });
    return () => { current = false; };
  }, [gameId]);
  async function watch(id: string) {
    setOpening(id);
    setProblem("");
    try {
      const result = await api.watchPublicGame(id);
      onGame(result.game_id, result.room_id);
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Couldn’t watch this game.");
    } finally {
      setOpening("");
    }
  }
  const visible = games?.filter((game) => !gameId || game.game_id === gameId);
  return <section className="panel community-tables">
    <h2>{gameId ? "Watch a public game" : "Public games"}</h2>
    <p>Watch a Commander game without taking a seat.</p>
    {!games && !problem && <p role="status">Loading public games…</p>}
    {visible?.length === 0 && <p>{gameId ? "That public game is unavailable." : "No public games to watch."}</p>}
    {gameId && visible?.length === 0 && <a href="#/public">Browse public games</a>}
    {visible && visible.length > 0 && <ul className="community-table-list">
      {visible.map((game) => <li key={game.game_id} className="profile-recent-entry">
        <div>
          <strong>{game.seat_count === 2 ? "Commander duel" : "Commander pod"}</strong>
          <small>Hosted by {game.host} · {statusLabel(game.status)}</small>
        </div>
        <div className="community-table-actions">
          <button type="button" className="secondary-button" disabled={Boolean(opening)}
            onClick={() => void watch(game.game_id)}>{opening === game.game_id ? "Opening…" : "Watch game"}</button>
          {!gameId && <a href={"#/watch/" + game.game_id}>Spectator link</a>}
        </div>
      </li>)}
    </ul>}
    {problem && <p role="alert">{problem}</p>}
  </section>;
}

function LifetimeResults({ results, checking, onCheckMore }: {
  results: PlayerProfile["lifetime"];
  checking: boolean;
  onCheckMore: () => void;
}) {
  const formatRate = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });
  return <section aria-labelledby="lifetime-results-title">
    <h3 id="lifetime-results-title">Lifetime results</h3>
    <div aria-live="polite" aria-atomic="true">
      {results.completed === 0 ? <p>No verified game results yet.</p> : <>
        <p>{results.completed} verified results · {counted(results.wins, "win")} · {counted(results.losses, "loss", "losses")} · {counted(results.draws, "draw")}</p>
        <p>Win rate in verified games {formatRate.format(results.wins / results.completed)}</p>
      </>}
      {results.pending > 0 && <p>
        {results.pending} completed {results.pending === 1 ? "game needs" : "games need"} checking.
      </p>}
      {results.unavailable > 0 && <p>
        Saved results are unavailable for {results.unavailable} completed {results.unavailable === 1 ? "game" : "games"}.
      </p>}
      {results.unfinished + results.aborted > 0 && <p>
        {results.unfinished} unfinished · {results.aborted} aborted
      </p>}
    </div>
    {results.pending > 0 && <button type="button" className="secondary-button" disabled={checking} onClick={onCheckMore}>
      {checking ? "Checking results…" : "Check more results"}
    </button>}
  </section>;
}

export function PlayerProfileView({ onGame }: { onGame: OnGame }) {
  const [profile, setProfile] = useState<PlayerProfile | null>(null);
  const [problem, setProblem] = useState("");
  const [requestNumber, setRequestNumber] = useState(0);
  const [checking, setChecking] = useState(true);
  const loadProfile = () => setRequestNumber((number) => number + 1);
  useEffect(() => {
    let current = true;
    setChecking(true);
    setProblem("");
    void api.profile().then((result) => { if (current) setProfile(result); }).catch((caught) => {
      if (current) setProblem(caught instanceof Error ? caught.message : "Couldn’t load your profile.");
    }).finally(() => {
      if (current) setChecking(false);
    });
    return () => { current = false; };
  }, [requestNumber]);
  return <section className="panel player-profile" aria-labelledby="player-profile-title">
    <h2 id="player-profile-title">{profile?.guest.display_name ?? "Your profile"}</h2>
    {problem && <p role="alert">{problem}</p>}
    {problem && !profile && <button type="button" className="secondary-button" onClick={loadProfile}>
      Retry loading profile
    </button>}
    {!profile && !problem && <p role="status">Loading your profile…</p>}
    {profile && <>
      <LifetimeResults results={profile.lifetime} checking={checking} onCheckMore={loadProfile} />
      {profile.activity && <ProfileActivityView activity={profile.activity} checking={checking} onCheckMore={loadProfile} />}
      <PrivateProfileCommunity />
      <section aria-labelledby="profile-recent-title">
        <h3 id="profile-recent-title">Recent games</h3>
        <p>{counted(profile.stats.games, "game")} · {counted(profile.stats.wins, "win")} · {counted(profile.stats.losses, "loss", "losses")} · {counted(profile.stats.draws, "draw")}</p>
        {profile.games.length === 0 && <p>Games you play will appear here.</p>}
        <ul className="profile-recent-list" aria-labelledby="profile-recent-title">{profile.games.map((game) => {
          const summaryId = "profile-game-" + game.game_id;
          const deckId = summaryId + "-deck";
          const actionId = summaryId + "-open";
          return <li key={game.game_id} className="profile-recent-entry">
            <span id={summaryId}>
              <time dateTime={game.created_at}>
                {new Date(game.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
              </time>
              {Object.hasOwn(profileFormatLabels, game.format_profile) && " · " + profileFormatLabels[game.format_profile]}
              {game.player_count ? " · " + game.player_count + " players" : " · Table size unavailable"}
              {" · "}Seat {game.seat} · {statusLabel(game.status)}
              {game.outcome && " · " + { win: "Win", loss: "Loss", draw: "Draw" }[game.outcome]}
            </span>
            <small id={deckId}>{game.deck ? [game.deck.name, ...game.deck.commanders].join(" · ") : "Submitted deck unavailable"}</small>
            {game.can_open && <button type="button" className="quiet-button" aria-labelledby={actionId + " " + summaryId}
              aria-describedby={deckId} onClick={() => onGame(game.game_id, game.room_id)}>
              <span id={actionId}>View game</span>
            </button>}
          </li>;
        })}</ul>
      </section>
    </>}
  </section>;
}
