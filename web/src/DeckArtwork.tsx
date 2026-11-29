import { useEffect, useRef, useState } from "react";
import { ApiError, request, type ArtworkCarrySelection } from "./api";
import { ArtworkCardFace, type ArtworkFace } from "./ArtworkCardFace";
import { ManaText } from "./ManaText";
import "./deck-artwork.css";

type Face = { oracle: string; face: number };
type ArtworkKind = "illustration" | "full_card";
type ArtworkCard = { oracle: string; name: string; faces: string[] };
type Candidate = Face & {
  id: string; origin: "import" | "generation"; status: "pending" | "ready" | "failed";
  attempt: number; approved: boolean | number; kind?: ArtworkKind; display_name?: string | null;
  failure?: string;
};
type GenerationState = { status: Candidate["status"]; failure?: string };
const generationErrors: Record<string, string> = {
  text_check_failed: "The complete card failed its layout or text check. Retry the candidate or adjust its art direction.",
  text_check_unavailable: "The local text check is busy. Retry the candidate shortly.",
  generation_timeout: "Codex exceeded the complete-card time limit. You can retry this candidate.",
  generation_interrupted: "The previous generation was interrupted. You can retry this candidate.",
};
type ArtworkRevision = { id: string; name: string; faces: Face[] };
type ArtworkWorkspace = {
  deck_revision: string; theme: string; cards: ArtworkCard[]; generation_available: boolean;
  generation_provider?: "codex" | "openai"; codex_pairing_required?: boolean;
  full_card_verification_available: boolean;
  full_card_generation_available?: boolean;
  candidates: Candidate[]; revisions: ArtworkRevision[]; selected_revision: string | null;
};
type Preview = {
  key: number; card: ArtworkFace; src: string; candidate?: string; hash?: string; selectedRevision?: string;
};
export type DeckArtworkRow = { oracle: string; name: string; selectedRevisionName?: string; approved: boolean };
export type DeckArtworkRows = {
  deckId: string; cards: DeckArtworkRow[];
  selection?: ArtworkCarrySelection & { name: string };
};
export const DECK_ARTWORK_PANEL = "deck-workspace-artwork";
type PortraitPrompt = { prompt: string };

function artworkPath(deckId: string): string {
  return "/api/v1/me/decks/" + encodeURIComponent(deckId) + "/artwork";
}

function rowArtwork(deckId: string, data: ArtworkWorkspace): DeckArtworkRows {
  const selected = data.revisions.find((row) => row.id === data.selected_revision);
  const selectedCards = new Set(selected?.faces.map((row) => row.oracle));
  const approvedCards = new Set(data.candidates.filter((row) => row.approved && row.status === "ready").map((row) => row.oracle));
  return {
    deckId,
    cards: data.cards.map(({ oracle, name }) => ({
      oracle, name, approved: approvedCards.has(oracle),
      selectedRevisionName: selectedCards.has(oracle) ? selected?.name : undefined,
    })),
    selection: selected ? { deck_revision: data.deck_revision, artwork_revision: selected.id, name: selected.name } : undefined,
  };
}

export async function readDeckArtworkRows(deckId: string, signal: AbortSignal): Promise<DeckArtworkRows> {
  const data = await request<ArtworkWorkspace>(artworkPath(deckId), { signal });
  return rowArtwork(deckId, data);
}

function selectedFace(data: ArtworkWorkspace, oracle: string, revision = data.selected_revision): { revision: string; face: number } | undefined {
  const selected = data.revisions.find((row) => row.id === revision);
  const faces = selected?.faces.filter((row) => row.oracle === oracle) ?? [];
  if (selected && faces.length) return { revision: selected.id, face: Math.min(...faces.map((row) => row.face)) };
}

function selectedImage(revision: string, oracle: string, face: number): string {
  return "/revisions/" + revision + "/faces/" + oracle + "/" + face + "/image";
}

