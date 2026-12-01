import { FullscreenToggle } from "./FullscreenToggle";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { ApiError, api, beginGuestSession, roomJoinRequestPending, type Guest, type Room, type SystemStatus, type TableVisibility } from "./api";
import { AiMatchHistory } from "./AiMatchHistory";
import { PlayerProfileView, PublicTables } from "./CommunityLobby";
import { DiscordSignIn } from "./DiscordSignIn";
import { DeckDiscovery } from "./DeckDiscovery";
import { ProfileDirectory, PublicPlayerProfile } from "./ProfileCommunity";
import { InvitationInbox } from "./RoomSocial";
import { PublicRooms } from "./RoomSocialViews";
import { BuildIdentity } from "./GameMenu";
import { parseLobbyRoute, readInviteCode } from "./lobbyRoutes";
import { SavedDeckLibrary, RecentGames, type SavedDeckSelection } from "./PlayLibrary";
import { ReplayChapterPage } from "./ReplayClipPanel";
import { ReplayPlaylists, SharedReplayPlaylist } from "./ReplayPlaylists";
import { PostgameRecapPage } from "./PostgameRecap";
import { SoloPractice } from "./SoloPractice";
import { AdministrationPage, hasAdministrationAccess, useAdministrationAccess } from "./UserAdministration";
import "./lobby.css";

