import { type FormEvent, useEffect, useRef, useState } from "react";
import { ApiError, api, type CodexSeatConfiguration, type Room } from "./api";
import "./codex-seat-form.css";

const effortLabels = new Map([
  ["minimal", "Minimal"], ["low", "Low"], ["medium", "Medium"], ["high", "High"],
  ["xhigh", "Extra high"], ["max", "Max"], ["ultra", "Ultra"],
]);

export function CodexSeatForm({ roomId, openSeats, refreshConnection, disabled, onAdded }: {
  roomId: string;
  openSeats: string[];
  refreshConnection: number;
  disabled: boolean;
  onAdded: (room: Room, seat: string) => void;
}) {
  const panel = useRef<HTMLDetailsElement>(null);
  const summary = openSeats.length ? "Add Codex seat" : "Codex seat connection";
  const [config, setConfig] = useState<CodexSeatConfiguration>();
  const [settingsAttempt, setSettingsAttempt] = useState(0);
  const [settingsState, setSettingsState] = useState<"unavailable" | "checking">();
  const [code, setCode] = useState("");
  const [selectedSeat, setSelectedSeat] = useState(openSeats[0] ?? "");
  const [modelId, setModelId] = useState("");
  const [effort, setEffort] = useState("");
  const [ultrafast, setUltrafast] = useState(false);
  const [callLimit, setCallLimit] = useState<string>();
  const [name, setName] = useState("");
  const [commander, setCommander] = useState("");
  const [source, setSource] = useState<"text" | "link">("text");
  const [decklist, setDecklist] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [instructions, setInstructions] = useState("");
  const [pending, setPending] = useState<"pair" | "add">();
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
          || (caught instanceof ApiError && caught.status === 503);
        setSettingsState(unavailable ? "unavailable" : undefined);
      }
    });
    return () => controller.abort();
  }, [roomId, settingsAttempt, refreshConnection]);

  useEffect(() => {
    if (!openSeats.length && panel.current) panel.current.open = false;
  }, [openSeats.length]);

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
  const seat = openSeats.includes(selectedSeat) ? selectedSeat : "";
  const model = config.models.find((option) => option.id === modelId) ?? config.models[0];
  const efforts = model?.reasoning_efforts ?? [];
  const selectedEffort = efforts.includes(effort) ? effort : efforts[0];
  const limitInput = callLimit ?? String(config.default_call_limit);
  const limit = Number(limitInput);
  const locked = disabled || Boolean(pending);
  const deckSource = source === "text" ? decklist.trim() : sourceUrl.trim();
  const canAdd = seat && model && selectedEffort && name.trim() && deckSource
    && Number.isSafeInteger(limit) && limit >= 1 && limit <= config.max_call_limit;

  async function pair(event: FormEvent) {
    event.preventDefault();
    const pairingCode = code.trim();
    if (locked || pairingCode.length < 32) return;
    setCode("");
    setProblem("");
    setPending("pair");
    try {
      await api.authorizeCodexSeats(roomId, pairingCode);
      checkSettings();
    } catch (caught) {
      setProblem(caught instanceof Error ? caught.message : "Couldn’t connect this browser to Codex.");
    } finally {
      setPending(undefined);
    }
  }

  async function add(event: FormEvent) {
    event.preventDefault();
    if (locked || !canAdd || !model || !seat || !selectedEffort) return;
    setPending("add");
    setProblem("");
    try {
      const result = await api.addCodexSeat(roomId, seat, {
        model: model.id,
        reasoning_effort: selectedEffort,
        ultrafast: model.ultrafast && ultrafast,
        call_limit: limit,
        name: name.trim(),
        commander: commander.trim() || undefined,
        ...(source === "text" ? { decklist: deckSource } : { source_url: deckSource }),
        instructions: instructions.trim() || undefined,
      });
      setSelectedSeat("");
      setName("");
      setCommander("");
      setDecklist("");
      setSourceUrl("");
      setInstructions("");
      onAdded(result.room, seat);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 403) {
        const updated = await api.codexSeats(roomId).catch(() => undefined);
        if (updated?.enabled && !updated.connected) setConfig(updated);
      }
      setProblem(caught instanceof Error ? caught.message : "Couldn’t add a Codex player.");
    } finally {
      setPending(undefined);
    }
  }

  return <details ref={panel} className="codex-seat-setup">
    <summary>{summary}</summary>
    <div className="codex-seat-setup-body">
      <p>Codex uses the configured ChatGPT account’s allowance. The call limit caps requests from this seat.</p>
      {problem && <p className="error-banner" role="alert">{problem}</p>}
      {!config.connected ? <form onSubmit={pair} className="codex-seat-pair">
        <label>Codex pairing code
          <input type="password" autoComplete="off" spellCheck={false} minLength={32} maxLength={128}
            value={code} disabled={locked} onChange={(event) => setCode(event.target.value)} />
        </label>
        <button type="submit" className="secondary-button" disabled={locked || code.trim().length < 32}>
          {pending === "pair" ? "Connecting…" : "Pair Codex"}
        </button>
      </form> : !openSeats.length ? <p>This browser is paired for Codex seats.</p>
        : model ? <form onSubmit={add} className="codex-seat-editor">
        <fieldset disabled={locked}>
          <div className="codex-seat-fields">
            <label>Open seat
              <select value={seat} onChange={(event) => setSelectedSeat(event.target.value)}>
                <option value="" disabled>Choose an open seat</option>
                {openSeats.map((option) => <option value={option} key={option}>Seat {option}</option>)}
              </select>
            </label>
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
            <label>Call limit
              <input type="number" min={1} max={config.max_call_limit} step={1} required
                value={limitInput} onChange={(event) => setCallLimit(event.target.value)} />
            </label>
          </div>
          <label className="codex-seat-speed">
            <input type="checkbox" checked={model.ultrafast && ultrafast} disabled={!model.ultrafast}
              onChange={(event) => setUltrafast(event.target.checked)} />
            Ultrafast
            {!model.ultrafast && <small>Unavailable for this model</small>}
          </label>
          <div className="codex-seat-fields">
            <label>Deck name
              <input value={name} maxLength={100} required onChange={(event) => setName(event.target.value)} />
            </label>
            <label>Commander (optional)
              <input value={commander} maxLength={160} placeholder="Use the deck’s commander"
                onChange={(event) => setCommander(event.target.value)} />
            </label>
            <label>Deck source
              <select value={source} onChange={(event) => setSource(event.target.value === "link" ? "link" : "text")}>
                <option value="text">Paste deck list</option>
                <option value="link">Moxfield or Archidekt link</option>
              </select>
            </label>
          </div>
          {source === "text" ? <label>Pasted deck list
            <textarea rows={5} value={decklist} maxLength={32_000} required
              onChange={(event) => setDecklist(event.target.value)} />
            <small>Include the commander in the list or enter it above.</small>
          </label> : <label>Public deck link
            <input type="url" value={sourceUrl} maxLength={400} required
              onChange={(event) => setSourceUrl(event.target.value)} />
          </label>}
          <label>Playing instructions (optional)
            <textarea rows={3} value={instructions} maxLength={2000}
              onChange={(event) => setInstructions(event.target.value)} />
          </label>
          <button type="submit" className="secondary-button" disabled={!canAdd}>Add Codex player</button>
        </fieldset>
        {pending === "add" && <p role="status">Checking the deck and adding the Codex player…</p>}
      </form> : <p>No Codex models are available.</p>}
    </div>
  </details>;
}
