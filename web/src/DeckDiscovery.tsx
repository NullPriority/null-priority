import { type FormEvent, useEffect, useRef, useState } from "react";

import { ApiError, api, request, type DeckBoard, type PublicDeckDetailResponse, type PublicDeckSummary } from "./api";
import { ArtworkCardFace, type ArtworkFace } from "./ArtworkCardFace";
import type { ArtworkFrameSpec } from "./artwork-frame";
import { DeckPrimerReader } from "./DeckPrimer";
import "./deck-discovery.css";

const boards: { id: DeckBoard; title: string }[] = [
  { id: "commander", title: "Commander" },
  { id: "mainboard", title: "Mainboard" },
  { id: "sideboard", title: "Sideboard" },
  { id: "companion", title: "Companion" },
  { id: "maybeboard", title: "Maybeboard" },
  { id: "tokens", title: "Tokens" },
];

type SearchResult = { decks: PublicDeckSummary[]; has_more: boolean };
type PublicArtworkFace = { name: string; image_url: string; card?: ArtworkFace; frame?: ArtworkFrameSpec };

const publicationLabels = { curated: "Curated list", challenge: "Challenge list" };
const revisionDateFormat = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium", timeStyle: "medium", timeZone: "UTC",
});

export function DeckDiscovery({ deckId }: { deckId?: string }) {
  const [input, setInput] = useState("");
  const [criteria, setCriteria] = useState({ query: "", page: 1 });
  const [result, setResult] = useState<SearchResult>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    if (deckId) return;
    const controller = new AbortController();
    setResult(undefined);
    setProblem("");
    void api.publicDecks(criteria.query, criteria.page, controller.signal).then((response) => {
      if (!controller.signal.aborted) setResult(response);
    }).catch(() => {
      if (!controller.signal.aborted) setProblem("Couldn’t load public decks. Try searching again.");
    });
    return () => controller.abort();
  }, [criteria, deckId]);

  function search(event: FormEvent) {
    event.preventDefault();
    setCriteria({ query: input.trim(), page: 1 });
  }

  if (deckId) return <PublicDeckDetail key={deckId} deckId={deckId} />;

  return <section className="panel deck-discovery" aria-labelledby="deck-discovery-title">
    <a className="deck-discovery-back" href="#/decks">Back to Decks</a>
    <h2 id="deck-discovery-title">Public decks</h2>
    <form className="deck-discovery-search" onSubmit={search} role="search" aria-label="Public decks">
      <label>Deck name or commander
        <input type="search" value={input} maxLength={200}
          onChange={(event) => setInput(event.target.value)} />
      </label>
      <button type="submit">Search</button>
    </form>
    {problem && <p className="error-banner" role="alert">{problem}</p>}
    {!problem && !result && <p role="status">Loading public decks…</p>}
    {result?.decks.length === 0 && <p role="status">
      {criteria.query ? "No public decks match your search." : "There are no public decks yet."}
    </p>}
    {result && result.decks.length > 0 && <ul className="deck-discovery-results">
      {result.decks.map((deck) => <li key={deck.id}>
        <a href={"#/decks/" + deck.id}>{deck.name}</a>
        <p>{deck.commanders.join(" and ") || "Commander not selected"}
          {deck.publication_kind && <> · <span>{publicationLabels[deck.publication_kind]}</span></>}
        </p>
      </li>)}
    </ul>}
    {result && (criteria.page > 1 || result.has_more) && <div className="deck-discovery-pagination">
      <button type="button" className="secondary-button" disabled={criteria.page === 1}
        onClick={() => setCriteria({ ...criteria, page: criteria.page - 1 })}>Previous page</button>
      <span>Page {criteria.page}</span>
      <button type="button" className="secondary-button" disabled={!result.has_more}
        onClick={() => setCriteria({ ...criteria, page: criteria.page + 1 })}>Next page</button>
    </div>}
  </section>;
}

function PublicDeckArtwork({ deckId }: { deckId: string }) {
  const [faces, setFaces] = useState<PublicArtworkFace[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    void request<{ faces: PublicArtworkFace[] }>("/api/v1/public/decks/" + encodeURIComponent(deckId) + "/artwork",
      { signal: controller.signal }).then((result) => {
      if (!controller.signal.aborted) setFaces(result.faces);
    }).catch(() => {
      if (!controller.signal.aborted) setFaces([]);
    });
    return () => controller.abort();
  }, [deckId]);

  return faces.length > 0 && <details className="deck-discovery-artwork">
    <summary>Shared artwork ({faces.length})</summary>
    <div className="deck-discovery-artwork-grid">
      {faces.map((face) => <figure key={face.image_url}>
        {face.card
          ? <ArtworkCardFace face={face.card} src={face.image_url} frameSpec={face.frame}
            onError={() => setFaces((current) => current.filter((row) => row.image_url !== face.image_url))} />
          : <img src={face.image_url} alt={face.name + " artwork"} loading="lazy"
            onError={() => setFaces((current) => current.filter((row) => row.image_url !== face.image_url))} />}
        <figcaption>{face.name}</figcaption>
      </figure>)}
    </div>
  </details>;
}

