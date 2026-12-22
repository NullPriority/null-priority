import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api, deckProviderHint, type CodexSeatConfiguration, type CodexSeatInput, type Room, type SavedDeck } from "./api";
import "./codex-seat-form.css";
import { collectionOf, deckSourceFor, RoomDeckPicker, type RoomLibrary } from "./RoomDeckPicker";
import { CodexDeckAssignments } from "./CodexDeckAssignments";

const effortLabels = new Map([
  ["minimal", "Minimal"], ["low", "Low"], ["medium", "Medium"], ["high", "High"],
  ["xhigh", "Extra high"], ["max", "Max"], ["ultra", "Ultra"], ["persistent", "Persistent"],
]);

type BatchSeats = "vacant" | "table";
type DeckSource = "text" | "link" | "saved";

function shuffleDecks(decks: SavedDeck[]) {
  const shuffled = [...decks];
  for (let index = shuffled.length - 1; index > 0; index--) {
    const other = Math.floor(Math.random() * (index + 1));
    [shuffled[index], shuffled[other]] = [shuffled[other], shuffled[index]];
  }
  return shuffled;
}

export function CodexSeatForm({ roomId, openSeats, ownSeat, canSetUpCodexTable, library, target, onAvailableChange, refreshConnection, disabled, backfillVacancies = false, onPendingChange, onAdded }: {
  roomId: string;
  openSeats: string[];
  ownSeat?: string;
  canSetUpCodexTable: boolean;
  library: RoomLibrary;
  target?: { seat: string };
  onAvailableChange: (available: boolean) => void;
  refreshConnection: number;
  disabled: boolean;
  backfillVacancies?: boolean;
  onPendingChange: (pending: boolean) => void;
  onAdded: (room: Room, seats: string[]) => void;
}) {
  const { saved: savedDecks } = library;
  const [pilotOpen, setPilotOpen] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [deckNames, setDeckNames] = useState<Record<string, string>>({});
  const panel = useRef<HTMLDetailsElement>(null);
  const summary = openSeats.length || (ownSeat && !backfillVacancies) ? "Add Codex seat"
    : ownSeat ? "Codex seat options" : "Codex seats";
  const [config, setConfig] = useState<CodexSeatConfiguration>();
  const [settingsAttempt, setSettingsAttempt] = useState(0);
  const [settingsState, setSettingsState] = useState<"unavailable" | "checking">();
  const [selectedSeat, setSelectedSeat] = useState("");
  const [replacementSeat, setReplacementSeat] = useState("");
  const [modelId, setModelId] = useState("");
  const [effort, setEffort] = useState("");
  const [ultrafast, setUltrafast] = useState(false);
  const [name, setName] = useState("");
  const [commander, setCommander] = useState("");
  const [selectedSource, setSource] = useState<DeckSource>();
  const [libraryChoice, setLibraryChoice] = useState("");
  const [batch, setBatch] = useState<BatchSeats>();
  const [batchDeckIds, setBatchDeckIds] = useState<Record<string, string>>({});
  const [checkingSeats, setCheckingSeats] = useState<string[]>([]);
  const randomDeckOrder = useMemo(() => shuffleDecks(savedDecks), [roomId, savedDecks]);
  const [decklist, setDecklist] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [instructions, setInstructions] = useState("");
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void api.codexSeats(roomId, controller.signal).then((result) => {
      if (!controller.signal.aborted) {
        setConfig(result);
        setSettingsState(undefined);
      }
    }).catch((caught) => {
      if (!controller.signal.aborted) {
        const unavailable = settingsAttempt > 0 || refreshConnection > 0
          || !(caught instanceof ApiError) || caught.status >= 500 || [408, 429].includes(caught.status);
        setSettingsState(unavailable ? "unavailable" : undefined);
      }
    });
    return () => controller.abort();
  }, [roomId, settingsAttempt, refreshConnection]);

  useEffect(() => {
    onAvailableChange(Boolean(config?.enabled && config.models.length && !settingsState));
  }, [config, settingsState, onAvailableChange]);

  useEffect(() => {
    if (!target || !panel.current) return;
    setSelectedSeat(target.seat);
    setReplacementSeat("");
    setBatch(undefined);
    setProblem("");
    panel.current.open = true;
    panel.current.querySelector("summary")?.focus({ preventScroll: true });
    panel.current.scrollIntoView({ block: "nearest", behavior: "instant" });
  }, [target]);

  useEffect(() => {
    if (expanded && backfillVacancies && panel.current) {
      const block = panel.current.clientHeight > window.innerHeight ? "start" : "nearest";
      panel.current.scrollIntoView({ block, behavior: "instant" });
    }
  }, [expanded, batch, backfillVacancies]);

  useEffect(() => {
    if (!openSeats.length && !batch && !replacementSeat && !problem && !pending && panel.current
        && !(backfillVacancies && selectedSeat)) panel.current.open = false;
  }, [openSeats.length, batch, replacementSeat, problem, pending, backfillVacancies, selectedSeat]);

  useEffect(() => {
    if (refreshConnection && panel.current) panel.current.open = true;
  }, [refreshConnection]);

  function checkSettings() {
    setSettingsState("checking");
    setSettingsAttempt((attempt) => attempt + 1);
  }

  if (settingsState) return <details ref={panel} className="codex-seat-setup" onToggle={event => setExpanded(event.currentTarget.open)}>
    <summary>{summary}</summary>
    <div className="codex-seat-setup-body">
      {settingsState === "checking" ? <p role="status">Checking Codex settings…</p> : <>
        <p role="alert">Codex settings are temporarily unavailable.</p>
        <button type="button" className="secondary-button" disabled={disabled}
          onClick={checkSettings}>Retry loading Codex settings</button>
      </>}
    </div>
  </details>;
  if (!config?.enabled) return null;
  const replacingOwnSeat = Boolean(ownSeat) && replacementSeat === ownSeat;
  const lostSeat = backfillVacancies && selectedSeat && !openSeats.includes(selectedSeat) && !replacingOwnSeat;
  const openSeat = lostSeat ? undefined : openSeats.includes(selectedSeat) ? selectedSeat : openSeats[0];
  const seat = replacingOwnSeat ? ownSeat : openSeat;
  const preferredModel = backfillVacancies ? config.models.find(option => option.id === "gpt-6.2-sol") : undefined;
  const model = config.models.find(option => option.id === modelId) ?? preferredModel ?? config.models[0];
  const efforts = model?.reasoning_efforts ?? [];
  const defaultEffort = backfillVacancies && efforts.includes("low") ? "low" : efforts[0];
  const selectedEffort = efforts.includes(effort) ? effort : defaultEffort;
  const locked = disabled || Boolean(pending);
  const source = selectedSource ?? (backfillVacancies || savedDecks.length ? "saved" : "text");
  const deckSource = source === "text" ? decklist.trim() : sourceUrl.trim();
  const libraryId = libraryChoice || (!backfillVacancies && selectedSource === undefined ? randomDeckOrder[0]?.id : "");
  const targets = batch === "table" && ownSeat ? [...openSeats, ownSeat] : openSeats;
  const batchReady = targets.length > 0 && (batch !== "table" || canSetUpCodexTable) && targets.every(
    target => batchDeckIds[target] && (collectionOf(batchDeckIds[target]) !== "saved"
      || savedDecks.some(deck => deck.id === batchDeckIds[target])),
  );
  const canAdd = model && selectedEffort && (batch ? batchReady :
    seat && (source === "saved" ? libraryId : name.trim() && deckSource));

  function setUpBatch(mode: BatchSeats) {
    const seats = mode === "table" && ownSeat ? [...openSeats, ownSeat] : openSeats;
    setBatchDeckIds(randomDeckOrder.length ? Object.fromEntries(seats.map((target, index) =>
      [target, randomDeckOrder[index % randomDeckOrder.length].id])) : {});
    setReplacementSeat("");
    setProblem("");
    setBatch(mode);
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    if (locked || !canAdd || !model || !selectedEffort) return;
    setPending(true);
    onPendingChange(true);
    setProblem("");
    const shared = {
      model: model.id,
      reasoning_effort: selectedEffort,
      ultrafast: model.ultrafast && ultrafast,
      instructions: instructions.trim() || undefined,
    };
    const singleDeck = source === "saved" ? deckSourceFor(libraryId) : {
      name: name.trim(), commander: commander.trim() || undefined,
      ...(source === "text" ? { decklist: deckSource } : { source_url: deckSource }),
    };
    const requested = batch ? targets : seat ? [seat] : [];
    const delegatedSeat = batch === "table" ? ownSeat : undefined;
    async function addSeat(target: string) {
      const input: CodexSeatInput = {
        ...shared,
        ...(batch ? deckSourceFor(batchDeckIds[target]) : singleDeck),
        ...(target === ownSeat ? { replace_own_seat: true } : {}),
        ...(backfillVacancies && batch === "vacant" && collectionOf(batchDeckIds[target]) === "saved" ? { backfill: true } : {}),
      };
      try {
        return (await api.addCodexSeat(roomId, target, input)).room;
      } finally {
        setCheckingSeats(current => current.filter(checking => checking !== target));
      }
    }

    const vacancies = requested.filter(target => target !== delegatedSeat);
    setCheckingSeats(vacancies);
    try {
      const results = await Promise.allSettled(vacancies.map(addSeat));
      const added = vacancies.filter((_, index) => results[index].status === "fulfilled");
      const problems = results.flatMap((result, index) => result.status === "rejected"
        ? [`Seat ${vacancies[index]}: ${result.reason instanceof Error ? result.reason.message : "Couldn’t add a Codex player."}`] : []);
      let missingPermission = results.some(result => result.status === "rejected"
        && result.reason instanceof ApiError && result.reason.status === 403);

      if (delegatedSeat && !problems.length) {
        setCheckingSeats([delegatedSeat]);
        try {
          await addSeat(delegatedSeat);
          added.push(delegatedSeat);
        } catch (error) {
          missingPermission ||= error instanceof ApiError && error.status === 403;
          problems.push(error instanceof Error ? error.message : "Couldn’t assign the host seat.");
        }
      }

      if (missingPermission) {
        const updated = await api.codexSeats(roomId).catch(() => undefined);
        if (updated) setConfig(updated);
      }
      const latestRoom = (await api.room(roomId).catch(() => undefined))?.room;
      if (latestRoom) onAdded(latestRoom, added);

      if (problems.length) {
        if (panel.current) panel.current.open = true;
        setProblem(problems.join(" "));
        return;
      }
      if (backfillVacancies && panel.current) {
        const focused = panel.current.contains(document.activeElement);
        panel.current.open = false;
        if (focused) panel.current.querySelector("summary")?.focus();
      }
      setLibraryChoice("");
      if (backfillVacancies) setSource(undefined);
      setSelectedSeat("");
      setReplacementSeat("");
      setBatch(undefined);
      setName("");
      setCommander("");
      setDecklist("");
      setSourceUrl("");
      setInstructions("");
    } finally {
      setCheckingSeats([]);
      setPending(false);
      onPendingChange(false);
    }
  }

  return <details ref={panel} className="codex-seat-setup"
    onToggle={event => {
      const open = event.currentTarget.open;
      setExpanded(open);
      if (open && backfillVacancies && !selectedSeat && openSeats.length) setSelectedSeat(openSeats[0]);
    }}
    onKeyDown={event => {
      if (event.key === "Escape" && !event.defaultPrevented) {
        event.currentTarget.open = false;
        event.currentTarget.querySelector("summary")?.focus();
      }
    }}>
    <summary>{summary}</summary>
    <div className="codex-seat-setup-body">
      <div className="codex-seat-modes">
        <p>Codex uses the configured ChatGPT account’s allowance.</p>
        {problem && <p className="error-banner" role="alert">{problem}</p>}
        {batch ? <>
          {batch === "table" && <p>Codex will take your seat last. You’ll watch the game and can start it as host.</p>}
          {backfillVacancies && <p>Model, effort and playstyle apply to all selected seats.</p>}
          {batch === "table" && !canSetUpCodexTable && <p role="status">Another player has joined. Cancel this setup to keep their seat.</p>}
          <button type="button" className="secondary-button" disabled={locked} onClick={() => {
            setBatch(undefined);
            setProblem("");
          }}>Cancel batch setup</button>
        </> : <>
          {(openSeats.length >= (backfillVacancies ? 1 : 2) || canSetUpCodexTable) && <div className="codex-seat-shortcuts">
            {openSeats.length >= (backfillVacancies ? 1 : 2) && <button type="button" className="secondary-button" disabled={locked}
              onClick={() => setUpBatch("vacant")}>Fill vacant seats with Codex</button>}
            {canSetUpCodexTable && <button type="button" className="secondary-button" disabled={locked}
              onClick={() => setUpBatch("table")}>Set up an all-Codex table</button>}
          </div>}
          {ownSeat && (replacingOwnSeat ? <>
          <p>Codex will take your seat ({ownSeat}). You’ll watch the game and can still start it as host.</p>
          <button type="button" className="secondary-button" disabled={locked}
            onClick={() => setReplacementSeat("")}>Cancel seat replacement</button>
        </> : <button type="button" className="secondary-button" disabled={locked}
          onClick={() => setReplacementSeat(ownSeat)}>Use Codex for my seat</button>)}
        </>}
      </div>
      {lostSeat && !batch && !pending && <p role="alert">Seat {selectedSeat} is no longer open. Choose another seat.</p>}
      {!batch && !openSeats.length && !replacingOwnSeat ? <p>No vacant seat is available.</p>
        : model ? <form onSubmit={add} className="codex-seat-editor">
        <fieldset disabled={locked}>
          <div className="codex-pilot-settings">
            {backfillVacancies && <button type="button" className="codex-customize secondary-button" aria-expanded={pilotOpen}
              onClick={() => setPilotOpen(open => !open)}>
              {pilotOpen ? "Hide settings" : "Pilot settings"} · {model.label} · {effortLabels.get(selectedEffort) ?? selectedEffort}
            </button>}
            <div className="codex-seat-fields">
              {!batch && !replacingOwnSeat && <label>Open seat
                <select value={seat ?? ""} onChange={(event) => setSelectedSeat(event.target.value)}>
                  <option value="" disabled>Choose an open seat</option>
                  {openSeats.map((option) => <option value={option} key={option}>Seat {option}</option>)}
                </select>
              </label>}
              <label className="codex-custom-field">Model
                <select value={model.id} onChange={(event) => {
                  const next = config.models.find((option) => option.id === event.target.value);
                  setModelId(event.target.value);
                  if (!next?.ultrafast) setUltrafast(false);
                }}>
                  {config.models.map((option) => <option value={option.id} key={option.id}>{option.label}</option>)}
                </select>
              </label>
              <label className="codex-custom-field">Reasoning effort
                <select value={selectedEffort ?? ""} onChange={(event) => setEffort(event.target.value)}>
                  {efforts.map((option, index) =>
                    <option value={option} key={option}>{effortLabels.get(option) ?? `Effort ${index + 1}`}</option>)}
                </select>
              </label>
            </div>
            <label className="codex-seat-speed codex-custom-field">
              <input type="checkbox" checked={model.ultrafast && ultrafast} disabled={!model.ultrafast}
                onChange={(event) => setUltrafast(event.target.checked)} />
              Ultrafast
              {!model.ultrafast && <small>Unavailable for this model</small>}
            </label>
            <label className="codex-custom-field">{backfillVacancies ? "Playstyle instructions (optional)" : "Playing instructions (optional)"}
              <textarea rows={batch && backfillVacancies ? 2 : 3} value={instructions} maxLength={2000}
                onChange={(event) => setInstructions(event.target.value)} />
            </label>
          </div>
          <div className="codex-deck-settings">
            {batch ? <CodexDeckAssignments library={library} targets={targets} deckIds={batchDeckIds} names={deckNames}
              replaceable={backfillVacancies && batch === "vacant"} meridian={backfillVacancies} expanded={expanded}
              busy={locked} onChoose={(target, id, name) => {
                if (name) setDeckNames(current => ({ ...current, [id]: name }));
                setBatchDeckIds(current => ({ ...current, [target]: id }));
              }} /> : <>
              {backfillVacancies ? <div className="codex-input-method" role="group" aria-label="Deck input">
                {(["saved", "link", "text"] as const).map(method =>
                  <button type="button" className="secondary-button" key={method} aria-pressed={source === method}
                    onClick={() => setSource(method)}>{method === "saved" ? "Deck library" : method === "link" ? "Import link" : "Paste list"}</button>)}
              </div> : <label>Deck source
                <select value={source} onChange={(event) => {
                  const value = event.target.value;
                  if (value === "saved" && !backfillVacancies && !libraryChoice) setLibraryChoice(randomDeckOrder[0]?.id ?? "");
                  setSource(value === "saved" || value === "link" ? value : "text");
                }}>
                  <option value="text">Paste deck list</option>
                  <option value="link">Public deck link</option>
                  <option value="saved">Deck library</option>
                </select>
              </label>}
              {source === "saved" ? (expanded || libraryId) && <RoomDeckPicker library={library} selectedId={libraryId}
                savedLabel="Your saved deck" meridian={backfillVacancies} busy={locked} onChoose={(id, title) => {
                  if (title) setDeckNames(names => ({ ...names, [id]: title }));
                  setSource("saved");
                  setLibraryChoice(id);
                }} /> : <div className="codex-seat-fields">
                <label>Deck name
                  <input value={name} maxLength={100} required onChange={(event) => setName(event.target.value)} />
                </label>
                <label>Commander (optional)
                  <input value={commander} maxLength={160} placeholder="Use the deck’s commander"
                    onChange={(event) => setCommander(event.target.value)} />
                </label>
              </div>}
              {source === "text" && <label>Pasted deck list
                <textarea rows={5} value={decklist} maxLength={32_000} required
                  onChange={(event) => setDecklist(event.target.value)} />
                <small>Include the commander in the list or enter it above.</small>
              </label>}
              {source === "link" && <label>Public deck link
                <input type="url" value={sourceUrl} maxLength={400} required
                  aria-label="Public deck link" aria-describedby="seat-deck-sites" onChange={(event) => setSourceUrl(event.target.value)} />
                <small id="seat-deck-sites">{deckProviderHint}</small>
              </label>}
            </>}
          </div>
          <div className="codex-confirm">
            {backfillVacancies && seat && !batch && !pending &&
              <strong>Seat {seat}{source === "saved" && deckNames[libraryId] ? " · " + deckNames[libraryId] : ""}</strong>}
            {pending && <p role="status">{!batch ? "Checking the deck and adding the Codex player…"
              : checkingSeats.length ? `Checking ${checkingSeats.length === 1 ? "seat" : "seats"} ${checkingSeats.join(", ")}…`
              : "Updating seats…"}</p>}
            {backfillVacancies && <button type="button" className="quiet-button" onClick={() => {
              if (panel.current) panel.current.open = false;
              panel.current?.querySelector("summary")?.focus();
            }}>Close</button>}
            <button type="submit" className={backfillVacancies ? undefined : "secondary-button"} disabled={!canAdd}>
              {batch ? `Add ${targets.length} Codex ${targets.length === 1 ? "player" : "players"}` :
                replacingOwnSeat ? "Replace my seat with Codex" : "Add Codex player"}
            </button>
          </div>
        </fieldset>
      </form> : <p>No Codex models are available.</p>}
    </div>
  </details>;
}
