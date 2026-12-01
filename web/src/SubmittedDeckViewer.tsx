import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, request, type DeckBoard, type DeckCardSummary, type DeckPrinting, type OpposingDeckPrimer } from "./api";
import { asList, asRecord, cardImageUrl, printingLabel } from "./CardSurface";
import { ManaText } from "./ManaText";
import { DeckPrimerReader } from "./DeckPrimer";
import type { ProjectedView } from "./protocol";
import { useCompanionWindow } from "./useCompanionWindow";
import "./submitted-deck-viewer.css";

const boards = [
  { id: "commander", label: "Commander" },
  { id: "mainboard", label: "Main deck" },
  { id: "companion", label: "Companion" },
] as const;

type SubmittedDeckEntry = {
  name: string;
  quantity: number;
  board: DeckBoard;
  printing: DeckPrinting | null;
};

export type SubmittedDeck = {
  deck: { name: string; commanders: string[]; entries: SubmittedDeckEntry[] };
  card_details: Readonly<Record<string, DeckCardSummary>>;
  primer?: string;
};

function SelectedDeckCard({ entry, detail }: { entry: SubmittedDeckEntry; detail?: DeckCardSummary }) {
  const [failedImage, setFailedImage] = useState(false);
  const card = { n: entry.name, cid: detail?.cid ?? "", printing: entry.printing };
  const imagePath = cardImageUrl(card, "normal");
  const art = imagePath && new URL(imagePath, window.location.origin).href;
  const printing = printingLabel(card);
  return <section className="submitted-deck-card" aria-label="Selected card">
    <h3>{entry.name}</h3>
    {detail?.mana_cost && <ManaText text={detail.mana_cost} />}
    {detail?.type_line && <p>{detail.type_line}</p>}
    {printing && <p>{printing}</p>}
    {art && !failedImage && <img src={art} alt="" onError={() => setFailedImage(true)} />}
  </section>;
}

const tutorGroups = [
  ["Creature", "Creatures"],
  ["Artifact", "Artifacts"],
  ["Enchantment", "Enchantments"],
  ["Land", "Lands"],
  ["Planeswalker", "Planeswalkers"],
  ["Battle", "Battles"],
  ["Instant", "Instants"],
  ["Sorcery", "Sorceries"],
] as const;

function libraryCandidates(result: SubmittedDeck, view: ProjectedView, seat: string) {
  const player = asRecord(asRecord(view.state.players)[seat]);
  const entries = new Map<string, SubmittedDeckEntry>();
  for (const entry of result.deck.entries) {
    if (entry.board !== "mainboard") continue;
    const prior = entries.get(entry.name);
    entries.set(entry.name, prior
      ? { ...prior, quantity: prior.quantity + entry.quantity, printing: null }
      : { ...entry });
  }
  const names = new Map(Object.entries(result.card_details).map(([name, detail]) => [detail.cid, name]));
  const seen = new Set<string>();
  for (const zone of ["hand", "bf", "gy", "ex", "cmd"] as const) {
    for (const card of asList(player[zone])) {
      const { id, cid, cmd, tok, ctl, n } = asRecord(card);
      // A visible identity is required. A borrowed battlefield permanent belongs to someone else.
      if (typeof id !== "string" || typeof cid !== "string" || seen.has(id) || cmd || tok
          || (zone === "bf" && ctl) || n === "?") continue;
      seen.add(id);
      const name = names.get(cid);
      const entry = name ? entries.get(name) : undefined;
      if (entry && entry.quantity > 0) entry.quantity -= 1;
    }
  }
  const count = Number(player.lib_n ?? 0);
  const candidates = count ? [...entries.values()].filter((entry) => entry.quantity > 0) : [];
  return { count, candidates };
}

function tutorGroup(typeLine: string) {
  const types = typeLine.split(" — ", 1)[0].split(/\s+/);
  return tutorGroups.find(([type]) => types.includes(type))?.[1] ?? "Other";
}

