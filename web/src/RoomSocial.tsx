import { listenForControls } from "./tabletop/audio/interfaceSound";
import { createContext, type FormEvent, type ReactNode, useCallback, useContext, useEffect, useEffectEvent, useRef, useState } from "react";
import { parseLobbyRoute } from "./lobbyRoutes";
import { ApiError, api, roomJoinRequestPending, type PlayerInvitation, type ProfileFriend, type PodReadiness, type Room } from "./api";
import { invitationChime } from "./tabletop/audio/invitation";
import "./room-social.css";
import { nativeDisplayRule } from "./nativeBrowserRules";

const INVITATION_POLL_INTERVAL = 5_000;
const NO_INVITATIONS: PlayerInvitation[] = [];

type Social = {
  available: boolean;
  setAvailable: (value: boolean) => void;
  canSharePod: boolean;
  podReady: PodReadiness | null;
  podUpdating: boolean;
  savePodReadiness: (value: PodReadiness | null) => void;
  invites: PlayerInvitation[];
  friends: ProfileFriend[];
  changeFriend: (friend: ProfileFriend, accept: boolean) => void;
  checking: boolean;
  presenceFailed: boolean;
  busy: string;
  accept: (invite: PlayerInvitation) => void;
  decline: (invite: PlayerInvitation) => void;
};

const SocialContext = createContext<Social | null>(null);

export function roomFormat(profile: string): string {
  const native = nativeDisplayRule("roomFormat", profile);
  if (native !== undefined) return native;
  if (profile === "commander_duel") return "Commander duel";
  if (profile === "commander_multiplayer") return "Commander table";
  return "Commander";
}

export function useVisibleRoomPoll(enabled: boolean, interval: number, read: (signal: AbortSignal) => Promise<void>) {
  const load = useEffectEvent(read);
  const refresh = useRef<(() => void) | undefined>(undefined);

  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let queued = false;
    let timer: number | undefined;
    let active: AbortController | undefined;

    async function check() {
      window.clearTimeout(timer);
      if (stopped || document.visibilityState !== "visible") return;
      if (active) {
        queued = true;
        return;
      }
      queued = false;
      const request = new AbortController();
      active = request;
      let delay = interval;
      try {
        await load(request.signal);
      } catch {
        delay = interval * 3;
      } finally {
        active = undefined;
        if (!stopped && document.visibilityState === "visible") {
          if (queued) void check();
          else timer = window.setTimeout(() => void check(), delay);
        }
      }
    }

    const refreshVisible = () => void check();
    refresh.current = refreshVisible;
    refreshVisible();
    document.addEventListener("visibilitychange", refreshVisible);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      active?.abort();
      refresh.current = undefined;
      document.removeEventListener("visibilitychange", refreshVisible);
    };
  }, [enabled, interval]);

  return useCallback(() => refresh.current?.(), []);
}

function loadAvailability(key: string): boolean | undefined {
  try {
    const stored = localStorage.getItem(key);
    if (stored === "true") return true;
    if (stored === "false") return false;
  } catch {
    // The default is still usable for the current page.
  }
  return undefined;
}

