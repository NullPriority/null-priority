import { useRef, useState } from "react";
import { ApiError, api, deckProviderHint, errorMessage, type LegalityConfirmationRequired, type Room } from "./api";
import type { LocalAiLevel, LocalAiSeatInput } from "./api/types/rooms";
import { defaultDifficulty, LocalAiDifficulty } from "./LocalAiDifficulty";
import { deckSourceFor, PreconSwap, RoomDeckPicker, type RoomLibrary } from "./RoomDeckPicker";
import decks from "./localAiDecks.json";
import styles from "./localAi.module.css";

const sources = {
  preset: "Demo deck", library: "Deck library", text: "Paste list", link: "Public deck link",
};

export function LocalAiSeatForm({ roomId, openSeats, ownSeat, library, meridian, disabled, onPending, onAdded }: {
  roomId: string;
  openSeats: string[];
  ownSeat?: string;
  library: RoomLibrary;
  meridian: boolean;
  disabled: boolean;
  onPending: (pending: boolean) => void;
  onAdded: (room: Room, seat: string) => void;
}) {
  const panel = useRef<HTMLDetailsElement>(null);
  const submitting = useRef(false);
  const [seat, setSeat] = useState("");
  const [levels, setLevels] = useState<Record<string, LocalAiLevel>>({});
  const difficulty = levels[seat] ?? defaultDifficulty;
  const [source, setSource] = useState<keyof typeof sources>("preset");
  const [preset, setPreset] = useState(0);
  const [selection, setSelection] = useState({ id: "", name: "" });
  const [alternate, setAlternate] = useState("");
  const [name, setName] = useState("");
  const [commander, setCommander] = useState("");
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<LegalityConfirmationRequired>();
  const replacing = seat === ownSeat;
  const available = replacing || openSeats.includes(seat);
  const saved = deckSourceFor(selection.id);
  const chosen = decks[preset];
  const complete = source === "preset" || (source === "library" ? selection.id
    : name.trim() && (source === "text" ? text.trim() : url.trim()));

  function resetWarning() {
    setPreview(undefined);
    setError("");
  }

  async function assign(confirmation?: string) {
    if (submitting.current || disabled || !complete || !available) return;
    const deck: LocalAiSeatInput = source === "preset"
      ? { name: chosen.name, commander: chosen.commander, decklist: chosen.list }
      : source === "library"
        ? { name: selection.name || "Commander deck", ...saved, precon_commander: alternate || undefined }
        : { name: name.trim(), commander: commander.trim(),
            ...(source === "text" ? { decklist: text } : { source_url: url.trim() }) };
    submitting.current = true;
    setPending(true);
    onPending(true);
    resetWarning();
    try {
      const { room } = await api.addLocalAiSeat(roomId, seat, {
        ...deck, difficulty, legality_confirmation: confirmation, ...(replacing ? { replace_own_seat: true } : {}),
      });
      if (panel.current) panel.current.open = false;
      onAdded(room, seat);
    } catch (cause) {
      const detail = cause instanceof ApiError ? cause.detail : null;
      if (detail && typeof detail === "object" && "code" in detail && detail.code === "legality_confirmation_required") {
        setPreview(detail as LegalityConfirmationRequired);
      } else setError(errorMessage(cause, "Couldn’t add Local AI. Check the seat and deck."));
    } finally {
      submitting.current = false;
      setPending(false);
      onPending(false);
    }
  }

  return <details ref={panel} className={styles.assign}>
    <summary onClick={() => {
      // Native toggle events are delivered in a later task. Select the
      // opening default before a user can change seats, never afterwards.
      if (!panel.current?.open && !submitting.current) {
        setSeat(openSeats[0] ?? "");
        resetWarning();
      }
    }}>Add Local AI</summary>
    <form onChange={resetWarning} onSubmit={event => {
      event.preventDefault();
      if (!preview) void assign();
    }}>
      <fieldset disabled={disabled || pending}>
        <div className={styles.fields}>
          <label>AI seat
            <select value={available ? seat : ""} onChange={event => setSeat(event.target.value)} required>
              <option value="" disabled>Choose a seat</option>
              {openSeats.map(key => <option key={key} value={key}>Seat {key}</option>)}
              {ownSeat && <option value={ownSeat}>My seat ({ownSeat}) · watch instead</option>}
            </select>
          </label>
          <label>AI deck source
            <select value={source} onChange={event => setSource(event.target.value as keyof typeof sources)}>
              {Object.entries(sources).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
            </select>
          </label>
          {source === "preset" && <label>Demo deck
            <select value={preset} onChange={event => setPreset(Number(event.target.value))}>
              {decks.map((deck, i) => <option key={deck.cid} value={i}>{deck.commander} · {deck.style}</option>)}
            </select>
          </label>}
          {(source === "text" || source === "link") && <>
            <label>Deck name<input required maxLength={100} value={name} onChange={event => setName(event.target.value)} /></label>
            <label>Commander (optional)<input maxLength={200} value={commander}
              onChange={event => setCommander(event.target.value)} /></label>
          </>}
        </div>
        {available && <LocalAiDifficulty key={seat} value={difficulty} scope={`Seat ${seat}`}
          onChange={level => setLevels(current => ({ ...current, [seat]: level }))} />}
        {source === "library" && <>
          <RoomDeckPicker library={library} selectedId={selection.id} meridian={meridian} compact
            busy={disabled || pending} savedLabel="AI saved deck" onChoose={(id, title) => {
              resetWarning();
              setSelection({ id, name: title ?? "" });
              setAlternate("");
            }} />
          {saved.precon_id && <PreconSwap key={saved.precon_id} id={saved.precon_id} busy={disabled || pending}
            value={alternate} onChange={setAlternate} />}
        </>}
        {source === "text" && <label>AI deck list
          <textarea required rows={5} maxLength={100000} value={text} onChange={event => setText(event.target.value)} />
          <small>Mark the commander in the list or enter it above.</small>
        </label>}
        {source === "link" && <label>AI deck link
          <input type="url" required maxLength={500} value={url} onChange={event => setUrl(event.target.value)} />
          <small>{deckProviderHint}</small>
        </label>}
        {seat && !available && <p role="alert">Seat {seat} is no longer open. Choose another seat.</p>}
        {replacing && <p>Local AI will take your seat. You’ll watch the game and keep host controls.</p>}
        {error && <p className="error-banner" role="alert">{error}</p>}
        {preview ? <section role="alert">
          <p>{preview.message}</p>
          <ul>{preview.issues.map(issue => <li key={issue.card + issue.board}>{issue.card} · {issue.message}</li>)}</ul>
          <button type="button" disabled={!available} onClick={() => void assign(preview.confirmation)}>
            I understand — use this preview list
          </button>
        </section> : <button type="submit" disabled={!available || !complete}>
          {pending ? "Checking deck…" : replacing ? "Replace my seat with Local AI" : "Add Local AI player"}
        </button>}
      </fieldset>
    </form>
  </details>;
}
