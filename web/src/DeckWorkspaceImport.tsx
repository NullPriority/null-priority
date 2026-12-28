import { useEffect, useRef, useState } from "react";
import { readDeckArtworkRows } from "./deckArtworkWorkspace";
import { readLook, saveLook, useKeeperAccess } from "./tabletop/deckAppearance";
import "./deck-import-match.css";
import { api, deckProviderHint, deckProviderNames, errorMessage, type DeckImportPreview, type SavedDeckWorkspace, type EditableDeckEntry, type WorkspaceDeck, type WorkspaceDeckOrigin } from "./api";
import { printingLabel } from "./CardSurface";
import { deckBoardLabels, deckEditorText } from "./DeckEditor";
import { copyTextToClipboard } from "./clipboard";

type ImportReview = DeckImportPreview;

export function workspaceDeckOrigin(deck: WorkspaceDeck): WorkspaceDeckOrigin {
  const source = typeof deck.source === "string" && /^https?:\/\//i.test(deck.source) ? deck.source : null;
  return { source_url: source, format: typeof deck.metadata?.format === "string" ? deck.metadata.format : null };
}

function deckFromExport(text: string): WorkspaceDeck {
  const parsed = JSON.parse(text);
  const deck = parsed?.deck;
  const boards = Object.keys(deckBoardLabels);
  if (parsed?.format !== "quorune-deck" || parsed?.version !== 1 || typeof deck?.name !== "string"
      || !Array.isArray(deck.entries) || !deck.entries.every((row: EditableDeckEntry) =>
        row && typeof row.name === "string" && typeof row.quantity === "number"
        && Number.isInteger(row.quantity) && row.quantity > 0 && boards.includes(row.board)
        && Array.isArray(row.tags) && row.tags.every((tag) => typeof tag === "string"))) {
    throw new Error("This file is not a supported Null Priority deck export.");
  }
  return deck;
}

function restorePrintedDetails(current: EditableDeckEntry[], incoming: EditableDeckEntry[]) {
  const entryText = (entry: EditableDeckEntry) => deckEditorText([{ ...entry, quantity: 1, board: "mainboard" }]);
  const byLine = new Map<string, EditableDeckEntry[]>();
  for (const entry of current) {
    const line = entryText(entry);
    byLine.set(line, [...(byLine.get(line) ?? []), entry]);
  }
  return incoming.map((entry) => {
    const matching = byLine.get(entryText(entry));
    if (!matching?.length) return entry;
    const exactSection = matching.findIndex((prior) => prior.board === entry.board);
    const [prior] = matching.splice(exactSection < 0 ? 0 : exactSection, 1);
    return { ...entry, tags: prior.tags, printing: prior.printing };
  });
}

function replacementChanges(current: EditableDeckEntry[], incoming: EditableDeckEntry[]) {
  const changes = new Map<string, { entry: EditableDeckEntry; quantity: number }>();
  const update = (entry: EditableDeckEntry, delta: number) => {
    const sortedPrinting = Object.entries(entry.printing ?? {}).sort(([left], [right]) => left.localeCompare(right));
    const key = JSON.stringify([entry.name, entry.board, [...entry.tags].sort(), sortedPrinting]);
    changes.set(key, { entry, quantity: (changes.get(key)?.quantity ?? 0) + delta });
  };
  current.forEach((entry) => update(entry, -entry.quantity));
  incoming.forEach((entry) => update(entry, entry.quantity));
  return [...changes.values()].filter(({ quantity }) => quantity !== 0);
}

export function DeckEntryChanges({ current, incoming, label, emptyMessage }: {
  current: EditableDeckEntry[];
  incoming: EditableDeckEntry[];
  label?: string;
  emptyMessage: string;
}) {
  const changes = replacementChanges(current, incoming);
  return changes.length ? <ul aria-label={label}>{changes.map(({ entry, quantity }, index) => <li key={index}>
    {quantity > 0 ? "+" : "−"}{Math.abs(quantity)} × {entry.name}
    <small> {deckBoardLabels[entry.board]}{entry.printing && " · " + printingLabel({ printing: entry.printing })}
      {entry.tags.length > 0 && " · " + entry.tags.join(", ")}</small>
  </li>)}</ul> : <p>{emptyMessage}</p>;
}

export type DeckImportInput = { mode: "text" | "url"; text: string; link: string; editingCurrentText: boolean };
export const blankDeckImport = (existing: boolean): DeckImportInput =>
  ({ mode: existing ? "text" : "url", text: "", link: "", editingCurrentText: false });

