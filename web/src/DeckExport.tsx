import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { errorMessage, request, triggerBlobDownload, type DeckCardSummary, type EditableDeckEntry, type WorkspaceDeckOrigin, type DeckToken } from "./api";
import { ManualDeckPrint } from "./DeckManualPrint";
import { deckEditorText, tokenFaceLabel, useRelatedDeckTokens } from "./DeckEditor";
import type { PrintArtworkScope } from "./deckPrintImages";
import type { PrintBack, PrintImage } from "./deckPrintPdf";
import { sheetLayout, type SheetSettings } from "./deckPrintLayout";
import { copyTextToClipboard } from "./clipboard";
import "./deck-export.css";

function saveFile(data: Blob, name: string, extension: string) {
  triggerBlobDownload(data, (name.trim().replace(/[^\p{L}\p{N}.-]+/gu, "-").replace(/^-+|-+$/g, "") || "null-priority-deck") + extension);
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
  const [layout, setLayout] = useState<"3x3" | "2x4">("3x3");
  const [paper, setPaper] = useState<"letter" | "a4">("letter");
  const [bleed, setBleed] = useState("0");
  const [bleedEdge, setBleedEdge] = useState<"mirror" | "black">("mirror");
  const settings: SheetSettings = { layout, paper, bleedMm: bleed === "" ? NaN : Number(bleed), bleedEdge };
  const sheet = sheetLayout(settings);
  const cardsPerSheet = sheet.capacity;
  const exportCount = firstSheet ? Math.min(cardsPerSheet, printCount) : printCount;
  const sheets = Math.ceil(exportCount / cardsPerSheet);
  const pages = sheets * (back === "none" ? 1 : 2);
  const openSlots = sheets * cardsPerSheet - exportCount;
  const [offsetX, setOffsetX] = useState("0");
  const [offsetY, setOffsetY] = useState("0");
  const backOffsetX = back === "none" ? 0 : Number(offsetX);
  const backOffsetY = back === "none" ? 0 : Number(offsetY);
  const problem = sheet.problem(backOffsetX, backOffsetY);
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
      setError(errorMessage(caught, "Couldn’t open the card back."));
    } finally {
      setCheckingBack(false);
    }
  }

  async function print() {
    if (active.current) return;
    if (!chosenBack || problem) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError("");
    setStatus("Preparing full-size card images…");
    try {
      const { createDeckPDF } = await import("./deckPrintPdf");
      const images = await prepare(controller.signal, firstSheet ? cardsPerSheet : undefined);
      const bytes = await createDeckPDF({
        ...settings, cards: images.cards, title, back: chosenBack, firstSheet, backFit,
        backOffsetX, backOffsetY,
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
        setError(errorMessage(caught, "Couldn’t export this PDF."));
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
          setStatus(await copyTextToClipboard(deckEditorText(entries))
            ? "Decklist copied."
            : "Clipboard unavailable. You can download the TXT instead.");
        }}>Copy to clipboard</button>
        {includeJson && <button type="button" className="secondary-button" onClick={exportJson}>Download Null Priority JSON</button>}
        {extraActions}
      </div>
      {status && !dialog.current?.open && <p role="status">{status}</p>}
    </Container>
    <dialog className="deck-print-dialog" ref={dialog} aria-labelledby={heading} onClose={close}>
      <h3 id={heading}>Export print PDF</h3>
      <p>{paper === "letter" ? "US Letter" : "A4"} · 63 × 88 mm trim · Actual Size</p>
      {manual && printer && chosenBack && chosenBack !== "none"
        ? <ManualDeckPrint printer={printer} title={title} back={chosenBack} backFit={backFit}
          settings={settings} offsetX={backOffsetX} offsetY={backOffsetY} prepare={prepare} onClose={() => setManual(false)} />
        : <form onSubmit={(event) => { event.preventDefault(); void print(); }}>
        <fieldset disabled={busy} className="deck-print-settings">
          <legend>Print options</legend>
          <div className="deck-print-layout">
            <div className="deck-print-paper">
              <label>Paper
                <select autoFocus value={paper} onChange={event => setPaper(event.target.value as typeof paper)}>
                  <option value="letter">US Letter</option>
                  <option value="a4">A4</option>
                </select>
              </label>
              <label>Sheet layout
                <select value={layout} onChange={event => setLayout(event.target.value as typeof layout)}>
                  <option value="3x3">3 × 3 upright</option>
                  <option value="2x4">2 × 4 sideways</option>
                </select>
              </label>
              <label>Bleed per edge (mm)
                <input type="number" min="0" max={sheet.maxBleed} step="0.1" required value={bleed}
                  onChange={event => setBleed(event.target.value)} />
              </label>
              {sheet.bleedMm > 0 && <label>Bleed fill
                <select value={bleedEdge} onChange={event => setBleedEdge(event.target.value as typeof bleedEdge)}>
                  <option value="mirror">Mirror edges</option>
                  <option value="black">Black</option>
                </select>
              </label>}
            </div>
            {!problem && <svg viewBox={`0 0 ${sheet.pageWidth} ${sheet.pageHeight}`} role="img"
              aria-label={`First sheet, ${sheet.columns} columns and ${sheet.rows} rows, ${cardsPerSheet} cards per sheet`}>
              {Array.from({ length: cardsPerSheet }, (_, index) => {
                const { x, y, width, height } = sheet.slot(index);
                const b = sheet.bleedMm;
                return <g key={index} transform={`translate(${x} ${sheet.pageHeight - y - height})`}>
                  {index < exportCount && b > 0 && <rect x={-b} y={-b} width={width + 2 * b}
                    height={height + 2 * b} fill={bleedEdge === "black" ? "#09090c" : "#66ada0"} />}
                  <rect width={width} height={height} stroke="#567167" fill={index < exportCount ? "#244d41" : "#fff"} />
                  {index < exportCount && <text transform={`translate(${width / 2} ${height / 2}) rotate(${sheet.sideways ? 90 : 0})`}
                    textAnchor="middle" dominantBaseline="central" fill="white" fontSize="24">{index + 1}</text>}
                </g>;
              })}
            </svg>}
          </div>
          {problem ? <p role="alert">{problem}</p> : <small>
            Bleed extends beyond the cut by up to {sheet.maxBleed} mm per edge. Cards have a {sheet.gap} mm gap between cut lines.
            {sheet.bleedMm > 0 && " Check your printer margins on a test sheet."}
          </small>}
          <label>Card back
            <select value={back} onChange={(event) => setBack(event.target.value as typeof back)}>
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
            onChange={(event) => setFirstSheet(event.target.checked)} />First sheet only (PDF)</label>
          {entries.some(({ board }) => board === "sideboard") &&
            <label className="deck-print-check"><input type="checkbox" checked={extras}
              onChange={(event) => setExtras(event.target.checked)} />Include sideboard</label>}
          {entries.some(({ board }) => board === "maybeboard") &&
            <label className="deck-print-check"><input type="checkbox" checked={maybeboard}
              onChange={(event) => setMaybeboard(event.target.checked)} />Include Maybeboard</label>}
          <p aria-live="polite">
            {exportCount} {exportCount === 1 ? "card" : "cards"} · {sheets} {sheets === 1 ? "sheet" : "sheets"} · {pages} PDF {pages === 1 ? "page" : "pages"}
          </p>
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
          <button type="submit" disabled={busy || !!problem || checkingBack || (back === "custom" && !backFile)}>
            {busy ? "Building PDF…" : "Download PDF"}
          </button>
          {printer && <button type="button" className="secondary-button"
            disabled={busy || !!problem || !chosenBack || chosenBack === "none" || checkingBack}
            onClick={event => { if (event.currentTarget.form?.reportValidity()) { setStatus(""); setError(""); setManual(true); } }}>Direct print with manual flip</button>}
          <button type="button" className="secondary-button" onClick={() => dialog.current?.close()}>
            {busy ? "Cancel export" : "Close"}
          </button>
        </footer>
      </form>}
    </dialog>
  </>;
}
