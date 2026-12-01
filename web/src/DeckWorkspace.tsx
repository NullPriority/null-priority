import { useEffect, useId, useMemo, useRef, useState } from "react";
import {
  api, type ArtworkCarryOutcome, type DeckCardSummary, type EditableDeckEntry, type SavedDeck,
  type WorkspaceDeckCheck, type WorkspaceDeckOrigin, type WorkspaceDeckSave,
} from "./api";
import { DeckEditor } from "./DeckEditor";
import { DeckArtwork, readDeckArtworkRows, type DeckArtworkRow, type DeckArtworkRows } from "./DeckArtwork";
import { DeckWorkspaceImport, workspaceDeckOrigin } from "./DeckWorkspaceImport";
import { DeckWorkspaceOverview } from "./DeckWorkspaceOverview";
import { DeckWorkspaceComparison } from "./DeckWorkspaceComparison";
import { DeckWorkspaceShare } from "./DeckWorkspaceShare";
import { DeckPerformancePanel } from "./DeckPerformance";
import { CodexDeckTools } from "./CodexDeckTools";
import { DeckPrimerEditor } from "./DeckPrimer";
import "./deck-workspace.css";
import "./deck-discovery.css";

const initialName = "Untitled Commander deck";
const identity = (name: string, entries: EditableDeckEntry[], origin?: WorkspaceDeckOrigin) =>
  JSON.stringify([name, entries, origin]);

function carryResult(outcome: ArtworkCarryOutcome): string {
  const count = (value: number) => value === 1 ? "1 face" : value + " faces";
  return [
    outcome.carried ? count(outcome.carried) + " carried forward." : "No artwork carried forward.",
    outcome.off_deck ? count(outcome.off_deck) + " no longer in the deck." : "",
    outcome.unverified ? count(outcome.unverified) + " skipped because the canonical face could not be verified." : "",
  ].filter(Boolean).join(" ");
}