function readPng(file: File): Promise<string> {
  if (file.size > 5 * 1024 * 1024) return Promise.reject(new Error("Choose a PNG image up to 5 MiB."));
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") resolve(reader.result.slice(reader.result.indexOf(",") + 1));
      else reject(new Error("Couldn’t read the selected file."));
    };
    reader.onerror = () => reject(new Error("Couldn’t read the selected file."));
    reader.readAsDataURL(file);
  });
}

function CanonicalPortraitFields({ card }: { card: ArtworkFace }) {
  const stats = card.power != null && card.toughness != null ? card.power + "/" + card.toughness
    : card.loyalty != null ? card.loyalty + " loyalty" : card.defense != null ? card.defense + " defense" : null;
  return <dl className="deck-artwork-canonical">
    {card.display_name && <div><dt>Alternate title</dt><dd>{card.display_name}</dd></div>}
    <div><dt>Canonical name</dt><dd>{card.name}</dd></div>
    <div><dt>Mana cost</dt><dd>{card.mana_cost ? <ManaText text={card.mana_cost} /> : "None"}</dd></div>
    <div><dt>Type</dt><dd>{card.type_line}</dd></div>
    <div><dt>Rules text</dt><dd>{card.oracle_text ? <ManaText text={card.oracle_text} /> : "None"}</dd></div>
    {stats && <div><dt>Printed stats</dt><dd>{stats}</dd></div>}
  </dl>;
}

