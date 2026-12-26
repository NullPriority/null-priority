import { lazy, Suspense, useEffect, useState } from "react";
import { api, errorMessage, gameOpenBlockLabel, type PlayerProfile, type PublicGame } from "./api";
import { ProfileActivityView } from "./ProfileActivity";
import { LobbyProfile, useProfileEditor } from "./profile/ProfileHost";
import { PrivateProfileCommunity } from "./ProfileCommunity";
import { useSpectatorRequests } from "./SpectatorAdmission";
import { nativeDisplayRule } from "./nativeBrowserRules";
import { useVisibleRoomPoll } from "./RoomSocial";
import { mediumDateTimeFormat } from "./formatLabel";

type OnGame = (gameId: string, roomId?: string) => void;

const profileFormatLabels: Readonly<Record<string, string>> = {
  commander_duel: "Commander duel",
  commander_multiplayer: "Commander pod",
};

function counted(value: number, unit: string, plural = unit + "s"): string {
  return value + " " + (value === 1 ? unit : plural);
}

function statusLabel(status: string): string {
  const native = nativeDisplayRule("statusLabel", status);
  if (native !== undefined) return native;
  if (status === "active") return "Playing";
  if (status === "paused") return "Paused";
  if (status === "waiting") return "Delayed view warming";
  if (status === "complete") return "Complete";
  return "Ended";
}

