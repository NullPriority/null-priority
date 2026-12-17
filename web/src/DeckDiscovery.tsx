import { useEffect, useMemo, useRef, useState } from "react";

import { ApiError, api, request, type FollowedDeck, type PublicDeckDetailResponse, type PublicDeckSnapshot, type SavedDeck } from "./api";
import { DeckCardArtwork, useDeckArtworkCache, type DeckArtworkCache, type SharedArtworkFace } from "./DeckCardArtwork";
import { DeckPrimerReader } from "./DeckPrimer";
import { DeckEditor, deckEditorText } from "./DeckEditor";
import { DeckExport } from "./DeckExport";
import { DeckWorkspaceOverview } from "./DeckWorkspaceOverview";
import { deckFormatLabel } from "./DeckWorkspace";
import "./deck-discovery.css";

const publicationLabels = { curated: "Curated list", challenge: "Challenge list" };
const revisionDateFormat = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium", timeStyle: "medium", timeZone: "UTC",
});

function PublicDeckArtwork({ faces, cache }: { faces: SharedArtworkFace[]; cache: DeckArtworkCache }) {
  const [open, setOpen] = useState(false);
  if (!faces.length) return null;
  return <details className="deck-discovery-artwork" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Shared artwork ({faces.length})</summary>
    {open && <div className="deck-discovery-artwork-grid">
      {faces.map((face) => <figure key={face.image_url}>
        <DeckCardArtwork source={face} cache={cache} label={face.name} lazy />
        <figcaption>{face.name}</figcaption>
      </figure>)}
    </div>}
  </details>;
}