export function DeckArtwork({ deckId, focusedOracle, onRows, onBackToRow }: {
  deckId: string;
  focusedOracle?: string;
  onRows: (rows: DeckArtworkRows) => void;
  onBackToRow: () => void;
}) {
  const path = artworkPath(deckId);
  const [opened, setOpened] = useState(Boolean(focusedOracle));
  const [data, setData] = useState<ArtworkWorkspace>();
  const [unavailable, setUnavailable] = useState(false);
  const summary = useRef<HTMLElement>(null);
  const [theme, setTheme] = useState("");
  const [subject, setSubject] = useState("");
  const [pairingCode, setPairingCode] = useState("");
  const [oracle, setOracle] = useState("");
  const [face, setFace] = useState(0);
  const [file, setFile] = useState<File>();
  const [chosenKind, setKind] = useState<ArtworkKind>();
  const kind = chosenKind ?? (data?.full_card_generation_available ? "full_card" : "illustration");
  const [prompt, setPrompt] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [manaSymbols, setManaSymbols] = useState("");
  const [rulesSymbols, setRulesSymbols] = useState("");
  const [glyphsConfirmed, setGlyphsConfirmed] = useState(false);
  const [legibilityConfirmed, setLegibilityConfirmed] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const [checked, setChecked] = useState<string[]>([]);
  const [revisionName, setRevisionName] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [previewLoaded, setPreviewLoaded] = useState(false);
  const previewKey = useRef(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [generating, setGenerating] = useState(false);
  const generationPoll = useRef<AbortController | undefined>(undefined);

  useEffect(() => () => { generationPoll.current?.abort(); }, [path]);

  useEffect(() => {
    if (focusedOracle) summary.current?.focus();
  }, [focusedOracle]);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        const result = await request<ArtworkWorkspace>(path, { signal: controller.signal });
        if (controller.signal.aborted) return;
        const target = focusedOracle
          ? result.cards.find((row) => row.oracle === focusedOracle)
          : result.cards[0];
        if (focusedOracle && !target) {
          setUnavailable(true);
          setError("This card is unavailable in the saved revision.");
          return;
        }
        const chosen = target && focusedOracle ? selectedFace(result, target.oracle) : undefined;
        setData(result);
        setTheme(result.theme);
        setOracle(target?.oracle ?? "");
        setFace(chosen?.face ?? 0);
        if (target && chosen) {
          setBusy(true);
          await readPreview(selectedImage(chosen.revision, target.oracle, chosen.face), {
            face: chosen.face, name: target.faces[chosen.face], selectedRevision: chosen.revision,
            signal: controller.signal,
          });
        }
      } catch (caught) {
        if (!controller.signal.aborted) reportError(caught, "Couldn’t load the artwork workspace.");
      } finally {
        if (!controller.signal.aborted) setBusy(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [path, focusedOracle]);

  useEffect(() => {
    if (data || unavailable) onRows(data ? rowArtwork(deckId, data) : { deckId, cards: [] });
  }, [data, unavailable, deckId, onRows]);

  const card = data?.cards.find((row) => row.oracle === oracle);
  const codexProvider = data?.generation_provider === "codex";
  const pairingRequired = codexProvider && data?.codex_pairing_required;
  const generationAvailable = data?.generation_available && !pairingRequired;
  const formatCanGenerate = kind === "illustration" || data?.full_card_generation_available;
  const candidates = data?.candidates.filter((row) => row.oracle === oracle && row.face === face) ?? [];
  const selected = data?.revisions.find((row) => row.id === data.selected_revision);
  const hasSelectedArt = selected?.faces.some((row) => row.oracle === oracle && row.face === face);
  const approved = data?.candidates.filter((row) => row.approved) ?? [];
  const fullPreview = preview?.card.artwork_kind === "full_card";
  const expectedRulesSymbols = preview?.card.oracle_text.match(/\{[^{}]+\}/g)?.join("") ?? "";
  const symbolsMatch = manaSymbols.replace(/\s+/g, "") === (preview?.card.mana_cost ?? "")
    && rulesSymbols.replace(/\s+/g, "") === expectedRulesSymbols;
  const presentationReviewed = Boolean(preview?.hash && legibilityConfirmed
    && (!fullPreview || (glyphsConfirmed && symbolsMatch)));

  function label(value: Face): string {
    const row = data?.cards.find((entry) => entry.oracle === value.oracle);
    return row?.faces[value.face] ?? row?.name ?? "Card face";
  }

  function reportError(caught: unknown, fallback: string) {
    if (caught instanceof ApiError && [401, 403, 404].includes(caught.status)) {
      setData(undefined);
      setUnavailable(true);
      setPreview(undefined);
    }
    setError(caught instanceof Error ? caught.message : fallback);
  }

  function updateWorkspace(updated: ArtworkWorkspace) {
    if (updated.theme !== data?.theme) setPrompt("");
    setData(updated);
    setChecked((ids) => ids.filter((id) => updated.candidates.some((row) => row.id === id && row.approved)));
  }

  async function run(operation: () => Promise<unknown>, refresh = true) {
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      await operation();
      if (refresh) updateWorkspace(await request<ArtworkWorkspace>(path));
    } catch (caught) {
      reportError(caught, "Couldn’t update the artwork workspace.");
    } finally {
      setBusy(false);
    }
  }

  function write<T>(suffix: string, method: string, body: object): Promise<T> {
    return request<T>(path + suffix, {
      method, body: JSON.stringify({ deck_revision: data?.deck_revision, ...body }),
    });
  }

  async function readPreview(suffix: string, expected: {
    face: number; name: string | undefined; candidate?: string; selectedRevision?: string; signal?: AbortSignal;
  }) {
    const result = await request<{ png: string; card: ArtworkFace; image_sha256?: string }>(
      path + suffix, { signal: expected.signal },
    );
    if (expected.signal?.aborted) return;
    if (result.card.index !== expected.face || result.card.name !== expected.name) {
      throw new Error("The artwork does not match this card face.");
    }
    setPreviewLoaded(false);
    setGlyphsConfirmed(false);
    setLegibilityConfirmed(false);
    setManaSymbols("");
    setRulesSymbols("");
    setPreview({ key: ++previewKey.current, card: result.card, src: "data:image/png;base64," + result.png,
      candidate: expected.candidate, hash: result.image_sha256, selectedRevision: expected.selectedRevision });
  }

  function show(suffix: string, candidate?: string, selectedRevision?: string) {
    void run(async () => {
      setPreview(undefined);
      await readPreview(suffix, { face, name: card?.faces[face], candidate, selectedRevision });
    }, false);
  }

  function pairCodex() {
    const code = pairingCode.trim();
    if (busy || !code) return;
    setPairingCode("");
    void run(async () => {
      try {
        await write("/codex/authorize", "POST", { code });
      } catch (caught) {
        if (caught instanceof ApiError && caught.status === 403) throw new Error(caught.message);
        throw caught;
      }
    });
  }

  async function followCandidate(candidate: string, state: GenerationState, signal: AbortSignal) {
    let current = state;
    while (current.status === "pending" && !signal.aborted) {
      await new Promise((resolve) => window.setTimeout(resolve, 1900));
      if (signal.aborted) return;
      current = await request<GenerationState>(path + "/candidates/" + candidate + "/status", { signal, cache: "no-store" });
    }
    if (signal.aborted) return;
    if (current.status === "ready") {
      await readPreview("/candidates/" + candidate + "/image", { face, name: card?.faces[face], candidate, signal });
    } else if (current.failure) {
      setError(generationErrors[current.failure] ?? "Codex could not generate the complete card. Try again.");
    }
  }

  function generate(suffix: string, body: object, pendingCandidate?: string) {
    void run(async () => {
      setPreview(undefined);
      setGenerating(true);
      const controller = new AbortController();
      generationPoll.current = controller;
      try {
        const result = pendingCandidate
          ? { candidate: pendingCandidate, status: "pending" as const }
          : await write<GenerationState & { candidate: string }>(suffix, "POST", body);
        await followCandidate(result.candidate, result, controller.signal);
      } catch (caught) {
        if (controller.signal.aborted) return;
        if (codexProvider && caught instanceof ApiError && caught.status === 403) {
          const updated = await request<ArtworkWorkspace>(path, { cache: "no-store" }).catch(() => undefined);
          if (updated?.generation_provider === "codex" && updated.codex_pairing_required === true) {
            updateWorkspace(updated);
            throw new Error(caught.message);
          }
        }
        throw caught;
      } finally {
        if (generationPoll.current === controller) generationPoll.current = undefined;
        setGenerating(false);
      }
    });
  }

  function preparePrompt() {
    const query = new URLSearchParams({ display_name: displayName.trim() });
    void run(async () => {
      const result = await request<PortraitPrompt>(path + "/faces/" + oracle + "/" + face + "?" + query);
      setPrompt(result.prompt);
    }, false);
  }

  function importFile() {
    if (!file || !card) return;
    void run(async () => {
      setPreview(undefined);
      const png = await readPng(file);
      const { candidate } = await write<{ candidate: string }>("/candidates/import", "POST", {
        oracle, face, png, kind, display_name: displayName.trim() || null,
      });
      await readPreview("/candidates/" + candidate + "/image", { face, name: card.faces[face], candidate });
      setFile(undefined);
      if (fileInput.current) fileInput.current.value = "";
    });
  }

  function changeSelectedRevision(revision: string | null) {
    void run(async () => {
      await write("/selection", "PUT", { revision });
      setData((current) => current && { ...current, selected_revision: revision });
      setPreview(undefined);
      const chosen = data && focusedOracle && selectedFace(data, focusedOracle, revision);
      if (chosen && card && focusedOracle) {
        setFace(chosen.face);
        await readPreview(selectedImage(chosen.revision, focusedOracle, chosen.face), {
          face: chosen.face, name: card.faces[chosen.face], selectedRevision: chosen.revision,
        });
      }
    });
  }

  const showSelectedAbove = Boolean(focusedOracle && preview?.selectedRevision);
  const previewCard = preview && (<figure className="deck-artwork-preview" aria-label={"Card preview for " + preview.card.name}>
      <ArtworkCardFace key={preview.key} face={preview.card} src={preview.src}
        onLoad={() => setPreviewLoaded(true)}
        onError={() => { setPreviewLoaded(false); setError("Couldn’t load the artwork to preview."); }} />
      {(fullPreview || preview.card.display_name) && <figcaption>
        <h4>Canonical card face</h4>
        <CanonicalPortraitFields card={preview.card} />
        {preview.candidate && !candidates.find((row) => row.id === preview.candidate)?.approved && <>
          {fullPreview && preview.card.mana_cost && <label>Mana symbols you see in the image
            <input value={manaSymbols} disabled={!previewLoaded || busy} placeholder="For example {2}{G}"
              onChange={(event) => setManaSymbols(event.target.value)} />
          </label>}
          {fullPreview && expectedRulesSymbols && <label>Rules symbols you see in the image
            <input value={rulesSymbols} disabled={!previewLoaded || busy} placeholder="For example {T}{G}"
              onChange={(event) => setRulesSymbols(event.target.value)} />
          </label>}
          {fullPreview && <label className="deck-artwork-check">
            <input type="checkbox" checked={glyphsConfirmed} disabled={!previewLoaded || busy}
              onChange={(event) => setGlyphsConfirmed(event.target.checked)} />
            Mana and other symbols match the canonical face.
          </label>}
          <label className="deck-artwork-check">
            <input type="checkbox" checked={legibilityConfirmed} disabled={!previewLoaded || busy}
              onChange={(event) => setLegibilityConfirmed(event.target.checked)} />
            {fullPreview ? "Both names and all text are readable and the full frame is visible."
              : "The alternate title and canonical name are correct."}
          </label>
        </>}
      </figcaption>}
    </figure>);

  return <details id={DECK_ARTWORK_PANEL} className="deck-artwork" data-testid="deck-artwork"
    open={opened} onToggle={(event) => {
      const isOpen = event.currentTarget.open;
      if (!isOpen && focusedOracle) onBackToRow();
      setOpened(isOpen);
    }}>
    <summary ref={summary}>Alternate artwork</summary>
    {focusedOracle && <div className="deck-artwork-focus">
      <h3>{card?.name ?? "Selected card"}</h3>
      <button type="button" className="link-button" onClick={onBackToRow}>Back to card row</button>
    </div>}
    {opened && !data && !error && <p role="status">Loading artwork…</p>}
    {error && <p role="alert" className="error-banner">{error}</p>}
    {data && <>
      {showSelectedAbove && <section className="deck-artwork-group" aria-label="Selected artwork">
        <h3>{preview?.card.display_name ?? "Selected artwork"}</h3>
        {selected && <p>Artwork revision: {selected.name}</p>}
        <div className="deck-artwork-review" data-kind={preview?.card.artwork_kind ?? (preview?.card.display_name ? "named" : undefined)}>
          {previewCard}
        </div>
      </section>}
      <p>Choose an illustration or a complete card design for an exact face, then review it before approval.</p>
      <section aria-label="Deck artwork theme" className="deck-artwork-group">
        <label>Deck theme
          <textarea value={theme} maxLength={400} rows={2} onChange={(event) => setTheme(event.target.value)} />
        </label>
        <div className="deck-artwork-actions">
          <button type="button" className="secondary-button" disabled={busy || theme.trim() === data.theme}
            onClick={() => void run(() => write("/theme", "PUT", { theme }))}>Save theme</button>
        </div>
      </section>

      <section aria-labelledby="deck-artwork-face" className="deck-artwork-group">
        <h3 id="deck-artwork-face">Card face</h3>
        <div className="deck-artwork-fields">
          {!focusedOracle && <label>Card
            <select aria-label="Card" value={oracle} disabled={busy} onChange={(event) => {
              setOracle(event.target.value); setFace(0); setPreview(undefined); setPrompt("");
            }}>
              {data.cards.map((row) => <option key={row.oracle} value={row.oracle}>{row.name}</option>)}
            </select>
          </label>}
          {(card?.faces.length ?? 0) > 1 && <label>Face
            <select aria-label="Face" value={face} disabled={busy} onChange={(event) => { setFace(Number(event.target.value)); setPreview(undefined); setPrompt(""); }}>
              {card?.faces.map((name, index) => <option key={index} value={index}>{name}</option>)}
            </select>
          </label>}
        </div>
        <label>Alternate display name (optional)
          <input value={displayName} maxLength={80} disabled={busy} onChange={(event) => {
            setDisplayName(event.target.value); setPrompt("");
          }} />
        </label>
        <label>Image format
          <select aria-label="Image format" value={kind} disabled={busy} onChange={(event) => { setKind(event.target.value as ArtworkKind); setPreview(undefined); }}>
            <option value="illustration">Illustration</option>
            <option value="full_card" disabled={!data.full_card_verification_available}>Complete card</option>
          </select>
        </label>
        {kind === "full_card" && <>
          <p>{data.full_card_generation_available ? "Generate or import a complete 5:7 card." : "Import a complete 5:7 PNG."} The server checks its text locally before review.</p>
          <div className="deck-artwork-actions">
            <button type="button" className="secondary-button" disabled={busy || !card} onClick={preparePrompt}>
              Prepare image prompt
            </button>
          </div>
          {prompt && <label>Copy this prompt to your image generator
            <textarea value={prompt} rows={6} readOnly />
          </label>}
        </>}
        {!data.full_card_verification_available && <p>Complete card imports require the local text verifier.</p>}
        <label>Original PNG
          <input ref={fileInput} type="file" accept="image/png" onChange={(event) => setFile(event.target.files?.[0])} />
        </label>
        {formatCanGenerate && (generationAvailable || pairingRequired) && <label>Art direction
          <input value={subject} maxLength={400} onChange={(event) => setSubject(event.target.value)} />
        </label>}
        {formatCanGenerate && pairingRequired && <form className="deck-artwork-actions" onSubmit={(event) => {
          event.preventDefault();
          pairCodex();
        }}>
          <label>Codex pairing code
            <input type="password" autoComplete="off" spellCheck={false} value={pairingCode} disabled={busy}
              onChange={(event) => setPairingCode(event.target.value)} />
          </label>
          <button type="submit" className="secondary-button" disabled={busy || !pairingCode.trim()}>Pair Codex</button>
        </form>}
        {kind === "illustration" && generationAvailable && !codexProvider &&
          <p>Generation sends the saved theme and optional description to the configured artwork provider.</p>}
        {kind === "illustration" && !generationAvailable && !pairingRequired &&
          <p>Import original artwork. A generation provider is unavailable on this server.</p>}
        {generating && <p role="status">Generating {kind === "full_card" ? "complete card" : "illustration"}…</p>}
        <div className="deck-artwork-actions">
          <button type="button" disabled={busy || !card || !file} onClick={importFile}>Import candidate</button>
          {formatCanGenerate && generationAvailable && <button type="button" className="secondary-button"
            disabled={busy || !card || !data.theme || theme.trim() !== data.theme}
            onClick={() => generate("/candidates/generate", { oracle, face, kind, subject, display_name: displayName.trim() || null })}>
            {codexProvider ? "Generate with Codex" : "Generate with API credits"}
          </button>}
          {hasSelectedArt && selected && <button type="button" className="secondary-button" disabled={busy}
            onClick={() => show(selectedImage(selected.id, oracle, face), undefined, selected.id)}>
            Preview selected artwork
          </button>}
        </div>
      </section>

      <section aria-label="Artwork candidates" className="deck-artwork-group">
        <h3>Candidates for this face</h3>
        <div className="deck-artwork-review" data-preview={preview ? "true" : undefined}
          data-kind={preview?.card.artwork_kind ?? (preview?.card.display_name ? "named" : undefined)}>
          <div className="deck-artwork-candidates">
            {candidates.length === 0 && <p>No candidates for this face.</p>}
            {candidates.map((row) => <div key={row.id} className="deck-artwork-row">
              <span>{row.display_name && row.display_name + " · "}{
                row.kind === "full_card" ? "Complete card · text verified" : row.origin === "import" ? "Imported" : "Generated"
              } · {
                row.status === "failed" ? "Generation failed" : row.status === "pending" ? "Generating…" :
                  row.approved ? "Approved" : "Ready for review"
              }</span>
              <div className="deck-artwork-actions">
                {row.status === "ready" && <>
                  <button type="button" className="secondary-button" disabled={busy}
                    onClick={() => show("/candidates/" + row.id + "/image", row.id)}>Preview</button>
                  <button type="button" className="secondary-button" disabled={busy || (!row.approved
                    && (!previewLoaded || preview?.candidate !== row.id
                      || (row.kind && !presentationReviewed)))}
                    onClick={() => void run(() => write("/candidates/" + row.id + "/review", "PUT", {
                      approved: !row.approved,
                      ...(row.kind && !row.approved
                        ? { image_sha256: preview?.hash, display_name: preview?.card.display_name ?? null,
                          glyphs_confirmed: glyphsConfirmed, legibility_confirmed: legibilityConfirmed,
                          mana_symbols: manaSymbols, rules_symbols: rulesSymbols }
                        : {}),
                    }))}>
                    {row.approved ? "Undo approval" : "Approve for face"}
                  </button>
                </>}
                {row.origin === "generation" && row.status !== "pending" && generationAvailable &&
                  <button type="button" className="secondary-button" disabled={busy}
                    onClick={() => generate("/candidates/" + row.id + "/retry", {})}>
                    {codexProvider ? "Retry with Codex" : "Retry with API credits"}
                  </button>}
                {row.origin === "generation" && row.status === "pending" &&
                  <button type="button" className="secondary-button" disabled={busy}
                    onClick={() => generate("", {}, row.id)}>Check progress</button>}
                <button type="button" className="quiet-button" disabled={busy} onClick={() => void run(async () => {
                  await request(path + "/candidates/" + row.id, { method: "DELETE" });
                  if (preview?.candidate === row.id) setPreview(undefined);
                })}>Remove</button>
              </div>
            </div>)}
          </div>
          {!showSelectedAbove && previewCard}
        </div>
      </section>

      <section className="deck-artwork-group" aria-label="Artwork revisions">
        <h3>Artwork revisions</h3>
        {approved.map((row) => <label key={row.id} className="deck-artwork-check">
          <input type="checkbox" checked={checked.includes(row.id)} disabled={busy}
            onChange={(event) => {
              const include = event.target.checked;
              setChecked((ids) => include
                ? [...ids.filter((id) => !approved.some((other) => (
                    other.id === id && other.oracle === row.oracle && other.face === row.face
                  ))), row.id]
                : ids.filter((id) => id !== row.id));
            }} />
          Include {row.display_name ?? label(row)}{row.kind === "full_card" ? " · complete card" : ""}
        </label>)}
        <label>Artwork revision name
          <input value={revisionName} maxLength={80} onChange={(event) => setRevisionName(event.target.value)} />
        </label>
        <div className="deck-artwork-actions">
          <button type="button" className="secondary-button" disabled={busy || !revisionName.trim() || !checked.length}
            onClick={() => void run(async () => {
              await write("/revisions", "POST", { name: revisionName, candidates: checked });
              setRevisionName(""); setChecked([]);
            })}>Save artwork revision</button>
        </div>
        {data.revisions.map((row) => <div key={row.id} className="deck-artwork-row">
          <span>{row.name} · {row.faces.length} {row.faces.length === 1 ? "face" : "faces"}</span>
          <button type="button" className="secondary-button" disabled={busy || selected?.id === row.id}
            onClick={() => changeSelectedRevision(row.id)}>
            {selected?.id === row.id ? "Selected" : "Use this artwork revision"}
          </button>
        </div>)}
        {selected && <button type="button" className="quiet-button" disabled={busy}
          onClick={() => changeSelectedRevision(null)}>Use original artwork</button>}
      </section>
      {busy && <p role="status">Updating artwork…</p>}
    </>}
  </details>;
}
