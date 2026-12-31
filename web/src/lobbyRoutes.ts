export const PUBLIC_GALLERY_PATH = "/artwork/templates/";
export const ARTWORK_GALLERY_PATH = "#/artwork/templates";

export type AdministrationSection = "accounts" | "roles" | "permissions" | "matches" | "artwork" | "performance"
  | "dashboard" | "analytics" | "tokens" | "animations" | "configuration";

export type LobbyRoute =
  | { kind: "lobby" }
  | { kind: "gallery" }
  | { kind: "invite"; code: string }
  | { kind: "invitation"; id: string }
  | { kind: "friend-request"; id: string }
  | { kind: "inbox" }
  | { kind: "public" }
  | { kind: "ai-games" }
  | { kind: "local-ai"; difficulty?: 5; duel?: true }
  | { kind: "campaign" }
  | { kind: "practice" }
  | { kind: "tutorials"; course?: "gameplay" | "board" | "editor" | "match" }
  | { kind: "administration"; section?: AdministrationSection; profile?: string }
  | { kind: "replay-chapter"; gameId: string; chapterId: string }
  | { kind: "replay-playlists"; chapterLink?: string }
  | { kind: "shared-replay-playlist"; token: string }
  | { kind: "recap"; gameId: string }
  | { kind: "watch"; gameId: string }
  | { kind: "decks" }
  | { kind: "discover-decks" }
  | { kind: "precons" }
  | { kind: "precon"; preconId: string }
  | { kind: "owned-decks" }
  | { kind: "new-deck" }
  | { kind: "deck"; deckId: string; share?: true }
  | { kind: "deck-artwork"; deckId: string; oracle?: string }
  | { kind: "profile" }
  | { kind: "profiles" }
  | { kind: "player"; id: string };

export type DeckRoute = Extract<LobbyRoute, {
  kind: "decks" | "discover-decks" | "precons" | "precon" | "owned-decks" | "new-deck" | "deck" | "deck-artwork";
}>;

export function isDeckRoute(route: LobbyRoute): route is DeckRoute {
  return ["decks", "discover-decks", "precons", "precon", "owned-decks", "new-deck", "deck", "deck-artwork"].includes(route.kind);
}

export const savedDeckPath = (id: string) => "#/decks/" + id;
export const preconsPath = () => "#/decks/precons";
export const preconDetailPath = (id: string) => "#/decks/precons/" + encodeURIComponent(id);
export const shareDeckPath = (id: string) => savedDeckPath(id) + "/share";
export const artworkPath = (id: string, oracle?: string) =>
  savedDeckPath(id) + "/artwork" + (oracle ? "/" + oracle : "");

export type LobbyNavigationGuard = (leave: (replaceFragment?: string) => void) => void;

const INVITE_CODE = /^[A-Za-z0-9_-]{20,64}$/;

