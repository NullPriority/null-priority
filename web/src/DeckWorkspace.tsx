import { SaveVisibilityDialog } from "./SaveVisibilityDialog";
import { DeckTabs } from "./DeckTabs";
import { type RefObject, useCallback, useEffect, useEffectEvent, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  api, type ArtworkCarryOutcome, type DeckBracket, type DeckCardSummary, type EditableDeckEntry, type SavedDeck,
  type ReviewRowTags, type SavedDeckPrimer, type SavedDeckWorkspace,
  type WorkspaceDeckCheck, type WorkspaceDeckOrigin, type WorkspaceDeckSave,
} from "./api";
import { deckEditorText, DeckEditor } from "./DeckEditor";
import { useArtworkSession } from "./ArtworkSession";
import { rowArtwork as artworkRowsFrom, readDeckArtworkRows, selectDeckArtworkFace, type DeckArtworkRow, type DeckArtworkRows } from "./deckArtworkWorkspace";
import { blankDeckImport, DeckWorkspaceImport, workspaceDeckOrigin, type DeckImportInput } from "./DeckWorkspaceImport";
import { DeckExport } from "./DeckExport";
import { DeckAppearance } from "./tabletop/DeckStyleStudio";
import { readLook, saveLook } from "./tabletop/deckAppearance";
import { DeckWorkspaceOverview, DeckCheckResults } from "./DeckWorkspaceOverview";
import { useDeckAdviceAccess } from "./useDeckAdviceAccess";
import { DeckRevisionSummary } from "./DeckWorkspaceComparison";
import { DeckWorkspaceShare } from "./DeckWorkspaceShare";
import { DeckPerformancePanel } from "./DeckPerformance";
import { CodexDeckTools } from "./CodexDeckTools";
import { DeckComboPanel } from "./DeckComboPanel";
import { blankPrimer, DeckPrimerEditor } from "./DeckPrimer";
import { artworkPath, savedDeckPath, type LobbyNavigationGuard } from "./lobbyRoutes";
import { preconProvenanceLabel } from "./preconFilters";
import "./deck-workspace.css";
import "./deck-discovery.css";

import { assessBracket, bracketNames } from "./commanderBracket";
import { CommanderBracketAdvice } from "./CommanderBracketAdvice";

export const bracketLabel = (bracket: DeckBracket) => "Bracket " + bracket + " · " + bracketNames[bracket];
const deckFormats: Record<string, string> = { commander: "Commander", standard: "Standard", pioneer: "Pioneer",
  modern: "Modern", legacy: "Legacy", vintage: "Vintage", pauper: "Pauper", brawl: "Brawl", oathbreaker: "Oathbreaker" };
export function deckFormatLabel(format?: string) {
  const name = format || "commander";
  return deckFormats[name] ?? name.replace(/[a-z]/, (letter) => letter.toUpperCase());
}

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

type LocalDraft = {
  name: string; entries: EditableDeckEntry[]; origin?: WorkspaceDeckOrigin;
  details: Record<string, DeckCardSummary>;
  public: boolean; bracket: DeckBracket | null; publication: NonNullable<WorkspaceDeckSave["publication"]>;
  primer: SavedDeckPrimer; view: "visual" | "transfer"; transfer?: DeckImportInput;
};

function readLocalDraft(key: string): LocalDraft | undefined {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? "null");
    if (value && typeof value.name === "string" && Array.isArray(value.entries) && value.details
      && value.publication && typeof value.primer?.markdown === "string") return value;
  } catch {
    // Local drafts may be disabled by the browser or contain an older format.
  }
}

