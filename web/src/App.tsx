import { lazy, Suspense, type ReactNode, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { api, ApiError, errorMessage, type Guest, type Room, type SystemStatus } from "./api";
import { inviteStorageKey, RoomView } from "./RoomView";
import { PersonalModelScope } from "./PersonalModels";
import { SetupScreen } from "./SetupScreen";
import { Lobby, Welcome } from "./Lobby";
import { ProfileHost } from "./profile/ProfileHost";
import type { SavedDeckSelection } from "./PlayLibrary";
import type { MatchRules } from "./api/types/rooms";
import type { LauncherDrafts } from "./useLocalTable";
import { useAccountTableSettings } from "./useAccountTableSettings";
import { RoomSocialScope } from "./RoomSocial";
import { ARTWORK_GALLERY_PATH, PUBLIC_GALLERY_PATH, clearLobbyRoute, parseLobbyRoute } from "./lobbyRoutes";
import { applyDiscordReturn } from "./tabletop/discordReturn";
import { linkedMethods, callbackMessage } from "./account/auth";
import { finishOpening, guestReturnEnabled, interruptProfile, restoreOnBoot, setProfile, useAccountView } from "./account/session";

import { GameSessionHost } from "./GameSessionHost";
import { dressRoom, KeeperOwner } from "./tabletop/deckAppearance";
import type { TableRenderer } from "./table/session/tablePort";
import { rendererForPath, rendererPath, type TableRendererMode } from "./tabletop/tabletopRoute";

type Screen = "loading" | "setup" | "welcome" | "lobby" | "room" | "game";
type AccountTableSettings = ReturnType<typeof useAccountTableSettings>;
function AccountTableScope({ guestId, roomScope, roomEntryGeneration, children }: {
  guestId: string;
  roomScope: string;
  roomEntryGeneration: number;
  children: (settings: AccountTableSettings) => ReactNode;
}) {
  return children(useAccountTableSettings(guestId, roomScope, roomEntryGeneration));
}

const ArtworkPublicGallery = lazy(() => import("./ArtworkPublicGallery"));
const LocalAiDemo = lazy(() => import("./LocalAiDemo"));
const Duel = lazy(() => import("./Duel"));
const Campaign = lazy(() => import("./campaign/Campaign"));
// A history-fallback development server may serve the app without the production redirect.
if (/^\/campaign\/?$/.test(window.location.pathname) && !window.location.hash) {
  window.history.replaceState(window.history.state, "", "/#/campaign");
} else if (/^\/duel\/?$/.test(window.location.pathname) && !window.location.hash) {
  window.history.replaceState(window.history.state, "", "/tabletop#/duel");
}
const publicGallery = window.location.pathname.replace(/\/+$/, "") === PUBLIC_GALLERY_PATH.slice(0, -1);

function listenToHash(change: () => void) {
  window.addEventListener("hashchange", change);
  return () => window.removeEventListener("hashchange", change);
}

export default function App({ rendererMode = "meridian" }: { rendererMode?: TableRendererMode }) {
  const tabletopEnabled = rendererMode !== "classic";
  const [renderer, setRenderer] = useState(() => rendererForPath(window.location.pathname, rendererMode));
  const [tabletopChosen, setTabletopChosen] = useState(() => renderer === "tabletop");
  const allowSwitch = rendererMode === "dual" && (renderer === "tabletop" || tabletopChosen
    || new URLSearchParams(window.location.search).get("tabletop") === "1"
    || (import.meta.env.DEV && new URLSearchParams(window.location.search).get("compare") === "1"));
  function setTableRenderer(next: TableRenderer) {
    if (rendererMode !== "dual") return;
    window.history.replaceState(window.history.state, "",
      rendererPath(next) + window.location.search + window.location.hash);
    if (next === "tabletop") setTabletopChosen(true);
    setRenderer(next);
  }
  const [screen, setScreen] = useState<Screen>("loading");
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [bootNonce, setBootNonce] = useState(0);
  const [guest, setGuest] = useState<Guest | null>(null);
  const [room, setRoom] = useState<Room | null>(null);
  const [roomEntryGeneration, setRoomEntryGeneration] = useState(0);
  const [invite, setInvite] = useState("");
  const [gameId, setGameId] = useState("");
  const roomSwitch = useRef<((room: Room) => void) | null>(null);
  const [preferredDeck, setPreferredDeck] = useState<SavedDeckSelection>();
  const [roomRules, setRoomRules] = useState<MatchRules>("reference");
  const guestLauncherDrafts = useRef<LauncherDrafts>({});
  const [returnOwner, setReturnOwner] = useState<string>();
  const [bootProblem, setBootProblem] = useState("");
  useAccountView(guest?.guest_id);
  // The signed-in lobby owns its own navigation guard. Guest entry needs
  // the same fragment transitions when a visitor follows the campaign link.
  const welcomeHash = useSyncExternalStore(listenToHash, () => screen === "welcome" ? window.location.hash : "");
  useEffect(() => {
    if (guest && screen === "welcome" && !["campaign", "local-ai"].includes(parseLobbyRoute(welcomeHash).kind)) {
      setScreen("lobby");
    }
  }, [guest, screen, welcomeHash]);

  useEffect(() => {
    let stopped = false;
    async function boot() {
      try {
        const restore = await restoreOnBoot();
        if (stopped) return;
        const nextSystem = await api.system();
        if (stopped) return;
        setSystem(nextSystem);
        if (!nextSystem.card_data.ready) {
          setScreen("setup");
          return;
        }
        try {
          const result = await api.me(restore);
          if (stopped) return;
          // Restore the validated OAuth return before clearing the previous profile's tab data.
          // Only public locators without account-specific state can survive a profile change.
          if (!publicGallery) applyDiscordReturn(linkedMethods(result.guest).length > 0, tabletopEnabled);
          const switched = setProfile(result.guest.guest_id);
          if (switched && !["invitation", "friend-request", "local-ai", "campaign"].includes(parseLobbyRoute(window.location.hash).kind)) {
            clearLobbyRoute();
          }
          setReturnOwner(guestReturnEnabled && restore && result.restored_guest === true &&
            !switched && !callbackMessage() && !linkedMethods(result.guest).length ? result.guest.guest_id : undefined);
          if (publicGallery && window.location.pathname.startsWith("/artwork/")) {
            window.history.replaceState(window.history.state, "", (tabletopEnabled ? "/tabletop" : "/") + window.location.search + ARTWORK_GALLERY_PATH);
          }
          setRenderer(rendererForPath(window.location.pathname, rendererMode));
          setGuest(result.guest);
          // Room restoration is tab-scoped for the same reason authentication
          // is: localStorage is shared by incognito windows.
          localStorage.removeItem("commander-room");
          if (callbackMessage() || parseLobbyRoute(window.location.hash).kind !== "lobby") {
            setScreen("lobby");
            return;
          }
          const roomId = sessionStorage.getItem("commander-room");
          if (!roomId) {
            setScreen("lobby");
            return;
          }
          try {
            const saved = (await api.room(roomId)).room;
            if (stopped) return;
            setRoom(saved);
            setInvite(sessionStorage.getItem(inviteStorageKey(saved.room_id)) ?? "");
            if (saved.game_id) {
              dressRoom(result.guest.guest_id, saved);
              setGameId(saved.game_id);
              setScreen("game");
            } else {
              setScreen("room");
            }
          } catch (caught) {
            if (!(caught instanceof ApiError) || ![403, 404].includes(caught.status)) throw caught;
            if (stopped) return;
            sessionStorage.removeItem("commander-room");
            sessionStorage.removeItem(inviteStorageKey(roomId));
            setScreen("lobby");
          }
        } catch (caught) {
          if (!(caught instanceof ApiError) || ![401, 403].includes(caught.status)) throw caught;
          if (stopped) return;
          if (!publicGallery) applyDiscordReturn(false, tabletopEnabled);
          finishOpening();
          setReturnOwner(undefined);
          interruptProfile();
          setGuest(null);
          setRenderer(rendererForPath(window.location.pathname, rendererMode));
          setScreen("welcome");
        }
      } catch (caught) {
        if (stopped) return;
        setBootProblem(errorMessage(caught, "The server did not respond."));
        setScreen("loading");
      }
    }
    void boot();
    return () => { stopped = true; };
  }, [bootNonce, rendererMode, tabletopEnabled]);

  function enterRoom(next: Room, code = "", selection?: SavedDeckSelection, owner = guest, rules: MatchRules = "reference") {
    if (owner && next.game_id) dressRoom(owner.guest_id, next);
    clearLobbyRoute();
    setRoomEntryGeneration((value) => value + 1);
    setRoom(next);
    setInvite(code);
    setPreferredDeck(selection);
    setRoomRules(rules);
    setGameId(next.game_id ?? "");
    sessionStorage.setItem("commander-room", next.room_id);
    if (code) sessionStorage.setItem(inviteStorageKey(next.room_id), code);
    setScreen(next.game_id ? "game" : "room");
  }

  function enterGame(id: string, roomId?: string) {
    // Refreshing a campaign table returns to the private save and its locked encounter.
    if (parseLobbyRoute(window.location.hash).kind === "campaign") sessionStorage.removeItem("commander-room");
    else clearLobbyRoute();
    if (!room) setRoomEntryGeneration((value) => value + 1);
    if (roomId) sessionStorage.setItem("commander-room", roomId);
    setGameId(id);
    setScreen("game");
  }

  function leaveRoomScreen() {
    if (room) sessionStorage.removeItem(inviteStorageKey(room.room_id));
    sessionStorage.removeItem("commander-room");
    setRoom(null);
    setInvite("");
    setPreferredDeck(undefined);
    setGameId("");
    setScreen("lobby");
  }

  function finishSignOut() {
    leaveRoomScreen();
    if (!["invitation", "friend-request"].includes(parseLobbyRoute(window.location.hash).kind)) clearLobbyRoute();
    setReturnOwner(undefined);
    setProfile();
    setGuest(null);
    setScreen("welcome");
    // Retain this tab's signed-out selector. A new document drops all in-memory caches.
    window.location.reload();
  }

  const meridian = renderer === "tabletop";
  if ((publicGallery && window.location.pathname.startsWith("/artwork/") || window.location.hash === ARTWORK_GALLERY_PATH)
      && (screen === "welcome" || screen === "setup" || bootProblem)) {
    return <Suspense fallback={<main>Loading artwork gallery…</main>}><ArtworkPublicGallery /></Suspense>;
  }
  if (screen === "loading") return <main className="loading-screen" data-meridian-lobby={meridian || undefined}>
    {bootProblem ? <section className="setup-card">
      <h1>Couldn’t open Null Priority</h1>
      <p>Check that the server is running, then try again.</p>
      <button type="button" onClick={() => { setBootProblem(""); setBootNonce((value) => value + 1); }}>Retry connection</button>
      <details><summary>Connection details</summary><p>{bootProblem}</p></details>
    </section> : <div role="status"><div className="spinner" /><p>Opening Null Priority…</p></div>}
  </main>;
  if (screen === "setup" && system) return <SetupScreen meridian={meridian} initial={system} onReady={() => { setScreen("loading"); setBootNonce((value) => value + 1); }} />;
  function exitGuestMode() {
    clearLobbyRoute();
    if (guest) setScreen("lobby");
    // replaceState does not deliver hashchange. Refresh only the route
    // observer so a late boot cannot undo a new guest's sign-in.
    else window.dispatchEvent(new Event("hashchange"));
  }
  const welcomeRoute = screen === "welcome" ? parseLobbyRoute(welcomeHash) : undefined;
  if (welcomeRoute?.kind === "campaign") {
    return <Suspense fallback={<main className="loading-screen" role="status">Opening Commander Campaign…</main>}>
      <Campaign guest={guest} onGuest={player => { setProfile(player.guest_id); setGuest(player); }}
        onGame={enterGame} onExit={exitGuestMode} />
    </Suspense>;
  }
  if (welcomeRoute?.kind === "local-ai") {
    const Launcher = welcomeRoute.duel ? Duel : LocalAiDemo;
    return <Suspense fallback={<main className="loading-screen" role="status">Opening Local AI…</main>}>
      <Launcher guest={guest} meridian={meridian} initialDifficulty={welcomeRoute.difficulty}
        launcherDrafts={guestLauncherDrafts} nativeMatches={system?.browser?.native_matches === true}
        nativePriority={system?.browser?.native_priority_controls === true}
        onGuest={player => { setProfile(player.guest_id); setGuest(player); }}
        onRoom={(next, code, player, rules) => enterRoom(next, code, undefined, player, rules)}
        onExit={exitGuestMode} />
    </Suspense>;
  }
  if (screen === "welcome") return <Welcome meridian={meridian} showCampaign={system?.browser?.show_campaign === true} onReady={(value) => { setProfile(value.guest_id); setGuest(value); setScreen("lobby"); }} />;
  if (!guest) return null;
  const tableSettingsScope = room?.room_id ?? (screen === "game" ? gameId : "");
  return <RoomSocialScope key={guest.guest_id} guestId={guest.guest_id} onRoom={(next) => {
    if (roomSwitch.current) roomSwitch.current(next);
    else enterRoom(next);
  }}>
    <KeeperOwner.Provider value={guest.can_use_keeper === true ? guest.guest_id : undefined}>
    <PersonalModelScope>
    <AccountTableScope guestId={guest.guest_id} roomScope={tableSettingsScope}
      roomEntryGeneration={roomEntryGeneration}>{(accountTable) => {
      if (screen === "lobby") return <ProfileHost guest={guest} meridian={meridian} onChange={setGuest}>
        <Lobby dismissReturn={returnOwner === guest.guest_id ? () => setReturnOwner(undefined) : undefined}
          meridian={meridian} accountTable={accountTable} guest={guest} system={system}
          onRoom={(next, code, deck, rules) => enterRoom(next, code, deck, guest, rules)}
          onGame={enterGame} onSignOut={finishSignOut} />
      </ProfileHost>;
      if (screen === "room" && room) return <RoomView key={room.room_id} meridian={meridian} guest={guest} initial={room} invite={invite}
        onGame={enterGame} onRoom={enterRoom} onLeave={leaveRoomScreen} initialSavedDeck={preferredDeck}
        nativeMatches={system?.browser?.native_matches === true} nativePriority={system?.browser?.native_priority_controls === true}
        initialRules={roomRules} />;
      if (screen === "game" && gameId) return <GameSessionHost key={gameId} gameId={gameId} roomSwitch={roomSwitch} accountTable={accountTable} onGame={enterGame}
        renderer={renderer} onRendererChange={allowSwitch ? setTableRenderer : undefined}
        guest={guest} system={system} onExit={leaveRoomScreen} onRoom={enterRoom} />;
      return null;
    }}</AccountTableScope>
    </PersonalModelScope>
    </KeeperOwner.Provider>
  </RoomSocialScope>;
}
