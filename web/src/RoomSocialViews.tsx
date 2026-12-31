import { useEffect, useState } from "react";
import { ApiError, api, errorMessage, roomJoinRequestPending, type OnlinePlayer, type PlayerInvitation, type PublicRoom, type Room } from "./api";
import { roomFormat, useVisibleRoomPoll } from "./RoomSocial";

const PLAYER_POLL_INTERVAL = 8_000;

export function PublicRooms({ onRoom, embedded = false }: { onRoom: (room: Room) => void; embedded?: boolean }) {
  const [rooms, setRooms] = useState<PublicRoom[]>();
  const [refresh, setRefresh] = useState(0);
  const [opening, setOpening] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [listFailed, setListFailed] = useState(false);

  async function loadRooms(signal: AbortSignal) {
    try {
      const { rooms: listings } = await api.publicRooms(signal);
      if (signal.aborted) return;
      setRooms(listings.filter(room => room.status === "open" && (!embedded
        || (room.visibility === "public" && (room.joinable ?? room.occupied < room.seat_count)))));
      setListFailed(false);
    } catch (error) {
      if (!signal.aborted) setListFailed(true);
      throw error;
    }
  }

  const refreshLiveRooms = useVisibleRoomPoll(embedded, PLAYER_POLL_INTERVAL, loadRooms);
  useEffect(() => {
    if (embedded) return;
    const controller = new AbortController();
    void loadRooms(controller.signal).catch(() => {});
    return () => controller.abort();
  }, [embedded, refresh]);

  async function join(room: PublicRoom) {
    setOpening(room.room_id);
    setProblem("");
    setNotice("");
    try {
      const result = await api.joinPublicRoom(room.room_id);
      onRoom(result.room);
    } catch (caught) {
      if (roomJoinRequestPending(caught)) {
        setNotice(caught.message);
        return;
      }
      setProblem(caught instanceof ApiError && [404, 409].includes(caught.status)
        ? "That table is no longer open. Choose another table." : errorMessage(caught, "Couldn’t join that table."));
      if (embedded) refreshLiveRooms();
      else setRefresh((value) => value + 1);
    } finally {
      setOpening("");
    }
  }

  return <section className={embedded ? "meridian-directory-list" : "panel community-tables"} aria-labelledby="open-tables">
    {embedded ? <h3 id="open-tables">Open tables {rooms && <span>{rooms.length}</span>}</h3> : <h2 id="open-tables">Open tables</h2>}
    {problem && <p role="alert">{problem}</p>}
    {listFailed && <p role={embedded ? "status" : "alert"}>Couldn’t load open tables.</p>}
    {notice && <p role="status">{notice}</p>}
    {!rooms && !listFailed && <p role="status">Finding open tables…</p>}
    {rooms?.length === 0 && !listFailed && <p>No open tables.{embedded && " Host a table or join with an invite."}</p>}
    {rooms && rooms.length > 0 && <ul className="community-table-list">{rooms.map((room) => <li key={room.room_id}>
      <div><strong>{roomFormat(room.format_profile)}</strong>
        <small>{room.visibility === "invite" ? "Invite only" : "Hosted by " + room.host_name} · {room.occupied} of {room.seat_count} seats occupied
          {embedded && room.joinable && room.occupied >= room.seat_count && " · Codex seat available"}</small>
      </div>
      {room.visibility === "public" && (room.joinable ?? room.occupied < room.seat_count) &&
        <button type="button" className="secondary-button" disabled={Boolean(opening)}
          aria-label={"Join table hosted by " + room.host_name}
          onClick={() => void join(room)}>{opening === room.room_id ? "Joining…" : embedded ? "Join" : "Join table"}</button>}
    </li>)}</ul>}
    {!embedded && (rooms !== undefined || problem || listFailed) ? <button type="button" className="quiet-button" disabled={Boolean(opening)}
      onClick={() => { setProblem(""); setRefresh((value) => value + 1); }}>Refresh open tables</button> : null}
  </section>;
}

function eligibleCandidate(player: OnlinePlayer) {
  if (!player.offline && !player.discord_online) return true;
  return player.friend === true && player.discord_online === true;
}

