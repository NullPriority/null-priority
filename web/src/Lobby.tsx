import { DiscordCommunity, LobbyNavigation } from "./LobbyNavigation";
import type { LauncherDrafts } from "./useLocalTable";
import type { MatchRules } from "./api/types/rooms";
import { LobbyProfile } from "./profile/ProfileHost";
import { ServiceNotices } from "./ServiceNotices";
import { lazy, Suspense, type FormEvent, useLayoutEffect, useRef, useState } from "react";
import { FullscreenToggle } from "./FullscreenToggle";
import { BugReport } from "./BugReport";
import { ApiError, api, beginGuestSession, errorMessage, roomJoinRequestPending, type Guest, type Room, type SystemStatus, type TableVisibility } from "./api";
import { AiMatchHistory } from "./AiMatchHistory";
import type { useAccountTableSettings } from "./useAccountTableSettings";
import { PlayerProfileView, PublicTables } from "./CommunityLobby";
import { SignInMethods, useSignInMethods } from "./DiscordSignIn";
import { AccountSettings } from "./account/AccountSettings";
import { accountLabel } from "./account/auth";
import { ProfileDirectory, PublicPlayerProfile } from "./ProfileCommunity";
import { InvitationInbox } from "./RoomSocial";
import { PublicRooms } from "./RoomSocialViews";
import { BuildIdentity } from "./GameMenu";
import { ARTWORK_GALLERY_PATH, isDeckRoute, parseLobbyRoute, readInviteCode, type LobbyNavigationGuard, type LobbyRoute } from "./lobbyRoutes";
import { usePersonalModel } from "./PersonalModels";
import { ResumeGame, type SavedDeckSelection } from "./PlayLibrary";
import { ReplayChapterPage } from "./ReplayClipPanel";
import { ReplayPlaylists, SharedReplayPlaylist } from "./ReplayPlaylists";
import { PostgameRecapPage } from "./PostgameRecap";
import { SoloPractice } from "./SoloPractice";
import { CampaignHome } from "./campaign/CampaignHome";
import { AdministrationPage, hasAdministrationAccess, useAdministrationAccess } from "./UserAdministration";
import "./lobby.css";
import "./meridian-lobby.css";
import "./table-directory.css";
import nullMark from "../../docs/design/tabletop-ui-v2/null-mark.svg";

const loadDeckLibrary = () => import("./DeckLibraryWorkspace").then(({ DeckLibraryWorkspace }) => ({ default: DeckLibraryWorkspace }));
const DeckLibraryWorkspace = lazy(loadDeckLibrary);
const ArtworkPublicGallery = lazy(() => import("./ArtworkPublicGallery"));
const TutorialHub = lazy(() => import("./tutorials/TutorialHub"));
const TutorialCourse = lazy(() => import("./tutorials/TutorialCourse"));
const Campaign = lazy(() => import("./campaign/Campaign"));
const LocalAiDemo = lazy(() => import("./LocalAiDemo"));
const Duel = lazy(() => import("./Duel"));
const warmDeckLibrary = () => { void loadDeckLibrary().catch(() => {}); };

const meridianPageNames: Partial<Record<LobbyRoute["kind"], string>> = {
  "ai-games": "Match history",
  "practice": "Practice",
  "tutorials": "Tutorials",
  "profile": "Your profile",
  "profiles": "Find players",
  "player": "Player profile",
  "replay-playlists": "Replay library",
  "shared-replay-playlist": "Shared playlist",
  "replay-chapter": "Replay chapter",
  "recap": "Match recap",
  "watch": "Watch a table",
};

