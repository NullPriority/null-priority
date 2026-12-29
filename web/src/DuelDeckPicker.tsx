import { useState } from "react";
import type { DeckTileData } from "./api";
import { DeckChoice } from "./deckLibrary/DeckChoice";
import { DuelImport } from "./DuelImport";
import { featured, fromLibrary, useCollection, type Pick, type Selection, type Source, type Starter } from "./duelDecks";
import styles from "./duel.module.css";

const sources: Source[] = ["Featured", "Discover", "My decks", "Import"];
function Tile({ pick, selected, choose, row }: {
  pick: Pick; selected?: string; choose: (pick: Pick) => void; row?: DeckTileData;
}) {
  const starter = pick.starter;
  const deck = row ?? { id: pick.key, name: pick.name, commanders: [pick.commander],
    commander_art: pick.art, bracket: starter?.bracket };
  return <DeckChoice deck={deck} selected={pick.key === selected} choose={() => choose(pick)}
    heading={starter && pick.commander.split(",")[0]} strategy={starter?.style} />;
}

type CollectionProps = {
  owner?: string; shared: boolean; selected?: string; choose: (value: Pick) => void;
};

function Collection({ owner, shared, selected, choose }: CollectionProps) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const { decks, more, problem, retry } = useCollection(shared, owner, query, page);
  if (!shared && !owner) return <div className={styles.message}>
    <strong>No profile in this browser yet</strong>
    <p>Use Discover or Import to play as a guest. To use decks you’ve saved, sign in from the home page.</p>
    <a href="#/">Back to home</a>
  </div>;
  return <>
    <label className={styles.search}>
      <input type="search" autoComplete="off" value={query} aria-label="Search decks"
        placeholder="Find a deck or commander" maxLength={120}
        onChange={event => { setQuery(event.target.value); setPage(0); }} />
    </label>
    {problem ? <div className={styles.message}><p role="alert">{problem}</p>
      <button type="button" onClick={retry}>Try again</button></div>
      : !decks ? <p role="status">Finding decks…</p>
      : !decks.length ? <p role="status">{query ? "No matching decks. Try a different search."
        : shared ? "No public decks here yet. Try a featured deck or import your own."
        : "No saved decks yet. Choose a featured deck or import your own."}</p>
      : <div className={styles.gallery}>
        {decks.map(row => <Tile key={row.id} row={row} pick={fromLibrary(row, shared)}
          selected={selected} choose={choose} />)}
      </div>}
    {(page > 0 || more) && <div className={styles.pages}>
      <button type="button" className="quiet-button" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
      <span>Page {page + 1}</span>
      <button type="button" className="quiet-button" disabled={!more} onClick={() => setPage(page + 1)}>Next</button>
    </div>}
  </>;
}

export function DuelDeckPicker({ owner, value, selected, catalog, change }: {
  owner?: string; value: Selection; selected?: Pick;
  catalog: { decks: Starter[]; error: string; retry: () => void };
  change: (s: Selection) => void;
}) {
  const { decks, error, retry } = catalog;
  const { source } = value;
  const starter = selected?.starter;
  const [showAll, setShowAll] = useState(false);
  const visible = !showAll && starter && !decks.slice(0, 6).includes(starter)
    ? [starter, ...decks.filter(row => row !== starter).slice(0, 5)] : showAll ? decks : decks.slice(0, 6);
  return <>
    <div role="group" aria-label="Deck source" className={styles.sources}>
      {sources.map(label => <button type="button" key={label} aria-pressed={source === label}
        onClick={() => change({ ...value, source: label })}>{label}</button>)}
    </div>
    {source === "Import" ? <DuelImport value={value.draft} onChange={draft => change({ ...value, draft })} />
      : source !== "Featured" ? <Collection key={source} owner={owner} shared={source === "Discover"}
        selected={selected?.key} choose={pick => change(source === "Discover" ? { ...value, discover: pick } : { ...value, saved: pick })} />
      : error ? <div className={styles.message}><p role="alert">{error}</p><button type="button" onClick={retry}>Try again</button></div>
      : !decks.length ? <p role="status">Loading featured decks…</p>
      : <>
        <div className={styles.gallery}>
          {visible.map(row => <Tile key={row.cid} pick={featured(row)} selected={selected?.key}
            choose={pick => change({ ...value, featured: pick })} />)}
        </div>
        {decks.length > 6 && <button type="button" className={styles.more} aria-expanded={showAll}
          onClick={() => setShowAll(!showAll)}>{showAll ? "Show fewer decks" : `Show all ${decks.length} decks`}</button>}
        {starter && <div className={styles.notes}>
          <strong>{starter.commander}</strong>
          <p>{starter.plan}</p>
          <details key={starter.cid}><summary>View deck list · 100 cards</summary>
            <pre>{`Commander\n1 ${starter.commander}\n\nDeck\n${starter.list}`}</pre>
          </details>
        </div>}
      </>}
  </>;
}