export function DeckWorkspaceImport({ compact = false, name, entries, origin, existing, input, onInput, onImport, guestId, onMatched }: {
  name: string;
  entries: EditableDeckEntry[];
  origin?: WorkspaceDeckOrigin;
  existing: boolean;
  compact?: boolean;
  guestId: string;
  onMatched: (workspace: SavedDeckWorkspace, priorId: string) => void;
  input: DeckImportInput;
  onInput: (change: (previous: DeckImportInput) => DeckImportInput) => void;
  onImport: (review: ImportReview, replace: boolean) => void;
}) {
  const canReplace = existing || entries.length > 0;
  const { mode, text, link, editingCurrentText } = input;
  const [duplicate, setDuplicate] = useState<ImportReview>();
  const [confirmReplace, setConfirmReplace] = useState(false);
  const [review, setReview] = useState<ImportReview>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const active = useRef(false);

  useEffect(() => {
    active.current = true;
    return () => { active.current = false; };
  }, []);

  function setInput<K extends keyof DeckImportInput>(key: K, value: DeckImportInput[K]) {
    onInput((previous) => ({ ...previous, [key]: value }));
  }

  async function inspect() {
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    setReview(undefined);
    setConfirmReplace(false);
    try {
      const input = text.trim();
      if (mode === "text" && input.startsWith("{")) {
        const deck = deckFromExport(input);
        const review = await api.previewDeckImport({ name: deck.name, entries: deck.entries, origin: workspaceDeckOrigin(deck) });
        if (active.current) {
          if (!canReplace && review.matches?.length) setDuplicate(review);
          else setReview(review);
        }
      } else {
        const incoming = await api.previewDeckImport({
          name: name.trim() || "Imported deck",
          ...(mode === "url" ? { source_url: link.trim() } : { text: input }),
        });
        if (!active.current) return;
        if (mode === "text" && editingCurrentText) {
          incoming.deck.entries = restorePrintedDetails(entries, incoming.deck.entries);
          incoming.deck.source = origin?.source_url;
          incoming.deck.metadata = { format: origin?.format ?? undefined };
        }
        if (!canReplace && incoming.matches?.length) setDuplicate(incoming);
        else if (mode === "url" && !canReplace) onImport(incoming, true);
        else setReview(incoming);
      }
    } catch (problem) {
      if (active.current) setError(errorMessage(problem, "Could not review the import."));
    } finally {
      if (active.current) setBusy(false);
    }
  }

  function apply(replace: boolean) {
    if (!review) return;
    onImport(review, replace);
    setMessage(replace ? "Draft contents replaced." : "Imported entries added.");
    setReview(undefined);
    setConfirmReplace(false);
  }

  async function readDeckFile(file: File) {
    setError("");
    setBusy(true);
    setInput("editingCurrentText", false);
    setReview(undefined);
    try {
      if (file.size > 2_000_000) throw new Error("The deck file exceeds the supported import size.");
      setInput("text", await file.text());
    } catch (caught) {
      setError(errorMessage(caught, "Could not read the deck file."));
    } finally {
      setBusy(false);
    }
  }

  return <section className="deck-workspace-transfer" aria-label="Import and edit deck text">
    {!compact && <>
    <h3>Import deck text</h3>
    <div className="deck-workspace-tools">
      <button type="button" className="secondary-button" disabled={busy} aria-pressed={mode === "url"}
        onClick={() => { setInput("mode", "url"); setReview(undefined); }}>Public deck link</button>
      <button type="button" className="secondary-button" disabled={busy} aria-pressed={mode === "text"}
        onClick={() => { setInput("mode", "text"); setReview(undefined); }}>Deck text or JSON</button>
    </div></>}
    {mode === "text" ? <>
      <label>Open text or JSON file<input type="file" accept=".txt,.csv,.json,text/plain,text/csv,application/json" disabled={busy}
        onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (file) void readDeckFile(file);
        }} /></label>
      <small>ManaBox text keeps commander and partner assignments. For a single ManaBox CSV list, choose commanders after importing.</small>
      <label>Deck text or Null Priority JSON<textarea rows={10} value={text} onChange={(event) => {
        setInput("text", event.target.value);
        setReview(undefined);
      }} maxLength={2000000} disabled={busy} /></label>
      {!compact && <div className="deck-workspace-tools">
        <button type="button" className="secondary-button" disabled={busy || entries.length === 0}
          onClick={() => { setInput("text", deckEditorText(entries)); setReview(undefined); setInput("editingCurrentText", true); }}>Edit current deck text</button>
        <button type="button" className="link-button" disabled={entries.length === 0}
          onClick={() => {
            void copyTextToClipboard(deckEditorText(entries)).then((copied) => {
              if (copied) {
                setMessage("Deck text copied.");
                setError("");
              } else {
                setError("Clipboard unavailable. Use Edit current deck text to copy the list.");
              }
            });
          }}>
          Copy deck text
        </button>
      </div>}
    </> : <label>Public deck URL<input type="url" aria-label="Public deck URL" aria-describedby="workspace-deck-sites" value={link} onChange={(event) => {
      setInput("link", event.target.value);
      setReview(undefined);
    }} maxLength={500} disabled={busy} /><small id="workspace-deck-sites">{deckProviderHint}</small></label>}
    <button type="button" onClick={() => void inspect()} disabled={busy || !(mode === "url" ? link : text).trim()}>
      {busy ? "Reading list…" : mode === "url" && !canReplace ? "Import deck" : "Review import"}
    </button>
    {(text || link) && <button type="button" className="link-button" disabled={busy} onClick={() => {
      onInput(() => ({ mode, text: "", link: "", editingCurrentText: false }));
      setReview(undefined);
      setConfirmReplace(false);
      setError("");
    }}>Clear import input</button>}
    {error && <p role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
    {duplicate && <ExistingDeckImport guestId={guestId} incoming={duplicate}
      onCancel={() => setDuplicate(undefined)} onMatched={onMatched}
      onCopy={copy => { setDuplicate(undefined); onImport(copy, true); }} />}
    {review && <section className="deck-import-review" aria-label="Import review">
      <h4>{review.deck.entries.reduce((total, entry) => total + entry.quantity, 0)} cards to import</h4>
      <ul>{review.deck.entries.map((entry, index) => <li key={index}>
        {entry.quantity} × {entry.name} <small>{deckBoardLabels[entry.board]}</small>
      </li>)}</ul>
      {entries.length > 0 && <details>
        <summary>Changes if replaced</summary>
        <DeckEntryChanges current={entries} incoming={review.deck.entries}
          emptyMessage="This import has the same entries as the current draft." />
      </details>}
      {confirmReplace && <div className="deck-workspace-confirm" role="group" aria-label="Confirm full deck replacement">
        <p>Replace the entire draft? All current cards, printings, and tags will be replaced by the imported list.
          Save the draft to apply the replacement to your library.</p>
        <button type="button" onClick={() => apply(true)}>Confirm full replacement</button>
        <button type="button" className="secondary-button" onClick={() => setConfirmReplace(false)}>Keep current draft</button>
      </div>}
      {!confirmReplace && <div className="deck-workspace-tools">
        {canReplace && <button type="button" onClick={() => apply(false)}>Add to current draft</button>}
        <button type="button" className="secondary-button"
          onClick={() => canReplace ? setConfirmReplace(true) : apply(true)}>Replace draft contents</button>
        <button type="button" className="link-button" onClick={() => setReview(undefined)}>Cancel import</button>
      </div>}
    </section>}
  </section>;
}
export function ExistingDeckImport({ incoming, guestId, onCancel, onMatched, onCopy, copyVisibility, match = false }: {
  incoming: DeckImportPreview;
  guestId: string;
  onCancel: () => void;
  onMatched: (workspace: SavedDeckWorkspace, priorId: string) => void;
  onCopy?: (copy: DeckImportPreview) => void;
  match?: boolean;
  copyVisibility?: "public" | "private" | "session";
}) {
  const canUseKeeper = useKeeperAccess(guestId);
  const choices = incoming.matches!;
  const [id, setId] = useState(choices[0].id);
  const [saved, setSaved] = useState<SavedDeckWorkspace>();
  const [working, setWorking] = useState(false);
  const [problem, setProblem] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const current = saved?.summary.id === id ? saved : undefined;
  const provider = choices[0].provider;
  const source = provider ? deckProviderNames[provider] : "this list";
  const changes = current ? replacementChanges(current.deck.entries, incoming.deck.entries) : [];
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setProblem("");
    void api.savedDeckWorkspace(id, controller.signal).then(result => {
      if (controller.signal.aborted) return;
      if (result.summary.archived) throw new Error("This revision is no longer current. Import again to see the latest version.");
      setSaved(result);
    }).catch(error => { if (!controller.signal.aborted) setProblem(error.message); });
    return () => controller.abort();
  }, [id]);

  async function save(copy: boolean) {
    if (working || (!copy && !current)) return;
    const original = copy ? undefined : current;
    const deck = incoming.deck;
    const used = new Set(choices.map(item => item.name.toLowerCase()));
    let name = original?.deck.name ?? deck.name;
    if (copy) {
      for (let index = 1; ; index++) {
        const suffix = index === 1 ? " (copy)" : " (copy " + index + ")";
        name = Array.from(deck.name).slice(0, 100 - suffix.length).join("") + suffix;
        if (!used.has(name.toLowerCase())) break;
      }
    }
    if (copy && onCopy) {
      onCopy({...incoming, deck:{...deck, name}});
      return;
    }
    setWorking(true);
    setProblem("");
    try {
      if (original && localStorage.getItem("quorune:deck-draft:v1:" + guestId + ":" + id)) {
        throw new Error("This deck has unsaved edits. Save or discard them in Decks first, or make a separate copy.");
      }
      const art = original ? await readDeckArtworkRows(id, new AbortController().signal) : undefined;
      const selection = art?.selection;
      const result = await api.saveDeckDraft({
        name, entries: deck.entries, previous_id: original?.summary.id,
        origin: workspaceDeckOrigin(original && !provider ? original.deck : deck),
        ...(copy ? { public: copyVisibility === "public" } : {}),
        ...(selection ? {carry_artwork: {deck_revision:selection.deck_revision, artwork_revision:selection.artwork_revision}} : {}),
      });
      if (original && result.deck.id !== id) {
        const look = readLook(guestId, id, canUseKeeper);
        if (Object.values(look).some(Boolean)) saveLook(guestId, result.deck.id, look, canUseKeeper);
      }
      onMatched({summary:result.deck,deck:result.definition,primer:original?.primer ?? null,card_details:incoming.card_details}, original?.summary.id ?? "");
    } catch (error) {
      setProblem(errorMessage(error, "Unable to save this list."));
    } finally { setWorking(false); }
  }

  return <dialog className="deck-import-match" ref={dialog} aria-labelledby="import-match-title"
    onCancel={event => { event.preventDefault(); if (!working) onCancel(); }}>
    <h2 id="import-match-title">Already in your library</h2>
    {choices.length > 1 ? <label>Saved deck<select disabled={working} value={id} onChange={e=>setId(e.target.value)}>
      {choices.map((item, index) => <option key={item.id} value={item.id}>{item.name} · {item.revision ? "Revision " + item.revision : "Saved list"}{index === 0 ? " · Latest" : " · " + item.id.slice(0,6)}</option>)}
    </select></label> : <strong>{choices[0].name}</strong>}
    <p>{provider ? "You’ve imported this " + source + " deck before." : "This list matches the cards in a saved deck."}</p>
    {current && (changes.length ? <>
      <details><summary>Compare {changes.length} changes</summary>
        <DeckEntryChanges current={current.deck.entries} incoming={incoming.deck.entries} emptyMessage="No changes" />
      </details>
      <p>Updating saves the imported cards, tags and printings as a new revision. Your deck stays {current.summary.public ? "public" : "private"}. Applied artwork carries over for eligible cards. Unapplied drafts stay on the previous revision.</p>
    </> : <p>The saved list is already up to date.</p>)}
    {!problem && !current && <p role="status">Comparing saved cards…</p>}
    {problem && <p role="alert">{problem}</p>}
    {working && <p role="status">Saving…</p>}
    {match && <p>Use the saved version without changing it, or {onCopy ? "edit a separate copy" : "save a " + copyVisibility + " copy of the import"}.</p>}
    {(match || (current && !changes.length)) && <button type="button" disabled={!current || working} onClick={()=>current && onMatched(current,id)}>
      {match ? "Use existing deck" : "Open existing deck"}</button>}
    {current && changes.length > 0 && <button type="button" className={match ? "secondary-button" : undefined} disabled={!current || working} onClick={()=>void save(false)}>
      {provider ? "Update from " + source : "Update existing deck"}</button>}
    <button type="button" className="secondary-button" disabled={working} onClick={()=>void save(true)}>Create a separate deck</button>
    <button type="button" className="link-button" disabled={working} onClick={onCancel}>Cancel</button>
  </dialog>;
}