export function PublicTables({ gameId, onGame, embedded = false }: { gameId?: string; onGame: OnGame; embedded?: boolean }) {
  const [games, setGames] = useState<PublicGame[] | null>(null);
  const [accessReady, setAccessReady] = useState(false);
  const [problem, setProblem] = useState("");
  const [opening, setOpening] = useState("");
  const { statuses, ask } = useSpectatorRequests(!embedded && !gameId && Boolean(games?.some((game) => game.visibility === "invite")));
  const [listFailed, setListFailed] = useState(false);
  const refreshLiveGames = useVisibleRoomPoll(embedded, 8_000, async (signal) => {
    try {
      const verified = await api.publicGames(undefined, signal);
      if (signal.aborted) return;
      setGames(verified.games);
      setAccessReady(true);
      setListFailed(false);
    } catch (error) {
      if (!signal.aborted) setListFailed(true);
      throw error;
    }
  });
  useEffect(() => {
    if (embedded) return;
    const controller = new AbortController();
    const { signal } = controller;
    setGames(null);
    setAccessReady(false);
    setProblem("");

    async function loadGames() {
      const summary = await api.publicGames(gameId, signal, "summary").catch(() => null);
      if (signal.aborted) return;
      if (summary) setGames(summary.games);
      try {
        const verified = await api.publicGames(gameId, signal);
        if (signal.aborted) return;
        setGames(verified.games);
        setAccessReady(true);
      } catch (caught) {
        if (!signal.aborted) setProblem(errorMessage(caught, "Couldn’t load games."));
      }
    }
    void loadGames();
    return () => controller.abort();
  }, [gameId, embedded]);
  async function openGame(game: PublicGame, approved = false) {
    setOpening(game.game_id);
    setProblem("");
    try {
      const result = game.can_rejoin || approved
        ? (await api.game(game.game_id)).game
        : await api.watchPublicGame(game.game_id);
      onGame(result.game_id, result.room_id);
    } catch (caught) {
      setProblem(errorMessage(caught, "Couldn’t open this game."));
      if (embedded) refreshLiveGames();
    } finally {
      setOpening("");
    }
  }
  async function askToWatch(game: PublicGame) {
    setOpening(game.game_id);
    setProblem("");
    try {
      await ask(game.game_id);
    } catch (caught) {
      setProblem(errorMessage(caught, "Couldn’t request spectator access."));
    } finally {
      setOpening("");
    }
  }
  const visible = games?.filter(game => game.status !== "complete"
    && (!embedded || game.visibility === "public" && !game.open_block)
    && (!gameId || (game.game_id === gameId && (game.visibility === "public" || game.can_rejoin))));
  return <section className={embedded ? "meridian-directory-list" : "panel community-tables"}
    aria-labelledby={embedded ? "meridian-games-in-progress" : undefined}>
    {embedded ? <h3 id="meridian-games-in-progress">Games in progress {visible && <span>{visible.length}</span>}</h3> : <h2>{gameId ? "Watch a game" : "Games"}</h2>}
    {listFailed && <p role="status">Couldn’t refresh games.</p>}
    {!games && !problem && !listFailed && <p role="status">Loading games…</p>}
    {games && !accessReady && !problem && <p role="status">Checking game availability…</p>}
    {accessReady && visible?.length === 0 && <p>{gameId ? "That game is unavailable." : embedded ? "Public games appear here when they start." : "No games to show."}</p>}
    {accessReady && gameId && visible?.length === 0 && <a href="#/public">Browse games</a>}
    {visible && visible.length > 0 && <ul className="community-table-list">
      {visible.map((game) => {
        const status = statuses[game.game_id];
        const action = game.can_rejoin ? "Rejoin" : "Watch";
        const watchRequest = !gameId && game.visibility === "invite" && (Boolean(status) || !game.can_rejoin);
        return <li key={game.game_id} data-game-id={game.game_id} className={embedded ? undefined : "profile-recent-entry"}>
          <div>
            <strong>{game.seat_count === 2 ? "Commander duel" : "Commander pod"}</strong>
            <small>{game.host ? "Hosted by " + game.host + " · " : ""}{statusLabel(game.status)} · {game.visibility === "public" ? "Public" : "Invite only"}</small>
          </div>
          {accessReady && (game.open_block ? <small>{gameOpenBlockLabel(game.open_block)}</small>
            : watchRequest ? <div className="community-table-actions">
            {status === "pending" ? <span role="status">Waiting for host approval</span>
              : status === "declined" ? <span role="status">Spectator request declined</span>
              : status === "revoked" ? <span role="status">Spectator access revoked</span>
              : <button type="button" className="secondary-button" disabled={Boolean(opening)}
                onClick={() => void (status === "approved" ? openGame(game, true) : askToWatch(game))}>
                {opening === game.game_id ? "Opening…" : status === "approved" ? "Watch game" : "Request to watch"}
              </button>}
          </div> : (game.can_rejoin || game.visibility === "public") && <div className="community-table-actions">
            <button type="button" className="secondary-button" disabled={Boolean(opening)}
              aria-label={embedded && !opening ? action + " game" : undefined}
              onClick={() => void openGame(game)}>
              {opening === game.game_id ? "Opening…" : embedded ? action : action + " game"}
            </button>
            {!embedded && !gameId && game.visibility === "public" && <a href={"#/watch/" + game.game_id}>Spectator link</a>}
          </div>)}
        </li>;
      })}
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

const ProfilePreferences = lazy(() => import("./ProfilePreferences").then(module => ({ default: module.ProfilePreferences })));

export function PlayerProfileView({ onGame, accountTable, meridian }: {
  onGame: OnGame; accountTable: ReturnType<typeof import("./useAccountTableSettings").useAccountTableSettings>; meridian: boolean;
}) {
  const { guest } = useProfileEditor();
  const [profile, setProfile] = useState<PlayerProfile | null>(null);
  const [accessReady, setAccessReady] = useState(false);
  const [problem, setProblem] = useState("");
  const [requestNumber, setRequestNumber] = useState(0);
  const [checking, setChecking] = useState(true);
  const loadProfile = () => setRequestNumber((number) => number + 1);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setChecking(true);
    setAccessReady(false);
    setProblem("");

    async function loadHistory() {
      const summary = await api.profile(signal, "summary").catch(() => null);
      if (signal.aborted) return;
      if (summary) setProfile(summary);
      try {
        const verified = await api.profile(signal);
        if (signal.aborted) return;
        setProfile(verified);
        setAccessReady(true);
      } catch (caught) {
        if (!signal.aborted) setProblem(errorMessage(caught, "Couldn’t load your profile."));
      } finally {
        if (!signal.aborted) setChecking(false);
      }
    }
    void loadHistory();
    return () => controller.abort();
  }, [requestNumber]);
  return <section className="panel player-profile personal-profile" aria-labelledby="player-profile-title">
    <LobbyProfile headingId="player-profile-title" />
    {problem && <p role="alert">{problem}</p>}
    {problem && <button type="button" className="secondary-button" onClick={loadProfile}>
      Retry loading profile
    </button>}
    {!profile && !problem && <p role="status">Loading your profile…</p>}
    {profile && <>
      <Suspense fallback={<p role="status">Loading preferences…</p>}>
        <ProfilePreferences key={guest.guest_id} guest={guest} account={accountTable} meridian={meridian} />
      </Suspense>
      <PrivateProfileCommunity />
      <div className="profile-results-strip">
        <LifetimeResults results={profile.lifetime} checking={checking} onCheckMore={loadProfile} />
        {profile.activity && <ProfileActivityView activity={profile.activity} checking={checking} onCheckMore={loadProfile} collapsible />}
      </div>
      <section aria-labelledby="profile-recent-title">
        <h3 id="profile-recent-title">Recent games</h3>
        {!accessReady && !problem && profile.games.length > 0 && <p role="status">Checking game availability…</p>}
        <p>{counted(profile.stats.games, "game")} · {counted(profile.stats.wins, "win")} · {counted(profile.stats.losses, "loss", "losses")} · {counted(profile.stats.draws, "draw")}</p>
        {profile.games.length === 0 && <p>Games you play will appear here.</p>}
        <ul className="profile-recent-list" aria-labelledby="profile-recent-title">{profile.games.map((game) => {
          const summaryId = "profile-game-" + game.game_id;
          const deckId = summaryId + "-deck";
          const actionId = summaryId + "-open";
          return <li key={game.game_id} className="profile-recent-entry">
            <span id={summaryId}>
              <time dateTime={game.created_at}>
                {mediumDateTimeFormat.format(new Date(game.created_at))}
              </time>
              {Object.hasOwn(profileFormatLabels, game.format_profile) && " · " + profileFormatLabels[game.format_profile]}
              {game.player_count ? " · " + game.player_count + " players" : " · Table size unavailable"}
              {" · "}Seat {game.seat} · {statusLabel(game.status)}
              {game.outcome && " · " + { win: "Win", loss: "Loss", draw: "Draw" }[game.outcome]}
            </span>
            <small id={deckId}>{game.deck ? [game.deck.name, ...game.deck.commanders].join(" · ") : "Submitted deck unavailable"}</small>
            {accessReady && game.open_block && <small>{gameOpenBlockLabel(game.open_block)}</small>}
            {accessReady && game.can_open && !game.open_block && <button type="button" className="quiet-button" aria-labelledby={actionId + " " + summaryId}
              aria-describedby={deckId} onClick={() => onGame(game.game_id, game.room_id)}>
              <span id={actionId}>View game</span>
            </button>}
          </li>;
        })}</ul>
      </section>
    </>}
  </section>;
}
