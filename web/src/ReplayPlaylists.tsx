import { useEffect, useState, type FormEvent } from "react";
import { api, errorMessage, request } from "./api";
import { parseLobbyRoute } from "./lobbyRoutes";
import { copyTextToClipboard } from "./clipboard";
import "./replay-playlists.css";

type ChapterReference = { game_id: string; chapter_id: string };
type DraftEntry = ChapterReference & { note: string; label?: string; available?: boolean };
type PlaylistSummary = { id: string; title: string; revision: number; shared_revision: number | null };
type Playlist = PlaylistSummary & { entries: DraftEntry[] };
type Editor = Omit<Playlist, "id"> & { id?: string };
type SharedEntry = ({ kind: "chapter"; label: string; note: string } & ChapterReference) | { kind: "watch"; game_id: string };
type SharedPlaylist = { title: string; entries: SharedEntry[] };

const draftPath = "/api/v1/me/replay-playlists";
const sharedPath = "/api/v1/replay-playlists/open-shared";

function blankEditor(): Editor {
  return { title: "", revision: 0, shared_revision: null, entries: [] };
}

function chapterHref(reference: ChapterReference): string {
  return "/?view=replay#/replay/" + reference.game_id + "/" + reference.chapter_id;
}

function readChapterLink(input: string): ChapterReference | null {
  try {
    const target = new URL(input.trim(), window.location.origin);
    if (target.origin !== window.location.origin || target.pathname !== "/" || target.username || target.password) return null;
    const route = parseLobbyRoute(target.hash);
    return route.kind === "replay-chapter" ? { game_id: route.gameId, chapter_id: route.chapterId } : null;
  } catch {
    return null;
  }
}