export function DeckWorkspace({ initial, savedDecks, onBack, onRemove, onSaved, onSubmit }: {
  initial: SavedDeck | null;
  savedDecks: SavedDeck[];
  onBack: () => void;
  onRemove: (deck: SavedDeck) => Promise<void>;
  onSaved: (deck: SavedDeck, previous: SavedDeck | null) => void;
  onSubmit: (deck: SavedDeck) => Promise<void>;
}) {
  const [revision, setRevision] = useState(initial);
  const [publicDraft, setPublicDraft] = useState(initial ? initial.public ?? false : true);
  const [publicationDraft, setPublicationDraft] = useState<NonNullable<WorkspaceDeckSave["publication"]>>(
    () => initial?.publication ?? { kind: null, note: "" },
  );
  const [name, setName] = useState(initial?.name ?? initialName);
  const [entries, setEntries] = useState<EditableDeckEntry[]>([]);
  const [details, setDetails] = useState<Record<string, DeckCardSummary>>({});
  const [origin, setOrigin] = useState<WorkspaceDeckOrigin>();
  const [saved, setSaved] = useState(() => identity(initial?.name ?? initialName, []));
  const [view, setView] = useState<"visual" | "transfer">(initial ? "visual" : "transfer");
  const [importCheck, setImportCheck] = useState<{ snapshot: string; draft: typeof draft }>();
  const [importCheckError, setImportCheckError] = useState<{ snapshot: string; message: string }>();
  const [loading, setLoading] = useState(Boolean(initial));
  const [openFailed, setOpenFailed] = useState(false);
  const [openedCheck, setOpenedCheck] = useState<{ snapshot: string; result: WorkspaceDeckCheck }>();
  const [rulesFocus, setRulesFocus] = useState<{ index: number; snapshot: string }>();
  const [busy, setBusy] = useState<"save" | "check" | "submit" | "remove">();
  const [status, setStatus] = useState("");
  const [problem, setProblem] = useState("");
  const [leavePrompt, setLeavePrompt] = useState(false);
  const [primerDirty, setPrimerDirty] = useState(false);
  const [generatedPrimer, setGeneratedPrimer] = useState<{ markdown: string }>();
  const running = useRef(false);
  const [removalError, setRemovalError] = useState("");
  const removalDialog = useRef<HTMLDialogElement>(null);
  const removalTrigger = useRef<HTMLButtonElement>(null);
  const removalCancel = useRef<HTMLButtonElement>(null);
  const removalTitle = useId();
  const removalDescription = useId();
  const visibilityDescription = useId();
  const publicationDescription = useId();
  const [artwork, setArtwork] = useState<DeckArtworkRows>();
  const [carry, setCarry] = useState<string>();
  const [artworkFocus, setArtworkFocus] = useState<{ deckId: string; oracle: string; request: number }>();
  const artworkRequest = useRef(0);
  const artworkTrigger = useRef<HTMLButtonElement>(null);
  const snapshot = identity(name, entries, origin);
  const contentDirty = snapshot !== saved;
  const visibilityDirty = publicDraft !== (revision ? revision.public ?? false : true);
  const publication = { kind: publicationDraft.kind, note: publicationDraft.kind ? publicationDraft.note.trim() : "" };
  const publicationDirty = publication.kind !== (revision?.publication?.kind ?? null)
    || publication.note !== (revision?.publication?.note ?? "");
  const dirty = contentDirty || visibilityDirty || publicationDirty;
  const check = openedCheck?.snapshot === snapshot ? openedCheck.result : null;
  const rulesReviewRows = useMemo(() => new Set(check?.preflight?.affected_rows?.map(({ index }) => index)), [check]);
  const valid = Boolean(name.trim()) && entries.every((entry) =>
    Boolean(entry.name.trim()) && Number.isInteger(entry.quantity) && entry.quantity > 0);
  const draft = { name, entries, previous_id: revision?.id, origin };
  const locked = loading || Boolean(busy) || openFailed;
  const checkingImport = importCheck?.snapshot === snapshot && !check && importCheckError?.snapshot !== snapshot;

  const artworkDeckId = !loading && !openFailed && !contentDirty ? revision?.id : undefined;
  const previousDeckId = !loading && !openFailed && contentDirty ? revision?.id : undefined;
  const carryChoice = previousDeckId && artwork?.deckId === previousDeckId ? artwork.selection : undefined;
  const carryEnabled = Boolean(carryChoice && carry === carryChoice.artwork_revision);
  const focusedArtwork = artworkDeckId && artworkFocus?.deckId === artworkDeckId ? artworkFocus : undefined;
  const rowArtwork = useMemo(() => {
    const rows = new Map<number, DeckArtworkRow>();
    if (!artworkDeckId || artwork?.deckId !== artworkDeckId) return rows;
    const names = new Map(artwork.cards.map((card) => [card.name, card]));
    const ids = new Map<string, DeckArtworkRow | null>();
    for (const card of artwork.cards) {
      const cid = card.oracle.slice(0, 8);
      // The short card reference is authoritative only when unique within this saved revision.
      ids.set(cid, ids.has(cid) ? null : card);
    }
    entries.forEach((entry, index) => {
      const canonical = names.get(entry.name);
      const cid = details[entry.name]?.cid;
      const match = canonical ?? (cid ? ids.get(cid) : undefined);
      if (match) rows.set(index, match);
    });
    return rows;
  }, [artwork, artworkDeckId, details, entries]);

  useEffect(() => {
    if (!artworkDeckId) {
      setArtworkFocus(undefined);
      artworkTrigger.current = null;
    }
  }, [artworkDeckId]);

  useEffect(() => {
    if (!previousDeckId || artwork?.deckId === previousDeckId) return;
    const controller = new AbortController();
    void readDeckArtworkRows(previousDeckId, controller.signal).then((rows) => {
      if (!controller.signal.aborted) setArtwork(rows);
    }).catch(() => {
      if (!controller.signal.aborted) setArtwork({ deckId: previousDeckId, cards: [] });
    });
    return () => controller.abort();
  }, [artwork?.deckId, previousDeckId]);

  useEffect(() => {
    if (!carryChoice || carryChoice.artwork_revision !== carry) setCarry(undefined);
  }, [carry, carryChoice]);

  function openRowArtwork(oracle: string, trigger: HTMLButtonElement) {
    if (!artworkDeckId) return;
    artworkTrigger.current = trigger;
    setArtworkFocus({ deckId: artworkDeckId, oracle, request: ++artworkRequest.current });
  }

  function returnToCardRow() {
    const trigger = artworkTrigger.current;
    const fallback = trigger?.closest("li")?.querySelector<HTMLButtonElement>(".deck-editor-row");
    setArtworkFocus(undefined);
    window.requestAnimationFrame(() => {
      if (trigger?.isConnected) trigger.focus();
      else if (fallback?.isConnected) fallback.focus();
    });
  }

  useEffect(() => {
    if (!initial) return;
    let stopped = false;
    void api.savedDeck(initial.id).then(({ deck, card_details }) => {
      if (stopped) return;
      setName(deck.name);
      setEntries(deck.entries);
      setDetails(card_details ?? {});
      const loadedOrigin = workspaceDeckOrigin(deck);
      const retainedOrigin = loadedOrigin.source_url || loadedOrigin.format ? loadedOrigin : undefined;
      setOrigin(retainedOrigin);
      setSaved(identity(deck.name, deck.entries, retainedOrigin));
      setLoading(false);
    }).catch((caught) => {
      if (stopped) return;
      setOpenFailed(true);
      setProblem(caught instanceof Error ? caught.message : "Could not open this saved deck.");
      setLoading(false);
    });
    return () => { stopped = true; };
  }, [initial]);

  useEffect(() => {
    if (!importCheck || importCheck.snapshot !== snapshot) return;
    const controller = new AbortController();
    setImportCheckError(undefined);
    void api.checkWorkspaceDeck(importCheck.draft, controller.signal, true).then((result) => {
      if (controller.signal.aborted) return;
      setOpenedCheck({ snapshot: importCheck.snapshot, result });
      setImportCheck(undefined);
    }).catch((caught) => {
      if (controller.signal.aborted) return;
      setImportCheckError({
        snapshot: importCheck.snapshot,
        message: caught instanceof Error ? caught.message : "Could not check rules coverage.",
      });
      setImportCheck(undefined);
    });
    return () => controller.abort();
  }, [importCheck, snapshot]);

  async function save(explicitSave: boolean) {
    if (revision && !dirty) return revision;
    const selection = explicitSave && carryEnabled ? carryChoice : undefined;
    const { deck, artwork_carry } = await api.saveDeckDraft({
      ...draft,
      ...(!revision || visibilityDirty ? { public: publicDraft } : {}),
      ...(publicationDirty ? { publication } : {}),
      ...(selection ? { carry_artwork: {
        deck_revision: selection.deck_revision, artwork_revision: selection.artwork_revision,
      } } : {}),
    });
    onSaved(deck, revision);
    setRevision(deck);
    setPublicDraft(deck.public ?? publicDraft);
    setPublicationDraft(deck.publication ?? { kind: null, note: "" });
    setSaved(snapshot);
    setCarry(undefined);
    const savedMessage = deck.draft ? "Saved draft · revision " + deck.draft.revision : "Saved deck";
    setStatus(artwork_carry ? savedMessage + " · " + carryResult(artwork_carry) : savedMessage);
    return deck;
  }

  async function perform(action: "save" | "check" | "submit") {
    if (running.current || locked || !valid) return;
    running.current = true;
    setBusy(action);
    setStatus("");
    setProblem("");
    try {
      if (action === "check") {
        setImportCheck(undefined);
        setImportCheckError(undefined);
        const result = await api.checkWorkspaceDeck(draft);
        setOpenedCheck({ snapshot, result });
        setStatus("Deck checks updated.");
      } else {
        const deck = await save(action === "save");
        if (action === "submit") await onSubmit(deck);
      }
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Could not complete the deck action.");
    } finally {
      running.current = false;
      setBusy(undefined);
    }
  }

  function askToRemove() {
    setRemovalError("");
    removalDialog.current?.showModal();
    removalCancel.current?.focus();
  }

  async function confirmRemoval() {
    if (!revision || locked || running.current) return;
    running.current = true;
    setBusy("remove");
    setRemovalError("");
    try {
      await onRemove(revision);
    } catch (caught) {
      setRemovalError(caught instanceof Error ? caught.message : "Could not remove this saved deck.");
    } finally {
      running.current = false;
      setBusy(undefined);
    }
  }

  return <section className="panel deck-workspace" aria-labelledby="deck-workspace-title" aria-busy={Boolean(busy) || loading}>
    <header className="deck-workspace-header">
      <div>
        <button type="button" className="link-button workspace-back" disabled={Boolean(busy)} onClick={() => {
          if (dirty || primerDirty) setLeavePrompt(true);
          else onBack();
        }}>Back to deck library</button>
        <h2 id="deck-workspace-title">Deck workspace</h2>
        <span className="deck-workspace-revision">
          {revision?.draft ? `Draft · revision ${revision.draft.revision}` : revision ? "Saved list" : "New deck"}
          {(dirty || primerDirty) && " · Unsaved changes"}
        </span>
        {revision && !loading && !openFailed && <button ref={removalTrigger} type="button"
          className="link-button workspace-remove-deck" aria-haspopup="dialog" disabled={locked}
          onClick={askToRemove}>Remove saved deck</button>}
      </div>
      <div className="deck-workspace-name-settings">
        <label>Deck name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={100}
          disabled={locked} /></label>
        <label className="deck-workspace-visibility">
          <input type="checkbox" checked={publicDraft} disabled={locked} aria-describedby={visibilityDescription}
            onChange={(event) => setPublicDraft(event.target.checked)} />
          List in Public decks
        </label>
        <p id={visibilityDescription}>Other players can view and copy decks listed in Discover. Clear this box to save privately.</p>
        <label>Public deck type
          <select value={publicationDraft.kind ?? ""} disabled={locked} onChange={(event) => {
            const value = event.target.value;
            const kind = value === "curated" || value === "challenge" ? value : null;
            setPublicationDraft((current) => ({ ...current, kind }));
          }}>
            <option value="">Standard deck</option>
            <option value="curated">Curated list</option>
            <option value="challenge">Challenge list</option>
          </select>
        </label>
        {publicationDraft.kind && <>
          <label>Creator note
            <textarea value={publicationDraft.note} rows={2} maxLength={500} disabled={locked}
              aria-describedby={publicationDescription}
              placeholder={publicationDraft.kind === "challenge" ? "Describe the challenge or deck-building rules." : "Describe what this list is built to do."}
              onChange={(event) => setPublicationDraft((current) => ({ ...current, note: event.target.value }))} />
          </label>
          <small id={publicationDescription}>This note is visible when the deck is listed publicly.</small>
        </>}
      </div>
      <div className="deck-workspace-tools workspace-actions">
        <button type="button" className="secondary-button" disabled={locked || !valid || Boolean(revision && !dirty)}
          onClick={() => void perform("save")}>{busy === "save" ? "Saving…" : "Save draft"}</button>
        <button type="button" className="secondary-button" disabled={locked || !valid || !entries.length || checkingImport}
          onClick={() => void perform("check")}>{busy === "check" ? "Checking…" : "Check deck"}</button>
        <button type="button" disabled={locked || !valid || !entries.length}
          onClick={() => void perform("submit")}>{busy === "submit" ? "Opening table…" : "Check and submit"}</button>
      </div>
    </header>
    <dialog ref={removalDialog} className="deck-removal-dialog" aria-labelledby={removalTitle}
      aria-describedby={removalDescription} onClose={() => removalTrigger.current?.focus()}
      onCancel={(event) => { if (running.current) event.preventDefault(); }}>
      <h3 id={removalTitle}>Remove saved deck?</h3>
      <p id={removalDescription}>Remove <strong>{revision?.name}</strong> from Saved decks.
        Existing tables and rematches keep their submitted deck.</p>
      {(dirty || primerDirty) && <p>Unsaved changes will be discarded.</p>}
      {removalError && <p role="alert" className="deck-workspace-error">{removalError}</p>}
      <div className="deck-workspace-tools deck-removal-actions">
        <button type="button" className="secondary-button" disabled={busy === "remove"}
          onClick={() => void confirmRemoval()}>{busy === "remove" ? "Removing…" : "Remove"}</button>
        <button ref={removalCancel} type="button" className="secondary-button" disabled={busy === "remove"}
          onClick={() => removalDialog.current?.close()}>Cancel</button>
      </div>
    </dialog>
    {artworkDeckId && <DeckArtwork key={artworkDeckId + ":" + (focusedArtwork?.request ?? 0)} deckId={artworkDeckId}
      savedPublic={Boolean(revision?.public)} focusedOracle={focusedArtwork?.oracle} onRows={setArtwork} onBackToRow={returnToCardRow} />}
    {carryChoice && <label className="deck-artwork-check deck-artwork-carry">
      <input type="checkbox" checked={carryEnabled} disabled={locked} onChange={(event) => {
        setCarry(event.target.checked ? carryChoice.artwork_revision : undefined);
      }} />
      <span>Carry selected artwork when saving this draft <small>{carryChoice.name}</small></span>
    </label>}
    {!loading && !openFailed && !artworkDeckId && entries.length > 0 &&
      <p className="deck-artwork-save-hint">Save this deck version to manage artwork for its cards.</p>}
    {leavePrompt && <div className="deck-workspace-confirm" role="group" aria-label="Unsaved changes">
      <span>Leave without saving these changes?</span>
      <button type="button" className="secondary-button" onClick={() => setLeavePrompt(false)}>Keep editing</button>
      <button type="button" className="secondary-button" onClick={onBack}>Discard changes</button>
    </div>}
    {problem && <p role="alert" className="deck-workspace-error">{problem}</p>}
    {status && <p role="status" className="deck-workspace-status">{status}</p>}
    {!loading && !openFailed && <>
      <CodexDeckTools draft={draft} snapshot={snapshot} disabled={locked || !valid || !entries.length}
        primerDirty={primerDirty} onPrimer={(markdown) => setGeneratedPrimer({ markdown })} />
      <DeckPrimerEditor deckId={revision?.id} publicDraft={revision ? Boolean(revision.public) : publicDraft}
        generated={generatedPrimer} onDirty={setPrimerDirty} />
    </>}
    {revision && !loading && !openFailed && <DeckWorkspaceShare key={"share:" + revision.id} deckId={revision.id} dirty={contentDirty} />}
    {view === "visual" && revision && !loading && !openFailed && !contentDirty &&
      <DeckPerformancePanel key={revision.id} deckId={revision.id} />}
    {revision?.draft && !loading && !openFailed && <DeckWorkspaceComparison
      key={"history:" + revision.id} current={revision} entries={entries} savedDecks={savedDecks} />}
    {loading && <p role="status">Opening saved deck…</p>}
    {!loading && !openFailed && <fieldset disabled={Boolean(busy)} className="deck-workspace-editing">
      <div className="deck-workspace-tools deck-workspace-view" role="group" aria-label="Deck workspace view">
        <button type="button" className="secondary-button" aria-pressed={view === "visual"} onClick={() => setView("visual")}>
          {!revision && !entries.length ? "Build from scratch" : "Visual editor"}</button>
        <button type="button" className="secondary-button" aria-pressed={view === "transfer"} onClick={() => setView("transfer")}>Text and import</button>
      </div>
      <div className="deck-workspace-content">
        {view === "visual" ? <DeckEditor entries={entries} cardRefs={{}} cardDetails={details} onChange={setEntries}
          rulesReviewRows={rulesReviewRows} rulesFocus={rulesFocus?.snapshot === snapshot ? rulesFocus : undefined}
          onRulesFocused={() => setRulesFocus(undefined)}
          rowArtwork={rowArtwork} onArtwork={openRowArtwork}
          onDiscover={(card) => setDetails((old) => ({ ...old, [card.name]: card }))} /> :
          <DeckWorkspaceImport name={name} entries={entries} origin={origin} existing={Boolean(revision)}
            onImport={({ deck, card_details }, replace) => {
              const nextEntries = replace ? deck.entries : [...entries, ...deck.entries];
              const nextName = replace && deck.name && (revision || name === initialName) ? deck.name : name;
              const importedOrigin = workspaceDeckOrigin(deck);
              const nextOrigin = replace || (!revision && entries.length === 0 && importedOrigin.source_url)
                ? importedOrigin : origin;
              const nextSnapshot = identity(nextName, nextEntries, nextOrigin);
              setEntries(nextEntries);
              setDetails((old) => replace ? card_details : { ...old, ...card_details });
              setOrigin(nextOrigin);
              setName(nextName);
              setOpenedCheck(undefined);
              setImportCheckError(undefined);
              setImportCheck(nextEntries.length ? {
                snapshot: nextSnapshot,
                draft: { name: nextName, entries: nextEntries, previous_id: undefined, origin: nextOrigin },
              } : undefined);
              setView("visual");
              setStatus(entries.length || revision
                ? replace ? "Draft contents replaced." : "Imported entries added."
                : "Deck imported.");
            }} />}
        <DeckWorkspaceOverview entries={entries} details={details} check={check} checking={checkingImport}
          checkProblem={importCheckError?.snapshot === snapshot ? importCheckError.message : undefined} onReviewRow={(index) => {
          setRulesFocus({ index, snapshot });
          setView("visual");
        }} />
      </div>
    </fieldset>}
  </section>;
}