function PublicDeckDetail({ deckId }: { deckId: string }) {
  const [detail, setDetail] = useState<PublicDeckDetailResponse>();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState<"copy" | "follow" | "export">();
  const [added, setAdded] = useState(false);
  const pending = useRef(false);
  const deck = detail?.deck;
  const available = detail?.deck ? detail : undefined;
  const following = detail?.following ?? false;
  const canSave = Boolean(available?.can_follow && !available.is_owner);
  const date = deck?.saved_at ? new Date(deck.saved_at) : undefined;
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

  async function addCopy() {
    if (pending.current || added || !deck) return;
    pending.current = true;
    setBusy("copy");
    setProblem("");
    try {
      await api.copyPublicDeck(deck.id);
      setAdded(true);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        setDetail(following ? { deck: null, following: true } : undefined);
        setProblem("This deck is no longer public.");
      } else {
        setProblem("Couldn’t save a copy. Try again.");
      }
    } finally {
      pending.current = false;
      setBusy(undefined);
    }
  }

  async function updateFollow() {
    if (pending.current || (!canSave && !following)) return;
    pending.current = true;
    setBusy("follow");
    setProblem("");
    const currentId = deck?.id ?? deckId;
    const shouldFollow = !following;
    try {
      await api.setPublicDeckFollow(currentId, shouldFollow);
      setDetail(await api.publicDeck(currentId));
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        setDetail(undefined);
        setProblem("This deck is no longer public.");
      } else {
        setProblem("Couldn’t update this follow. Try again.");
      }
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
      setProblem("Couldn’t download this revision. Try again.");
    } finally {
      pending.current = false;
      setBusy(undefined);
    }
  }

  return <section className="panel deck-discovery" aria-labelledby="public-deck-title">
    <a className="deck-discovery-back" href="#/decks/discover">Back to public decks</a>
    <h2 id="public-deck-title">{deck?.name ?? "Public deck"}</h2>
    {problem && <p className="error-banner" role="alert">{problem}</p>}
    {!problem && !detail && <p role="status">Loading deck…</p>}
    {!problem && detail?.deck === null && <p role="status">This deck is no longer public.</p>}
    {deck?.publication && <section className="deck-discovery-board" aria-label="Creator notes">
      <h3>{publicationLabels[deck.publication.kind]}</h3>
      {deck.publication.note && <p style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{deck.publication.note}</p>}
    </section>}
    {savedAt && deck && <p>Revision saved <time dateTime={deck.saved_at} title={deck.saved_at}>{savedAt} UTC</time></p>}
    {available && <p className="deck-discovery-counts">
      {available.follower_count} {available.follower_count === 1 ? "follower" : "followers"}
      {available.viewer_count !== undefined && <>
        {" · "}{available.viewer_count} unique {available.viewer_count === 1 ? "viewer" : "viewers"}
      </>}
    </p>}
    {(canSave || following) && <div className="deck-discovery-copy">
      <button type="button" className="secondary-button" disabled={busy !== undefined}
        onClick={() => void updateFollow()}>{following ? "Unfollow" : "Follow"}</button>
      {canSave && <p>{following ? "This deck is in your Followed decks." : "Follow to keep up with public updates."}</p>}
    </div>}
    {canSave && <div className="deck-discovery-copy">
      <button type="button" disabled={busy !== undefined || added} aria-describedby="public-deck-copy-help"
        onClick={() => void addCopy()}>{busy === "copy" ? "Adding deck…" : "Add to Saved decks"}</button>
      {added ? <p id="public-deck-copy-help" role="status">
        Private copy added. <a href="#/decks/owned">Go to Saved decks</a>
      </p> : <p id="public-deck-copy-help">Saves an independent private copy you can edit.</p>}
    </div>}
    {deck && <>
      <div className="deck-discovery-copy">
        <button type="button" className="secondary-button" disabled={busy !== undefined}
          onClick={() => void downloadRevision()}>{busy === "export" ? "Downloading…" : "Download this revision"}</button>
      </div>
      {deck.primer && <details className="deck-primer-panel">
        <summary>Deck primer</summary>
        <DeckPrimerReader markdown={deck.primer} />
      </details>}
      <PublicDeckArtwork key={deck.id} deckId={deck.id} />
      {deck.entries.length === 0 && <p>This draft has no cards yet.</p>}
      {boards.map(({ id, title }) => {
        const entries = deck.entries.filter((entry) => entry.board === id);
        if (!entries.length) return null;
        return <section className="deck-discovery-board" key={id} aria-labelledby={"public-deck-" + id}>
          <h3 id={"public-deck-" + id}>{title}</h3>
          <ul>{entries.map((entry, index) => {
            const printing = entry.printing;
            const edition = [printing?.set_code?.toUpperCase(), printing?.collector_number, printing?.language, printing?.finish]
              .filter(Boolean).join(" · ");
            return <li key={index}>
              <span>{entry.quantity} ×</span><span>{entry.name}{edition && <small>{edition}</small>}</span>
            </li>;
          })}</ul>
        </section>;
      })}
    </>}
  </section>;
}
