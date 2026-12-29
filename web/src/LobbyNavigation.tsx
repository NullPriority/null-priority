import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { DiscordSignIn, type useSignInMethods } from "./DiscordSignIn";
import { api, type Guest } from "./api";
import { accountLabel } from "./account/auth";
import { usePersonalModel } from "./PersonalModels";
import { ARTWORK_GALLERY_PATH, isDeckRoute, type LobbyRoute } from "./lobbyRoutes";
import { InvitationAvailability } from "./RoomSocial";
import nullMark from "../../docs/design/tabletop-ui-v2/null-mark.svg";
import "./lobby-navigation.css";

type Membership = Awaited<ReturnType<typeof api.discordMembership>>["status"];

export function useDiscordMembership(owner: string, linked: boolean, enabled: boolean) {
  const [status, setStatus] = useState<Membership>("unknown");
  useLayoutEffect(() => {
    // Invalidate the previous account or page before the browser can paint.
    setStatus("unknown");
    if (!enabled) return;
    let pending: AbortController | undefined;
    let frame: number | undefined;
    function refresh() {
      pending?.abort();
      setStatus("unknown");
      if (frame !== undefined) cancelAnimationFrame(frame);
      if (document.visibilityState !== "visible") return;
      // A tab returning to the foreground may emit all three events together.
      frame = requestAnimationFrame(() => {
        pending = new AbortController();
        const { signal } = pending;
        void api.discordMembership(signal).then(result => {
          if (!signal.aborted) setStatus(result.status);
        }).catch(() => {
          if (!signal.aborted) setStatus("unknown");
        });
      });
    }
    refresh();
    window.addEventListener("focus", refresh);
    window.addEventListener("pageshow", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      pending?.abort();
      if (frame !== undefined) cancelAnimationFrame(frame);
      window.removeEventListener("focus", refresh);
      window.removeEventListener("pageshow", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [owner, linked, enabled]);
  return enabled ? status : "unknown";
}

export function DiscordCommunity({ status, methods, disabled }: {
  status: Membership;
  methods: ReturnType<typeof useSignInMethods>;
  disabled: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const icon = <svg width="21" height="21" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <path fillRule="evenodd" d="M5 5Q7 4 9 3.6l.7 1.5q2.3-.4 4.6 0l.7-1.5q2 .4 4 1.4 3.8 5.6 3.4 12-2 1.9-5.4 3l-1.2-1.9 2.1-1.1-.6-.5q-5.3 2.3-10.6 0l-.6.5 2.1 1.1L7 20q-3.4-1.1-5.4-3Q1.2 10.6 5 5Zm5.5 7.5a1.8 2.1 0 1 0-3.6 0 1.8 2.1 0 1 0 3.6 0Zm6.6 0a1.8 2.1 0 1 0-3.6 0 1.8 2.1 0 1 0 3.6 0Z" />
    </svg>;
  if (status === "not_member") return <a className="lobby-discord" href="https://discord.gg/kScbZdwK99"
    target="_blank" rel="noopener noreferrer" title="Join Discord (opens in a new tab)">
    {icon} Join Discord
  </a>;
  if (status !== "unlinked") return null;
  return <>
    <button type="button" className="lobby-discord" aria-haspopup="dialog" disabled={disabled || methods.busy}
      onClick={() => dialog.current?.showModal()}>{icon} Link Discord</button>
    <dialog ref={dialog} className="lobby-discord-prompt" aria-labelledby="discord-community-title">
      <h2 id="discord-community-title">Link Discord first</h2>
      <p>Link your Discord account so we can check whether you’re already in the Null Priority server.</p>
      {methods.available && !methods.available.discord
        ? <p>Discord linking is currently unavailable.</p>
        : <DiscordSignIn methods={methods} disabled={disabled} />}
      {methods.problem && <p role="alert">{methods.problem}</p>}
      <button type="button" className="secondary-button" onClick={() => dialog.current?.close()}>Close</button>
    </dialog>
  </>;
}

type Props = {
  community: ReactNode;
  guest: Guest;
  route: LobbyRoute;
  admin: boolean;
  title: string;
  onWarmDecks: () => void;
  showCampaign?: boolean;
  children: ReactNode;
};

export function LobbyNavigation({ community, guest, route, admin, title, onWarmDecks, children, showCampaign }: Props) {
  const { artwork } = usePersonalModel();
  const header = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const previous = useRef(route.kind);
  const account = useRef<HTMLDetailsElement>(null);
  const playing = ["lobby", "invite", "public", "watch"].includes(route.kind);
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
        <a href="#/duel">Duel a bot</a>
        <a href="#/decks" onPointerEnter={onWarmDecks} onFocus={onWarmDecks}
          aria-current={isDeckRoute(route) ? "page" : undefined}>Decks</a>
        <a href="#/tutorials" aria-current={learn ? "page" : undefined}>Tutorials</a>
        <details className="np-menu np-more" data-current={people || route.kind === "gallery" || undefined}>
          <summary>More <span aria-hidden="true">▾</span></summary>
          <div className="np-popover">
            <strong>Play</strong>
            {showCampaign && <a href="#/campaign">Campaign</a>}
            <a href="#/practice" aria-current={route.kind === "practice" ? "page" : undefined}>Practice</a>
            <a href="#/inbox" aria-current={route.kind === "inbox" ? "page" : undefined}>Inbox</a>
            <a href="#/profiles" aria-current={people ? "page" : undefined}>Find players</a>
            {artwork && <a href={ARTWORK_GALLERY_PATH} aria-current={route.kind === "gallery" ? "page" : undefined}>Artwork gallery</a>}
            {admin && <><strong>Manage</strong><a href="#/admin">Administration</a></>}
          </div>
        </details>
      </nav>
      {community}
      <InvitationAvailability />
      <div className="np-account">
        <a href="#/profile" aria-label="Your profile" title={guest.display_name} aria-current={route.kind === "profile" ? "page" : undefined}>
          <strong>{guest.display_name}</strong>
          <small>{accountLabel(guest)}</small>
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
      {(people || route.kind === "profile") && <a href={people ? "#/profile" : "#/profiles"}>
        {people ? "My profile" : "Find players"} →</a>}
    </div>
  </>;
}
