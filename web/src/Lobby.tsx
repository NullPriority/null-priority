import { type FormEvent, useEffect, useRef, useState } from "react";
import { ApiError, api, beginGuestSession, type Guest, type Room, type SystemStatus, type TableVisibility } from "./api";
import { PlayerProfileView, PublicTables } from "./CommunityLobby";
import { DiscordSignIn } from "./DiscordSignIn";
import { ProfileDirectory, PublicPlayerProfile } from "./ProfileCommunity";
import { InvitationInbox } from "./RoomSocial";
import { PublicRooms } from "./RoomSocialViews";
import { BuildIdentity } from "./GameMenu";
import { parseLobbyRoute, readInviteCode } from "./lobbyRoutes";
import { PlayLibrary, type SavedDeckSelection } from "./PlayLibrary";
import "./lobby.css";

export function Lobby({ guest, system, onRoom, onGame, onSignOut }: {
  guest: Guest; system: SystemStatus | null;
  onRoom: (room: Room, invite?: string, selection?: SavedDeckSelection) => void;
  onGame: (gameId: string, roomId?: string) => void;
  onSignOut: () => void;
}) {
  const [route, setRoute] = useState(() => parseLobbyRoute(window.location.hash));
  const [invite, setInvite] = useState(() => route.kind === "invite" ? route.code : "");
  const [visibility, setVisibility] = useState<TableVisibility>("invite");
  const [seat, setSeat] = useState("B");
  const [playerCount, setPlayerCount] = useState<2 | 4>(4);
  const [error, setError] = useState("");
  const [inviteProblem, setInviteProblem] = useState("");
  const [opening, setOpening] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [signOutProblem, setSignOutProblem] = useState("");
  const pending = useRef(false);
  const invited = route.kind === "invite";
  const browsing = route.kind === "public" || route.kind === "watch";
  const tables = invited || route.kind === "lobby";

  useEffect(() => {
    const update = () => {
      const next = parseLobbyRoute(window.location.hash);
      setInvite(next.kind === "invite" ? next.code : "");
      setInviteProblem("");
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
    try {
      const result = await request();
      onRoom(result.room, result.invite_code);
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : "Couldn’t open the table. Try again.";
      if (fromInvite) setInviteProblem(message);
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

  return (
    <main className="page-shell narrow lobby-shell">
      <header className="lobby-header">
        <div>
          <a className="lobby-brand" href="#">Null Priority</a>
          <h1>{invited ? "You’re invited" : "Find your table"}</h1>
        </div>
        <div className="lobby-identity">
          <div className="lobby-account-name">
            <span className="lobby-account-status">Signed in as</span>
            <strong>{guest.display_name}</strong>
            <span className="lobby-account-status">{guest.discord_linked ? "Discord linked" : "Guest"}</span>
          </div>
          <DiscordSignIn linkCurrent showButton={!guest.discord_linked} disabled={opening || signingOut} />
          {guest.discord_linked && <button className="secondary-button" type="button" disabled={signingOut || opening}
            onClick={() => void signOut()}>{signingOut ? "Signing out…" : "Sign out"}</button>}
          {signOutProblem && <p className="error-banner" role="alert">{signOutProblem}</p>}
        </div>
      </header>
      <nav aria-label="Lobby" className="lobby-tabs">
        <a href="#" aria-current={tables ? "page" : undefined}>Tables</a>
        <a href="#/public" aria-current={browsing ? "page" : undefined}>Public games</a>
        <a href="#/profile" aria-current={route.kind === "profile" ? "page" : undefined}>Your profile</a>
        <a href="#/profiles" aria-current={route.kind === "profiles" || route.kind === "player" ? "page" : undefined}>Find players</a>
      </nav>
      {route.kind === "profile" && <PlayerProfileView onGame={onGame} />}
      {route.kind === "profiles" && <ProfileDirectory />}
      {route.kind === "player" && <PublicPlayerProfile key={route.id} id={route.id} />}
      {route.kind === "public" && <PublicRooms onRoom={onRoom} />}
      {browsing && <PublicTables
        key={route.kind === "watch" ? route.gameId : ""}
        gameId={route.kind === "watch" ? route.gameId : undefined} onGame={onGame} />}
      {tables && <div className={"lobby-entry" + (invited ? " lobby-entry-invited" : "")}>
        <section className="panel lobby-entry-panel" aria-labelledby="join-table-title">
          <h2 id="join-table-title">Join a table</h2>
          <p>{invited ? "Choose a seat to play, or watch the table without taking a seat." : "Have an invite? Use the link or code to play or watch."}</p>
          <form onSubmit={(event) => { event.preventDefault(); openInvite(false); }} className="stack-form">
            <label>
              Invite link or code
              <input data-testid="invite-code" value={invite} onChange={(event) => {
                setInvite(event.target.value);
                setInviteProblem("");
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
                <option value="public">Public spectators</option>
              </select>
            </label>
            <p id="table-visibility-details" className="lobby-field-help">{visibility === "public"
              ? "Guests can find and watch the game after it starts. Players still need an invite."
              : "Players and spectators need the invite link or code."}</p>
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
        <PlayLibrary tableSize={playerCount} onRoom={onRoom} onGame={onGame} />
      </>}
      <details className="lobby-build"><summary>Build details</summary><BuildIdentity system={system} /></details>
    </main>
  );
}

export function Welcome({ onReady }: { onReady: (guest: Guest) => void }) {
  const route = parseLobbyRoute(window.location.hash);
  const invite = route.kind === "invite";
  const watch = route.kind === "watch" || route.kind === "public";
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
    <main className={"welcome-shell" + (invite || watch ? " routed-welcome" : "")}>
      <section className="hero-card">
        <div className="hero-copy">
          <div className="brand-mark" aria-hidden="true">Q</div>
          <h1>{invite ? "You’re invited" : watch ? "Watch Commander games" : "Null Priority"}</h1>
          <p>{invite ? "Join a Commander table on Null Priority." : watch ? "Watch public games on Null Priority."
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
              {joining ? "Joining…" : invite ? "Continue with invite" : watch ? "Continue to public games" : "Continue as guest"}
            </button>
            {error && <div className="error-banner" role="alert">{error}</div>}
          </form>
          <DiscordSignIn disabled={joining} onOpeningChange={setOpeningDiscord} />
        </div>
      </section>
    </main>
  );
}
