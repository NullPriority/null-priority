import { type FormEvent, useEffect, useRef, useState } from "react";
import { request } from "./api";
import { roomFormat } from "./RoomSocial";
import "./room-social.css";

type Playgroup = {
  id: string;
  name: string;
  members: { display_name: string; preferred_seat: string }[];
};

type PlaygroupPage = {
  playgroups: Playgroup[];
  hosted_tables: { room_id: string; format_profile: string; created_at: string; roster: string }[];
  next_page: string | null;
};

type Draft = { kind: "create" } | { kind: "rename" | "roster"; group: Playgroup };

const PLAYGROUPS = "/api/v1/me/playgroups";

export function Playgroups({ roomId, hasCurrentRoster = false, canInvite = false }: {
  roomId?: string;
  hasCurrentRoster?: boolean;
  canInvite?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const [catalog, setCatalog] = useState<PlaygroupPage>();
  const [loading, setLoading] = useState(false);
  const [retry, setRetry] = useState(0);
  const [draft, setDraft] = useState<Draft>();
  const [name, setName] = useState("");
  const [source, setSource] = useState("");
  const [removing, setRemoving] = useState("");
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const pending = useRef(false);

  const currentSource = hasCurrentRoster ? roomId : undefined;
  const olderTables = (catalog?.hosted_tables ?? []).filter((table) => table.room_id !== roomId);
  const hasSources = Boolean(currentSource) || olderTables.length > 0;

  useEffect(() => {
    if (!expanded) return;
    const controller = new AbortController();
    setLoading(true);
    setProblem("");
    void request<PlaygroupPage>(PLAYGROUPS, { cache: "no-store", signal: controller.signal }).then((result) => {
      if (!controller.signal.aborted) setCatalog(result);
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("Couldn’t load your saved playgroups.");
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [expanded, retry]);

  async function act(operation: () => Promise<void>) {
    if (pending.current) return;
    pending.current = true;
    setWorking(true);
    setProblem("");
    setNotice("");
    try {
      await operation();
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Couldn’t update your playgroups.");
    } finally {
      pending.current = false;
      setWorking(false);
    }
  }

  function openDraft(next: Draft) {
    setRemoving("");
    setProblem("");
    setNotice("");
    setName(next.kind === "rename" ? next.group.name : "");
    setSource(currentSource ?? "");
    setDraft(next);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft || working || loading) return;
    const needsName = draft.kind !== "roster";
    const needsSource = draft.kind !== "rename";
    if ((needsName && !name.trim()) || (needsSource && !source)) return;
    const editing = draft.kind !== "create";
    const path = draft.kind === "create" ? PLAYGROUPS : PLAYGROUPS + "/" + draft.group.id;
    const changes = {
      ...(needsName ? { name: name.trim() } : {}),
      ...(needsSource ? { room_id: source } : {}),
    };
    await act(async () => {
      const { playgroup } = await request<{ playgroup: Playgroup }>(path, {
        method: editing ? "PATCH" : "POST",
        body: JSON.stringify(changes),
      });
      setCatalog((current) => current && {
        ...current,
        playgroups: editing ? current.playgroups.map((group) => group.id === playgroup.id ? playgroup : group)
          : [playgroup, ...current.playgroups],
      });
      setDraft(undefined);
      setNotice(editing ? "Playgroup updated." : "Playgroup saved.");
    });
  }

  function remove(group: Playgroup) {
    return act(async () => {
      await request(PLAYGROUPS + "/" + group.id, { method: "DELETE" });
      setCatalog((current) => current && {
        ...current, playgroups: current.playgroups.filter((item) => item.id !== group.id),
      });
      setRemoving("");
      setNotice("Playgroup removed.");
    });
  }

  function invite(group: Playgroup) {
    if (!roomId || !canInvite) return;
    return act(async () => {
      const { sent, pending: existing } = await request<{ sent: number; pending: number }>(
        "/api/v1/rooms/" + roomId + "/playgroups/" + group.id + "/invite", { method: "POST" },
      );
      const counts = [];
      if (sent) counts.push(sent === 1 ? "1 invitation sent." : sent + " invitations sent.");
      if (existing) counts.push(existing === 1 ? "1 invitation already pending." : existing + " invitations already pending.");
      setNotice(counts.join(" ") || "No group members are available to invite.");
    });
  }

  function more() {
    const cursor = catalog?.next_page;
    if (!cursor) return;
    return act(async () => {
      const result = await request<PlaygroupPage>(PLAYGROUPS + "?before=" + encodeURIComponent(cursor), { cache: "no-store" });
      setCatalog((current) => current && {
        ...current, playgroups: [...current.playgroups, ...result.playgroups], next_page: result.next_page,
      });
    });
  }

  const busy = loading || working;
  return <details className="room-player-invites saved-playgroups" onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary>Saved playgroups</summary>
    {expanded && <div className="room-player-invite-body">
      {loading && <p role="status">Loading playgroups…</p>}
      {problem && <p role="alert">{problem}</p>}
      {notice && <p role="status">{notice}</p>}
      {!catalog && !loading && problem && <button type="button" className="quiet-button"
        onClick={() => setRetry((value) => value + 1)}>Retry</button>}
      {catalog && <>
        {catalog.playgroups.length === 0 && <p>No saved playgroups.</p>}
        {!draft && hasSources && <button type="button" className="secondary-button" disabled={busy}
          onClick={() => openDraft({ kind: "create" })}>Save a playgroup</button>}
        {!hasSources && catalog.playgroups.length === 0 && <p>Seat another human player at a table you host to save a playgroup.</p>}
        {draft && <form className="room-player-invite-form" onSubmit={(event) => void save(event)}>
          {draft.kind !== "roster" && <label>Playgroup name
            <input value={name} maxLength={80} required disabled={busy}
              onChange={(event) => setName(event.target.value)} />
          </label>}
          {draft.kind !== "rename" && <label>Hosted table
            <select value={source} required disabled={busy} onChange={(event) => setSource(event.target.value)}>
              <option value="" disabled>Choose a table</option>
              {currentSource && <option value={currentSource}>Current table</option>}
              {olderTables.map((table) => <option key={table.room_id} value={table.room_id}>
                {roomFormat(table.format_profile)} · {table.roster} · {new Date(table.created_at).toLocaleString()}
              </option>)}
            </select>
          </label>}
          <button type="submit" className="secondary-button" disabled={busy}>
            {draft.kind === "create" ? "Save" : draft.kind === "rename" ? "Save name" : "Replace roster"}
          </button>
          <button type="button" className="quiet-button" disabled={busy} onClick={() => setDraft(undefined)}>Cancel</button>
        </form>}
        {catalog.playgroups.length > 0 && <ul className="social-list saved-playgroup-list">
          {catalog.playgroups.map((group) => <li key={group.id}>
            <div><strong>{group.name}</strong>
              {group.members.length > 0 && <small>{group.members.map(
                (member) => member.display_name + " · Seat " + member.preferred_seat,
              ).join("  /  ")}</small>}
            </div>
            {removing === group.id ? <div className="social-actions" role="group" aria-label={"Remove " + group.name + "?"}>
              <button type="button" className="secondary-button" disabled={busy}
                onClick={() => void remove(group)}>Remove playgroup</button>
              <button type="button" className="quiet-button" disabled={busy} onClick={() => setRemoving("")}>Cancel</button>
            </div> : <div className="social-actions">
              {canInvite && group.members.length > 0 && <button type="button" className="secondary-button" disabled={busy}
                onClick={() => void invite(group)}>Invite available members</button>}
              <button type="button" className="quiet-button" disabled={busy}
                onClick={() => openDraft({ kind: "rename", group })}>Rename</button>
              {hasSources && <button type="button" className="quiet-button" disabled={busy}
                onClick={() => openDraft({ kind: "roster", group })}>Update roster</button>}
              <button type="button" className="quiet-button" disabled={busy}
                onClick={() => { setDraft(undefined); setRemoving(group.id); }}>Remove</button>
            </div>}
          </li>)}
        </ul>}
        {catalog.next_page && <button type="button" className="quiet-button" disabled={busy}
          onClick={() => void more()}>Show more playgroups</button>}
      </>}
    </div>}
  </details>;
}