export function SubmittedDeckList({ result, library }: {
  result: SubmittedDeck;
  library?: ReturnType<typeof libraryCandidates>;
}) {
  const [query, setQuery] = useState("");
  const [selection, setSelection] = useState<number | string>();
  const [sort, setSort] = useState("type");
  const filter = query.trim().toLocaleLowerCase();
  const matches = (library?.candidates ?? result.deck.entries).map((entry, index) => ({ entry, index }))
    .filter(({ entry }) => entry.name.toLocaleLowerCase().includes(filter));
  const byName = (left: typeof matches[number], right: typeof matches[number]) =>
    left.entry.name.localeCompare(right.entry.name);
  const byMana = (left: typeof matches[number], right: typeof matches[number]) =>
    (result.card_details[left.entry.name]?.mana_value ?? Infinity)
      - (result.card_details[right.entry.name]?.mana_value ?? Infinity) || byName(left, right);
  const groups = library
    ? sort === "type"
      ? [...tutorGroups.map(([, label]) => label), "Other"].map((label) => ({
        id: label, label, rows: matches.filter(({ entry }) =>
          tutorGroup(result.card_details[entry.name]?.type_line ?? "") === label).sort(byMana),
      }))
      : [{ id: sort, label: "Possible cards", rows: [...matches].sort(sort === "mana" ? byMana : byName) }]
    : boards.map(({ id, label }) => ({
      id, label, rows: matches.filter(({ entry }) => entry.board === id).sort(byName),
    }));
  const selected = matches.find(({ entry, index }) => (library ? entry.name : index) === selection)
    ?? groups.find(({ rows }) => rows.length)?.rows[0];
  const detail = selected && Object.hasOwn(result.card_details, selected.entry.name)
    ? result.card_details[selected.entry.name] : undefined;

  return <>
    <p className="submitted-deck-name">{library ? `${library.count} cards in library` : result.deck.name}</p>
    {library && library.count > 0 && <p className="library-estimate">
      This estimate subtracts cards you can see outside your library from your submitted deck.
      Hidden moves, borrowed cards and cards added during play can make it incomplete.
      {library.candidates.reduce((total, entry) => total + entry.quantity, 0) !== library.count
        && " The possible cards do not add up to the current library count."}
    </p>}
    <div className="submitted-deck-filters">
      <label className="submitted-deck-search">
        <span>Search cards</span>
        <input type="search" value={query} autoComplete="off" onChange={(event) => setQuery(event.target.value)} />
      </label>
      {library && <label className="submitted-deck-sort">Sort by
        <select value={sort} onChange={(event) => setSort(event.target.value)}>
          <option value="type">Card type, then mana value</option>
          <option value="mana">Mana value</option>
          <option value="name">Name</option>
        </select>
      </label>}
    </div>
    {selected ? <div className="submitted-deck-body">
      <div className="submitted-deck-list">
        {groups.filter(({ rows }) => rows.length).map(({ id, label, rows }) => <section key={id}>
          <h3>{label} · {rows.reduce((sum, { entry }) => sum + entry.quantity, 0)}</h3>
          <ul>{rows.map(({ entry, index }) => {
            const printing = printingLabel({ printing: entry.printing });
            return <li key={index}>
              <button type="button" aria-pressed={index === selected.index} onClick={() => setSelection(library ? entry.name : index)}>
                <span>{entry.quantity} ×</span><span>{entry.name}{printing && <small>{printing}</small>}</span>
              </button>
            </li>;
          })}</ul>
        </section>)}
      </div>
      <SelectedDeckCard key={library ? selected.entry.name : selected.index} entry={selected.entry} detail={detail} />
    </div> : <p role="status">No matching cards.</p>}
  </>;
}

