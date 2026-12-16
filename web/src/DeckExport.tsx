import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { request, type DeckCardSummary, type EditableDeckEntry, type WorkspaceDeckOrigin, type DeckToken } from "./api";
import { ManualDeckPrint } from "./DeckManualPrint";
import { deckEditorText, tokenFaceLabel, useRelatedDeckTokens } from "./DeckEditor";
import type { PrintArtworkScope } from "./deckPrintImages";
import type { PrintBack, PrintImage } from "./deckPrintPdf";
import "./deck-export.css";

function saveFile(data: Blob, name: string, extension: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(data);
  link.download = (name.trim().replace(/[^\p{L}\p{N}.-]+/gu, "-").replace(/^-+|-+$/g, "") || "null-priority-deck") + extension;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function csvCell(value: string | number) {
  const text = String(value);
  return '"' + (/^\s*[=+@-]/u.test(text) ? "'" : "") + text.replaceAll('"', '""') + '"';
}

function deckCsv(entries: EditableDeckEntry[]) {
  const rows = entries.map(({ name, quantity, board, printing, tags }) => [
    quantity, name, board, printing?.set_code ?? "", printing?.collector_number ?? "", printing?.language ?? "",
    printing?.finish ?? "", tags.join(" "),
  ]);
  return ["Quantity,Name,Board,Set,Collector number,Language,Finish,Tags",
    ...rows.map((row) => row.map(csvCell).join(","))].join("\r\n") + "\r\n";
}

function printTokenOptions(entries: EditableDeckEntry[], found: DeckToken[]) {
  const known = new Map(found.map((token) => [token.oracle_id, token]));
  const handled = new Set<string>();
  const options: { key: string; entry: EditableDeckEntry; quantity: number; match?: DeckToken }[] = [];
  for (const entry of entries) {
    if (entry.board !== "tokens") continue;
    const matches = entry.printing ? [] : found.filter(({ name }) => name === entry.name);
    const oracle = entry.token_oracle_id ?? (matches.length === 1 ? matches[0].oracle_id : undefined);
    if (oracle) handled.add(oracle);
    const key = JSON.stringify([oracle, entry.name, entry.printing]);
    const existing = options.find((row) => row.key === key);
    if (existing) {
      existing.quantity += entry.quantity;
    } else {
      options.push({ key, entry: { ...entry, token_oracle_id: oracle }, quantity: entry.quantity,
        match: oracle ? known.get(oracle) : undefined });
    }
  }
  for (const match of found) {
    if (handled.has(match.oracle_id)) continue;
    options.push({ key: match.oracle_id, quantity: 0, entry: {
      board: "tokens", name: match.name, quantity: 1, tags: [], token_oracle_id: match.oracle_id,
    }, match });
  }
  return options;
}

export function DeckExport({ title, entries, details, artwork, origin, extraActions, includeJson = true, expanded = false }: {
  title: string; entries: EditableDeckEntry[]; details: Record<string, DeckCardSummary>; artwork?: PrintArtworkScope;
  origin?: WorkspaceDeckOrigin; extraActions?: ReactNode; includeJson?: boolean; expanded?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const active = useRef<AbortController>(undefined);
  const heading = useId();
  const [back, setBack] = useState<"none" | "proxying" | "null-priority" | "custom">("none");
  const [backFile, setBackFile] = useState<{ name: string; image: PrintImage }>();
  const [backFit, setBackFit] = useState<"stretch" | "cover">("stretch");
  const [firstSheet, setFirstSheet] = useState(false);
  const [extras, setExtras] = useState(true);
  const [maybeboard, setMaybeboard] = useState(false);
  const [loadTokens, setLoadTokens] = useState(false);
  const [tokenCounts, setTokenCounts] = useState<Record<string, number>>({});
  const related = useRelatedDeckTokens(entries, loadTokens);
  const tokenOptions = printTokenOptions(entries, related.data.tokens);
  const tokens = tokenOptions.flatMap(({ key, entry, quantity }) => {
    const copies = tokenCounts[key] ?? quantity;
    return copies > 0 ? [{ ...entry, quantity: copies }] : [];
  });
  const printedEntries = entries.filter(({ board }) => (
    board === "commander" || board === "mainboard" || (extras && board === "sideboard") ||
    (maybeboard && board === "maybeboard")
  ));
  const printCount = [...printedEntries, ...tokens].reduce((sum, { quantity }) => sum + quantity, 0);
  const openSlots = (9 - printCount % 9) % 9;
  const sheets = Math.ceil(printCount / 9);
  const [offsetX, setOffsetX] = useState("0");
  const [offsetY, setOffsetY] = useState("0");
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checkingBack, setCheckingBack] = useState(false);
  const [printer, setPrinter] = useState<string>();
  const [manual, setManual] = useState(false);

  useEffect(() => {
    if (!["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname)) return;
    const controller = new AbortController();
    void request<{ printer: string | null }>("/api/v1/local-print", { signal: controller.signal })
      .then(({ printer: configured }) => { if (!controller.signal.aborted) setPrinter(configured ?? undefined); })
      .catch(() => undefined);
    return () => controller.abort();
  }, []);

  useEffect(() => () => active.current?.abort(), []);

  const chosenBack: PrintBack | undefined = back === "custom" ? backFile?.image : back;

  async function prepare(signal: AbortSignal, maxCards?: number) {
    const { preparePrintImages } = await import("./deckPrintImages");
    return preparePrintImages({ entries, details, artwork, extras, maybeboard, tokens, maxCards, signal });
  }

  async function chooseBack(file?: File) {
    if (!file) return;
    setCheckingBack(true);
    setError("");
    try {
      const { validatePrintBack } = await import("./deckPrintImages");
      setBackFile({ name: file.name, image: await validatePrintBack(file) });
    } catch (caught) {
      setBackFile(undefined);
      setError(caught instanceof Error ? caught.message : "Couldn’t open the card back.");
    } finally {
      setCheckingBack(false);
    }
  }

  async function print() {
    if (active.current) return;
    if (!chosenBack) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError("");
    setStatus("Preparing full-size card images…");
    try {
      const { createDeckPDF, cardsPerSheet } = await import("./deckPrintPdf");
      const images = await prepare(controller.signal, firstSheet ? cardsPerSheet : undefined);
      const bytes = await createDeckPDF({
        cards: images.cards, title, back: chosenBack, firstSheet, backFit,
        backOffsetX: Number(offsetX), backOffsetY: Number(offsetY),
      }, images.read, (count, total) => {
        if (!controller.signal.aborted) setStatus(`Adding card ${count} of ${total}…`);
      });
      if (!controller.signal.aborted) {
        const buffer = bytes.buffer;
        const file = buffer instanceof ArrayBuffer && bytes.byteOffset === 0 && bytes.byteLength === buffer.byteLength
          ? buffer : bytes.slice().buffer;
        saveFile(new Blob([file], { type: "application/pdf" }), title, firstSheet ? "-first-sheet.pdf" : ".pdf");
        setStatus(images.partialArtwork.size
          ? `PDF downloaded. ${images.partialArtwork.size} illustration-only selections used their printed card faces.`
          : "PDF downloaded.");
      }
    } catch (caught) {
      if (!controller.signal.aborted) {
        setError(caught instanceof Error ? caught.message : "Couldn’t export this PDF.");
        setStatus("");
      }
    } finally {
      active.current = undefined;
      setBusy(false);
    }
  }

  function close() {
    active.current?.abort();
    setStatus("");
    setError("");
    setManual(false);
  }

  function exportJson() {
    const payload = { format: "quorune-deck", version: 1, deck: {
      name: title, entries, commanders: [...new Set(entries.filter(({ board }) => board === "commander").map(({ name }) => name))],
      ...(origin?.source_url ? { source: origin.source_url } : {}),
      ...(origin?.format ? { metadata: { format: origin.format } } : {}),
    } };
    saveFile(new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" }), title, ".json");
  }

  const Container = expanded ? "section" : "details";
  return <>
    <Container className="deck-export">
      {expanded ? <h3>Export</h3> : <summary>Export</summary>}
      <div className="deck-export-actions">
        <button type="button" disabled={!entries.length} onClick={() => {
          setStatus("");
          setError("");
          dialog.current?.showModal();
        }}>Export PDF</button>
        <button type="button" className="secondary-button" disabled={!entries.length} onClick={() =>
          saveFile(new Blob([deckEditorText(entries) + "\n"], { type: "text/plain;charset=utf-8" }), title, ".txt")}>Export TXT</button>
        <button type="button" className="secondary-button" disabled={!entries.length} onClick={() =>
          saveFile(new Blob([deckCsv(entries)], { type: "text/csv;charset=utf-8" }), title, ".csv")}>Export CSV</button>
        <button type="button" className="secondary-button" disabled={!entries.length} onClick={async () => {
          try {
            await navigator.clipboard.writeText(deckEditorText(entries));
            setStatus("Decklist copied.");
          } catch {
            setStatus("Clipboard unavailable. You can download the TXT instead.");
          }
        }}>Copy to clipboard</button>
        {includeJson && <button type="button" className="secondary-button" onClick={exportJson}>Download Null Priority JSON</button>}
        {extraActions}
      </div>
      {status && !dialog.current?.open && <p role="status">{status}</p>}
    </Container>
    <dialog className="deck-print-dialog" ref={dialog} aria-labelledby={heading} onClose={close}>
      <h3 id={heading}>Export print PDF</h3>
      <p>US Letter · 63 × 88 mm cards · 2 mm gaps · Actual Size</p>
      {manual && printer && chosenBack && chosenBack !== "none"
        ? <ManualDeckPrint printer={printer} title={title} back={chosenBack} backFit={backFit}
          offsetX={Number(offsetX)} offsetY={Number(offsetY)} prepare={prepare} onClose={() => setManual(false)} />
        : <form onSubmit={(event) => { event.preventDefault(); void print(); }}>
        <fieldset disabled={busy} className="deck-print-settings">
          <legend>Print options</legend>
          <label>Card back
            <select autoFocus value={back} onChange={(event) => setBack(event.target.value as typeof back)}>
              <option value="none">Fronts only</option>
              <option value="proxying">Magic the Proxying</option>
              <option value="null-priority">Null Priority</option>
              <option value="custom">Upload a card back</option>
            </select>
          </label>
          {back === "custom" && <>
            <label>Back image
              <input type="file" accept="image/png,image/jpeg" onChange={(event) => void chooseBack(event.target.files?.[0])} />
              <small>{backFile?.name || "PNG or JPEG up to 5 MiB."}</small>
            </label>
            <label>Back image fit
              <select value={backFit} onChange={(event) => setBackFit(event.target.value as typeof backFit)}>
                <option value="stretch">Fit entire image to card</option>
                <option value="cover">Crop to fill card</option>
              </select>
            </label>
          </>}
          {back !== "none" && <details>
            <summary>Adjust back alignment</summary>
            <p>Positive values move the back artwork right or up as viewed on its PDF page.</p>
            <div className="deck-print-offsets">
              <label>Horizontal offset (mm)<input type="number" min="-2" max="2" step="0.1" value={offsetX}
                onChange={(event) => setOffsetX(event.target.value)} /></label>
              <label>Vertical offset (mm)<input type="number" min="-2" max="2" step="0.1" value={offsetY}
                onChange={(event) => setOffsetY(event.target.value)} /></label>
            </div>
          </details>}
          <label className="deck-print-check"><input type="checkbox" checked={firstSheet}
            onChange={(event) => setFirstSheet(event.target.checked)} />First sheet only</label>
          {entries.some(({ board }) => board === "sideboard") &&
            <label className="deck-print-check"><input type="checkbox" checked={extras}
              onChange={(event) => setExtras(event.target.checked)} />Include sideboard</label>}
          {entries.some(({ board }) => board === "maybeboard") &&
            <label className="deck-print-check"><input type="checkbox" checked={maybeboard}
              onChange={(event) => setMaybeboard(event.target.checked)} />Include Maybeboard</label>}
          <p>{printCount} cards · {sheets} sheets · {sheets * (chosenBack && chosenBack !== "none" ? 2 : 1)} PDF pages</p>
          <details>
            <summary onClick={() => setLoadTokens(true)}>Token copies · {openSlots} open on last sheet</summary>
            {related.pending && <p role="status">Finding tokens for this deck…</p>}
            {related.unavailable && <p>Related tokens are unavailable. Saved token rows remain available.</p>}
            {!related.pending && !related.unavailable && !tokenOptions.length && <p>No tokens found for this list.</p>}
            {tokenOptions.length > 0 && <div className="deck-print-tokens">
              {tokenOptions.map(({ key, entry, quantity, match }, index) => {
                const label = match?.faces?.map((face) => tokenFaceLabel(face, true)).join(" / ");
                const id = heading + "-token-" + index;
                return <div key={key}>
                  <label htmlFor={id}>{entry.name}{entry.printing?.set_code ? " (" + entry.printing.set_code.toUpperCase() + (entry.printing.collector_number ? " #" + entry.printing.collector_number : "") + ")" : ""}
                    {label && <small>{label}</small>}
                  </label>
                  <input id={id} type="number" min="0" max="99" step="1" inputMode="numeric" value={tokenCounts[key] ?? quantity}
                    onChange={(event) => setTokenCounts((previous) => ({
                      ...previous, [key]: Math.max(0, Math.min(99, Math.trunc(Number(event.target.value) || 0))),
                    }))} />
                </div>;
              })}
            </div>}
          </details>
        </fieldset>
        {back !== "none" && <p>Pages alternate front and back. Flip on the long edge, or print each side separately for manual feeding.</p>}
        {status && <p role="status">{status}</p>}
        {error && <p role="alert">{error}</p>}
        <footer>
          <button type="submit" disabled={busy || checkingBack || (back === "custom" && !backFile)}>
            {busy ? "Building PDF…" : "Download PDF"}
          </button>
          {printer && <button type="button" className="secondary-button"
            disabled={busy || !chosenBack || chosenBack === "none" || checkingBack}
            onClick={() => { setStatus(""); setError(""); setManual(true); }}>Direct print with manual flip</button>}
          <button type="button" className="secondary-button" onClick={() => dialog.current?.close()}>
            {busy ? "Cancel export" : "Close"}
          </button>
        </footer>
      </form>}
    </dialog>
  </>;
}
