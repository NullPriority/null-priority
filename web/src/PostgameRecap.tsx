import { useEffect, useState } from "react";
import { request } from "./api";

type RecapSettings = {
  revision: number;
  published: boolean;
  host: boolean;
  seat: string | null;
  approved_deck: string | null;
  decks: Array<{ id: string; name: string }>;
};

type Recap = {
  format_profile: string;
  winner: string | null;
  draw: boolean;
  turns: number;
  published_at: string;
  highlights: Array<{ id: number; category: string; summary: string }>;
  decks: Array<{ seat: string; id: string; name: string }>;
};

function recapUrl(gameId: string) {
  return `/api/v1/games/${gameId}/recap`;
}

export function PostgameRecapControls({ gameId, onOpen }: { gameId: string; onOpen: () => void }) {
  const [expanded, setExpanded] = useState(false);
  const [settings, setSettings] = useState<RecapSettings>();
  const [selected, setSelected] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const base = recapUrl(gameId);
  const page = `#/recap/${gameId}`;

  useEffect(() => {
    if (!expanded) return;
    const abort = new AbortController();
    setProblem("");
    void request<RecapSettings>(base + "/settings", { signal: abort.signal }).then((data) => {
      if (abort.signal.aborted) return;
      setSettings(data);
      setSelected(data.decks.find((deck) => deck.id === data.approved_deck)?.id
        ?? (data.decks.length === 1 ? data.decks[0].id : ""));
    }).catch((error: unknown) => {
      if (!abort.signal.aborted) setProblem(error instanceof Error ? error.message : "Couldn’t load recap settings.");
    });
    return () => abort.abort();
  }, [base, expanded]);

  async function update(operation: "publication" | "deck", change: { published: boolean } | { deck_id: string | null }) {
    if (!settings || busy) return;
    setBusy(true);
    setProblem("");
    try {
      const next = await request<RecapSettings>(base + "/" + operation,
        { method: "PUT", body: JSON.stringify({ revision: settings.revision, ...change }) });
      setSettings(next);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn’t save the recap.");
    } finally {
      setBusy(false);
    }
  }

  return <details onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary>Postgame recap</summary>
    <div className="stack-form">
      {!settings && !problem && <p role="status">Loading recap settings…</p>}
      {settings?.host && <button type="button" className="secondary-button" disabled={busy}
        onClick={() => void update("publication", { published: !settings.published })}>
        {settings.published ? "Unpublish recap" : "Publish public recap"}
      </button>}
      {settings?.published && <a href={page} onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        window.location.hash = page;
        onOpen();
      }}>Open recap</a>}
      {settings?.seat && settings.decks.length > 0 && <label>Deck to link
        <select value={selected} disabled={busy} onChange={(event) => setSelected(event.target.value)}>
          <option value="">Choose a public deck</option>
          {settings.decks.map((deck) => <option key={deck.id} value={deck.id}>{deck.name}</option>)}
        </select>
      </label>}
      {settings?.seat && settings.decks.length > 0 && <button type="button" className="secondary-button"
        disabled={busy || !selected || settings.approved_deck === selected}
        onClick={() => void update("deck", { deck_id: selected })}>Link my deck</button>}
      {settings?.approved_deck && <button type="button" className="quiet-button" disabled={busy}
        onClick={() => void update("deck", { deck_id: null })}>Remove my deck link</button>}
      {problem && <p role="alert">{problem}</p>}
    </div>
  </details>;
}

export function PostgameRecapPage({ gameId }: { gameId: string }) {
  const [recap, setRecap] = useState<Recap>();
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const abort = new AbortController();
    void request<Recap>(recapUrl(gameId), { signal: abort.signal }).then((data) => {
      if (!abort.signal.aborted) setRecap(data);
    }).catch((error: unknown) => {
      if (!abort.signal.aborted) setProblem(error instanceof Error ? error.message : "Couldn’t open this recap.");
    });
    return () => abort.abort();
  }, [gameId]);

  return <section className="panel" aria-labelledby="recap-title">
    <h2 id="recap-title">{recap?.format_profile === "commander_duel" ? "Commander duel recap" : "Postgame recap"}</h2>
    {problem && <p role="alert">{problem}</p>}
    {!recap && !problem && <p role="status">Loading recap…</p>}
    {recap && <>
      <p><strong>{recap.draw ? "Draw" : `Seat ${recap.winner} won`}</strong> · {recap.turns} {recap.turns === 1 ? "turn" : "turns"}</p>
      <time dateTime={recap.published_at}>{new Date(recap.published_at).toLocaleDateString()}</time>
      {recap.highlights.length > 0 && <section aria-label="Notable plays">
        <h3>Notable plays</h3>
        <ol>{recap.highlights.map((play) => <li key={play.id}><small>{play.category}</small><p>{play.summary}</p></li>)}</ol>
      </section>}
      {recap.decks.length > 0 && <section aria-label="Player-approved decks">
        <h3>Player-approved decks</h3>
        <ul>{recap.decks.map((deck) => <li key={deck.seat}>Seat {deck.seat} · <a href={`#/decks/${deck.id}`}>{deck.name}</a></li>)}</ul>
      </section>}
    </>}
    <a href="#/public">Browse games</a>
  </section>;
}