function SubmittedDeckContents({ gameId, titleId, view, seat, onClose, onPopout }: {
  gameId: string; titleId: string; view: ProjectedView; seat: string; onClose: () => void; onPopout?: () => void;
}) {
  const [result, setResult] = useState<SubmittedDeck>();
  const [failed, setFailed] = useState(false);
  const [startingDeck, setStartingDeck] = useState(false);
  const [opposingPrimers, setOpposingPrimers] = useState<OpposingDeckPrimer[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    void request<SubmittedDeck>(`/api/v1/games/${encodeURIComponent(gameId)}/my-deck`, {
      signal: controller.signal, cache: "no-store",
    }).then((deck) => {
      if (!controller.signal.aborted) setResult(deck);
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    });
    void api.opposingDeckPrimers(gameId, controller.signal).then(({ primers }) => {
      if (!controller.signal.aborted) setOpposingPrimers(primers);
    }).catch(() => {});
    return () => controller.abort();
  }, [gameId]);

  return <div className="submitted-deck-content">
    <header>
      <h2 id={titleId}>Your library</h2>
      <div className="submitted-deck-actions">
        {onPopout && <button type="button" className="secondary-button" onClick={onPopout}>Open in window</button>}
        <button type="button" className="secondary-button" onClick={onClose}>Close</button>
      </div>
    </header>
    {result?.primer && <details className="deck-primer-panel">
      <summary>Your deck primer</summary>
      <DeckPrimerReader markdown={result.primer} />
    </details>}
    {opposingPrimers.map(({ seat, deck_name, markdown }) => <details key={seat} className="deck-primer-panel">
      <summary>{deck_name} primer · Seat {seat}</summary>
      <DeckPrimerReader markdown={markdown} />
    </details>)}
    {result ? <>
      <label className="submitted-deck-mode">
        <input type="checkbox" checked={startingDeck} onChange={(event) => setStartingDeck(event.target.checked)} />
        Show submitted deck
      </label>
      <SubmittedDeckList key={String(startingDeck)} result={result}
        library={startingDeck ? undefined : libraryCandidates(result, view, seat)} />
    </> : failed
      ? <p className="error-banner" role="alert">Your submitted deck is unavailable.</p>
      : <p role="status">Loading deck…</p>}
  </div>;
}

export function SubmittedDeckViewer({ gameId, view, seat }: { gameId: string; view: ProjectedView; seat: string }) {
  const titleId = useId();
  const opener = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [inline, setInline] = useState(false);
  const { host, open } = useCompanionWindow("Null Priority — Your library", "width=860,height=740");

  useLayoutEffect(() => {
    if (inline && dialog.current && !dialog.current.open) dialog.current.showModal();
  }, [inline]);

  return <>
    <button ref={opener} type="button" className="submitted-deck-open"
      aria-label="Browse your library" aria-haspopup="dialog" title="Browse your library"
      onClick={() => setInline(true)}>
      <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5">
        <path d="M10 4H4.5A1.5 1.5 0 0 0 3 5.5v10A1.5 1.5 0 0 0 4.5 17h10a1.5 1.5 0 0 0 1.5-1.5V10M11 3h6v6m0-6-8 8" />
      </svg>
    </button>
    {inline && <dialog ref={dialog} className="submitted-deck-dialog" aria-labelledby={titleId}
      onKeyDown={(event) => {
        if (event.key === "Tab") event.stopPropagation();
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          event.currentTarget.close();
        }
      }} onClose={() => {
        setInline(false);
        opener.current?.focus({ preventScroll: true });
      }}>
      <SubmittedDeckContents gameId={gameId} titleId={titleId} view={view} seat={seat}
        onClose={() => dialog.current?.close()}
        onPopout={() => { if (open()) dialog.current?.close(); }} />
    </dialog>}
    {host && createPortal(<main className="submitted-deck-window" aria-labelledby={titleId}>
      <SubmittedDeckContents gameId={gameId} titleId={titleId} view={view} seat={seat}
        onClose={() => host.ownerDocument.defaultView?.close()} />
    </main>, host)}
  </>;
}
