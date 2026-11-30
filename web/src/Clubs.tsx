import { type FormEvent, useEffect, useRef, useState } from "react";
import { request } from "./api";
import { ClubStandings } from "./ClubStandings";
import "./clubs.css";

type MemberRole = "member" | "moderator";
type ClubRole = MemberRole | "owner";
type ClubSummary = { id: string; name: string; role: ClubRole };
type Member = { id: string | null; display_name: string; role: ClubRole };
type GameNight = { id: string; title: string; starts_at: string; notes: string; cancelled_at: string | null };
type Club = ClubSummary & { members: Member[]; nights: GameNight[]; invite_expires_at?: string | null };
type NightDraft = { id?: string; title: string; starts: string; notes: string };

const roleLabels = { owner: "Owner", moderator: "Moderator", member: "Member" };
const localDate = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const emptyNight: NightDraft = { title: "", starts: "", notes: "" };

function message(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function localInput(date: Date): string {
  return new Date(date.valueOf() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

export function Clubs({ clubId, inviteCode }: { clubId?: string; inviteCode?: string }) {
  if (inviteCode) return <ClubInvitation key={inviteCode} code={inviteCode} />;
  if (clubId) return <ClubPage key={clubId} clubId={clubId} />;
  return <ClubDirectory />;
}

function ClubDirectory() {
  const [clubs, setClubs] = useState<ClubSummary[]>();
  const [name, setName] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void request<{ clubs: ClubSummary[] }>("/api/v1/me/clubs", { signal: controller.signal, cache: "no-store" })
      .then((reply) => { if (!controller.signal.aborted) setClubs(reply.clubs); })
      .catch((error) => { if (!controller.signal.aborted) setProblem(message(error, "Couldn’t load your clubs.")); });
    return () => controller.abort();
  }, []);

  async function create(event: FormEvent) {
    event.preventDefault();
    if (busy || !name.trim()) return;
    setBusy(true);
    setProblem("");
    try {
      const { club_id } = await request<{ club_id: string }>("/api/v1/clubs", {
        method: "POST", body: JSON.stringify({ name: name.trim() }),
      });
      window.location.hash = "/clubs/" + club_id;
    } catch (error) {
      setProblem(message(error, "Couldn’t create the club."));
    } finally {
      setBusy(false);
    }
  }

  return <section className="panel club-space" aria-labelledby="clubs-heading">
    <h2 id="clubs-heading">Clubs</h2>
    {problem && <p role="alert">{problem}</p>}
    {!clubs && !problem && <p role="status">Loading clubs…</p>}
    {clubs?.length === 0 && <p>You haven’t joined a club yet.</p>}
    {!!clubs?.length && <ul className="club-list" aria-label="Your clubs">
      {clubs.map((club) => <li key={club.id}>
        <a href={"#/clubs/" + club.id}>{club.name}</a>
        <span>{roleLabels[club.role]}</span>
      </li>)}
    </ul>}
    <form className="club-inline-form" onSubmit={(event) => void create(event)}>
      <label>Club name<input required value={name} maxLength={100} disabled={busy}
        onChange={(event) => setName(event.target.value)} /></label>
      <button type="submit" disabled={busy || !name.trim()}>Create private club</button>
    </form>
  </section>;
}

function ClubInvitation({ code }: { code: string }) {
  const [name, setName] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void request<{ name: string }>("/api/v1/club-invites/preview", {
      method: "POST", body: JSON.stringify({ code }), signal: controller.signal,
    }).then((reply) => { if (!controller.signal.aborted) setName(reply.name); })
      .catch((error) => { if (!controller.signal.aborted) setProblem(message(error, "This club invitation is unavailable.")); });
    return () => controller.abort();
  }, [code]);

  async function accept() {
    if (busy || !name) return;
    setBusy(true);
    setProblem("");
    try {
      const { club_id } = await request<{ club_id: string }>("/api/v1/club-invites/accept", {
        method: "POST", body: JSON.stringify({ code }),
      });
      window.location.replace("#/clubs/" + club_id);
    } catch (error) {
      setProblem(message(error, "Couldn’t accept the invitation."));
    } finally {
      setBusy(false);
    }
  }

  return <section className="panel club-space" aria-labelledby="club-invitation-heading">
    <a href="#/clubs">Back to clubs</a>
    <h2 id="club-invitation-heading">Private club invitation</h2>
    {problem && <p role="alert">{problem}</p>}
    {!name && !problem && <p role="status">Checking invitation…</p>}
    {name && <>
      <p>You’re invited to {name}.</p>
      <button type="button" disabled={busy} onClick={() => void accept()}>Accept invite</button>
    </>}
  </section>;
}

