import { useEffect, useRef, useState } from "react";
import { errorMessage, request } from "./api";
import type { preparePrintImages } from "./deckPrintImages";
import type { PrintBack, PrintOptions } from "./deckPrintPdf";
import { sheetLayout, type SheetSettings } from "./deckPrintLayout";

type PreparedDeck = Awaited<ReturnType<typeof preparePrintImages>>;
type PreparedSession = { deck: PreparedDeck; token: string; sheets: number; printer: string };
const path = "/api/v1/local-print";

export function ManualDeckPrint({ printer, title, back, backFit, settings, offsetX, offsetY, prepare, onClose }: {
  printer: string; title: string; back: Exclude<PrintBack, "none">; backFit: PrintOptions["backFit"];
  settings: SheetSettings; offsetX: number; offsetY: number;
  prepare: (signal: AbortSignal) => Promise<PreparedDeck>; onClose: () => void;
}) {
  const cardsPerSheet = sheetLayout(settings).capacity;
  const submitted = useRef<AbortController | undefined>(undefined);
  const token = useRef<string | undefined>(undefined);
  const [session, setSession] = useState<PreparedSession>();
  const [page, setPage] = useState(1);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => () => {
    submitted.current?.abort();
    if (token.current) {
      void request(path + "/end", { method: "POST", headers: { "X-Print-Token": token.current }, keepalive: true })
        .catch(() => undefined);
    }
  }, []);

  async function run(action: (signal: AbortSignal) => Promise<void>) {
    if (submitted.current) return;
    const controller = new AbortController();
    submitted.current = controller;
    setError("");
    setBusy(true);
    try {
      await action(controller.signal);
    } catch (caught) {
      if (!controller.signal.aborted) setError(errorMessage(caught, "The print request could not finish."));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
      submitted.current = undefined;
    }
  }

  function authorize() {
    void run(async (signal) => {
      const deck = await prepare(signal);
      const sheets = Math.ceil(deck.cards.length / cardsPerSheet);
      if (!sheets) throw new Error("Add cards to the deck before printing.");
      const accepted = await request<{ token: string; printer: string }>(path + "/authorize", {
        method: "POST", body: JSON.stringify({ sheets, paper: settings.paper, layout: settings.layout }), signal,
      });
      if (!signal.aborted) {
        token.current = accepted.token;
        setSession({ ...accepted, deck, sheets });
      }
    });
  }

  function confirm() {
    if (!session) return;
    void run(async (signal) => {
      await request(path + "/continue", { method: "POST", headers: { "X-Print-Token": session.token }, signal });
      if (!signal.aborted) setApproved(true);
    });
  }

  function send() {
    if (!session) return;
    void run(async (signal) => {
      const { createDeckPDF } = await import("./deckPrintPdf");
      const sheetNumber = Math.ceil(page / 2);
      const start = (sheetNumber - 1) * cardsPerSheet;
      const bytes = await createDeckPDF({
        ...settings, title, cards: session.deck.cards.slice(start, start + cardsPerSheet), back, backFit,
        backOffsetX: offsetX, backOffsetY: offsetY, sheetNumber, totalSheets: session.sheets, side: page % 2 ? "front" : "back",
      }, session.deck.read);
      if (signal.aborted) return;
      try {
        const response = await request<{ next_page: number }>(path + "/side", {
          method: "POST", signal, body: bytes.buffer as ArrayBuffer,
          headers: { "Content-Type": "application/pdf", "X-Print-Token": session.token, "X-Print-Page": String(page) },
        });
        if (!signal.aborted) setPage(response.next_page);
      } catch (caught) {
        throw new Error(errorMessage(caught, "The print request was interrupted.")
          + " Check the Windows print queue before submitting this side again.");
      }
    });
  }

  const sheet = Math.ceil(page / 2);
  const nextIsFront = page % 2 === 1;
  const waitingForTest = Boolean(session && page === 3 && session.sheets > 1 && !approved);
  const finished = Boolean(session && page > session.sheets * 2);
  return <section className="deck-print-session" aria-label="Direct print session">
    <h4>Print directly to {session?.printer ?? printer}</h4>
    <p>Full deck · {cardsPerSheet} cards per sheet · {settings.bleedMm} mm bleed per edge</p>
    {!session ? <>
      <p>Set the matte paper and quality in Windows Printing Preferences, then load one sheet in the rear feeder.</p>
      <p>Each side is sent at Actual Size as a separate single-sided job. You control when each side prints.</p>
      <button type="button" disabled={busy} onClick={authorize}>Allow direct printing for this deck</button>
    </> : finished ? <p role="status">All {session.sheets} sheets have been submitted. Check the printer queue for completion.</p>
      : waitingForTest ? <>
        <p>Check both sides of the test sheet against a light. Confirm when the front and back line up.</p>
        <button type="button" disabled={busy} onClick={confirm}>Test sheet is aligned</button>
      </> : <>
        <p>{nextIsFront
          ? "Load a fresh sheet in the rear feeder, printable side up."
          : "Let the front dry completely. Flip over a long edge and reload the same sheet with the unprinted side facing up and the same short edge first."}</p>
        <button type="button" disabled={busy} onClick={send}>
          {sheet === 1 ? "Print test" : "Print sheet " + sheet} {nextIsFront ? "front" : "back"}
        </button>
      </>}
    {busy && <p role="status">Preparing the current print step…</p>}
    {error && <p role="alert">{error}</p>}
    <button type="button" className="secondary-button" onClick={onClose}>
      {finished ? "Done" : "End print session"}
    </button>
  </section>;
}