export function Lobby({ guest, system, onRoom, onGame, onSignOut }: {
  guest: Guest; system: SystemStatus | null;
  onRoom: (room: Room, invite?: string, selection?: SavedDeckSelection) => void;
  onGame: (gameId: string, roomId?: string) => void;
  onSignOut: () => void;
}) {
  const [route, setRoute] = useState(() => parseLobbyRoute(window.location.hash));
  const { access, refresh: refreshAccess } = useAdministrationAccess(guest.guest_id);
  const [invite, setInvite] = useState(() => route.kind === "invite" ? route.code : "");
  const [visibility, setVisibility] = useState<TableVisibility>("public");
  const [seat, setSeat] = useState("B");
  const [playerCount, setPlayerCount] = useState<2 | 4>(4);
  const [error, setError] = useState("");
  const [inviteProblem, setInviteProblem] = useState("");
  const [inviteNotice, setInviteNotice] = useState("");
  const [opening, setOpening] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [signOutProblem, setSignOutProblem] = useState("");
  const pending = useRef(false);
  const invited = route.kind === "invite";
  const browsing = route.kind === "public" || route.kind === "watch";
  const showingAi = route.kind === "ai-games";
  const showingPlaylists = route.kind === "replay-playlists" || route.kind === "shared-replay-playlist";
  const browsingDecks = ["decks", "discover-decks", "owned-decks", "new-deck", "deck"].includes(route.kind);
  const tables = invited || route.kind === "lobby";
  const games = tables || browsing || showingAi || showingPlaylists || route.kind === "recap" || route.kind === "replay-chapter";

  useEffect(() => {
    const update = () => {
      const next = parseLobbyRoute(window.location.hash);
      setInvite(next.kind === "invite" ? next.code : "");
      setInviteProblem("");
      setInviteNotice("");
      setError("");
      setRoute(next);
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  async function openRoom(request: () => Promise<{ room: Room; invite_code?: string }>, fromInvite = false) {
    if (pending.current) return;
    pending.current = true;
    setOpening(true);
    setError("");
    setInviteProblem("");
    setInviteNotice("");
    try {
      const result = await request();
      onRoom(result.room, result.invite_code);
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "Couldn’t open the table. Try again.";
      if (fromInvite && roomJoinRequestPending(caught)) setInviteNotice(message);
      else if (fromInvite) setInviteProblem(message);
      else setError(message);
    } finally {
      pending.current = false;
      setOpening(false);
    }
  }

  function openInvite(watch: boolean) {
    const code = readInviteCode(invite, window.location.origin);
    if (!code) {
      setInviteProblem("Paste an invite code or a link from this Null Priority site.");
      return;
    }
    void openRoom(() => watch ? api.watchRoom(code) : api.joinRoom(code, seat), true);
  }

  async function signOut() {
    if (pending.current) return;
    pending.current = true;
    setSigningOut(true);
    setSignOutProblem("");
    try {
      await api.signOut();
      onSignOut();
    } catch (caught) {
      setSignOutProblem(caught instanceof Error ? caught.message : "Couldn’t sign out. Try again.");
      setSigningOut(false);
    } finally {
      pending.current = false;
    }
  }

  if (route.kind === "administration") {
    return <AdministrationPage guest={guest} access={access} section={route.section} refreshAccess={refreshAccess} />;
  }

  return (
    <main className="page-shell narrow lobby-shell">
      <header className="lobby-header">
        <div>
          <a className="lobby-brand" href="#">Null Priority</a>
          <h1>{invited ? "You’re invited" : browsingDecks ? "Decks" : "Find your table"}</h1>
        </div>
        <div className="lobby-identity">
          <div className="lobby-account-name">
            <span className="lobby-account-status">Signed in as</span>
            <strong>{guest.display_name}</strong>
            <span className="lobby-account-status">{guest.discord_linked ? "Discord linked" : "Guest"}</span>
          </div>
          <FullscreenToggle />
          <DiscordSignIn linkCurrent showButton={!guest.discord_linked} disabled={opening || signingOut} />
          {guest.discord_linked && <button className="secondary-button" type="button" disabled={signingOut || opening}
            onClick={() => void signOut()}>{signingOut ? "Signing out…" : "Sign out"}</button>}
          {signOutProblem && <p className="error-banner" role="alert">{signOutProblem}</p>}
        </div>
      </header>
      <nav aria-label="Lobby" className="lobby-tabs">
        <a href="#/public" aria-current={games ? "page" : undefined}>Games</a>
        <a href="#/decks" aria-current={browsingDecks ? "page" : undefined}>Decks</a>
        <a href="#/practice" aria-current={route.kind === "practice" ? "page" : undefined}>Practice</a>
        <a href="#/profile" aria-current={route.kind === "profile" ? "page" : undefined}>Your profile</a>
        <a href="#/profiles" aria-current={route.kind === "profiles" || route.kind === "player" ? "page" : undefined}>Find players</a>
        {hasAdministrationAccess(access) && <a href="#/admin">Administration</a>}
      </nav>
      {route.kind === "decks" && <div className="deck-hub" aria-label="Deck options">
        <a className="panel" href="#/decks/discover"><strong>Discover decks</strong><span>Browse, follow, and copy public decks.</span></a>
        <a className="panel" href="#/decks/new"><strong>Create a deck</strong><span>Import a public deck link or start from scratch.</span></a>
        <a className="panel" href="#/decks/owned"><strong>Your decks</strong><span>Open your saved and followed decks.</span></a>
      </div>}
      {(route.kind === "deck" || route.kind === "discover-decks") &&
        <DeckDiscovery deckId={route.kind === "deck" ? route.deckId : undefined} />}
      {(route.kind === "owned-decks" || route.kind === "new-deck") && <SavedDeckLibrary
        create={route.kind === "new-deck"} tableSize={playerCount} onRoom={onRoom} />}
      {route.kind === "practice" && <SoloPractice onGame={onGame} />}
      {route.kind === "profile" && <PlayerProfileView onGame={onGame} />}
      {route.kind === "profiles" && <ProfileDirectory />}
      {route.kind === "player" && <PublicPlayerProfile key={route.id} id={route.id} />}
      {games && !invited && <nav className="lobby-tabs" aria-label="Game lists">
        <a href="#" aria-current={tables ? "page" : undefined}>Play</a>
        <a href="#/public" aria-current={browsing ? "page" : undefined}>Public tables</a>
        <a href="#/games/ai" aria-current={showingAi ? "page" : undefined}>AI games</a>
        <a href="#/replay-playlists" aria-current={route.kind === "replay-playlists" ? "page" : undefined}>Replay playlists</a>
      </nav>}
      {route.kind === "public" && <PublicRooms onRoom={onRoom} />}
      {showingAi && <AiMatchHistory onGame={onGame} />}
      {route.kind === "recap" && <PostgameRecapPage key={route.gameId} gameId={route.gameId} />}
      {route.kind === "replay-chapter" && <ReplayChapterPage key={route.gameId + "/" + route.chapterId}
        gameId={route.gameId} chapterId={route.chapterId} />}
      {route.kind === "replay-playlists" && <ReplayPlaylists key={route.chapterLink ?? ""} chapterLink={route.chapterLink} />}
      {route.kind === "shared-replay-playlist" && <SharedReplayPlaylist key={route.token} token={route.token} />}
      {browsing && <PublicTables
        key={route.kind === "watch" ? route.gameId : ""}
        gameId={route.kind === "watch" ? route.gameId : undefined} onGame={onGame} />}
      {tables && <div className={"lobby-entry" + (invited ? " lobby-entry-invited" : "")}>
        <section className="panel lobby-entry-panel" aria-labelledby="join-table-title">
          <h2 id="join-table-title">Join a table</h2>
          <p>{invited ? "Choose a seat to join the table." : "Have an invite? Use the link or code to play or watch."}</p>
          {!invited && <a href="#/public">Browse open tables</a>}
          <form onSubmit={(event) => { event.preventDefault(); openInvite(false); }} className="stack-form">
            <label>
              Invite link or code
              <input data-testid="invite-code" value={invite} onChange={(event) => {
                setInvite(event.target.value);
                setInviteProblem("");
                setInviteNotice("");
              }} autoComplete="off" autoCapitalize="none" spellCheck={false} required
                aria-describedby={inviteProblem ? "invite-problem" : undefined} />
            </label>
            <label>
              Seat
              <select data-testid="seat-select" value={seat} onChange={(event) => setSeat(event.target.value)}>
                {"ABCD".split("").map((value) => <option key={value} value={value}>Seat {value}</option>)}
              </select>
            </label>
            {inviteProblem && <p id="invite-problem" className="error-banner" role="alert">{inviteProblem}</p>}
            {inviteNotice && <p role="status">{inviteNotice}</p>}
            <div className="lobby-entry-actions">
              <button data-testid="join-room" type="submit" disabled={opening}>Take seat</button>
              <button data-testid="watch-room" className="secondary-button" type="button" disabled={opening || !invite.trim()}
                onClick={() => openInvite(true)}>Watch only</button>
            </div>
          </form>
        </section>
        {!invited && <section className="panel lobby-entry-panel" aria-labelledby="host-table-title">
          <h2 id="host-table-title">Host a table</h2>
          <p>Choose a table size and who can watch.</p>
          <div className="stack-form">
            <label>
              Table size
              <select data-testid="room-size" value={playerCount} onChange={(event) => setPlayerCount(Number(event.target.value) as 2 | 4)}>
                <option value={4}>Commander table (3–4 players)</option>
                <option value={2}>1v1 Commander duel</option>
              </select>
            </label>
            <label>
              Table visibility
              <select value={visibility} aria-describedby="table-visibility-details"
                onChange={(event) => setVisibility(event.target.value as TableVisibility)}>
                <option value="invite">Invite only</option>
                <option value="public">Public lobby and spectators</option>
              </select>
            </label>
            <p id="table-visibility-details" className="lobby-field-help">{visibility === "public"
              ? "Guests can join open seats without an invite and watch after the game starts."
              : "Players join with an invite link or code."}</p>
            <div className="lobby-entry-actions">
              <button data-testid="create-room" type="button" disabled={opening}
                onClick={() => void openRoom(() => api.createRoom(playerCount, visibility))}>Create room</button>
            </div>
          </div>
        </section>}
      </div>}
      {opening && <p role="status">Opening table…</p>}
      {error && <div className="error-banner" role="alert">{error}</div>}
      {route.kind === "lobby" && <>
        <InvitationInbox />
        <RecentGames onRoom={onRoom} onGame={onGame} />
      </>}
      <details className="lobby-build"><summary>Build details</summary><BuildIdentity system={system} /></details>
    </main>
  );
}

export function Welcome({ onReady }: { onReady: (guest: Guest) => void }) {
  const route = parseLobbyRoute(window.location.hash);
  const invite = route.kind === "invite";
  const watch = route.kind === "watch" || route.kind === "public" || route.kind === "ai-games";
  const decks = ["decks", "discover-decks", "owned-decks", "new-deck", "deck"].includes(route.kind);
  const recap = route.kind === "recap";
  const playlist = route.kind === "shared-replay-playlist";
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [joining, setJoining] = useState(false);
  const [openingDiscord, setOpeningDiscord] = useState(false);
  const pending = useRef(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    const displayName = name.trim();
    if (pending.current || openingDiscord || !displayName) return;
    pending.current = true;
    setJoining(true);
    try {
      setError("");
      beginGuestSession();
      const result = await api.guest(displayName);
      onReady(result.guest);
    } catch (caught) {
      setError(caught instanceof ApiError && caught.status < 500
        ? caught.message : "Couldn’t join Null Priority. Try again when the server is ready.");
    } finally {
      pending.current = false;
      setJoining(false);
    }
  }
  return (
    <main className={"welcome-shell" + (invite || watch || decks || recap || playlist ? " routed-welcome" : "")}>
      <section className="hero-card">
        <div className="hero-copy">
          <div className="brand-mark" aria-hidden="true">Q</div>
          <h1>{invite ? "You’re invited" : watch ? "Watch Commander games" : decks ? "Decks" : recap ? "Postgame recap"
            : playlist ? "Replay playlist" : "Null Priority"}</h1>
          <p>{invite ? "Join a Commander table on Null Priority." : watch ? "Watch a game on Null Priority."
            : decks ? "Browse Commander decks and save a copy to your library."
            : recap ? "Sign in to read the shared match recap."
            : playlist ? "Sign in to open the shared replay playlist."
            : "Play a Commander duel or invite three friends to a table."}</p>
        </div>
        <div className="stack-form entry-form">
          <form onSubmit={submit} className="stack-form" aria-labelledby="guest-entry-title">
            <div>
              <h2 id="guest-entry-title">Join as a guest</h2>
              <p>Choose the name other players will see.</p>
            </div>
            <label>
              Display name
              <input
                data-testid="display-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={40}
                autoComplete="nickname"
                autoFocus
                required
              />
            </label>
            <button data-testid="create-guest" type="submit" disabled={joining || openingDiscord || !name.trim()}>
              {joining ? "Joining…" : invite ? "Continue with invite" : watch ? "Continue to Games"
                : decks ? "Continue to Decks" : "Continue as guest"}
            </button>
            {error && <div className="error-banner" role="alert">{error}</div>}
          </form>
          <DiscordSignIn disabled={joining} onOpeningChange={setOpeningDiscord} />
        </div>
      </section>
    </main>
  );
}