function ClubPage({ clubId }: { clubId: string }) {
  const path = "/api/v1/clubs/" + encodeURIComponent(clubId);
  const [club, setClub] = useState<Club>();
  const [problem, setProblem] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [link, setLink] = useState("");
  const [night, setNight] = useState<NightDraft>();
  const pending = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    void request<{ club: Club }>(path, { signal: controller.signal, cache: "no-store" })
      .then((reply) => { if (!controller.signal.aborted) setClub(reply.club); })
      .catch((error) => { if (!controller.signal.aborted) setProblem(message(error, "Couldn’t open this club.")); });
    return () => controller.abort();
  }, [path]);

  async function update(action: () => Promise<void>, confirmation: string) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setProblem("");
    setStatus("");
    try {
      await action();
      const reply = await request<{ club: Club }>(path, { cache: "no-store" });
      setClub(reply.club);
      setStatus(confirmation);
    } catch (error) {
      setProblem(message(error, "Couldn’t update the club."));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  function invite() {
    void update(async () => {
      const { code } = await request<{ code: string }>(path + "/invite", { method: "POST" });
      const url = new URL(window.location.href);
      url.search = "";
      url.hash = "/club-invite/" + code;
      setLink(url.href);
    }, "A one-use invite link is ready.");
  }

  function revoke() {
    void update(async () => {
      await request(path + "/invite", { method: "DELETE" });
      setLink("");
    }, "Invite link revoked.");
  }

  async function leave() {
    if (!club || pending.current || !window.confirm("Leave " + club.name + "?")) return;
    pending.current = true;
    setBusy(true);
    setProblem("");
    try {
      await request(path + "/membership", { method: "DELETE" });
      window.location.hash = "/clubs";
    } catch (error) {
      setProblem(message(error, "Couldn’t leave the club."));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  function saveNight(event: FormEvent) {
    event.preventDefault();
    if (!night || !night.title.trim()) return;
    const date = new Date(night.starts);
    if (!Number.isFinite(date.valueOf()) || localInput(date) !== night.starts) {
      setProblem("Choose a valid local date and time.");
      return;
    }
    void update(async () => {
      await request(path + "/nights" + (night.id ? "/" + night.id : ""), {
        method: night.id ? "PUT" : "POST",
        body: JSON.stringify({ title: night.title.trim(), starts_at: date.toISOString(), notes: night.notes.trim() }),
      });
      setNight(undefined);
    }, "Game night saved.");
  }

  const owner = club?.role === "owner";
  const manager = owner || club?.role === "moderator";

  return <section className="panel club-space" aria-labelledby="club-heading" aria-busy={busy}>
    <a href="#/clubs">Back to clubs</a>
    <h2 id="club-heading">{club?.name ?? "Private club"}</h2>
    {problem && <p role="alert">{problem}</p>}
    {status && <p role="status">{status}</p>}
    {!club && !problem && <p role="status">Loading club…</p>}
    {club && <>
      <p>Role {roleLabels[club.role]}</p>
      {owner && <section className="club-section" aria-labelledby="club-invite-heading">
        <h3 id="club-invite-heading">Invite a player</h3>
        <div className="club-actions">
          <button type="button" disabled={busy} onClick={invite}>
            {club.invite_expires_at ? "Replace invite link" : "Create invite link"}
          </button>
          {club.invite_expires_at && <button type="button" className="secondary-button" disabled={busy}
            onClick={revoke}>Revoke invite link</button>}
        </div>
        {club.invite_expires_at && <p>One-use link expires <time dateTime={club.invite_expires_at}>
          {localDate.format(new Date(club.invite_expires_at))}
        </time>.</p>}
        {link && club.invite_expires_at && <div className="club-inline-form">
          <label>Invite link<input value={link} readOnly onFocus={(event) => event.currentTarget.select()} /></label>
          <button type="button" className="secondary-button" onClick={() => {
            void navigator.clipboard.writeText(link).then(() => setStatus("Invite link copied."))
              .catch(() => setProblem("Select and copy the invite link."));
          }}>Copy invite link</button>
        </div>}
      </section>}
      <section className="club-section" aria-labelledby="club-nights-heading">
        <div className="club-actions">
          <h3 id="club-nights-heading">Online game nights</h3>
          {manager && !night && <button type="button" className="secondary-button" disabled={busy}
            onClick={() => setNight(emptyNight)}>Schedule game night</button>}
        </div>
        {manager && night && <form className="club-form" onSubmit={(event) => saveNight(event)}>
          <label>Game night title<input required value={night.title} maxLength={100} disabled={busy}
            onChange={(event) => setNight({ ...night, title: event.target.value })} /></label>
          <label>Starts (local time)<input required type="datetime-local" value={night.starts} disabled={busy}
            onChange={(event) => setNight({ ...night, starts: event.target.value })} /></label>
          <label>Game night notes<textarea rows={2} value={night.notes} maxLength={500} disabled={busy}
            onChange={(event) => setNight({ ...night, notes: event.target.value })} /></label>
          <div className="club-actions">
            <button type="submit" disabled={busy || !night.starts || !night.title.trim()}>Save game night</button>
            <button type="button" className="secondary-button" disabled={busy} onClick={() => setNight(undefined)}>
              Discard changes
            </button>
          </div>
        </form>}
        {!club.nights.length && <p>No game nights scheduled.</p>}
        {!!club.nights.length && <ul className="club-list">
          {club.nights.map((event) => <li key={event.id}>
            <div>
              <strong>{event.title}</strong>
              <p><time dateTime={event.starts_at}>{localDate.format(new Date(event.starts_at))}</time>
                {event.cancelled_at && " · Cancelled"}</p>
              {event.notes && <p className="club-note">{event.notes}</p>}
            </div>
            {manager && !event.cancelled_at && <div className="club-actions">
              <button type="button" className="secondary-button" aria-label={"Edit " + event.title}
                disabled={busy} onClick={() => setNight({
                  id: event.id, title: event.title, starts: localInput(new Date(event.starts_at)), notes: event.notes,
                })}>Edit</button>
              <button type="button" className="link-button" aria-label={"Cancel " + event.title} disabled={busy}
                onClick={() => {
                  if (window.confirm("Cancel " + event.title + "?")) void update(async () => {
                    await request(path + "/nights/" + event.id, { method: "DELETE" });
                    if (night?.id === event.id) setNight(undefined);
                  }, "Game night cancelled.");
                }}>Cancel game night</button>
            </div>}
          </li>)}
        </ul>}
      </section>
      <ClubStandings key={clubId} clubId={clubId} />
      <section className="club-section" aria-labelledby="club-members-heading">
        <h3 id="club-members-heading">Members</h3>
        <ul className="club-list">
          {club.members.map((member) => <li key={member.id ?? "owner"}>
            <span>{member.display_name} · {roleLabels[member.role]}</span>
            {owner && member.id && <div className="club-actions">
              <select aria-label={"Role for " + member.display_name} value={member.role} disabled={busy}
                onChange={(event) => {
                  const role = event.target.value === "moderator" ? "moderator" : "member";
                  void update(async () => {
                    await request(path + "/members/" + member.id, { method: "PUT", body: JSON.stringify({ role }) });
                  }, "Club role updated.");
                }}>
                <option value="member">Member</option>
                <option value="moderator">Moderator</option>
              </select>
              <button type="button" className="link-button" aria-label={"Remove " + member.display_name} disabled={busy}
                onClick={() => {
                  if (window.confirm("Remove " + member.display_name + " from the club?")) void update(async () => {
                    await request(path + "/members/" + member.id, { method: "DELETE" });
                  }, "Club member removed.");
                }}>Remove</button>
            </div>}
          </li>)}
        </ul>
        {!owner && <button type="button" className="link-button" disabled={busy} onClick={() => void leave()}>Leave club</button>}
      </section>
    </>}
  </section>;
}