export function ReplayPlaylists({ chapterLink, compact = false }: { chapterLink?: string; compact?: boolean }) {
  const [editing, setEditing] = useState(!compact || !!chapterLink);
  const [summaries, setSummaries] = useState<PlaylistSummary[]>();
  const [editor, setEditor] = useState<Editor>(blankEditor);
  const [link, setLink] = useState(chapterLink ?? "");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const [sharedLink, setSharedLink] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    request<{ playlists: PlaylistSummary[] }>(draftPath, { signal: controller.signal }).then(({ playlists }) => {
      if (!controller.signal.aborted) setSummaries(current => current
        ? [...current, ...playlists.filter(item => !current.some(known => known.id === item.id))] : playlists);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setProblem(errorMessage(error, "Couldn’t load playlists."));
    });
    return () => controller.abort();
  }, []);

  async function run(operation: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setProblem("");
    setNotice("");
    try {
      await operation();
    } catch (error) {
      setProblem(errorMessage(error, "Couldn’t update the playlist."));
    } finally {
      setBusy(false);
    }
  }

  function updateSummary(item: Playlist) {
    const { id, title, revision, shared_revision } = item;
    setSummaries(current => [{ id, title, revision, shared_revision }, ...(current ?? []).filter(row => row.id !== id)]);
  }

  function useSaved(item: Playlist) {
    setEditor(item);
    setDirty(false);
    updateSummary(item);
  }

  function edit(change: Partial<Pick<Editor, "entries" | "title">>) {
    setEditor(current => ({ ...current, ...change }));
    setDirty(true);
    setNotice("");
  }

  function addChapter() {
    setProblem("");
    const chapter = readChapterLink(link);
    if (!chapter) {
      setProblem("Paste a replay chapter link from this site.");
      return;
    }
    edit({ entries: [...editor.entries, { ...chapter, note: "" }] });
    setLink("");
  }

  function move(index: number, direction: -1 | 1) {
    const entries = [...editor.entries];
    const next = index + direction;
    [entries[index], entries[next]] = [entries[next], entries[index]];
    edit({ entries });
  }

  function save(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      const { id, revision, title, entries } = editor;
      const body = { title, entries: entries.map(({ game_id, chapter_id, note }) => ({ game_id, chapter_id, note })) };
      const saved = await request<Playlist>(id ? draftPath + "/" + id : draftPath, {
        method: id ? "PUT" : "POST", body: JSON.stringify(id ? { ...body, revision } : body),
      });
      useSaved(saved);
      setNotice("Playlist saved.");
    });
  }

  function share() {
    void run(async () => {
      const data = await request<{ playlist: Playlist; token: string }>(draftPath + "/" + editor.id + "/share", {
        method: "POST", body: JSON.stringify({ revision: editor.revision }),
      });
      useSaved(data.playlist);
      setSharedLink(new URL("/?view=replay#/replay-playlists/shared/" + data.token, window.location.origin).href);
      setNotice("Share link created.");
    });
  }

  function revoke() {
    void run(async () => {
      const saved = await request<Playlist>(draftPath + "/" + editor.id + "/share", {
        method: "DELETE", body: JSON.stringify({ revision: editor.revision }),
      });
      updateSummary(saved);
      setEditor(current => ({ ...current, revision: saved.revision, shared_revision: null }));
      setSharedLink("");
      setNotice("Sharing stopped.");
    });
  }

  return <section className="panel replay-playlists" aria-labelledby="replay-playlists-title">
    <h2 id="replay-playlists-title">Replay playlists</h2>
    <div className="replay-playlists-actions">
      <button type="button" className="quiet-button" disabled={busy || dirty} onClick={() => {
        setEditing(true); setEditor(blankEditor()); setSharedLink(""); setProblem(""); setNotice("");
      }}>New playlist</button>
      {summaries?.map(item => <button key={item.id} type="button" className="quiet-button" disabled={busy || dirty}
        aria-pressed={item.id === editor.id} onClick={() => void run(async () => {
          useSaved(await request<Playlist>(draftPath + "/" + item.id));
          setEditing(true);
          setSharedLink("");
        })}>{item.title}{compact && <small> · {item.shared_revision === null ? "Private" :
          item.shared_revision === item.revision ? "Shared" : "Earlier version shared"}</small>}</button>)}
    </div>
    {!summaries && !problem && <p role="status">Loading playlists…</p>}
    {!editing && summaries?.length === 0 && <p>Save moments from your games. Start a playlist, then paste a chapter link from a replay.</p>}
    {editing && <form className="stack-form" onSubmit={save}>
      {compact && <p>Open a replay and copy a chapter link to add it here.</p>}
      <label>Playlist title<input required maxLength={120} value={editor.title} disabled={busy}
        onChange={event => edit({ title: event.target.value })} /></label>
      <div className="replay-playlists-add">
        <label>Chapter link<input value={link} maxLength={600} spellCheck={false} autoComplete="off" disabled={busy}
          onChange={event => setLink(event.target.value)} /></label>
        <button type="button" className="quiet-button" disabled={busy || !link.trim() || editor.entries.length === 24}
          onClick={addChapter}>Add chapter</button>
      </div>
      {editor.entries.length > 0 && <ol className="replay-playlist-entries">
        {editor.entries.map((chapter, index) => <li key={index}>
          {chapter.available ? <a href={chapterHref(chapter)}>{chapter.label}</a>
            : <strong>{chapter.available === false ? "Chapter unavailable" : "New chapter"}</strong>}
          {chapter.chapter_id.startsWith("bookmark-") && <small>Private bookmark</small>}
          <label>Annotation {index + 1}<textarea value={chapter.note} rows={2} maxLength={800} disabled={busy}
            onChange={event => edit({ entries: editor.entries.map((entry, position) => position === index
              ? { ...entry, note: event.target.value } : entry) })} /></label>
          <div className="replay-playlists-actions">
            <button type="button" className="quiet-button" disabled={busy || index === 0}
              aria-label={"Move chapter " + (index + 1) + " up"} onClick={() => move(index, -1)}>Move up</button>
            <button type="button" className="quiet-button" disabled={busy || index === editor.entries.length - 1}
              aria-label={"Move chapter " + (index + 1) + " down"} onClick={() => move(index, 1)}>Move down</button>
            <button type="button" className="quiet-button" disabled={busy}
              aria-label={"Remove chapter " + (index + 1)} onClick={() => edit({ entries: editor.entries.filter((_, position) => position !== index) })}>
              Remove
            </button>
          </div>
        </li>)}
      </ol>}
      <div className="replay-playlists-actions">
        <button type="submit" disabled={busy || !editor.title.trim() || (!dirty && Boolean(editor.id))}>Save playlist</button>
        {dirty && <button type="button" className="quiet-button" disabled={busy} onClick={() => void run(async () => {
          if (editor.id) useSaved(await request<Playlist>(draftPath + "/" + editor.id));
          else { setEditor(blankEditor()); setDirty(false); }
        })}>Discard edits</button>}
      </div>
    </form>}
    {editor.id && <section className="stack-form" aria-label="Playlist sharing">
      <p>Share a saved snapshot of released public chapters. Signed-in viewers use the normal public spectator access.</p>
      {editor.shared_revision !== null && editor.shared_revision !== editor.revision &&
        <p>The current share still shows its published version.</p>}
      <div className="replay-playlists-actions">
        <button type="button" className="secondary-button" disabled={busy || dirty || !editor.entries.length}
          onClick={share}>{editor.shared_revision === null ? "Create share link" : "Replace share link"}</button>
        {editor.shared_revision !== null && <button type="button" className="quiet-button" disabled={busy}
          onClick={revoke}>Stop sharing</button>}
      </div>
      {sharedLink && <div className="replay-playlists-add">
        <label>Share link<input value={sharedLink} readOnly /></label>
        <button type="button" className="quiet-button" disabled={busy} onClick={() => void run(async () => {
          if (!(await copyTextToClipboard(sharedLink))) throw new Error("Could not copy share link.");
          setNotice("Share link copied.");
        })}>Copy share link</button>
      </div>}
    </section>}
    {notice && <p role="status">{notice}</p>}
    {problem && <p role="alert">{problem}</p>}
  </section>;
}

