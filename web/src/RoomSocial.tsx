import { createContext, type ReactNode, useContext, useEffect, useRef, useState } from "react";
import { ApiError, api, type PlayerInvitation, type Room } from "./api";
import "./room-social.css";

const PRESENCE_INTERVAL = 30_000;

type Social = {
  available: boolean;
  setAvailable: (value: boolean) => void;
  invites: PlayerInvitation[];
  refreshing: boolean;
  presenceFailed: boolean;
  busy: string;
  accept: (invite: PlayerInvitation) => void;
  dismiss: (invite: PlayerInvitation) => void;
};

const SocialContext = createContext<Social | null>(null);

export function roomFormat(profile: string): string {
  if (profile === "commander_duel") return "Commander duel";
  if (profile === "commander_multiplayer") return "Commander table";
  return "Commander";
}

function inviteAction(kind: PlayerInvitation["kind"]): string {
  return kind === "watch" ? "Watch table" : "Join table";
}

function isLive(invite: PlayerInvitation): boolean {
  return Date.parse(invite.expires_at) > Date.now();
}

function loadAvailable(key: string): boolean {
  try {
    return localStorage.getItem(key) === "true";
  } catch {
    return false;
  }
}

export function RoomSocialScope({ guestId, onRoom, children }: {
  guestId: string;
  onRoom: (room: Room) => void;
  children: ReactNode;
}) {
  const key = "quorune:open-to-invites:" + guestId;
  const [available, setAvailability] = useState(() => loadAvailable(key));
  const [invites, setInvites] = useState<PlayerInvitation[]>([]);
  const [toastId, setToastId] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [presenceFailed, setPresenceFailed] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const seen = useRef(new Set<string>());
  const resolved = useRef(new Set<string>());
  const handling = useRef(false);

  useEffect(() => {
    let stopped = false;
    let timer: number | undefined;
    let request: AbortController | undefined;
    async function check() {
      if (stopped || document.visibilityState !== "visible") return;
      const controller = new AbortController();
      request = controller;
      setRefreshing(true);
      try {
        const result = await api.playerPresence(available, controller.signal);
        if (stopped || controller.signal.aborted) return;
        const live = result.invites.filter((invite) => isLive(invite) && !resolved.current.has(invite.id));
        const incoming = live.find((invite) => !seen.current.has(invite.id));
        seen.current = new Set(live.map((invite) => invite.id));
        setInvites(live);
        setToastId((current) => incoming?.id ?? (live.some((invite) => invite.id === current) ? current : ""));
        setPresenceFailed(false);
      } catch {
        if (!stopped && !controller.signal.aborted) setPresenceFailed(true);
      } finally {
        if (!stopped && !controller.signal.aborted) {
          setRefreshing(false);
          timer = window.setTimeout(() => void check(), PRESENCE_INTERVAL);
        }
      }
    }
    function reset() {
      window.clearTimeout(timer);
      request?.abort();
      if (document.visibilityState === "visible") void check();
      else setRefreshing(false);
    }
    reset();
    document.addEventListener("visibilitychange", reset);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      request?.abort();
      document.removeEventListener("visibilitychange", reset);
    };
  }, [available, refresh]);

  useEffect(() => {
    function syncAvailability(event: StorageEvent) {
      if (event.key === key) setAvailability(event.newValue === "true");
    }
    window.addEventListener("storage", syncAvailability);
    return () => window.removeEventListener("storage", syncAvailability);
  }, [key]);

  function setAvailable(value: boolean) {
    setAvailability(value);
    try {
      localStorage.setItem(key, String(value));
    } catch {
      // Availability can still be used for the current page.
    }
  }

  function remove(id: string) {
    resolved.current.add(id);
    setInvites((current) => current.filter((invite) => invite.id !== id));
    setToastId((current) => current === id ? "" : current);
  }

  async function resolve(invite: PlayerInvitation, accept: boolean) {
    if (handling.current) return;
    setProblem("");
    if (!isLive(invite)) {
      remove(invite.id);
      setProblem("That invitation expired.");
      return;
    }
    handling.current = true;
    setBusy(invite.id);
    try {
      if (accept) {
        const { room } = await api.acceptPlayerInvitation(invite.id);
        remove(invite.id);
        onRoom(room);
      } else {
        await api.dismissPlayerInvitation(invite.id);
        remove(invite.id);
      }
      setRefresh((value) => value + 1);
    } catch (caught) {
      if (caught instanceof ApiError && [403, 404, 409, 410].includes(caught.status)) {
        remove(invite.id);
        setProblem(caught.status === 409 ? "That invitation can’t be used. The seat may have been taken."
          : "That invitation expired or is no longer available.");
        setRefresh((value) => value + 1);
      } else {
        setProblem("Couldn’t update that invitation. Try again.");
      }
    } finally {
      handling.current = false;
      setBusy("");
    }
  }

  const toast = invites.find((invite) => invite.id === toastId);
  const social: Social = { available, setAvailable, invites, refreshing, presenceFailed, busy,
    accept: (invite) => void resolve(invite, true), dismiss: (invite) => void resolve(invite, false) };
  return <SocialContext.Provider value={social}>
    {children}
    {(toast || problem) && <aside className="social-invite-toast" aria-label="Table invitation notification">
      {problem ? <div className="social-toast-content">
        <p role="alert">{problem}</p>
        <button type="button" className="quiet-button" onClick={() => setProblem("")}>Close</button>
      </div> : toast && <>
        <p role="status">You’re invited to {toast.kind === "watch" ? "watch" : "join"} a table hosted by <strong>{toast.host_name}</strong>.</p>
        <InvitationActions invite={toast} social={social} />
      </>}
    </aside>}
  </SocialContext.Provider>;
}

function InvitationActions({ invite, social }: { invite: PlayerInvitation; social: Social }) {
  return <div className="social-actions">
    <button type="button" className="secondary-button" disabled={Boolean(social.busy)}
      onClick={() => social.accept(invite)}>{inviteAction(invite.kind)}</button>
    <button type="button" className="quiet-button" disabled={Boolean(social.busy)}
      onClick={() => social.dismiss(invite)}>Dismiss</button>
  </div>;
}

export function InvitationInbox() {
  const social = useContext(SocialContext);
  if (!social) return null;
  return <section className="panel social-inbox" aria-labelledby="table-invitations-title">
    <div className="social-inbox-heading">
      <h2 id="table-invitations-title">Table invitations</h2>
      <label className="social-availability">
        <input type="checkbox" checked={social.available} onChange={(event) => social.setAvailable(event.target.checked)} />
        Available for invitations
      </label>
    </div>
    {social.presenceFailed && <p role="status">Couldn’t refresh invitations. Trying again shortly.</p>}
    {social.invites.length === 0 && !social.presenceFailed &&
      <p>{social.refreshing ? "Checking for invitations…" : "No pending invitations."}</p>}
    {social.invites.length > 0 && <ul className="social-list">{social.invites.map((invite) => <li key={invite.id}>
      <div>
        <strong>{invite.host_name}</strong>
        <small>{roomFormat(invite.format_profile)} · {invite.kind === "watch" ? "Watch invitation" : "Seat invitation"}</small>
      </div>
      <InvitationActions invite={invite} social={social} />
    </li>)}</ul>}
  </section>;
}