export function Lobby({ guest, dismissReturn, system, onRoom, onGame, onSignOut, accountTable, meridian = false }: {
  accountTable: ReturnType<typeof useAccountTableSettings>;
  meridian?: boolean;
  guest: Guest; system: SystemStatus | null;
  dismissReturn?: () => void;
  onRoom: (room: Room, invite?: string, selection?: SavedDeckSelection, rules?: MatchRules) => void;
  onGame: (gameId: string, roomId?: string) => void;
  onSignOut: () => void;
}) {
  const [route, setRoute] = useState(() => parseLobbyRoute(window.location.hash));
  const { artwork } = usePersonalModel();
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
  const [returnSlot, setReturnSlot] = useState<HTMLDivElement | null>(null);
  const [signOutProblem, setSignOutProblem] = useState("");
  const pending = useRef(false);
  const invited = route.kind === "invite";
  const showCampaign = system?.browser?.show_campaign === true;
  const browsing = route.kind === "public" || route.kind === "watch";
  const showingAi = route.kind === "ai-games";
  const showingPlaylists = route.kind === "replay-playlists" || route.kind === "shared-replay-playlist";
  const methods = useSignInMethods();
  const botDrafts = useRef<LauncherDrafts>({});
  const browsingDecks = isDeckRoute(route);
  const deckGuard = useRef<LobbyNavigationGuard | null>(null);
  const navigate = useRef((_fragment: string, _replace = false) => {});
  const tables = invited || route.kind === "lobby" || (meridian && route.kind === "public");
  const tableDirectory = meridian && tables && !invited;
  const games = tables || browsing || showingAi || showingPlaylists || route.kind === "recap" || route.kind === "replay-chapter";

  useLayoutEffect(() => {
    const positionKey = "quoruneLobbyPosition";
    let fragment = window.location.hash;
    let position = Number(window.history.state?.[positionKey] ?? 0);
    let returning: (() => void) | undefined;
    let accepting = false;
    function update(nextFragment: string) {
      fragment = nextFragment;
      const next = parseLobbyRoute(nextFragment);
      setInvite(next.kind === "invite" ? next.code : "");
      setInviteProblem("");
      setInviteNotice("");
      setError("");
      setRoute(next);
    }
    function write(next: string, replace: boolean) {
      if (!replace) position += 1;
      const state = { ...window.history.state, [positionKey]: position };
      const url = new URL(window.location.href);
      if (fragment === ARTWORK_GALLERY_PATH) {
        url.searchParams.delete("q");
        url.searchParams.delete("collection");
      }
      url.hash = next;
      if (replace) window.history.replaceState(state, "", url);
      else window.history.pushState(state, "", url);
      update(next);
    }
    // The editor and Share & export keep one mounted draft. Artwork and other
    // decks still navigate away from it and must honor the leave guard.
    function sameDraft(next: string) {
      const current = parseLobbyRoute(fragment);
      const destination = parseLobbyRoute(next);
      return current.kind === "deck" && destination.kind === "deck" && current.deckId === destination.deckId;
    }
    function open(next: string, replace = false) {
      if (next === fragment) return;
      if (replace || !deckGuard.current || sameDraft(next)) write(next, replace);
      else deckGuard.current((saved) => {
        const base = fragment.replace(/\/share$/, "");
        const artworkSuffix = next.startsWith(base + "/artwork") ? next.slice(base.length) : "";
        if (saved) write(saved, true);
        write(saved && artworkSuffix ? saved + artworkSuffix : next, false);
      });
    }
    navigate.current = open;
    update(fragment);
    window.history.replaceState({ ...window.history.state, [positionKey]: position }, "");
    function nativeNavigation() {
      const next = window.location.hash;
      if (returning && next === fragment) {
        const restored = returning;
        returning = undefined;
        restored();
        return;
      }
      if (next === fragment || returning) return;
      const nextPosition: unknown = window.history.state?.[positionKey];
      if (typeof nextPosition === "number") {
        const delta = nextPosition - position;
        if (accepting || !deckGuard.current || !delta || sameDraft(next)) {
          accepting = false;
          position = nextPosition;
          update(next);
          return;
        }
        returning = () => {
          const guard = deckGuard.current;
          const resume = (saved?: string) => {
            if (saved) write(saved, true);
            accepting = true;
            window.history.go(delta);
          };
          if (guard) guard(resume);
          else resume();
        };
        window.history.go(-delta);
      } else if (deckGuard.current && !sameDraft(next)) {
        // Direct fragment edits create an unmarked entry. Restore the editor
        // in that entry until the user settles its pending changes.
        write(fragment, true);
        deckGuard.current((saved) => {
          if (saved) write(saved, true);
          write(next, true);
        });
      } else {
        position += 1;
        write(next, true);
      }
    }
    function clicked(event: MouseEvent) {
      if (event.defaultPrevented || event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey
        || !(event.target instanceof Element)) return;
      const link = event.target.closest<HTMLAnchorElement>('a[href^="#"]');
      if (!link || link.target || link.hasAttribute("download") || !link.closest(".lobby-shell")) return;
      const destination = link.getAttribute("href");
      if (!destination || (destination !== "#" && !destination.startsWith("#/"))) return;
      event.preventDefault();
      open(destination === "#" ? "" : destination);
    }
    window.addEventListener("popstate", nativeNavigation);
    window.addEventListener("hashchange", nativeNavigation);
    window.addEventListener("click", clicked);
    return () => {
      window.removeEventListener("popstate", nativeNavigation);
      window.removeEventListener("hashchange", nativeNavigation);
      window.removeEventListener("click", clicked);
    };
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
      const message = errorMessage(caught, "Couldn’t open the table. Try again.");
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
      if (!(await api.signOut()).signed_out) throw new Error("Session still active");
      onSignOut();
    } catch {
      setSignOutProblem("Couldn’t sign out. Check the connection and try again.");
      setSigningOut(false);
    } finally {
      pending.current = false;
    }
  }

  if (route.kind === "campaign") {
    return <Suspense fallback={<main className="loading-screen" role="status">Opening Commander Campaign…</main>}>
      <Campaign key={guest.guest_id} guest={guest} onGame={onGame} onExit={() => navigate.current("", true)}
        navigationGuard={deckGuard} />
    </Suspense>;
  }

  if (meridian && route.kind === "tutorials" && route.course) {
    return <Suspense fallback={<main className="loading-screen" role="status">Opening tutorial…</main>}>
      <TutorialCourse key={guest.guest_id + route.course} guestId={guest.guest_id} course={route.course} onGame={onGame}
        permission={access?.permissions.includes("match.codex") ?? (access === null ? false : undefined)}
        onRoom={onRoom} navigate={(fragment) => navigate.current(fragment, true)} />
    </Suspense>;
  }

  if (route.kind === "administration") {
    const page = <AdministrationPage guest={guest} access={access} section={route.section} profile={route.profile} refreshAccess={refreshAccess} />;
    return meridian ? <div data-meridian-lobby>{page}</div> : page;
  }

  const choosingSeat = !tableDirectory || Boolean(readInviteCode(invite, window.location.origin));
  const joinPanel = <section className="panel lobby-entry-panel meridian-invite-panel" aria-labelledby="join-table-title">
      <h2 id="join-table-title">{meridian && !invited ? "Join by invite" : "Join a table"}</h2>
      {!tableDirectory && <p>{invited ? "Choose a seat to join the table." : "Have an invite? Use the link or code to play or watch."}</p>}
      {!invited && !meridian && <a href="#/public">Browse open tables</a>}
      <form onSubmit={(event) => { event.preventDefault(); openInvite(false); }} className="stack-form">
        <label>
          <span className={tableDirectory ? "table-visually-hidden" : undefined}>Invite link or code</span>
          <input placeholder={tableDirectory ? "Paste an invite link or code" : undefined} data-testid="invite-code" value={invite} onChange={(event) => {
            setInvite(event.target.value);
            setInviteProblem("");
            setInviteNotice("");
          }} autoComplete="off" autoCapitalize="none" spellCheck={false} required
            aria-describedby={inviteProblem ? "invite-problem" : undefined} />
        </label>
        {choosingSeat && <label>
          Seat
          <select data-testid="seat-select" value={seat} onChange={(event) => setSeat(event.target.value)}>
            {"ABCD".split("").map((value) => <option key={value} value={value}>Seat {value}</option>)}
          </select>
        </label>}
        {inviteProblem && <p id="invite-problem" className="error-banner" role="alert">{inviteProblem}</p>}
        {inviteNotice && <p role="status">{inviteNotice}</p>}
        {(choosingSeat || Boolean(invite.trim())) && <div className="lobby-entry-actions">
          <button data-testid="join-room" type="submit" disabled={opening}>{meridian && !choosingSeat ? "Check invite" : "Take seat"}</button>
          {choosingSeat && <button data-testid="watch-room" className="secondary-button" type="button" disabled={opening || !invite.trim()}
            onClick={() => openInvite(true)}>Watch only</button>}
        </div>}
      </form>
    </section>;
  const hostSettings = <div className="stack-form">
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
          ? "Anyone can join open seats and watch the game."
          : "Players join with an invite link or code."}</p>
        <div className="lobby-entry-actions">
          <button data-testid="create-room" type="button" disabled={opening}
            onClick={() => void openRoom(() => api.createRoom(playerCount, visibility))}>{tableDirectory ? visibility === "public" ? "Create public table" : "Create invite-only table" : "Create room"}</button>
          <a href="#/local-ai">Play Local AI</a>
        </div>
        {error && <div className="error-banner" role="alert">{error}</div>}
      </div>;
  const hostPanel = !invited && <section className="panel lobby-entry-panel meridian-host-panel" aria-labelledby="host-table-title">
      {tableDirectory ? <details open={window.matchMedia("(min-width: 800px)").matches}>
        <summary id="host-table-title">Host a table</summary>
        {hostSettings}
      </details> : <h2 id="host-table-title">Host a table</h2>}
      {!tableDirectory && <p>Choose a table size and who can watch.</p>}
      {!tableDirectory && hostSettings}
    </section>;
  const tableEntry = tables && (tableDirectory ? <div className="meridian-table-directory">
    <div className="meridian-table-actions">
      {hostPanel}
      {joinPanel}
    </div>
    <section className="panel meridian-tables-panel" aria-labelledby="meridian-tables-title">
      <h2 className="table-visually-hidden" id="meridian-tables-title">Tables</h2>
      <PublicRooms onRoom={onRoom} embedded />
      <PublicTables onGame={onGame} embedded />
    </section>
  </div> : <div className={"lobby-entry" + (invited ? " lobby-entry-invited" : "")}>
    {joinPanel}
    {hostPanel}
  </div>);

  const solo = route.kind === "local-ai" ? route : undefined;
  const Launcher = solo?.duel ? Duel : LocalAiDemo;
  const title = solo ? (solo.duel ? "Play a bot" : "Commander with Local AI")
            : route.kind === "inbox" ? "Inbox" : route.kind === "friend-request" ? "Friend request"
            : route.kind === "gallery" ? "Artwork template gallery" : invited ? "You’re invited" : browsingDecks ? "Decks"
            : meridian ? meridianPageNames[route.kind] ?? "Find your table" : "Find your table";
  const community = <DiscordCommunity guest={guest} signingOut={signingOut} />;
  const tools = <>
          <FullscreenToggle />
          <BugReport />
          <AccountSettings account={accountTable} methods={methods}
            returnSlot={returnSlot} dismissReturn={dismissReturn}
            guest={guest} meridian={meridian} disabled={opening} signingOut={signingOut}
            onSignOut={() => {
              if (deckGuard.current) deckGuard.current(() => void signOut());
              else void signOut();
            }} />
  </>;
  return (
    <main className="page-shell lobby-shell" data-meridian-lobby={meridian || undefined} data-bot-setup={solo && true}>
      {meridian ? <LobbyNavigation community={community} guest={guest} route={route} title={title} showCampaign={showCampaign}
        admin={hasAdministrationAccess(access)} onWarmDecks={warmDeckLibrary}>{tools}</LobbyNavigation> : <>
      <header className="lobby-header">
        <div>
          <a className="lobby-brand" href="#">Null Priority</a>
          <h1>{title}</h1>
        </div>
        <div className="lobby-identity">
          <div className="lobby-account-name">
            <span className="lobby-account-status">Signed in as</span>
            <strong>{guest.display_name}</strong>
            <span className="lobby-account-status">{accountLabel(guest)}</span>
          </div>
          {community}
          {tools}
          {signOutProblem && <p className="error-banner" role="alert">{signOutProblem}</p>}
        </div>
      </header>
      <nav aria-label="Lobby" className="lobby-tabs">
        <a href="#/public" aria-current={games ? "page" : undefined}>
          Games
        </a>
        <a href="#/decks" aria-current={browsingDecks ? "page" : undefined}
          onPointerEnter={warmDeckLibrary} onFocus={warmDeckLibrary}>Decks</a>
        {artwork && <a href={ARTWORK_GALLERY_PATH} aria-current={route.kind === "gallery" ? "page" : undefined}>Artwork gallery</a>}
        <a href="#/duel" aria-current={solo ? "page" : undefined}>Duel a bot</a>
        {showCampaign && <a href="#/campaign">Campaign</a>}
        <a href="#/practice" aria-current={route.kind === "practice" ? "page" : undefined}>Practice</a>
        <a href="#/inbox" aria-current={route.kind === "inbox" ? "page" : undefined}>Inbox</a>
        <a href="#/profile" aria-current={route.kind === "profile" ? "page" : undefined}>Your profile</a>
        <a href="#/profiles" aria-current={route.kind === "profiles" || route.kind === "player" ? "page" : undefined}>Find players</a>
        {hasAdministrationAccess(access) && <a href="#/admin">Administration</a>}
      </nav>
      </>}
      {dismissReturn && route.kind === "lobby" && <div ref={setReturnSlot} className="guest-return-slot" />}
      {route.kind === "lobby" ? <div className="lobby-profile-adventure">
        <LobbyProfile />
        <CampaignHome showCampaign={showCampaign} />
      </div> : tables && !invited && <LobbyProfile />}
      {meridian && signOutProblem && <p className="error-banner" role="alert">{signOutProblem}</p>}
      {solo && <Suspense fallback={<p role="status">Opening Local AI…</p>}>
        <Launcher key={solo.difficulty} guest={guest} meridian={meridian} initialDifficulty={solo.difficulty}
          drafts={botDrafts} navigationGuard={deckGuard} onBusy={setOpening}
          nativeMatches={system?.browser?.native_matches === true}
          nativePriority={system?.browser?.native_priority_controls === true}
          onRoom={(next, code, _player, rules) => onRoom(next, code, undefined, rules)} onExit={() => navigate.current("")} />
      </Suspense>}
      {route.kind === "gallery" && <Suspense fallback={<p role="status">Loading artwork gallery…</p>}>
        <ArtworkPublicGallery embedded />
      </Suspense>}
      {browsingDecks && <Suspense fallback={<p role="status">Opening decks…</p>}>
        <DeckLibraryWorkspace meridian={meridian} key={guest.guest_id} guest={guest} route={route} tableSize={playerCount}
          onRoom={onRoom} navigate={(fragment, replace) => navigate.current(fragment, replace)} navigationGuard={deckGuard} />
      </Suspense>}
      {meridian && route.kind === "tutorials" && <Suspense fallback={<p role="status">Loading tutorials…</p>}>
        <TutorialHub guestId={guest.guest_id} canPlayMatch={access?.permissions.includes("match.codex")} />
      </Suspense>}
      {route.kind === "practice" && <SoloPractice guest={guest.guest_id} onGame={onGame} />}
      {route.kind === "profile" && <PlayerProfileView onGame={onGame} meridian={meridian} accountTable={accountTable} />}
      {route.kind === "inbox" && <InvitationInbox unified />}
      {route.kind === "profiles" && <ProfileDirectory />}
      {route.kind === "player" && <PublicPlayerProfile key={route.id} id={route.id} />}
      {!meridian && games && !invited && <nav className="lobby-tabs" aria-label="Game lists">
        <a href="#" aria-current={tables ? "page" : undefined}>Play</a>
        <a href="#/public" aria-current={browsing ? "page" : undefined}>Public tables</a>
      </nav>}
      {!meridian && route.kind === "public" && <PublicRooms onRoom={onRoom} />}
      {showingAi && <AiMatchHistory compact={meridian} onGame={onGame} />}
      {route.kind === "recap" && <PostgameRecapPage key={route.gameId} gameId={route.gameId} />}
      {route.kind === "replay-chapter" && <ReplayChapterPage key={route.gameId + "/" + route.chapterId}
        gameId={route.gameId} chapterId={route.chapterId} />}
      {route.kind === "replay-playlists" && <ReplayPlaylists compact={meridian} key={route.chapterLink ?? ""} chapterLink={route.chapterLink} />}
      {route.kind === "shared-replay-playlist" && <SharedReplayPlaylist key={route.token} token={route.token} />}
      {browsing && !tableDirectory && <PublicTables
        key={route.kind === "watch" ? route.gameId : ""}
        gameId={route.kind === "watch" ? route.gameId : undefined} onGame={onGame} />}
      {tableDirectory ? <ResumeGame onRoom={onRoom} onGame={onGame}
        tableEntry={tableEntry} /> : tableEntry}
      {opening && !solo && <p role="status">Opening table…</p>}
      {!meridian && route.kind === "lobby" && <>
        <InvitationInbox />
        <ResumeGame onRoom={onRoom} onGame={onGame} />
      </>}
      <details className="lobby-build"><summary>Build details</summary><BuildIdentity system={system} /></details>
      <ServiceNotices />
    </main>
  );
}