function writeLocalDraft(key: string, draft?: LocalDraft) {
  try {
    if (draft) localStorage.setItem(key, JSON.stringify(draft));
    else localStorage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}

function retainedOrigin(result: SavedDeckWorkspace | undefined) {
  if (!result) return undefined;
  const value = workspaceDeckOrigin(result.deck);
  return value.source_url || value.format ? value : undefined;
}

function InlineDeckStyle({ deck, guest, name }: { deck: string; guest: string; name: string }) {
  const [opened, setOpened] = useState(false);
  return <details className="deck-inline-style" onToggle={event => setOpened(event.currentTarget.open)}>
    <summary>Deck style</summary>
    {opened && <DeckAppearance embedded deck={deck} name={name} guest={guest} />}
  </details>;
}

function DeckActivity({ deck }: { deck: SavedDeck }) {
  const counters = [
    [deck.like_count ?? 0, "like"],
    [deck.follower_count ?? 0, "follower"],
    [deck.viewer_count ?? 0, "unique viewer"],
  ] as const;
  return <ul className="deck-activity" aria-label="Deck activity">
    {counters.map(([count, label]) => <li key={label}><strong>{count.toLocaleString()}</strong> {label}{count === 1 ? "" : "s"}</li>)}
  </ul>;
}

export function DeckWorkspace({ meridian = false, sharing = false, activity, initial, guestId, navigate, focused, navigationGuard, initialArtwork, restoreArtworkOracle, initialStatus, onRemove, onSaved,
  onPrimerSaved, onSubmit, onPlay }: {
  meridian?: boolean;
  sharing?: boolean;
  activity?: SavedDeck;
  initial?: SavedDeckWorkspace;
  guestId: string;
  focused: boolean;
  navigate: (fragment: string, replace?: boolean) => void;
  navigationGuard: RefObject<LobbyNavigationGuard | null>;
  initialArtwork?: DeckArtworkRows;
  restoreArtworkOracle?: string;
  initialStatus?: string;
  onRemove: (deck: SavedDeck) => Promise<void>;
  onSaved: (deck: SavedDeckWorkspace, previous: SavedDeck | null, message: string) => void;
  onPrimerSaved: (id: string, primer: SavedDeckPrimer) => void;
  onSubmit: (deck: SavedDeck) => Promise<void>;
  onPlay: (deck: SavedDeck) => Promise<void>;
}) {
  const panel = useRef<HTMLElement>(null);
  const restoredArtwork = useRef<string | undefined>(undefined);
  const [revision, setRevision] = useState(initial?.summary ?? null);
  const archived = Boolean(revision?.archived);
  const localKey = "quorune:deck-draft:v1:" + guestId + ":" + (initial?.summary.id ?? "new");
  const [restored] = useState(() => archived ? undefined : readLocalDraft(localKey));
  const defaultPublic = !initial;
  const [confirmSave, setConfirmSave] = useState<"save" | "submit" | "leave">();
  const [publicDraft, setPublicDraft] = useState(restored?.public ?? initial?.summary.public ?? defaultPublic);
  const artSession = useArtworkSession();
  const [bracket, setBracket] = useState<DeckBracket | null>(() => restored ? restored.bracket : initial?.summary.bracket ?? null);
  const [publicationDraft, setPublicationDraft] = useState<NonNullable<WorkspaceDeckSave["publication"]>>(
    () => restored?.publication ?? initial?.summary.publication ?? { kind: null, note: "" },
  );
  const [name, setName] = useState(restored?.name ?? initial?.deck.name ?? initialName);
  const [entries, setEntries] = useState<EditableDeckEntry[]>(restored?.entries ?? initial?.deck.entries ?? []);
  const [details, setDetails] = useState<Record<string, DeckCardSummary>>(restored?.details ?? initial?.card_details ?? {});
  const [origin, setOrigin] = useState(() => restored ? restored.origin : retainedOrigin(initial));
  const [saved, setSaved] = useState(() => identity(initial?.deck.name ?? initialName, initial?.deck.entries ?? [], retainedOrigin(initial)));
  const [transfer, setTransfer] = useState(restored?.transfer ?? blankDeckImport(Boolean(initial)));
  const [view, setView] = useState<"visual" | "transfer">(restored?.view ?? (initial ? "visual" : "transfer"));
  const [importCheck, setImportCheck] = useState<{ snapshot: string; draft: typeof draft }>();
  const [importCheckError, setImportCheckError] = useState<{ snapshot: string; message: string }>();
  const [openedCheck, setOpenedCheck] = useState<{ snapshot: string; result: WorkspaceDeckCheck }>();
  const [rulesFocus, setRulesFocus] = useState<{ index: number; snapshot: string }>();
  const [busy, setBusy] = useState<"save" | "check" | "submit" | "remove" | "play">();
  const [status, setStatus] = useState(restored ? "Local draft restored." : initialStatus ?? "");
  const [problem, setProblem] = useState("");
  const [leave, setLeave] = useState<Parameters<LobbyNavigationGuard>[0]>();
  const leaveDialog = useRef<HTMLDialogElement>(null);
  const leaveTitle = useId();
  const [primer, setPrimer] = useState(restored?.primer ?? initial?.primer ?? blankPrimer);
  const [savedPrimer, setSavedPrimer] = useState(initial?.primer ?? blankPrimer);
  const primerFetch = useRef(0);
  const [primerVersion, setPrimerVersion] = useState(0);
  const [primerSaving, setPrimerSaving] = useState(false);
  const [generatedPrimer, setGeneratedPrimer] = useState(0);
  const [reviewRoles, setReviewRoles] = useState<{ revision?: string; rows: ReviewRowTags[] }>();
  const onReviewRoles = useCallback((rows: ReviewRowTags[]) => setReviewRoles({ revision: revision?.id, rows }), [revision?.id]);
  const [replacement, setReplacement] = useState<{ row: number; name: string; snapshot: string }>();
  const [localFailure, setLocalFailure] = useState(false);
  const running = useRef(false);
  const [removalError, setRemovalError] = useState("");
  const removalDialog = useRef<HTMLDialogElement>(null);
  const removalTrigger = useRef<HTMLButtonElement>(null);
  const removalCancel = useRef<HTMLButtonElement>(null);
  const removalTitle = useId();
  const removalDescription = useId();
  const visibilityDescription = useId();
  const publicationDescription = useId();
  const [artwork, setArtwork] = useState(initialArtwork?.selection ? initialArtwork : undefined);
  const [excludedArtwork, setExcludedArtwork] = useState<string>();
  const snapshot = identity(name, entries, origin);
  const currentSnapshot = useRef(snapshot);
  useLayoutEffect(() => { currentSnapshot.current = snapshot; }, [snapshot]);
  const format = origin?.format || "commander";
  const commanderFormat = format === "commander";
  const guidance = useMemo(() => assessBracket(entries), [entries]);
  const contentDirty = snapshot !== saved;
  const assignedTags = useMemo(() => contentDirty || reviewRoles?.revision !== revision?.id ? undefined
    : new Map(reviewRoles?.rows.map(({ row, tags }) => [row, tags])), [contentDirty, reviewRoles, revision?.id]);
  const visibilityDirty = publicDraft !== (revision ? revision.public ?? false : defaultPublic);
  const bracketDirty = bracket !== (revision?.bracket ?? null);
  const publication = { kind: publicationDraft.kind, note: publicationDraft.kind ? publicationDraft.note.trim() : "" };
  const publicationDirty = publication.kind !== (revision?.publication?.kind ?? null)
    || publication.note !== (revision?.publication?.note ?? "");
  const access = useDeckAdviceAccess(guestId + ":" + (revision?.id ?? "new"));
  const showPrimer = Boolean(access?.primer || savedPrimer.markdown.trim() || primer.markdown.trim());
  const primerDirty = primer.markdown !== savedPrimer.markdown || primer.visibility !== savedPrimer.visibility;
  const transferDirty = Boolean(transfer.link.trim() || (transfer.text.trim()
    && (!transfer.editingCurrentText || transfer.text !== deckEditorText(entries))));
  const editsDirty = contentDirty || visibilityDirty || bracketDirty || publicationDirty || primerDirty;
  const dirty = !archived && (editsDirty || transferDirty);
  const check = openedCheck?.snapshot === snapshot ? openedCheck.result : null;
  const rulesReviewRows = useMemo(() => {
    const rows = new Set(check?.preflight?.affected_rows?.map(({ index }) => index));
    // Keep the other flagged cards visible after a removal shifts row indices.
    const names = new Set(openedCheck?.result.preflight?.problem_card_names);
    entries.forEach(({ name, board }, index) => {
      if (names.has(name) && ["commander", "mainboard", "companion"].includes(board)) rows.add(index);
    });
    return rows;
  }, [check, openedCheck, entries]);
  const valid = Boolean(name.trim()) && entries.every((entry) =>
    Boolean(entry.name.trim()) && Number.isInteger(entry.quantity) && entry.quantity > 0);
  const draft = { name, entries, previous_id: revision?.id, origin };
  const locked = archived || Boolean(busy) || primerSaving;
  const checkingImport = importCheck?.snapshot === snapshot && !check && importCheckError?.snapshot !== snapshot;

  const artworkDeckId = !archived ? revision?.id : undefined;
  const carryChoice = contentDirty && artwork?.deckId === artworkDeckId ? artwork?.selection : undefined;
  const carryEnabled = Boolean(carryChoice && excludedArtwork !== carryChoice.artwork_revision);
  const rowArtwork = useMemo(() => {
    const rows = new Map<number, DeckArtworkRow>();
    if (!artworkDeckId || artwork?.deckId !== artworkDeckId) return rows;
    if (!contentDirty && artwork.cards.some((card) => card.entryIndices !== undefined)) {
      for (const card of artwork.cards) for (const index of card.entryIndices ?? []) rows.set(index, card);
      return rows;
    }
    const names = new Map(artwork.cards.map((card) => [card.name, card]));
    const oracles = new Map(artwork.cards.map((card) => [card.oracle, card]));
    const ids = new Map<string, DeckArtworkRow | null>();
    for (const card of artwork.cards) {
      const cid = card.oracle.slice(0, 8);
      // The short card reference is authoritative only when unique within this saved revision.
      ids.set(cid, ids.has(cid) ? null : card);
    }
    entries.forEach((entry, index) => {
      const canonical = names.get(entry.name);
      const cid = details[entry.name]?.cid;
      const match = entry.token_oracle_id ? oracles.get(entry.token_oracle_id) : canonical ?? (cid ? ids.get(cid) : undefined);
      if (match) rows.set(index, match);
    });
    return rows;
  }, [artwork, artworkDeckId, contentDirty, details, entries]);

  useEffect(() => {
    if (!restoreArtworkOracle || restoredArtwork.current === restoreArtworkOracle || !rowArtwork.size) return;
    const trigger = panel.current?.querySelector<HTMLButtonElement>(
      '[data-deck-artwork-oracle="' + restoreArtworkOracle + '"]',
    );
    if (trigger) {
      restoredArtwork.current = restoreArtworkOracle;
      trigger.focus();
    }
  }, [restoreArtworkOracle, rowArtwork]);

  useEffect(() => {
    if (!artworkDeckId) return;
    const controller = new AbortController();
    void artSession.read(artworkDeckId).then(data => artworkRowsFrom(artworkDeckId, data)).then((rows) => {
      if (!controller.signal.aborted) setArtwork(rows);
    }).catch(() => {
      if (!controller.signal.aborted) setArtwork((current) => current?.deckId === artworkDeckId
        ? current : { deckId: artworkDeckId, cards: [] });
    });
    return () => controller.abort();
  }, [artworkDeckId, artSession]);

  useEffect(() => {
    if (!carryChoice || carryChoice.artwork_revision !== excludedArtwork) setExcludedArtwork(undefined);
  }, [excludedArtwork, carryChoice]);

  function openRowArtwork(oracle: string) {
    if (artworkDeckId) navigate(artworkPath(artworkDeckId, oracle));
  }

  useLayoutEffect(() => {
    if (archived) return;
    const local = dirty ? {
      name, entries, origin, details, public: publicDraft, bracket, publication: publicationDraft, primer, view, transfer,
    } : undefined;
    setLocalFailure(!writeLocalDraft(localKey, local) && dirty);
  }, [archived, bracket, details, dirty, entries, localKey, name, origin, primer, publicDraft, publicationDraft, transfer, view]);

  useLayoutEffect(() => {
    if (!dirty && !busy && !primerSaving) return;
    navigationGuard.current = (next) => { setLeave(() => next); };
    return () => { navigationGuard.current = null; };
  }, [busy, dirty, navigationGuard, primerSaving]);

  useLayoutEffect(() => {
    const dialog = leaveDialog.current;
    if (leave && !dialog?.open) dialog?.showModal();
    if (!leave && dialog?.open) dialog.close();
  }, [leave]);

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

  async function save(isPublic = publicDraft) {
    if (revision && !editsDirty) return revision;
    // An early save can win the race with the initial artwork read. Never
    // mistake an unresolved selection for the user choosing original prints.
    const selection = carryEnabled ? carryChoice : contentDirty && artworkDeckId
      && (artwork?.deckId !== artworkDeckId || !artwork?.deckRevision)
      ? (await readDeckArtworkRows(artworkDeckId, new AbortController().signal)).selection : undefined;
    const { deck, definition, artwork_carry } = await api.saveDeckDraft({
      ...draft,
      ...(!revision || visibilityDirty ? { public: isPublic } : {}),
      ...(publicationDirty ? { publication } : {}),
      ...(bracketDirty ? { bracket } : {}),
      ...(primerDirty ? { primer } : {}),
      ...(selection ? { carry_artwork: {
        deck_revision: selection.deck_revision, artwork_revision: selection.artwork_revision,
      } } : {}),
    });
    // Visibility can change without a new revision ID. Refresh publication
    // metadata on the next visit while retaining immutable image previews.
    artSession.invalidate(deck.id);
    const committedPrimer = { ...primer, markdown: primer.markdown.trimEnd() };
    const savedMessage = deck.draft ? "Saved draft · revision " + deck.draft.revision : "Saved deck";
    const message = artwork_carry ? savedMessage + " · " + carryResult(artwork_carry) : savedMessage;
    onSaved({ summary: deck, deck: definition, card_details: details, primer: committedPrimer }, revision, message);
    writeLocalDraft(localKey);
    if (revision && revision.id !== deck.id && !Object.values(readLook(guestId, deck.id)).some(Boolean)) {
      const previous = readLook(guestId, revision.id);
      if (Object.values(previous).some(Boolean)) saveLook(guestId, deck.id, previous);
    }
    setRevision(deck);
    setName(definition.name);
    setEntries(definition.entries);
    const nextOrigin = retainedOrigin({ summary: deck, deck: definition, primer: committedPrimer });
    setOrigin(nextOrigin);
    setSaved(identity(definition.name, definition.entries, nextOrigin));
    setPrimer(committedPrimer);
    setSavedPrimer(committedPrimer);
    if (primerDirty) setPrimerVersion((value) => value + 1);
    setBracket(deck.bracket ?? null);
    setPublicDraft(deck.public ?? isPublic);
    setPublicationDraft(deck.publication ?? { kind: null, note: "" });
    setExcludedArtwork(undefined);
    setStatus(message);
    return deck;
  }

  async function perform(action: "save" | "check" | "submit", isPublic?: boolean) {
    if (running.current || locked || !valid || (transferDirty && action !== "check")) return;
    if (action !== "check" && (!revision || visibilityDirty) && isPublic === undefined) {
      setConfirmSave(action);
      return;
    }
    running.current = true;
    setBusy(action);
    setStatus("");
    setProblem("");
    try {
      if (action === "check") {
        setImportCheck(undefined);
        setImportCheckError(undefined);
        const result = await api.checkWorkspaceDeck(draft, undefined, true);
        setOpenedCheck({ snapshot, result });
        setStatus("Deck checks updated.");
      } else {
        const deck = await save(isPublic);
        if (action === "submit") {
          if (revision?.id !== deck.id) navigate(savedDeckPath(deck.id), true);
          await onSubmit(deck);
        } else if (revision?.id !== deck.id) navigate(savedDeckPath(deck.id), true);
      }
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Could not complete the deck action.");
    } finally {
      running.current = false;
      setBusy(undefined);
    }
  }

  async function playSaved() {
    if (!revision || dirty || locked || running.current) return;
    running.current = true;
    setBusy("play");
    setProblem("");
    try {
      await onPlay(revision);
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Couldn’t create the table.");
    } finally {
      running.current = false;
      setBusy(undefined);
    }
  }

  async function refreshPrimer(deckId: string, signal: AbortSignal) {
    const request = ++primerFetch.current;
    const next = await api.deckPrimer(deckId, signal);
    if (signal.aborted || request !== primerFetch.current || running.current) return;
    setPrimer((value) => value.markdown === savedPrimer.markdown && value.visibility === savedPrimer.visibility ? next : value);
    setSavedPrimer(next);
    onPrimerSaved(deckId, next);
  }

  const reloadPrimer = useEffectEvent(refreshPrimer);
  useEffect(() => {
    if (!revision?.id || archived) return;
    const controller = new AbortController();
    void reloadPrimer(revision.id, controller.signal).catch(() => {});
    return () => controller.abort();
  }, [revision?.id, archived]);

  async function savePrimer() {
    if (!revision || locked || running.current || !primerDirty) return;
    primerFetch.current++;
    running.current = true;
    setPrimerSaving(true);
    setProblem("");
    try {
      const next = await api.saveDeckPrimer(revision.id, primer);
      setPrimer(next);
      setSavedPrimer(next);
      onPrimerSaved(revision.id, next);
      setPrimerVersion((value) => value + 1);
      setStatus(next.markdown ? "Primer saved." : "Primer cleared.");
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Could not save the primer.");
    } finally {
      running.current = false;
      setPrimerSaving(false);
    }
  }

  async function settleLeave(action: "save" | "discard" | "keep", isPublic?: boolean) {
    if (!leave || running.current) return;
    if (action === "keep" && localFailure) return;
    if (action === "save" && dirty) {
      if (!valid || archived || transferDirty) return;
      if ((!revision || visibilityDirty) && isPublic === undefined) {
        setConfirmSave("leave");
        return;
      }
      running.current = true;
      setBusy("save");
      setProblem("");
      try {
        const deck = await save(isPublic);
        setLeave(undefined);
        leave(savedDeckPath(deck.id));
      } catch (caught) {
        setProblem(caught instanceof Error ? caught.message : "Could not save the deck.");
      } finally {
        running.current = false;
        setBusy(undefined);
      }
      return;
    }
    if (action === "discard") {
      writeLocalDraft(localKey);
      const savedDeck = initial?.deck;
      setName(savedDeck?.name ?? initialName);
      setEntries(savedDeck?.entries ?? []);
      setDetails(initial?.card_details ?? {});
      setOrigin(retainedOrigin(initial));
      setPublicDraft(revision ? Boolean(revision.public) : defaultPublic);
      setBracket(revision?.bracket ?? null);
      setPublicationDraft(revision?.publication ?? { kind: null, note: "" });
      setPrimer(savedPrimer);
      setTransfer(blankDeckImport(Boolean(revision)));
      setExcludedArtwork(undefined);
      setStatus("");
    }
    setLeave(undefined);
    leave();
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
      writeLocalDraft(localKey);
    } catch (caught) {
      setRemovalError(caught instanceof Error ? caught.message : "Could not remove this saved deck.");
    } finally {
      running.current = false;
      setBusy(undefined);
    }
  }

  const creating = meridian && !revision && !entries.length;
  const overview = (revision || entries.length > 0) && <DeckWorkspaceOverview entries={entries} details={details} />;
  const exchange = <section className="studio-exchange" aria-label="Share and export">
    {revision && contentDirty && <p className="deck-export-notice">
      Links open the saved revision. Downloads include your current edits.
    </p>}
    {revision && <DeckWorkspaceShare key={"share:" + revision.id} deckId={revision.id}
      archived={archived} publicDeck={Boolean(revision.public)} revision={revision.draft?.revision} visible={sharing} />}
    <DeckExport expanded={Boolean(revision)} key={revision?.id ?? "new-deck"} title={name} entries={entries} details={details} origin={origin}
      artwork={artworkDeckId ? { deckId: artworkDeckId, kind: "owned", exactEntries: !contentDirty } : undefined} />
  </section>;
  return <section ref={panel} className="panel deck-workspace" data-starting={creating || undefined} aria-label="Deck workspace" aria-busy={Boolean(busy) || primerSaving}>
    <header className="deck-workspace-header">
      <div className="deck-workspace-heading">
        <div>
          {revision && <DeckTabs id={revision.id} name={revision.name} archived={archived} sharing={sharing} />}
          <h2 className={revision ? "studio-sr" : undefined}>{revision?.name ?? "Create a deck"}</h2>
          {(revision || dirty) && <span className="deck-workspace-revision">
            {revision?.draft ? (archived ? "Archived revision " : "Draft · revision ") + revision.draft.revision : revision ? "Saved list" : ""}
            {archived && " · Read only"}
            {dirty && (revision ? " · Unsaved changes" : "Unsaved changes")}
          </span>}
          {revision?.precon_source && (
            <span className="precon-provenance-chip" data-testid="precon-provenance-chip">
              {preconProvenanceLabel(revision.precon_source)}
            </span>
          )}
        </div>
        {revision && !archived && <DeckActivity deck={activity?.id === revision.id ? activity : revision} />}
        {!meridian && <div className="deck-workspace-heading-actions">
          {artworkDeckId && <DeckAppearance key={artworkDeckId} deck={artworkDeckId} name={name} guest={guestId} />}
          {revision && !focused && <a className="deck-workspace-library-link" href="#/decks/owned">Back to Your decks</a>}
        </div>}
      </div>
      {!sharing && <>
        <section className="deck-properties" aria-label="Deck settings">
          <div className="deck-workspace-name-settings">
            <label>Deck name<input value={name} onChange={(event) => setName(event.target.value)} maxLength={100}
              disabled={locked} /></label>
            <label>MTG format
              <select value={format} disabled={locked} onChange={(event) => {
                const next = event.target.value;
                setOrigin({ source_url: origin?.source_url ?? null, format: next });
                if (next !== "commander") setBracket(null);
              }}>
                {!Object.hasOwn(deckFormats, format) && <option value={format}>{format}</option>}
                {Object.entries(deckFormats).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            {commanderFormat && <div className="bracket-field"><label>Commander bracket
              <select value={bracket ?? ""} disabled={locked}
                onChange={(event) => setBracket(event.target.value ? Number(event.target.value) as DeckBracket : null)}>
                <option value="">Unset</option>
                {([1, 2, 3, 4, 5] as const).map((value) => <option key={value} value={value}>{bracketLabel(value)}</option>)}
              </select>
            </label>
              <CommanderBracketAdvice report={guidance} selected={bracket} disabled={locked} onSelect={setBracket} />
              {bracket && bracket < Math.max(guidance.minimum, guidance.review) &&
                <small className="bracket-warning">{bracket < guidance.minimum ? "Outside bracket limits" : "Review bracket fit"}</small>}
            </div>}
            <label className="deck-workspace-visibility">
              <input type="checkbox" checked={publicDraft} disabled={locked} aria-describedby={visibilityDescription}
                onChange={(event) => setPublicDraft(event.target.checked)} />
              {meridian ? "List publicly in Discover" : "List in Public decks"}
            </label>
            <span id={visibilityDescription} className="deck-workspace-visibility-desc">
              {!publicDraft ? "Only you can browse this deck. Read-only links stay active until revoked." : "Discover shows your list and selected artwork. Visitors can copy the list."}
            </span>
            {(!meridian || publicDraft) && <label className="deck-workspace-listing">Discover label
              <select value={publicationDraft.kind ?? ""} disabled={locked} onChange={(event) => {
                const value = event.target.value;
                const kind = value === "curated" || value === "challenge" ? value : null;
                setPublicationDraft((current) => ({ ...current, kind }));
              }}>
                <option value="">No special label</option>
                <option value="curated">Curated list</option>
                <option value="challenge">Challenge list</option>
              </select>
            </label>}
            {!commanderFormat && <small>Format is saved with the list. Null Priority tables currently run Commander.</small>}
            {publicationDraft.kind && (!meridian || publicDraft) && <>
              <label className="deck-workspace-creator-note">Creator note
                <textarea value={publicationDraft.note} rows={2} maxLength={500} disabled={locked}
                  aria-describedby={publicationDescription}
                  placeholder={publicationDraft.kind === "challenge" ? "Describe the challenge or deck-building rules." : "Describe what this list is built to do."}
                  onChange={(event) => setPublicationDraft((current) => ({ ...current, note: event.target.value }))} />
              </label>
              <small id={publicationDescription}>This note is visible when the deck is listed publicly.</small>
            </>}
          </div>
        </section>
        {meridian && artworkDeckId && <InlineDeckStyle key={"style-" + artworkDeckId} deck={artworkDeckId} name={name} guest={guestId} />}
        {!archived && !creating && <div className="deck-workspace-tools workspace-actions">
          <button type="button" className="secondary-button" disabled={locked || !valid || transferDirty || Boolean(revision && !editsDirty)}
            onClick={() => void perform("save")}>{busy === "save" ? "Saving…" : meridian ? publicDraft ? "Save publicly" : "Save privately" : "Save draft"}</button>
          <button type="button" className="secondary-button" disabled={locked || !commanderFormat || !valid || !entries.length || checkingImport}
            onClick={() => void perform("check")}>{busy === "check" ? "Checking…" : meridian ? "Check deck" : "Check legality and card coverage"}</button>
          <button type="button" disabled={locked || !commanderFormat || !valid || !entries.length || transferDirty}
            onClick={() => void perform("submit")}>{busy === "submit" ? "Opening lobby…" : meridian ? "Start invite-only table" : "Check and start a lobby"}</button>
        </div>}
      </>}
    </header>
    {!sharing && commanderFormat && Boolean(check || checkingImport || importCheckError?.snapshot === snapshot) && <DeckCheckResults entries={entries} check={check} checking={checkingImport}
          checkProblem={importCheckError?.snapshot === snapshot ? importCheckError.message : undefined} onReviewRow={(index) => {
          setRulesFocus({ index, snapshot });
          setView("visual");
        }} />}
    {confirmSave && <SaveVisibilityDialog kind="deck" onCancel={() => setConfirmSave(undefined)}
      onSave={(isPublic) => {
        setConfirmSave(undefined);
        if (confirmSave === "leave") void settleLeave("save", isPublic);
        else void perform(confirmSave, isPublic);
      }} />}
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
    {!sharing && carryChoice && <label className="deck-artwork-check deck-artwork-carry">
      <input type="checkbox" checked={carryEnabled} disabled={locked} onChange={(event) => {
        setExcludedArtwork(event.target.checked ? undefined : carryChoice.artwork_revision);
      }} />
      <span>Carry selected artwork when saving this draft <small>{carryChoice.name} · Approved faces on matching cards only. Uncheck to keep original printings.</small></span>
    </label>}
    <dialog ref={leaveDialog} className="deck-removal-dialog deck-navigation-dialog" aria-labelledby={leaveTitle}
      onCancel={(event) => { event.preventDefault(); if (!running.current) setLeave(undefined); }}>
      <h3 id={leaveTitle}>Unsaved changes</h3>
      <p>Save to your deck library, discard the changes, or leave them in this browser for next time.</p>
      {localFailure && <p role="alert">This browser couldn’t retain your local draft.</p>}
      {problem && <p role="alert" className="deck-workspace-error">{problem}</p>}
      {transferDirty && <p>Review and apply the import before saving it to your deck.</p>}
      <div className="deck-workspace-tools">
        <button type="button" disabled={!valid || locked || transferDirty} onClick={() => void settleLeave("save")}>
          {busy === "save" ? "Saving…" : "Save and leave"}
        </button>
        <button type="button" className="secondary-button" disabled={locked || localFailure}
          onClick={() => void settleLeave("keep")}>Keep local draft</button>
        <button type="button" className="secondary-button" disabled={locked}
          onClick={() => void settleLeave("discard")}>Discard changes</button>
        <button type="button" className="link-button" disabled={Boolean(busy) || primerSaving}
          onClick={() => setLeave(undefined)}>Keep editing</button>
      </div>
    </dialog>
    {localFailure && !leave && <p role="alert" className="deck-workspace-error">This browser couldn’t retain your local draft.</p>}
    {problem && !leave && <p role="alert" className="deck-workspace-error">{problem}</p>}
    {status && <p role="status" className="deck-workspace-status">{status}</p>}
    {!creating && <div className="deck-workspace-pane" hidden={Boolean(revision) && !sharing}>{exchange}</div>}
    <div className="deck-workspace-pane" hidden={sharing}>
    <fieldset disabled={locked} className="deck-workspace-editing">
      {creating ? <div className="deck-start-options" role="group" aria-label="Start a deck">
        <button type="button" className="secondary-button" aria-pressed={view === "transfer" && transfer.mode === "url"}
          onClick={() => { setTransfer(previous => ({ ...previous, mode: "url" })); setView("transfer"); }}>Paste link</button>
        <button type="button" className="secondary-button" aria-pressed={view === "transfer" && transfer.mode === "text"}
          onClick={() => { setTransfer(previous => ({ ...previous, mode: "text" })); setView("transfer"); }}>Paste list or file</button>
        <button type="button" className="secondary-button" aria-pressed={view === "visual"}
          onClick={() => setView("visual")}>Build from scratch</button>
      </div> : !archived && <div className="deck-workspace-tools deck-workspace-view" role="group" aria-label="Deck workspace view">
        <button type="button" className="secondary-button" aria-pressed={view === "visual"} onClick={() => setView("visual")}>
          {!revision && !entries.length ? "Build from scratch" : "Visual editor"}</button>
        <button type="button" className="secondary-button" aria-pressed={view === "transfer"} onClick={() => setView("transfer")}>Text and import</button>
      </div>}
      {view === "visual" && transferDirty && <p className="deck-workspace-status">{creating ? "Finish or clear your pending import before saving." : "Review your pending import in Text and import before saving."}</p>}
      <div className="deck-workspace-content" data-overview={Boolean(overview) && (!meridian || view !== "visual")}>
        {view === "visual" ? <DeckEditor overview={meridian ? overview : undefined} entries={entries} cardRefs={{}} cardDetails={details} onChange={setEntries} browseControls deckFormat={format}
          selectionStorageKey={initial && !archived ? "quorune:deck-selection:v1:" + guestId + ":" + initial.summary.id : undefined}
          rulesReviewRows={rulesReviewRows} rulesFocus={rulesFocus?.snapshot === snapshot ? rulesFocus : undefined}
          onRulesFocused={() => setRulesFocus(undefined)}
          rowArtwork={rowArtwork} onArtwork={contentDirty ? undefined : openRowArtwork}
          reviewTags={assignedTags}
          onSuggestReplacement={commanderFormat && access?.review && !archived ? (row, name) => setReplacement({ row, name, snapshot }) : undefined}
          onSelectArtwork={!contentDirty && artwork?.deckRevision ? async (oracle, face, candidate) => {
            setArtwork(await selectDeckArtworkFace(artwork, oracle, face, candidate));
            artSession.invalidate(artwork.deckId);
          } : undefined}
          artworkPending={Boolean(artworkDeckId && artwork?.deckId !== artworkDeckId)}
          onDiscover={(card) => setDetails((old) => ({ ...old, [card.name]: card }))} /> :
          <DeckWorkspaceImport key={creating ? transfer.mode : "edit"} compact={creating} name={name} entries={entries} origin={origin} existing={Boolean(revision)}
            input={transfer} onInput={setTransfer} guestId={guestId}
            onMatched={(result, priorId) => {
              writeLocalDraft(localKey);
              onSaved(result, { ...result.summary, id: priorId }, result.summary.id === priorId
                ? "Opened saved deck." : "Updated deck · revision " + result.summary.draft?.revision);
              navigate(savedDeckPath(result.summary.id), true);
            }}
            onImport={({ deck, card_details }, replace) => {
              const nextEntries = replace ? deck.entries : [...entries, ...deck.entries];
              const nextName = replace && deck.name && (revision || name === initialName) ? deck.name : name;
              const importedOrigin = workspaceDeckOrigin(deck);
              const nextOrigin = replace || (!revision && entries.length === 0 && importedOrigin.source_url)
                ? importedOrigin : origin;
              const nextSnapshot = identity(nextName, nextEntries, nextOrigin);
              setEntries(nextEntries);
              setTransfer(blankDeckImport(true));
              setDetails((old) => replace ? card_details : { ...old, ...card_details });
              setOrigin(nextOrigin);
              setName(nextName);
              setOpenedCheck(undefined);
              setImportCheckError(undefined);
              setImportCheck(nextEntries.length && (!nextOrigin?.format || nextOrigin.format === "commander") ? {
                snapshot: nextSnapshot,
                draft: { name: nextName, entries: nextEntries, previous_id: undefined, origin: nextOrigin },
              } : undefined);
              setView("visual");
              setStatus(entries.length || revision
                ? replace ? "Draft contents replaced." : "Imported entries added."
                : "Deck imported.");
            }} />}
        {(!meridian || view !== "visual") && overview}
      </div>
    </fieldset>
    {view === "visual" && revision && !archived && !contentDirty &&
      <DeckPerformancePanel key={"performance:" + revision.id} deckId={revision.id} />}
    {showPrimer && <DeckPrimerEditor key={access?.primer ? "editor" : "reader"} deckId={revision?.id} publicDraft={revision ? Boolean(revision.public) : publicDraft}
      value={primer} saved={!access?.primer && !savedPrimer.markdown.trim() ? primer : savedPrimer} editingOnMount={Boolean(access?.primer && restored && primerDirty)} generated={generatedPrimer}
      dirty={primerDirty} saving={primerSaving} locked={locked} archived={archived || !access?.primer}
      unknown={archived && !initial?.primer} onChange={setPrimer} onSave={() => void savePrimer()} />}
    {commanderFormat && entries.length > 0 && <DeckComboPanel entries={entries} />}
    <CodexDeckTools access={access} key={"codex:" + (revision?.id ?? "new")} guestId={guestId} draft={draft}
      snapshot={snapshot} archived={archived} eligible={commanderFormat}
      savedRevision={contentDirty ? undefined : revision?.id} revisionNumber={revision?.draft?.revision}
      replacement={replacement?.snapshot === snapshot ? replacement : undefined}
      onClearReplacement={() => setReplacement(undefined)} onReviewRoles={onReviewRoles}
      bracket={bracket}
      onStage={({ entries: next, card_details, target_bracket }, expected) => {
        if (currentSnapshot.current !== expected) return false;
        setEntries(next);
        if (target_bracket !== undefined) setBracket(target_bracket);
        setDetails((current) => ({ ...current, ...card_details }));
        setView("visual");
        return true;
      }}
      disabled={locked || !valid || !entries.length}
      primerDirty={primerDirty} primerMarkdown={primer.markdown}
      onRefreshPrimer={async (signal) => {
        if (revision) await refreshPrimer(revision.id, signal);
      }} onPrimer={(markdown) => {
        setPrimer((current) => ({ ...current, markdown }));
        setGeneratedPrimer((value) => value + 1);
      }} />
    {revision && !archived && <div className="deck-workspace-footer">
      <button type="button" className="link-button" disabled={locked || dirty || !commanderFormat}
        onClick={() => void playSaved()}>{busy === "play" ? "Opening table…" : meridian ? "Play saved deck · Invite only" : "Play saved deck"}</button>
      <button ref={removalTrigger} type="button" className="link-button" aria-haspopup="dialog"
        disabled={locked} onClick={askToRemove}>Remove saved deck</button>
    </div>}
    {revision?.draft && <DeckRevisionSummary key={revision.id + ":" + primerVersion} current={revision} showPrimer={showPrimer} />}
    </div>
  </section>;
}
