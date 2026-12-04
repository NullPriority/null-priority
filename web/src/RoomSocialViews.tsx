import { useEffect, useState } from "react";
import { ApiError, api, roomJoinRequestPending, type OnlinePlayer, type PlayerInvitation, type PublicRoom, type Room } from "./api";
import { roomFormat, useVisibleRoomPoll } from "./RoomSocial";

const PLAYER_POLL_INTERVAL = 8_000;

export function PublicRooms({ onRoom }: { onRoom: (room: Room) => void }) {
  const [rooms, setRooms] = useState<PublicRoom[]>();
  const [refresh, setRefresh] = useState(0);
  const [opening, setOpening] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void api.publicRooms(controller.signal).then(({ rooms: listings }) => {
      if (!controller.signal.aborted) setRooms(listings.filter((room) => room.status === "open"));
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("Couldn’t load open tables.");
    });
    return () => controller.abort();
  }, [refresh]);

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
        ? "That table is no longer open. Choose another table." : caught instanceof Error ? caught.message : "Couldn’t join that table.");
      setRefresh((value) => value + 1);
    } finally {
      setOpening("");
    }
  }

  return <section className="panel community-tables" aria-labelledby="open-tables">
    <h2 id="open-tables">Open tables</h2>
    {problem && <p role="alert">{problem}</p>}
    {notice && <p role="status">{notice}</p>}
    {!rooms && !problem && <p role="status">Finding open tables…</p>}
    {rooms?.length === 0 && <p>No open tables.</p>}
    {rooms && rooms.length > 0 && <ul className="community-table-list">{rooms.map((room) => <li key={room.room_id}>
      <div><strong>{roomFormat(room.format_profile)}</strong>
        <small>{room.visibility === "invite" ? "Invite only" : "Hosted by " + room.host_name} · {room.occupied} of {room.seat_count} seats occupied</small>
      </div>
      {room.visibility === "public" && room.occupied < room.seat_count &&
        <button type="button" className="secondary-button" disabled={Boolean(opening)}
          aria-label={"Join table hosted by " + room.host_name}
          onClick={() => void join(room)}>{opening === room.room_id ? "Joining…" : "Join table"}</button>}
    </li>)}</ul>}
    {rooms !== undefined || problem ? <button type="button" className="quiet-button" disabled={Boolean(opening)}
      onClick={() => { setProblem(""); setRefresh((value) => value + 1); }}>Refresh open tables</button> : null}
  </section>;
}

export function RoomPlayerInvites({ roomId, watchOnly = false, allowWatch = true }: {
  roomId: string;
  watchOnly?: boolean;
  allowWatch?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const [listing, setListing] = useState<{ roomId: string; kind: PlayerInvitation["kind"]; players: OnlinePlayer[] }>();
  const [kind, setKind] = useState<PlayerInvitation["kind"]>("seat");
  const [searchFailed, setSearchFailed] = useState(false);
  const [sending, setSending] = useState("");
  const [problem, setProblem] = useState("");
  const [sent, setSent] = useState("");
  const invitationKind = watchOnly ? "watch" : allowWatch ? kind : "seat";
  const players = listing?.roomId === roomId && listing.kind === invitationKind ? listing.players : undefined;

  const refreshPlayers = useVisibleRoomPoll(expanded, PLAYER_POLL_INTERVAL, async (signal) => {
    try {
      const { players: listed } = await api.onlinePlayers(roomId, signal, invitationKind);
      if (signal.aborted) return;
      const ordered = listed.sort((first, second) => (
        Number(Boolean(second.friend)) - Number(Boolean(first.friend))
        || first.display_name.localeCompare(second.display_name) || first.id.localeCompare(second.id)
      ));
      setListing({ roomId, kind: invitationKind, players: ordered });
      setSearchFailed(false);
    } catch (caught) {
      if (!signal.aborted) {
        setSearchFailed(true);
        if (caught instanceof ApiError && [403, 404].includes(caught.status)) setListing(undefined);
      }
      throw caught;
    }
  });

  useEffect(() => { refreshPlayers(); }, [roomId, invitationKind, refreshPlayers]);

  async function send(player: OnlinePlayer) {
    if (sending) return;
    setProblem("");
    setSent("");
    setSending(player.id);
    try {
      await api.invitePlayer(roomId, player.id, invitationKind);
      setSent("Invitation sent to " + player.display_name + ".");
    } catch (caught) {
      setProblem(caught instanceof ApiError && [403, 404, 409].includes(caught.status)
        ? "That player or seat is no longer available." : "Couldn’t send that invitation.");
      refreshPlayers();
    } finally {
      setSending("");
    }
  }

  return <details className="room-player-invites" onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary>{watchOnly ? "Invite a watcher" : "Invite an online player"}</summary>
    <div className="room-player-invite-body">
      {problem && <p role="alert">{problem}</p>}
      {sent && <p role="status">{sent}</p>}
      {searchFailed && <p role="status">Couldn’t refresh available players.</p>}
      {!players && !searchFailed && <p role="status">Finding available players…</p>}
      {players?.length === 0 && !searchFailed && <p>No players are available for invitations.</p>}
      {!watchOnly && allowWatch && <label className="room-player-invite-kind">Invitation type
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
          const ready = !searchFailed && invitationKind === "seat" ? player.pod_ready : undefined;
          const availability = [
            player.friend ? "Friend" : "",
            ready ? "Ready · " + roomFormat(ready.format_profile) + " · " + ready.expected_minutes + " min" : "",
          ].filter(Boolean).join(" · ");
          return <li key={player.id}>
            <div><strong>{player.display_name}</strong>{availability && <small>{availability}</small>}</div>
            <button type="button" className="secondary-button" disabled={Boolean(sending)}
              aria-label={"Invite " + player.display_name} onClick={() => void send(player)}>
              {sending === player.id ? "Inviting…" : "Invite"}
            </button>
          </li>;
        })}
      </ul>}
      <button type="button" className="quiet-button" disabled={Boolean(sending)}
        onClick={() => { setProblem(""); refreshPlayers(); }}>Refresh available players</button>
    </div>
  </details>;
}