export function RoomSocialScope({ guestId, onRoom, children }: {
  guestId: string;
  onRoom: (room: Room) => void;
  children: ReactNode;
}) {
  const key = "quorune:open-to-invites:" + guestId;
  const [preference, setPreference] = useState(() => loadAvailability(key));
  const desiredAvailability = useRef(preference);
  const [serverAvailable, setServerAvailable] = useState(true);
  const [podReady, setPodReady] = useState<PodReadiness | null>(null);
  const [podUpdating, setPodUpdating] = useState(false);
  // Omitted updates are ordinary heartbeats, including from another browser tab.
  const pendingPod = useRef<{ value: PodReadiness | null } | undefined>(undefined);
  const [inbox, setInbox] = useState<PlayerInvitation[]>();
  const [friends, setFriends] = useState<ProfileFriend[]>([]);
  const revision = useRef(0);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState("");
  const [presenceFailed, setPresenceFailed] = useState(false);
  const resolved = useRef(new Map<string, number>());
  const handling = useRef(false);
  const mounted = useRef(false);
  const [chime] = useState(invitationChime);
  useEffect(listenForControls, []);
  useEffect(() => chime.listen(), [chime]);

  const refresh = useVisibleRoomPoll(true, INVITATION_POLL_INTERVAL, async (signal) => {
    const chosen = desiredAvailability.current;
    const requestedPod = pendingPod.current;
    try {
      const generation = revision.current;
      const current = parseLobbyRoute(window.location.hash);
      const result = await api.playerPresence(chosen !== false, chosen === true, signal, requestedPod?.value,
        current.kind === "invitation" ? current.id : undefined,
        current.kind === "friend-request" ? current.id : undefined, current.kind === "inbox" ? true : undefined);
      if (signal.aborted || revision.current !== generation) return;
      const now = Date.now();
      for (const [id, expiration] of resolved.current) {
        if (expiration <= now) resolved.current.delete(id);
      }
      setFriends((result.friends ?? []).filter(friend =>
        friend.status === "accepted" || (friend.expires_at && Date.parse(friend.expires_at) > now)));
      const live = result.invites.filter((invite) => Date.parse(invite.expires_at) > now && !resolved.current.has(invite.id));
      chime.receive(live, result.available && chosen !== false && desiredAvailability.current !== false, now);
      setInbox((current) => (
        current?.length === live.length && current.every((invite, index) => invite.id === live[index].id) ? current : live
      ));
      if (desiredAvailability.current === chosen) setServerAvailable(result.available);
      if (pendingPod.current === requestedPod) {
        if (requestedPod) {
          pendingPod.current = undefined;
          setPodUpdating(false);
        }
        setPodReady(desiredAvailability.current !== false && result.available ? result.pod_ready ?? null : null);
      }
      setPresenceFailed(false);
    } catch (error) {
      if (!signal.aborted) {
        chime.reset();
        setFriends([]);
        if (error instanceof ApiError && [401, 403].includes(error.status)) setInbox(undefined);
        setPresenceFailed(true);
      }
      throw error;
    }
  });

  const updatePreference = useCallback((value: boolean | undefined) => {
    if (desiredAvailability.current === value) return;
    desiredAvailability.current = value;
    setPreference(value);
    if (value === false) {
      chime.reset();
      if (podReady || pendingPod.current) {
        pendingPod.current = { value: null };
        setPodUpdating(true);
      }
      setPodReady(null);
    }
    refresh();
  }, [chime, podReady, refresh]);

  useEffect(() => {
    function syncAvailability(event: StorageEvent) {
      if (event.key === key || event.key === null) updatePreference(loadAvailability(key));
    }
    window.addEventListener("storage", syncAvailability);
    return () => window.removeEventListener("storage", syncAvailability);
  }, [key, updatePreference]);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  function setAvailable(value: boolean) {
    try {
      localStorage.setItem(key, String(value));
    } catch {
      // The preference still applies for the current page.
    }
    updatePreference(value);
  }

  const canSharePod = inbox !== undefined && serverAvailable && preference !== false;
  function savePodReadiness(value: PodReadiness | null) {
    if (!canSharePod || pendingPod.current) return;
    pendingPod.current = { value };
    setPodUpdating(true);
    refresh();
  }

  function remove(invite: PlayerInvitation) {
    resolved.current.set(invite.id, Date.parse(invite.expires_at));
    setInbox((current) => current?.filter((pending) => pending.id !== invite.id));
  }

  async function resolve(invite: PlayerInvitation, accept: boolean) {
    if (handling.current) return;
    setProblem("");
    if (Date.parse(invite.expires_at) <= Date.now()) {
      remove(invite);
      setProblem("That invitation expired.");
      return;
    }
    handling.current = true;
    setBusy(invite.id);
    try {
      let room: Room | undefined;
      if (accept) ({ room } = await api.acceptPlayerInvitation(invite.id));
      else await api.dismissPlayerInvitation(invite.id);
      if (!mounted.current) return;
      remove(invite);
      if (room) onRoom(room);
      else if (window.location.hash === "#/invitations/" + invite.id) window.location.hash = "/";
      refresh();
    } catch (caught) {
      if (!mounted.current) return;
      if (roomJoinRequestPending(caught)) {
        setProblem(caught.message);
      } else if (caught instanceof ApiError && [403, 404, 409, 410].includes(caught.status)) {
        remove(invite);
        setProblem(caught.status === 409 ? "That invitation can’t be used. The seat may have been taken."
          : "That invitation expired or is no longer available.");
        refresh();
      } else {
        setProblem("Couldn’t update that invitation. Try again.");
      }
    } finally {
      handling.current = false;
      if (mounted.current) setBusy("");
    }
  }

  async function changeFriend(friend: ProfileFriend, accept: boolean) {
    if (handling.current) return;
    handling.current = true;
    setBusy(friend.id);
    setProblem("");
    try {
      const { friendship } = await (accept ? api.acceptFriend(friend.id) : api.removeFriend(friend.id, friend.status));
      if (!mounted.current) return;
      setFriends(current => current.flatMap(item => item.id !== friend.id ? [item] :
        friendship ? [{ ...item, ...friendship, expires_at: undefined }] : []));
      if (window.location.hash === "#/friend-requests/" + friend.id) window.location.hash = "/inbox";
    } catch {
      if (mounted.current) setProblem("Couldn’t update this friendship. Check the current request in your inbox.");
    } finally {
      handling.current = false;
      if (mounted.current) {
        revision.current++;
        setBusy("");
        refresh();
      }
    }
  }

  const invites = inbox ?? NO_INVITATIONS;
  // The public fragment only selects a prompt from this player’s private inbox.
  const [, notifyNavigation] = useState(0);
  useEffect(() => {
    const changed = () => {
      notifyNavigation(count => count + 1);
      revision.current++;
      setFriends([]);
      if (["invitation", "friend-request", "inbox"].includes(parseLobbyRoute(window.location.hash).kind)) {
        setInbox(undefined);
        refresh();
      }
    };
    window.addEventListener("hashchange", changed);
    return () => window.removeEventListener("hashchange", changed);
  }, [refresh]);
  const route = parseLobbyRoute(window.location.hash);
  const request = route.kind === "friend-request"
    ? friends.find(item => item.status === "received" && item.id === route.id) : undefined;
  const prompt = route.kind === "invitation" ? invites.find(item => item.id === route.id)
    : route.kind === "friend-request" || route.kind === "inbox" ? undefined : invites[0];
  const unavailable = (route.kind === "invitation" || route.kind === "friend-request")
    && inbox !== undefined && !prompt && !request && !presenceFailed && !busy && !problem;
  const social: Social = {
    available: preference ?? serverAvailable, setAvailable, friends, changeFriend, invites, checking: inbox === undefined, presenceFailed, busy,
    canSharePod, podReady, podUpdating, savePodReadiness,
    accept: (invite) => void resolve(invite, true), decline: (invite) => void resolve(invite, false),
  };
  return <SocialContext.Provider value={social}>
    {children}
    {request && !problem && <aside className="social-invite-toast" aria-label="Friend request">
      <div className="social-invite-prompt">
        <p role="status"><strong>{request.display_name}</strong> sent you a friend request.</p>
        <FriendActions friend={request} social={social} />
        <a href="#/inbox">Open inbox</a>
      </div>
    </aside>}
    {route.kind === "friend-request" && presenceFailed && <aside className="social-invite-toast" role="status">
      Couldn’t refresh this request. Trying again shortly.
    </aside>}
    {unavailable && <aside className="social-invite-toast" role="status">
      <div className="social-toast-content">
        <p>This {route.kind === "friend-request" ? "friend request" : "invitation"} has expired or is unavailable for this account.
          To switch accounts, sign out and sign back in as the invited player in this tab.</p>
        <a href="#/">Return to lobby</a>
      </div>
    </aside>}
    {(prompt || problem) && <aside className="social-invite-toast" aria-label="Table invitation notification">
      {prompt && <div className="social-invite-prompt" key={prompt.id}>
        <p role="status">
          You’re invited to {prompt.kind === "watch" ? "watch" : "join"} a table hosted by <strong>{prompt.host_name}</strong>.
        </p>
        <InvitationActions invite={prompt} social={social} />
      </div>}
      {problem && <div className="social-toast-content">
        <p role="alert">{problem}</p>
        <button type="button" className="quiet-button" onClick={() => setProblem("")}>Close</button>
      </div>}
    </aside>}
  </SocialContext.Provider>;
}