export function Welcome({ onReady, meridian = false, showCampaign = false }: {
  onReady: (guest: Guest) => void; meridian?: boolean; showCampaign?: boolean;
}) {
  const route = parseLobbyRoute(window.location.hash);
  const invite = route.kind === "invite";
  const watch = route.kind === "watch" || route.kind === "public" || route.kind === "ai-games";
  const decks = isDeckRoute(route);
  const recap = route.kind === "recap";
  const playlist = route.kind === "shared-replay-playlist";
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [joining, setJoining] = useState(false);
  const methods = useSignInMethods();
  const pending = useRef(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    const displayName = name.trim();
    if (pending.current || methods.busy || !displayName) return;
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
    <main className={"welcome-shell" + (invite || watch || decks || recap || playlist ? " routed-welcome" : "")}
      data-meridian-lobby={meridian || undefined}>
      <section className="hero-card">
        <div className="hero-copy">
          {meridian ? <img className="meridian-lobby-mark" src={nullMark} alt="" />
            : <div className="brand-mark" aria-hidden="true">Q</div>}
          <h1>{invite ? "You’re invited" : watch ? "Watch Commander games" : decks ? "Decks" : recap ? "Postgame recap"
            : playlist ? "Replay playlist" : "Null Priority"}</h1>
          <p>{invite ? "Join a Commander table on Null Priority." : watch ? "Watch a game on Null Priority."
            : decks ? "Browse Commander decks and save a copy to your library."
            : recap ? "Sign in to read the shared match recap."
            : playlist ? "Sign in to open the shared replay playlist."
            : <>Play Magic: The Gathering Commander online in a duel or with three friends.{" "}
              <a className="np-gallery-link" href="/guide.html">Player guide</a></>}</p>
          {route.kind === "lobby" && <CampaignHome welcome showCampaign={showCampaign} />}
        </div>
        <div className="stack-form entry-form">
          <SignInMethods methods={methods} disabled={joining} />
          <form onSubmit={submit} className="stack-form" aria-labelledby="guest-entry-title">
            <div>
              <h2 id="guest-entry-title">Play as a guest</h2>
              <p id="guest-entry-help">This browser remembers you between visits. If you lose access
                before linking a sign-in method, we can’t recover your guest account.</p>
            </div>
            <label>
              Display name
              <input
                data-testid="display-name"
                aria-describedby="guest-entry-help"
                value={name}
                onChange={(event) => setName(event.target.value)}
                maxLength={40}
                autoComplete="nickname"
                required
              />
            </label>
            <button data-testid="create-guest" type="submit" disabled={joining || methods.busy || !name.trim()}>
              {joining ? "Joining…" : invite ? "Continue with invite" : watch ? "Continue to Games"
                : decks ? "Continue to Decks" : "Continue as guest"}
            </button>
            {error && <div className="error-banner" role="alert">{error}</div>}
          </form>
          <ServiceNotices entry />
        </div>
      </section>
    </main>
  );
}
