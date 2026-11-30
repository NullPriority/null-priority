export type LobbyRoute =
  | { kind: "lobby" }
  | { kind: "invite"; code: string }
  | { kind: "public" }
  | { kind: "ai-games" }
  | { kind: "practice" }
  | { kind: "clubs" }
  | { kind: "club"; clubId: string }
  | { kind: "club-invite"; code: string }
  | { kind: "replay-chapter"; gameId: string; chapterId: string }
  | { kind: "replay-playlists"; chapterLink?: string }
  | { kind: "shared-replay-playlist"; token: string }
  | { kind: "recap"; gameId: string }
  | { kind: "watch"; gameId: string }
  | { kind: "decks" }
  | { kind: "deck"; deckId: string }
  | { kind: "profile" }
  | { kind: "profiles" }
  | { kind: "player"; id: string };

const INVITE_CODE = /^[A-Za-z0-9_-]{20,64}$/;

export function parseLobbyRoute(hash: string): LobbyRoute {
  const code = hash.startsWith("#/invite/") ? hash.slice("#/invite/".length) : "";
  if (INVITE_CODE.test(code)) return { kind: "invite", code };
  const watch = /^#\/watch\/([0-9a-f]{32})$/.exec(hash);
  if (watch) return { kind: "watch", gameId: watch[1] };
  if (hash === "#/public") return { kind: "public" };
  if (hash === "#/games/ai") return { kind: "ai-games" };
  if (hash === "#/practice") return { kind: "practice" };
  if (hash === "#/clubs") return { kind: "clubs" };
  const club = /^#\/clubs\/([0-9a-f]{32})$/.exec(hash);
  if (club) return { kind: "club", clubId: club[1] };
  const clubInvite = /^#\/club-invite\/([A-Za-z0-9_-]{43})$/.exec(hash);
  if (clubInvite) return { kind: "club-invite", code: clubInvite[1] };
  const replay = /^#\/replay\/([0-9a-f]{32})\/((?:(?:turn|stack)-[0-9]{1,12}|bookmark-[0-9a-f]{32}))$/.exec(hash);
  if (replay) return { kind: "replay-chapter", gameId: replay[1], chapterId: replay[2] };
  const playlists = /^#\/replay-playlists(?:\?([^#]{0,600}))?$/.exec(hash);
  if (playlists) return { kind: "replay-playlists", chapterLink: new URLSearchParams(playlists[1]).get("chapter") ?? undefined };
  const sharedPlaylist = /^#\/replay-playlists\/shared\/([A-Za-z0-9_-]{32})$/.exec(hash);
  if (sharedPlaylist) return { kind: "shared-replay-playlist", token: sharedPlaylist[1] };
  const recap = /^#\/recap\/([0-9a-f]{32})$/.exec(hash);
  if (recap) return { kind: "recap", gameId: recap[1] };
  if (hash === "#/decks") return { kind: "decks" };
  const deck = /^#\/decks\/([0-9a-f]{32})$/.exec(hash);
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

const DISCORD_RETURN_ROUTE = "quorune:discord-return-route";

export function rememberLobbyRouteForDiscord(): void {
  if (parseLobbyRoute(window.location.hash).kind !== "lobby") {
    sessionStorage.setItem(DISCORD_RETURN_ROUTE, window.location.hash);
  }
}

export function restoreLobbyRouteAfterDiscord(): void {
  const saved = sessionStorage.getItem(DISCORD_RETURN_ROUTE);
  sessionStorage.removeItem(DISCORD_RETURN_ROUTE);
  if (!window.location.hash && saved && parseLobbyRoute(saved).kind !== "lobby") {
    window.history.replaceState(window.history.state, "", window.location.pathname + window.location.search + saved);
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