function InvitationActions({ invite, social }: { invite: PlayerInvitation; social: Social }) {
  return <div className="social-actions">
    <button type="button" className="secondary-button" disabled={Boolean(social.busy)}
      onClick={() => social.accept(invite)}>Accept</button>
    <button type="button" className="quiet-button" disabled={Boolean(social.busy)}
      onClick={() => social.decline(invite)}>Decline</button>
  </div>;
}

function PodReadinessForm({ social }: { social: Social }) {
  const readyFormat = social.podReady?.format_profile ?? "";
  const readyMinutes = social.podReady?.expected_minutes;
  const [format, setFormat] = useState<string>(readyFormat);
  const [minutes, setMinutes] = useState(readyMinutes?.toString() ?? "");
  useEffect(() => {
    setFormat(readyFormat);
    setMinutes(readyMinutes?.toString() ?? "");
  }, [readyFormat, readyMinutes]);

  function save(event: FormEvent) {
    event.preventDefault();
    const expected = Number(minutes);
    if ((format !== "commander_duel" && format !== "commander_multiplayer")
        || !Number.isInteger(expected) || expected < 1 || expected > 720) return;
    social.savePodReadiness({ format_profile: format, expected_minutes: expected });
  }

  return <form className="social-pod-form" onSubmit={save}>
    <fieldset disabled={social.podUpdating}>
      <legend>Ready for a pod</legend>
      <label>Preferred format
        <select required value={format} onChange={(event) => setFormat(event.target.value)}>
          <option value="" disabled>Choose a format</option>
          <option value="commander_multiplayer">{roomFormat("commander_multiplayer")}</option>
          <option value="commander_duel">{roomFormat("commander_duel")}</option>
        </select>
      </label>
      <label>Expected session length in minutes
        <input type="number" required min={1} max={720} step={1} value={minutes}
          onChange={(event) => setMinutes(event.target.value)} />
      </label>
      <div className="social-actions">
        <button type="submit" className="secondary-button">{social.podReady ? "Update readiness" : "Mark ready"}</button>
        {social.podReady && <button type="button" className="quiet-button"
          onClick={() => social.savePodReadiness(null)}>Clear readiness</button>}
      </div>
    </fieldset>
    {social.podUpdating ? <p role="status">Updating pod readiness…</p>
      : social.podReady && <p role="status">Ready for a pod</p>}
  </form>;
}