export function PublicDeckDetail({ deckId, followedId, onCopy, onFollow, onPlay }: {
  deckId: string; followedId?: string;
  onCopy: (deck: SavedDeck) => void;
  onFollow: () => void;
  onPlay: (entry: FollowedDeck, fromLikes?: boolean) => Promise<void>;
}) {
  const [detail, setDetail] = useState<PublicDeckDetailResponse>();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState<"copy" | "follow" | "like" | "export" | "play">();
  const [notice, setNotice] = useState("");
  const [revisionId, setRevisionId] = useState("");
  const [historical, setHistorical] = useState<PublicDeckSnapshot>();
  const [shared, setShared] = useState<{ deckId: string; faces: SharedArtworkFace[] }>();
  const pending = useRef(false);
  const artworkCache = useDeckArtworkCache();
  const deck = detail?.deck;
  const available = detail?.deck ? detail : undefined;
  const following = detail?.following ?? false;
  const liked = available?.liked ?? false;
  const canSave = Boolean(available?.can_follow && !available.is_owner);
  const lineageId = available?.followed_id ?? followedId ?? available?.liked_id;
  const historicalPath = following && lineageId && revisionId && revisionId !== deck?.id
    ? "/api/v1/me/deck-follows/" + encodeURIComponent(lineageId) + "/revisions/" + encodeURIComponent(revisionId)
    : undefined;
  const display = historicalPath ? historical?.deck.id === revisionId ? historical : undefined : available;
  const selected = display?.deck;
  const artworkDeckId = historicalPath ? undefined : selected?.id;
  const sharedFaces = artworkDeckId === shared?.deckId ? shared?.faces : undefined;
  const entries = useMemo(() => selected?.entries.map((entry) => ({ ...entry, tags: [] })) ?? [], [selected]);
  const details = display?.card_details ?? {};
  const date = selected?.saved_at ? new Date(selected.saved_at) : undefined;
  const savedAt = date && Number.isFinite(date.getTime()) ? revisionDateFormat.format(date) : undefined;

  useEffect(() => {
    const controller = new AbortController();
    void api.publicDeck(deckId, controller.signal).then((response) => {
      if (!controller.signal.aborted) setDetail(response);
    }).catch((error) => {
      if (!controller.signal.aborted) {
        setProblem(error instanceof ApiError && error.status === 404
          ? "This deck is no longer public." : "Couldn’t open this public deck.");
      }
    });
    return () => controller.abort();
  }, [deckId]);

  useEffect(() => {
    if (!historicalPath) return;
    const controller = new AbortController();
    void request<PublicDeckSnapshot>(historicalPath, { cache: "no-store", signal: controller.signal }).then((snapshot) => {
      if (!controller.signal.aborted) setHistorical(snapshot);
    }).catch(() => {
      if (!controller.signal.aborted) {
        setProblem("This followed revision is no longer available.");
        setRevisionId("");
      }
    });
    return () => controller.abort();
  }, [historicalPath]);

  useEffect(() => {
    if (!artworkDeckId) return;
    const controller = new AbortController();
    void request<{ faces: SharedArtworkFace[] }>("/api/v1/public/decks/" + encodeURIComponent(artworkDeckId) + "/artwork",
      { signal: controller.signal }).then(({ faces }) => {
      if (!controller.signal.aborted) setShared({ deckId: artworkDeckId, faces });
    }).catch(() => {
      if (!controller.signal.aborted) setShared({ deckId: artworkDeckId, faces: [] });
    });
    return () => controller.abort();
  }, [artworkDeckId]);

  async function addCopy() {
    if (pending.current || !selected) return;
    pending.current = true;
    setBusy("copy");
    setProblem("");
    try {
      const copy = historicalPath
        ? await request<{ deck: SavedDeck }>(historicalPath + "/copy", { method: "POST" })
        : await api.copyPublicDeck(selected.id);
      onCopy(copy.deck);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        setRevisionId("");
        setDetail(following ? { deck: null, following: true } : undefined);
        setProblem(historicalPath ? "This followed revision is no longer available." : "This deck is no longer public.");
      } else {
        setProblem("Couldn’t save a copy. Try again.");
      }
    } finally {
      pending.current = false;
      setBusy(undefined);
    }
  }

  async function updateReaction(kind: "follow" | "like") {
    if (pending.current || (!canSave && !(kind === "follow" && following))) return;
    pending.current = true;
    setBusy(kind);
    setProblem("");
    const currentId = deck?.id ?? deckId;
    try {
      if (kind === "like") await api.setPublicDeckLike(currentId, !liked);
      else await api.setPublicDeckFollow(currentId, !following);
      setRevisionId("");
      setDetail(await api.publicDeck(currentId));
      onFollow();
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        setDetail(undefined);
        setProblem("This deck is no longer public.");
      } else {
        setProblem("Couldn’t update this " + kind + ". Try again.");
      }
    } finally {
      pending.current = false;
      setBusy(undefined);
    }
  }

  async function playFollowed() {
    if (pending.current || !lineageId || !deck) return;
    pending.current = true;
    setBusy("play");
    setProblem("");
    try {
      await onPlay({ id: lineageId, deck }, !following && liked);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn’t create the table.");
    } finally {
      pending.current = false;
      setBusy(undefined);
    }
  }

  async function downloadRevision() {
    if (pending.current || !deck) return;
    pending.current = true;
    setBusy("export");
    setProblem("");
    try {
      const response = await fetch("/api/v1/public/decks/" + encodeURIComponent(deck.id) + "/export", { cache: "no-store" });
      if (response.status === 404) {
        setProblem("This deck revision is no longer public. Reopen the deck to see its current revision.");
        return;
      }
      if (response.status === 413) {
        setProblem("This revision exceeds the portable deck file size limit.");
        return;
      }
      if (!response.ok) throw new Error("Couldn’t download this revision.");
      const url = URL.createObjectURL(await response.blob());
      const file = document.createElement("a");
      file.href = url;
      file.download = "null-priority-deck-" + deck.id + ".json";
      file.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch {
      setProblem("Couldn’t export this deck. Try again.");
    } finally {
      pending.current = false;
      setBusy(undefined);
    }
  }

  async function copyMoxfieldList() {
    setProblem("");
    setNotice("");
    try {
      await navigator.clipboard.writeText(deckEditorText(entries, { moxfield: true }));
      setNotice("Decklist copied.");
    } catch {
      setProblem("Couldn’t copy the decklist.");
    }
  }

  return <section className="panel deck-workspace deck-discovery" aria-labelledby="public-deck-title">
    <header className="deck-workspace-header">
      <div className="deck-workspace-heading">
        <div>
          <h2 id="public-deck-title">{selected?.name ?? deck?.name ?? "Public deck"}</h2>
          {deck && <span className="deck-workspace-revision">{deckFormatLabel(selected?.format ?? deck.format)} · Public deck · Read-only</span>}
        </div>
        <a className="deck-workspace-library-link" href="#/decks/discover">Back to Discover</a>
      </div>
      {deck && <div className="deck-public-meta">
        {savedAt && selected && <span>Revision saved <time dateTime={selected.saved_at} title={selected.saved_at}>{savedAt} UTC</time></span>}
        {available && <span>
          {available.follower_count} {available.follower_count === 1 ? "follower" : "followers"}
          {" · "}{available.like_count ?? 0} {available.like_count === 1 ? "like" : "likes"}
          {available.viewer_count !== undefined && <>
            {" · "}{available.viewer_count} unique {available.viewer_count === 1 ? "viewer" : "viewers"}
          </>}
        </span>}
      </div>}
      {(deck || following) && <div className="deck-public-actions">
        {canSave && <button type="button" disabled={busy !== undefined || !selected}
          aria-describedby="public-deck-copy-help" onClick={() => void addCopy()}>
          {busy === "copy" ? "Adding deck…" : "Add to Saved decks"}
        </button>}
        {canSave && <button type="button" className="secondary-button deck-like-button" aria-pressed={liked}
          disabled={busy !== undefined} onClick={() => void updateReaction("like")}>
          <span aria-hidden="true">{liked ? "♥" : "♡"}</span> {liked ? "Unlike" : "Like"}
        </button>}
        {(canSave || following) && <button type="button" className="secondary-button" disabled={busy !== undefined}
          onClick={() => void updateReaction("follow")}>{following ? "Unfollow" : "Follow"}</button>}
        {(following || liked) && lineageId && deck && (!deck.format || deck.format === "commander") && !historicalPath && <button type="button" className="secondary-button"
          disabled={busy !== undefined} onClick={() => void playFollowed()}>
          {busy === "play" ? "Opening table…" : following ? "Play followed deck" : "Play liked deck"}
        </button>}
        {selected && entries.length > 0 && <DeckExport title={selected.name} entries={entries} details={details}
          key={selected.id} includeJson={false} artwork={artworkDeckId ? { deckId: artworkDeckId, kind: "public" } : undefined}
          extraActions={<>
            <button type="button" className="secondary-button" onClick={() => void copyMoxfieldList()}>Copy for Moxfield</button>
            {!historicalPath && <button type="button" className="secondary-button" disabled={busy !== undefined}
              onClick={() => void downloadRevision()}>{busy === "export" ? "Exporting…" : "Download deck file"}</button>}
          </>} />}
      </div>}
      {canSave && <p className="deck-public-help" id="public-deck-copy-help">
        Add to Saved decks to edit your own private copy. {!following && "Following also likes this deck. You can change either later."}
      </p>}
      {following && deck && (available?.revisions?.length ?? 0) > 1 && <label className="deck-public-revisions">
        Deck revision
        <select value={revisionId || deck.id} onChange={(event) => {
          setProblem("");
          setNotice("");
          setHistorical(undefined);
          setRevisionId(event.target.value === deck.id ? "" : event.target.value);
        }}>
          {available?.revisions?.map((row) => <option key={row.id} value={row.id}>
            {row.id === deck.id ? "Latest · " : ""}Revision {row.revision} · {row.name}
          </option>)}
        </select>
      </label>}
    </header>
    {problem && <p className="error-banner" role="alert">{problem}</p>}
    {notice && <p role="status">{notice}</p>}
    {!problem && !detail && <p role="status">Loading deck…</p>}
    {!problem && detail?.deck === null && <p role="status">This deck is no longer public.</p>}
    {!problem && historicalPath && !selected && <p role="status">Loading deck revision…</p>}
    {selected && <>
      {selected.publication && <section className="deck-discovery-board" aria-label="Creator notes">
        <h3>{publicationLabels[selected.publication.kind]}</h3>
        {selected.publication.note && <p className="deck-public-creator-note">{selected.publication.note}</p>}
      </section>}
      <div className="deck-workspace-content" data-overview={entries.length > 0}>
        <DeckEditor key={selected.id} entries={entries} cardRefs={{}} cardDetails={details} sharedArtwork={sharedFaces}
          sharedArtworkCache={artworkCache} artworkPending={Boolean(artworkDeckId && !sharedFaces)} browseControls />
        {entries.length > 0 && <DeckWorkspaceOverview entries={entries} details={details} />}
      </div>
      {selected.primer?.trim() && <details className="deck-primer-panel" open>
        <summary>Deck primer</summary>
        <DeckPrimerReader markdown={selected.primer} />
      </details>}
      {sharedFaces && <PublicDeckArtwork key={selected.id} faces={sharedFaces} cache={artworkCache} />}
    </>}
  </section>;
}
