import { type FormEvent, useEffect, useState } from "react";
import { ApiError, api, type OnlinePlayer, type PlayerInvitation, type PublicRoom, type Room } from "./api";
import { roomFormat } from "./RoomSocial";

export function PublicRooms({ onRoom }: { onRoom: (room: Room) => void }) {
  const [rooms, setRooms] = useState<PublicRoom[]>();
  const [refresh, setRefresh] = useState(0);
  const [opening, setOpening] = useState("");
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void api.publicRooms(controller.signal).then(({ rooms: listings }) => {
      if (!controller.signal.aborted) setRooms(listings.filter((room) => room.status === "open" && room.occupied < room.seat_count));
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("Couldn’t load open public tables.");
    });
    return () => controller.abort();
  }, [refresh]);

  async function join(room: PublicRoom) {
    setOpening(room.room_id);
    setProblem("");
    try {
      const result = await api.joinPublicRoom(room.room_id);
      onRoom(result.room);
    } catch (caught) {
      setProblem(caught instanceof ApiError && [404, 409].includes(caught.status)
        ? "That table is no longer open. Choose another table." : "Couldn’t join that table.");
      setRefresh((value) => value + 1);
    } finally {
      setOpening("");
    }
  }

  return <section className="panel community-tables" aria-labelledby="open-public-tables">
    <h2 id="open-public-tables">Open public tables</h2>
    <p>Join a table with an open seat.</p>
    {problem && <p role="alert">{problem}</p>}
    {!rooms && !problem && <p role="status">Finding open tables…</p>}
    {rooms?.length === 0 && <p>No open public tables.</p>}
    {rooms && rooms.length > 0 && <ul className="community-table-list">{rooms.map((room) => <li key={room.room_id}>
      <div><strong>{roomFormat(room.format_profile)}</strong>
        <small>Hosted by {room.host_name} · {room.occupied} of {room.seat_count} seats occupied</small>
      </div>
      <button type="button" className="secondary-button" disabled={Boolean(opening)}
        aria-label={"Join table hosted by " + room.host_name}
        onClick={() => void join(room)}>{opening === room.room_id ? "Joining…" : "Join table"}</button>
    </li>)}</ul>}
    {rooms !== undefined || problem ? <button type="button" className="quiet-button" disabled={Boolean(opening)}
      onClick={() => { setProblem(""); setRefresh((value) => value + 1); }}>Refresh open tables</button> : null}
  </section>;
}

export function RoomPlayerInvites({ roomId, watchOnly = false }: { roomId: string; watchOnly?: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const [players, setPlayers] = useState<OnlinePlayer[]>();
  const [selected, setSelected] = useState("");
  const [kind, setKind] = useState<PlayerInvitation["kind"]>("seat");
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [problem, setProblem] = useState("");
  const [sent, setSent] = useState("");
  const currentPlayer = players?.find((player) => player.id === selected);

  useEffect(() => {
    if (!expanded) return;
    const controller = new AbortController();
    setLoading(true);
    void api.onlinePlayers(roomId, controller.signal).then(({ players: listed }) => {
      if (!controller.signal.aborted) setPlayers(listed);
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("Couldn’t find available players.");
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [roomId, expanded, refresh]);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!currentPlayer || sending) return;
    setProblem("");
    setSent("");
    setSending(true);
    try {
      await api.invitePlayer(roomId, currentPlayer.id, watchOnly ? "watch" : kind);
      setSent("Invitation sent to " + currentPlayer.display_name + ".");
      setSelected("");
    } catch (caught) {
      setProblem(caught instanceof ApiError && [404, 409].includes(caught.status)
        ? "That player or seat is no longer available." : "Couldn’t send that invitation.");
      setRefresh((value) => value + 1);
    } finally {
      setSending(false);
    }
  }

  return <details className="room-player-invites" onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary>{watchOnly ? "Invite a watcher" : "Invite an online player"}</summary>
    <div className="room-player-invite-body">
      {problem && <p role="alert">{problem}</p>}
      {sent && <p role="status">{sent}</p>}
      {loading && <p role="status">Finding available players…</p>}
      {players?.length === 0 && !loading && <p>No players are available for invitations.</p>}
      {players && players.length > 0 && <form className="room-player-invite-form" onSubmit={send}>
        <label>Available player
          <select value={currentPlayer?.id ?? ""} disabled={sending || loading}
            onChange={(event) => setSelected(event.target.value)}>
            <option value="" disabled>Choose a player</option>
            {players.map((player) => <option key={player.id} value={player.id}>{player.display_name}</option>)}
          </select>
        </label>
        {!watchOnly && <label>Invitation type
          <select value={kind} disabled={sending} onChange={(event) => setKind(event.target.value === "watch" ? "watch" : "seat")}>
            <option value="seat">Invite to play</option>
            <option value="watch">Invite to watch</option>
          </select>
        </label>}
        <button type="submit" className="secondary-button" disabled={!currentPlayer || loading || sending}>Send invitation</button>
      </form>}
      <button type="button" className="quiet-button" disabled={loading || sending}
        onClick={() => { setProblem(""); setRefresh((value) => value + 1); }}>Refresh available players</button>
    </div>
  </details>;
}
