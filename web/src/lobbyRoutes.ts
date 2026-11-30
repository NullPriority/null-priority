export type LobbyRoute =
  | { kind: "lobby" }
  | { kind: "invite"; code: string }
  | { kind: "public" }
  | { kind: "watch"; gameId: string }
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
