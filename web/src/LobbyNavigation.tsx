import { useEffect, useRef, type ReactNode } from "react";
import { type Guest } from "./api";
import { ARTWORK_GALLERY_PATH, isDeckRoute, type LobbyRoute } from "./lobbyRoutes";
import { InvitationAvailability } from "./RoomSocial";
import nullMark from "../../docs/design/tabletop-ui-v2/null-mark.svg";
import "./lobby-navigation.css";

type Props = {
  guest: Guest;
  route: LobbyRoute;
  admin: boolean;
  title: string;
  onWarmDecks: () => void;
  children: ReactNode;
};

export function LobbyNavigation({ guest, route, admin, title, onWarmDecks, children }: Props) {
  const header = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const previous = useRef(route.kind);
  const account = useRef<HTMLDetailsElement>(null);
  const playing = ["lobby", "invite", "public", "watch"].includes(route.kind);
  const history = ["ai-games", "replay-playlists", "shared-replay-playlist", "replay-chapter", "recap"].includes(route.kind);
  const people = ["profiles", "player"].includes(route.kind);
  const learn = route.kind === "practice" || route.kind === "tutorials";

  useEffect(() => {
    const root = header.current!;
    function dismiss(event?: Event) {
      for (const panel of root.querySelectorAll<HTMLDetailsElement>("details[open]")) {
        if (event?.target instanceof Node && panel.contains(event.target)) continue;
        if (!panel.querySelector("dialog[open]")) panel.open = false;
      }
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.defaultPrevented || document.querySelector("dialog[open]")) return;
      const panel = root.querySelector<HTMLDetailsElement>("details[open]");
      panel?.querySelector("summary")?.focus();
      dismiss();
    }
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("focusin", dismiss);
      document.removeEventListener("keydown", escape);
    };
  }, []);

  useEffect(() => {
    header.current?.querySelectorAll("details").forEach(panel => { panel.open = false; });
    if (account.current?.querySelector('[role="alert"]')) account.current.open = true;
    if (previous.current !== route.kind && !isDeckRoute(route)) {
      if (!document.activeElement || document.activeElement === document.body || header.current?.contains(document.activeElement)) {
        heading.current?.focus({ preventScroll: true });
        window.scrollTo(0, 0);
      }
    }
    previous.current = route.kind;
  }, [route]);

  return <>
    <header ref={header} className="np-bar">
      <a href="#lobby-content" className="np-skip" onClick={event => {
        event.preventDefault();
        heading.current?.focus();
      }}>Skip to content</a>
      <a className="lobby-brand" href="#"><img src={nullMark} alt="" /><span>Null Priority</span></a>
      <nav aria-label="Lobby" className="np-links">
        <a href="#" aria-current={playing ? "page" : undefined}>Tables</a>
        <a href="#/decks" onPointerEnter={onWarmDecks} onFocus={onWarmDecks}
          aria-current={isDeckRoute(route) ? "page" : undefined}>Decks</a>
        <a href="#/tutorials" aria-current={learn ? "page" : undefined}>Tutorials</a>
        <details className="np-menu np-more" data-current={history || people || undefined}>
          <summary>More <span aria-hidden="true">▾</span></summary>
          <div className="np-popover">
            <strong>Play</strong>
            <a href="#/practice" aria-current={route.kind === "practice" ? "page" : undefined}>Practice</a>
            <a href="#/profiles" aria-current={people ? "page" : undefined}>Find players</a>
            <a href={ARTWORK_GALLERY_PATH} target="_blank" rel="noreferrer" title="Open gallery in a new tab">Artwork gallery <span aria-hidden="true">↗</span></a>
            <strong>History</strong>
            <a href="#/replay-playlists" aria-current={route.kind === "replay-playlists" ? "page" : undefined}>Replay playlists</a>
            <a href="#/games/ai" aria-current={route.kind === "ai-games" ? "page" : undefined}>AI games</a>
            {admin && <><strong>Manage</strong><a href="#/admin">Administration</a></>}
          </div>
        </details>
      </nav>
      <InvitationAvailability />
      <div className="np-account">
        <a href="#/profile" aria-label="Your profile" title={guest.display_name} aria-current={route.kind === "profile" ? "page" : undefined}>
          <strong>{guest.display_name}</strong>
          <small>{guest.discord_linked ? "Discord linked" : "Guest"}</small>
        </a>
        <details ref={account} className="np-menu">
          <summary aria-label="Account and tools" title="Account and tools">
            <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><path d="m5 8 5 5 5-5" stroke="currentColor" fill="none" strokeWidth="2"/></svg>
          </summary>
          <div className="np-popover"><strong>Account &amp; tools</strong>{children}</div>
        </details>
      </div>
    </header>
    <div className="np-page-heading">
      <h1 id="lobby-content" tabIndex={-1} ref={heading}>{title}</h1>
      {learn && <a href={route.kind === "practice" ? "#/tutorials" : "#/practice"}>
        {route.kind === "practice" ? "Back to tutorials" : "Practice with a deck"} →</a>}
      {history && <a href={route.kind === "ai-games" ? "#/replay-playlists" : "#/games/ai"}>
        {route.kind === "ai-games" ? "Replay playlists" : "AI games"} →</a>}
      {(people || route.kind === "profile") && <a href={people ? "#/profile" : "#/profiles"}>
        {people ? "My profile" : "Find players"} →</a>}
    </div>
  </>;
}
