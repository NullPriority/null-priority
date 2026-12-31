import { useEffect, useRef } from "react";
import { BugReport } from "./BugReport";
import type { Room } from "./api";
import nullMark from "../../docs/design/tabletop-ui-v2/null-mark.svg";

export function RoomViewHeader({
  room,
  meridian,
  owner,
  busy,
  currentInvite,
  invitePlayers,
  hostActions,
  onLeave,
  onCopyInvite,
  onReplaceInvite,
}: {
  room: Room;
  meridian: boolean;
  owner: boolean;
  busy: boolean;
  currentInvite: string;
  invitePlayers: React.ReactNode;
  hostActions: React.ReactNode;
  onLeave: () => void;
  onCopyInvite: (asLink?: boolean) => Promise<void>;
  onReplaceInvite: () => Promise<void>;
}) {
  const roomActions = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const actions = roomActions.current;
    if (!actions || !meridian) return;
    const ownerDoc = actions.ownerDocument;
    const closeOtherPanels = (event: Event) => {
      const target = event.target;
      if (!(target instanceof Node)) return;
      for (const panel of actions.querySelectorAll<HTMLDetailsElement>(":scope > details[open]")) {
        if (!panel.contains(target)) panel.open = false;
      }
    };
    ownerDoc.addEventListener("pointerdown", closeOtherPanels, true);
    ownerDoc.addEventListener("focusin", closeOtherPanels);
    return () => {
      ownerDoc.removeEventListener("pointerdown", closeOtherPanels, true);
      ownerDoc.removeEventListener("focusin", closeOtherPanels);
    };
  }, [meridian]);

  return (
    <header className="room-header">
      <div>
        <div className="eyebrow">{room.seat_count === 2 ? "COMMANDER DUEL" : "COMMANDER MULTIPLAYER"}</div>
        <h1 className={meridian ? "meridian-room-title" : undefined}>
          {meridian && <img className="meridian-lobby-mark" src={nullMark} alt="" />}
          {room.seat_count === 2 ? "Commander duel" : "Commander table"}
        </h1>
        <p className="room-visibility">{room.visibility === "public" ? "Public lobby and spectators" : "Invite only"}</p>
      </div>
      <div className="room-header-actions" ref={roomActions} onKeyDown={event => {
        if (!meridian || event.defaultPrevented || event.key !== "Escape") return;
        const panel = event.currentTarget.querySelector<HTMLDetailsElement>(":scope > details[open]");
        if (!panel) return;
        event.preventDefault();
        panel.open = false;
        panel.querySelector("summary")?.focus({ preventScroll: true });
      }}>
        {owner && <button type="button" className="quiet-button" data-testid="room-library" disabled={busy}
          onClick={onLeave}>Home</button>}
        {owner && currentInvite && (
          <div className="invite-chip">
            <div><span>Invite code</span><strong data-testid="room-invite">{currentInvite}</strong></div>
            <div className="invite-actions">
              <button type="button" className={meridian ? "room-copy-link" : "quiet-button"} onClick={() => void onCopyInvite(true)}>Copy invite link</button>
              <button type="button" className="icon-button" aria-label="Copy invite code" onClick={() => void onCopyInvite()}>Copy</button>
              {!meridian && <button type="button" className="quiet-button" data-testid="replace-invite" disabled={busy} onClick={onReplaceInvite}>Replace</button>}
            </div>
          </div>
        )}
        {owner && !currentInvite && (
          <button type="button" data-testid="replace-invite" disabled={busy} onClick={onReplaceInvite}>Generate new invite</button>
        )}
        {owner ? (
          meridian ? <details className="room-management">
            <summary>Manage table</summary>
            <div className="room-management-body">
              {currentInvite && <button type="button" className="secondary-button" data-testid="replace-invite"
                disabled={busy} onClick={onReplaceInvite}>Replace invite code</button>}
              {hostActions}
            </div>
          </details> : hostActions
        ) : (
          <button type="button" className="quiet-button" data-testid="leave-room" disabled={busy} onClick={onLeave}>Leave room</button>
        )}
        {meridian && invitePlayers}
        <BugReport roomId={room.room_id} host={owner} />
      </div>
    </header>
  );
}