export function parseLobbyRoute(hash: string): LobbyRoute {
  if (hash === "#/inbox") return { kind: "inbox" };
  const friend = /^#\/friend-requests\/([a-f0-9]{32})$/.exec(hash);
  if (friend) return { kind: "friend-request", id: friend[1] };
  const invitation = /^#\/invitations\/([a-f0-9]{32})$/.exec(hash);
  if (invitation) return { kind: "invitation", id: invitation[1] };
  const code = hash.startsWith("#/invite/") ? hash.slice("#/invite/".length) : "";
  if (INVITE_CODE.test(code)) return { kind: "invite", code };
  const watch = /^#\/watch\/([0-9a-f]{32})$/.exec(hash);
  if (watch) return { kind: "watch", gameId: watch[1] };
  if (hash === ARTWORK_GALLERY_PATH) return { kind: "gallery" };
  if (hash === "#/public") return { kind: "public" };
  if (hash === "#/games/ai") return { kind: "ai-games" };
  if (hash === "#/campaign") return { kind: "campaign" };
  if (hash === "#/duel") return { kind: "local-ai", duel: true, difficulty: 5 };
  if (hash === "#/local-ai") return { kind: "local-ai" };
  if (hash === "#/local-ai/navigator") return { kind: "local-ai", difficulty: 5 };
  if (hash === "#/practice") return { kind: "practice" };
  if (hash === "#/tutorials") return { kind: "tutorials" };
  for (const course of ["gameplay", "board", "editor", "match"] as const) {
    if (hash === "#/tutorials/" + course) return { kind: "tutorials", course };
  }
  const account = /^#\/admin\/accounts\/([0-9a-f]{32})$/.exec(hash);
  if (account) return { kind: "administration", section: "accounts", profile: account[1] };
  if (hash === "#/admin") return { kind: "administration" };
  const administration = /^#\/admin\/(accounts|roles|permissions|matches|artwork|performance|dashboard|analytics|tokens|animations|configuration)$/.exec(hash);
  if (administration) return { kind: "administration", section: administration[1] as AdministrationSection };
  const replay = /^#\/replay\/([0-9a-f]{32})\/((?:(?:turn|stack)-[0-9]{1,12}|bookmark-[0-9a-f]{32}))$/.exec(hash);
  if (replay) return { kind: "replay-chapter", gameId: replay[1], chapterId: replay[2] };
  const playlists = /^#\/replay-playlists(?:\?([^#]{0,600}))?$/.exec(hash);
  if (playlists) return { kind: "replay-playlists", chapterLink: new URLSearchParams(playlists[1]).get("chapter") ?? undefined };
  const sharedPlaylist = /^#\/replay-playlists\/shared\/([A-Za-z0-9_-]{32})$/.exec(hash);
  if (sharedPlaylist) return { kind: "shared-replay-playlist", token: sharedPlaylist[1] };
  const recap = /^#\/recap\/([0-9a-f]{32})$/.exec(hash);
  if (recap) return { kind: "recap", gameId: recap[1] };
  if (hash === "#/decks") return { kind: "decks" };
  if (hash === "#/decks/discover") return { kind: "discover-decks" };
  if (hash === "#/decks/precons") return { kind: "precons" };
  const precon = /^#\/decks\/precons\/([A-Za-z0-9_-]{1,120})$/.exec(hash);
  if (precon) return { kind: "precon", preconId: precon[1] };
  if (hash === "#/decks/owned") return { kind: "owned-decks" };
  if (hash === "#/decks/new") return { kind: "new-deck" };
  const share = /^#\/decks\/(?:owned\/)?([0-9a-f]{32})\/share$/.exec(hash);
  if (share) return { kind: "deck", deckId: share[1], share: true };
  const artwork = /^#\/decks\/(?:owned\/)?([0-9a-f]{32})\/artwork(?:\/([0-9a-f-]{36}))?$/.exec(hash);
  if (artwork) return { kind: "deck-artwork", deckId: artwork[1], oracle: artwork[2] };
  const deck = /^#\/decks\/(?:owned\/)?([0-9a-f]{32})$/.exec(hash);
  if (deck) return { kind: "deck", deckId: deck[1] };
  if (hash === "#/profile") return { kind: "profile" };
  if (hash === "#/profiles") return { kind: "profiles" };
  const player = /^#\/profiles\/([0-9a-f]{32})$/.exec(hash);
  if (player) return { kind: "player", id: player[1] };
  return { kind: "lobby" };
}

export function readInviteCode(input: string, origin: string): string | null {
  const value = input.trim();
  if (INVITE_CODE.test(value)) return value;
  try {
    const link = new URL(value);
    if (link.origin !== origin || link.username || link.password
      || (link.protocol !== "https:" && link.protocol !== "http:")) return null;
    const route = parseLobbyRoute(link.hash);
    return route.kind === "invite" ? route.code : null;
  } catch {
    return null;
  }
}

export function clearLobbyRoute(): void {
  if (parseLobbyRoute(window.location.hash).kind !== "lobby") {
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search);
  }
}

export function inviteLink(code: string, home: string): string {
  const link = new URL(home);
  link.search = "";
  link.hash = "/invite/" + encodeURIComponent(code);
  return link.href;
}