export function RoomPlayerInvites({ roomId, watchOnly = false, allowWatch = true, unified = false }: {
  unified?: boolean;
  roomId: string;
  watchOnly?: boolean;
  allowWatch?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const [listing, setListing] = useState<{
    roomId: string; mode: string; byKind: Partial<Record<PlayerInvitation["kind"], OnlinePlayer[]>>;
  }>();
  const [kind, setKind] = useState<PlayerInvitation["kind"]>("seat");
  const [searchFailed, setSearchFailed] = useState(false);
  const [sending, setSending] = useState("");
  const [problem, setProblem] = useState("");
  const [sent, setSent] = useState("");
  const invitationKind = watchOnly ? "watch" : allowWatch ? kind : "seat";
  const mode = unified && !watchOnly && allowWatch ? "both" : invitationKind;
  const byKind = listing?.roomId === roomId && listing.mode === mode ? listing.byKind : undefined;
  const players = byKind && [...new Map(
    [...(byKind.watch ?? []), ...(byKind.seat ?? [])].map(player => [player.id, player]),
  ).values()].sort((first, second) => Number(Boolean(second.friend)) - Number(Boolean(first.friend))
    || first.display_name.localeCompare(second.display_name) || first.id.localeCompare(second.id));

  const refreshPlayers = useVisibleRoomPoll(expanded, PLAYER_POLL_INTERVAL, async (signal) => {
    try {
      const kinds: PlayerInvitation["kind"][] = mode === "both" ? ["seat", "watch"] : [mode];
      const results = await Promise.allSettled(kinds.map(type => api.onlinePlayers(roomId, signal, type)));
      if (signal.aborted) return;
      const available = results.flatMap((result, index) => result.status === "fulfilled"
        ? [[kinds[index], result.value.players.filter(eligibleCandidate)] as const] : []);
      if (!available.length) throw (results[0] as PromiseRejectedResult).reason;
      setListing({ roomId, mode, byKind: Object.fromEntries(available) });
      setSearchFailed(available.length < kinds.length);
    } catch (caught) {
      if (!signal.aborted) {
        setSearchFailed(true);
        setListing(undefined);
      }
      throw caught;
    }
  });

  useEffect(() => { refreshPlayers(); }, [roomId, mode, refreshPlayers]);

  async function send(player: OnlinePlayer, type: PlayerInvitation["kind"]) {
    if (sending) return;
    setProblem("");
    setSent("");
    setSending(player.id);
    try {
      await api.invitePlayer(roomId, player.id, type);
      setSent("Invitation sent to " + player.display_name + ".");
    } catch (caught) {
      setListing(undefined);
      setProblem(caught instanceof ApiError && [403, 404, 409].includes(caught.status)
        ? "That player or seat is no longer available." : "Couldn’t send that invitation.");
      refreshPlayers();
    } finally {
      setSending("");
    }
  }

  return <details className="room-player-invites" onToggle={event => {
    setExpanded(event.currentTarget.open);
    if (!event.currentTarget.open) setListing(undefined);
  }}>
    <summary>{unified ? "Invite" : watchOnly ? "Invite a watcher" : "Invite an online player"}</summary>
    <div className="room-player-invite-body">
      <p>Invite players who are available in the app or friends confirmed online on Discord.</p>
      {problem && <p role="alert">{problem}</p>}
      {sent && <p role="status">{sent}</p>}
      {searchFailed && <p role="status">Couldn’t refresh available players.</p>}
      {!players && !searchFailed && <p role="status">Finding available players…</p>}
      {players?.length === 0 && !searchFailed && <p>No players are available for invitations.</p>}
      {!unified && !watchOnly && allowWatch && <label className="room-player-invite-kind">Invitation type
        <select value={kind} disabled={Boolean(sending)} onChange={(event) => {
          setSearchFailed(false);
          setKind(event.target.value === "watch" ? "watch" : "seat");
        }}>
          <option value="seat">Invite to play</option>
          <option value="watch">Invite to watch</option>
        </select>
      </label>}
      {players && players.length > 0 && <ul className="room-online-players" aria-label="Available players">
        {players.map((player) => {
          const ready = !searchFailed && byKind?.seat?.some(candidate => candidate.id === player.id) ? player.pod_ready : undefined;
          const availability = [
            player.discord_online ? "Friend · Online on Discord" : player.friend ? "Friend · Available in app" : "Available in app",
            ready ? "Ready · " + roomFormat(ready.format_profile) + " · " + ready.expected_minutes + " min" : "",
          ].filter(Boolean).join(" · ");
          return <li key={player.id}>
            <div><strong>{player.display_name}</strong><small>{availability}</small></div>
            {unified ? <div className="room-invite-actions">
              {(["seat", "watch"] as const).filter(type => byKind?.[type]?.some(entry => entry.id === player.id))
                .map(type => {
                  const label = type === "seat" ? "to play" : "to watch";
                  return <button type="button" key={type} className="secondary-button" disabled={Boolean(sending)}
                    aria-label={"Invite " + player.display_name + " " + label} onClick={() => void send(player, type)}>
                    Invite {label}
                  </button>;
                })}
            </div> : <button type="button" className="secondary-button" disabled={Boolean(sending)}
              aria-label={"Invite " + player.display_name} onClick={() => void send(player, invitationKind)}>
              {sending === player.id ? "Inviting…" : "Invite"}
            </button>}
          </li>;
        })}
      </ul>}
      <button type="button" className="quiet-button" disabled={Boolean(sending)}
        onClick={() => { setProblem(""); refreshPlayers(); }}>Refresh available players</button>
    </div>
  </details>;
}
