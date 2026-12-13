import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api, type CodexSeatConfiguration, type CodexSeatInput, type Room, type SavedDeck } from "./api";
import "./codex-seat-form.css";
import { savedDeckOptionLabel } from "./deckOptionLabel";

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

export function CodexSeatForm({ roomId, openSeats, ownSeat, canSetUpCodexTable, savedDecks, refreshConnection, disabled, backfillVacancies = false, onPendingChange, onAdded }: {
  roomId: string;
  openSeats: string[];
  ownSeat?: string;
  canSetUpCodexTable: boolean;
  savedDecks: SavedDeck[];
  refreshConnection: number;
  disabled: boolean;
  backfillVacancies?: boolean;
  onPendingChange: (pending: boolean) => void;
  onAdded: (room: Room, seats: string[]) => void;
}) {
  const panel = useRef<HTMLDetailsElement>(null);
  const summary = openSeats.length || ownSeat ? "Add Codex seat" : "Codex seats";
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
  const [savedDeckId, setSavedDeckId] = useState("");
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
    if (!openSeats.length && !batch && panel.current) panel.current.open = false;
  }, [openSeats.length, batch]);

  useEffect(() => {
    if (refreshConnection && panel.current) panel.current.open = true;
  }, [refreshConnection]);

  function checkSettings() {
    setSettingsState("checking");
    setSettingsAttempt((attempt) => attempt + 1);
  }

  if (settingsState) return <details ref={panel} className="codex-seat-setup">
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
  const openSeat = openSeats.includes(selectedSeat) ? selectedSeat : openSeats[0];
  const seat = replacingOwnSeat ? ownSeat : openSeat;
  const preferredModel = backfillVacancies ? config.models.find(option => option.id === "gpt-6.2-sol") : undefined;
  const model = config.models.find(option => option.id === modelId) ?? preferredModel ?? config.models[0];
  const efforts = model?.reasoning_efforts ?? [];
  const defaultEffort = backfillVacancies && efforts.includes("low") ? "low" : efforts[0];
  const selectedEffort = efforts.includes(effort) ? effort : defaultEffort;
  const locked = disabled || Boolean(pending);
  const source = selectedSource ?? (savedDecks.length ? "saved" : "text");
  const deckSource = source === "text" ? decklist.trim() : sourceUrl.trim();
  const savedDeck = savedDecks.find((deck) => deck.id === savedDeckId) ?? randomDeckOrder[0];
  const targets = batch === "table" && ownSeat ? [...openSeats, ownSeat] : openSeats;
  const batchReady = targets.length > 0 && (batch !== "table" || canSetUpCodexTable) && targets.every(
    (target) => savedDecks.some((deck) => deck.id === batchDeckIds[target]),
  );
  const canAdd = model && selectedEffort && (batch ? batchReady :
    seat && (source === "saved" ? savedDeck : name.trim() && deckSource));

  function setUpBatch(mode: BatchSeats) {
    if (!randomDeckOrder.length) return;
    const seats = mode === "table" && ownSeat ? [...openSeats, ownSeat] : openSeats;
    setBatchDeckIds(Object.fromEntries(seats.map((target, index) => [target, randomDeckOrder[index % randomDeckOrder.length].id])));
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
    const singleDeck = source === "saved" ? { saved_deck_id: savedDeck?.id } : {
      name: name.trim(), commander: commander.trim() || undefined,
      ...(source === "text" ? { decklist: deckSource } : { source_url: deckSource }),
    };
    const requested = batch ? targets : seat ? [seat] : [];
    const delegatedSeat = batch === "table" ? ownSeat : undefined;
    async function addSeat(target: string) {
      const input: CodexSeatInput = {
        ...shared,
        ...(batch ? { saved_deck_id: batchDeckIds[target] } : singleDeck),
        ...(target === ownSeat ? { replace_own_seat: true } : {}),
        ...(backfillVacancies && batch === "vacant" ? { backfill: true } : {}),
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
        setProblem(problems.join(" "));
        return;
      }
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

  return <details ref={panel} className="codex-seat-setup">
    <summary>{summary}</summary>
    <div className="codex-seat-setup-body">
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
          {openSeats.length >= (backfillVacancies ? 1 : 2) && <button type="button" className="secondary-button" disabled={locked || !savedDecks.length}
            onClick={() => setUpBatch("vacant")}>Fill vacant seats with Codex</button>}
          {canSetUpCodexTable && <button type="button" className="secondary-button" disabled={locked || !savedDecks.length}
            onClick={() => setUpBatch("table")}>Set up an all-Codex table</button>}
        </div>}
        {(openSeats.length >= (backfillVacancies ? 1 : 2) || canSetUpCodexTable) && !savedDecks.length && <p>Save a deck to fill multiple seats at once.</p>}
        {ownSeat && (replacingOwnSeat ? <>
        <p>Codex will take your seat ({ownSeat}). You’ll watch the game and can still start it as host.</p>
        <button type="button" className="secondary-button" disabled={locked}
          onClick={() => setReplacementSeat("")}>Cancel seat replacement</button>
      </> : <button type="button" className="secondary-button" disabled={locked}
        onClick={() => setReplacementSeat(ownSeat)}>Use Codex for my seat</button>)}
      </>}
      {!batch && !openSeats.length && !replacingOwnSeat ? <p>No vacant seat is available.</p>
        : model ? <form onSubmit={add} className="codex-seat-editor">
        <fieldset disabled={locked}>
          <div className="codex-seat-fields">
            {!batch && !replacingOwnSeat && <label>Open seat
              <select value={seat ?? ""} onChange={(event) => setSelectedSeat(event.target.value)}>
                <option value="" disabled>Choose an open seat</option>
                {openSeats.map((option) => <option value={option} key={option}>Seat {option}</option>)}
              </select>
            </label>}
            <label>Model
              <select value={model.id} onChange={(event) => {
                const next = config.models.find((option) => option.id === event.target.value);
                setModelId(event.target.value);
                if (!next?.ultrafast) setUltrafast(false);
              }}>
                {config.models.map((option) => <option value={option.id} key={option.id}>{option.label}</option>)}
              </select>
            </label>
            <label>Reasoning effort
              <select value={selectedEffort ?? ""} onChange={(event) => setEffort(event.target.value)}>
                {efforts.map((option, index) =>
                  <option value={option} key={option}>{effortLabels.get(option) ?? `Effort ${index + 1}`}</option>)}
              </select>
            </label>
          </div>
          <label className="codex-seat-speed">
            <input type="checkbox" checked={model.ultrafast && ultrafast} disabled={!model.ultrafast}
              onChange={(event) => setUltrafast(event.target.checked)} />
            Ultrafast
            {!model.ultrafast && <small>Unavailable for this model</small>}
          </label>
          {batch ? <div className="codex-seat-fields">
            {targets.map((target) => <label key={target}>Seat {target} deck
              <select value={batchDeckIds[target] ?? ""} onChange={(event) => {
                const id = event.target.value;
                setBatchDeckIds((previous) => ({ ...previous, [target]: id }));
              }}>
                <option value="" disabled>Choose a saved deck</option>
                {savedDecks.map((deck) => <option value={deck.id} key={deck.id}>{backfillVacancies ? savedDeckOptionLabel(deck) : deck.name}</option>)}
              </select>
            </label>)}
          </div> : <div className="codex-seat-fields">
            <label>Deck source
              <select value={source} onChange={(event) => {
                const value = event.target.value;
                setSource(value === "saved" || value === "link" ? value : "text");
              }}>
                <option value="text">Paste deck list</option>
                <option value="link">Moxfield or Archidekt link</option>
                <option value="saved" disabled={savedDecks.length === 0}>Saved deck</option>
              </select>
            </label>
            {source === "saved" ? <label>Your saved deck
              <select value={savedDeck?.id ?? ""} onChange={(event) => setSavedDeckId(event.target.value)}>
                {savedDecks.map((deck) => <option value={deck.id} key={deck.id}>{backfillVacancies ? savedDeckOptionLabel(deck) : deck.name}</option>)}
              </select>
            </label> : <>
              <label>Deck name
                <input value={name} maxLength={100} required onChange={(event) => setName(event.target.value)} />
              </label>
              <label>Commander (optional)
                <input value={commander} maxLength={160} placeholder="Use the deck’s commander"
                  onChange={(event) => setCommander(event.target.value)} />
              </label>
            </>}
          </div>}
          {!batch && source === "text" && <label>Pasted deck list
            <textarea rows={5} value={decklist} maxLength={32_000} required
              onChange={(event) => setDecklist(event.target.value)} />
            <small>Include the commander in the list or enter it above.</small>
          </label>}
          {!batch && source === "link" && <label>Public deck link
            <input type="url" value={sourceUrl} maxLength={400} required
              onChange={(event) => setSourceUrl(event.target.value)} />
          </label>}
          <label>{backfillVacancies ? "Playstyle instructions (optional)" : "Playing instructions (optional)"}
            <textarea rows={batch && backfillVacancies ? 2 : 3} value={instructions} maxLength={2000}
              onChange={(event) => setInstructions(event.target.value)} />
          </label>
          <button type="submit" className="secondary-button" disabled={!canAdd}>
            {batch ? `Add ${targets.length} Codex ${targets.length === 1 ? "player" : "players"}` :
              replacingOwnSeat ? "Replace my seat with Codex" : "Add Codex player"}
          </button>
        </fieldset>
        {pending && <p role="status">{!batch ? "Checking the deck and adding the Codex player…"
          : checkingSeats.length ? `Checking ${checkingSeats.length === 1 ? "seat" : "seats"} ${checkingSeats.join(", ")}…`
          : "Updating seats…"}</p>}
      </form> : <p>No Codex models are available.</p>}
    </div>
  </details>;
}