function readShared(token: string, signal?: AbortSignal): Promise<SharedPlaylist> {
  return request<SharedPlaylist>(sharedPath, { method: "POST", body: JSON.stringify({ token }), signal });
}

export function SharedReplayPlaylist({ token }: { token: string }) {
  const [playlist, setPlaylist] = useState<SharedPlaylist>();
  const [problem, setProblem] = useState("");
  const [opening, setOpening] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    readShared(token, controller.signal).then(value => {
      if (!controller.signal.aborted) setPlaylist(value);
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setProblem(errorMessage(error, "Couldn’t open this playlist."));
    });
    return () => controller.abort();
  }, [token]);

  async function watch(gameId: string) {
    setOpening(true);
    setProblem("");
    try {
      await api.watchPublicGame(gameId);
      setPlaylist(await readShared(token));
    } catch (error) {
      setProblem(errorMessage(error, "Couldn’t open this public replay."));
    } finally {
      setOpening(false);
    }
  }

  return <section className="panel replay-playlists" aria-labelledby="shared-replay-playlist-title">
    <h2 id="shared-replay-playlist-title">{playlist?.title ?? "Shared replay playlist"}</h2>
    {!playlist && !problem && <p role="status">Opening playlist…</p>}
    {playlist && <ol className="replay-playlist-entries">
      {playlist.entries.map((entry, index) => <li key={index}>
        {entry.kind === "chapter" ? <>
          <a href={chapterHref(entry)}>{entry.label}</a>
          {entry.note && <p className="replay-playlist-note">{entry.note}</p>}
        </> : <button type="button" className="quiet-button" disabled={opening} onClick={() => void watch(entry.game_id)}>
          {opening ? "Opening replay…" : "Open public replay"}
        </button>}
      </li>)}
    </ol>}
    {problem && <p role="alert">{problem}</p>}
  </section>;
}