export function InvitationAvailability() {
  const social = useContext(SocialContext);
  if (!social) return null;
  return <div className="meridian-invite-availability">
    <button type="button" role="switch" aria-label="Available for invites" title="In-app availability only. Manage Discord availability in Account settings."
      className="meridian-invite-switch" aria-checked={social.available}
      onClick={() => social.setAvailable(!social.available)}>
      <span className="meridian-invite-switch-track" aria-hidden="true" />
      <span className="np-invite-label">Available for invites</span><span className="np-invite-short" aria-hidden="true">Invites</span>
    </button>
    {social.presenceFailed && <small role="status">Couldn’t refresh invites. Trying again shortly.</small>}
  </div>;
}

function FriendActions({ friend, social }: { friend: ProfileFriend; social: Social }) {
  const disabled = Boolean(social.busy);
  return <div className="social-actions">
    {friend.status === "received" && <button type="button" className="secondary-button" disabled={disabled}
      onClick={() => social.changeFriend(friend, true)}>Accept</button>}
    <button type="button" className="quiet-button" disabled={disabled}
      onClick={() => social.changeFriend(friend, false)}>
      {friend.status === "received" ? "Decline" : friend.status === "sent" ? "Cancel request" : "Remove friend"}
    </button>
  </div>;
}

export function InvitationInbox({ unified = false }: { unified?: boolean }) {
  const social = useContext(SocialContext);
  if (!social) return null;
  return <section className="panel social-inbox" aria-labelledby="table-invitations-title">
    <div className="social-inbox-heading">
      <h2 id="table-invitations-title">Table invitations</h2>
      <label className="social-availability">
        <input type="checkbox" checked={social.available} onChange={(event) => social.setAvailable(event.target.checked)} />
        Available for invitations in the app
      </label>
    </div>
    {!unified && social.canSharePod && <PodReadinessForm social={social} />}
    {social.presenceFailed && <p role="status">Couldn’t refresh invitations. Trying again shortly.</p>}
    {social.invites.length === 0 && !social.presenceFailed &&
      <p>{social.checking ? "Checking for invitations…" : "No pending invitations."}</p>}
    {social.invites.length > 0 && <ul className="social-list">{social.invites.map((invite) => <li key={invite.id}>
      <div>
        <strong>{invite.host_name}</strong>
        <small>{roomFormat(invite.format_profile)} · {invite.kind === "watch" ? "Watch invitation" : "Seat invitation"}</small>
      </div>
      <InvitationActions invite={invite} social={social} />
    </li>)}</ul>}
    {unified && <>
      <h2>Friends and requests</h2>
      <a href="#/profiles">Find players</a>
      {!social.friends.length && !social.checking && !social.presenceFailed && <p>No friends or requests yet.</p>}
      <ul className="social-list">{social.friends.map(friend => <li key={friend.id}>
        <div><strong>{friend.display_name}</strong>
          <small>{friend.status === "accepted" ? "Friend" : friend.status === "received" ? "Friend request" : "Request sent"}</small>
        </div>
        <FriendActions friend={friend} social={social} />
      </li>)}</ul>
    </>}
  </section>;
}
