import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { request, type DeckCardSummary, type EditableDeckEntry, type WorkspaceDeckOrigin } from "./api";
import { ManualDeckPrint } from "./DeckManualPrint";
import { deckEditorText } from "./DeckEditor";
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

export function DeckExport({ title, entries, details, artwork, origin, extraActions, includeJson = true }: {
  title: string; entries: EditableDeckEntry[]; details: Record<string, DeckCardSummary>; artwork?: PrintArtworkScope;
  origin?: WorkspaceDeckOrigin; extraActions?: ReactNode; includeJson?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const active = useRef<AbortController>(undefined);
  const heading = useId();
  const [back, setBack] = useState<"none" | "proxying" | "null-priority" | "custom">("none");
  const [backFile, setBackFile] = useState<{ name: string; image: PrintImage }>();
  const [backFit, setBackFit] = useState<"stretch" | "cover">("stretch");
  const [firstSheet, setFirstSheet] = useState(false);
  const [extras, setExtras] = useState(false);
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
    return preparePrintImages({ entries, details, artwork, extras, maxCards, signal });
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

  return <>
    <details className="deck-export">
      <summary>Export</summary>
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
    </details>
    <dialog className="deck-print-dialog" ref={dialog} aria-labelledby={heading} onClose={close}>
      <h3 id={heading}>Export print PDF</h3>
      <p>US Letter · Up to 9 cards edge to edge · 63 × 88 mm · Actual Size</p>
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
          {entries.some(({ board }) => board === "sideboard" || board === "tokens") &&
            <label className="deck-print-check"><input type="checkbox" checked={extras}
              onChange={(event) => setExtras(event.target.checked)} />Include sideboard and tokens</label>}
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
