import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { request, type DeckBoard, type DeckCardSummary, type DeckPrinting } from "./api";
import { cardImageUrl, printingLabel } from "./CardSurface";
import { ManaText } from "./ManaText";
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

export function SubmittedDeckList({ result }: { result: SubmittedDeck }) {
  const [query, setQuery] = useState("");
  const [selection, setSelection] = useState<number>();
  const filter = query.trim().toLocaleLowerCase();
  const matches = result.deck.entries.map((entry, index) => ({ entry, index }))
    .filter(({ entry }) => entry.name.toLocaleLowerCase().includes(filter));
  const groups = boards.map(({ id, label }) => ({
    id, label, rows: matches.filter(({ entry }) => entry.board === id)
      .sort((left, right) => left.entry.name.localeCompare(right.entry.name)),
  }));
  const selected = matches.find(({ index }) => index === selection) ?? groups.find(({ rows }) => rows.length)?.rows[0];
  const detail = selected && Object.hasOwn(result.card_details, selected.entry.name)
    ? result.card_details[selected.entry.name] : undefined;

  return <>
    <p className="submitted-deck-name">{result.deck.name}</p>
    <label className="submitted-deck-search">
      <span>Search cards</span>
      <input type="search" value={query} autoComplete="off" onChange={(event) => setQuery(event.target.value)} />
    </label>
    {selected ? <div className="submitted-deck-body">
      <div className="submitted-deck-list">
        {groups.filter(({ rows }) => rows.length).map(({ id, label, rows }) => <section key={id}>
          <h3>{label} · {rows.reduce((sum, { entry }) => sum + entry.quantity, 0)}</h3>
          <ul>{rows.map(({ entry, index }) => {
            const printing = printingLabel({ printing: entry.printing });
            return <li key={index}>
              <button type="button" aria-pressed={index === selected.index} onClick={() => setSelection(index)}>
                <span>{entry.quantity} ×</span><span>{entry.name}{printing && <small>{printing}</small>}</span>
              </button>
            </li>;
          })}</ul>
        </section>)}
      </div>
      <SelectedDeckCard key={selected.index} entry={selected.entry} detail={detail} />
    </div> : <p role="status">No matching cards.</p>}
  </>;
}

function SubmittedDeckContents({ gameId, titleId, onClose }: { gameId: string; titleId: string; onClose: () => void }) {
  const [result, setResult] = useState<SubmittedDeck>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void request<SubmittedDeck>(`/api/v1/games/${encodeURIComponent(gameId)}/my-deck`, {
      signal: controller.signal, cache: "no-store",
    }).then((deck) => {
      if (!controller.signal.aborted) setResult(deck);
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => controller.abort();
  }, [gameId]);

  return <div className="submitted-deck-content">
    <header>
      <h2 id={titleId}>Your deck</h2>
      <button type="button" className="secondary-button" onClick={onClose}>Close</button>
    </header>
    {result ? <SubmittedDeckList result={result} /> : failed
      ? <p className="error-banner" role="alert">Your submitted deck is unavailable.</p>
      : <p role="status">Loading deck…</p>}
  </div>;
}

export function SubmittedDeckViewer({ gameId }: { gameId: string }) {
  const titleId = useId();
  const opener = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [inline, setInline] = useState(false);
  const { host, open } = useCompanionWindow("Null Priority — Your deck", "width=860,height=740");

  useLayoutEffect(() => {
    if (inline && dialog.current && !dialog.current.open) dialog.current.showModal();
  }, [inline]);

  return <>
    <button ref={opener} type="button" className="zone-pile submitted-deck-open" onClick={() => {
      if (!open()) setInline(true);
    }}>Your deck</button>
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
      <SubmittedDeckContents gameId={gameId} titleId={titleId} onClose={() => dialog.current?.close()} />
    </dialog>}
    {host && createPortal(<main className="submitted-deck-window" aria-labelledby={titleId}>
      <SubmittedDeckContents gameId={gameId} titleId={titleId} onClose={() => host.ownerDocument.defaultView?.close()} />
    </main>, host)}
  </>;
}
