import { useEffect, useState } from "react";
import { api, errorMessage, request, type DeckTileData } from "./api";
import { useDeckDiscovery } from "./deckLibrary/useDeckDiscovery";
import { deckSourceFor } from "./RoomDeckPicker";
import type { TableDeck } from "./useLocalTable";

export type Seat = "You" | "Bot";
export type Source = "Featured" | "Discover" | "My decks" | "Import";
export type Starter = {
  name: string; commander: string; list: string; cid: string;
  style: string; plan: string; bracket: DeckTileData["bracket"];
};
export type Pick = {
  key: string; name: string; commander: string; art?: DeckTileData["commander_art"];
  deck: TableDeck; starter?: Starter;
};
export type Draft = { kind: "text" | "link"; commander: string; text: string; link: string; name: string };
export type Selection = { source: Source; featured?: Pick; discover?: Pick; saved?: Pick; draft: Draft };

export function initialSeat(): Selection {
  return { source: "Featured", draft: { kind: "text", commander: "", text: "", link: "", name: "" } };
}

export function featured(deck: Starter): Pick {
  return { key: deck.cid, name: deck.name, commander: deck.commander,
    art: [{ name: deck.commander, cid: deck.cid }], deck, starter: deck };
}

export function fromLibrary(row: DeckTileData, shared: boolean): Pick {
  const name = row.name;
  const commander = row.commanders.join(" + ");
  const source = deckSourceFor(row.id);
  return { key: (shared ? "public:" : "saved:") + row.id, name, commander,
    art: row.commander_art, deck: { name, commander, source } };
}

export function activePick(selection: Selection, fallback?: Starter): Pick | undefined {
  if (selection.source === "Featured") return selection.featured ?? (fallback && featured(fallback));
  if (selection.source === "Discover") return selection.discover;
  if (selection.source === "My decks") return selection.saved;
  const draft = selection.draft;
  const commander = draft.commander.trim();
  const name = draft.name.trim() || "Imported deck";
  const value = (draft.kind === "link" ? draft.link : draft.text).trim();
  if (!value) return;
  if (draft.kind === "link") {
    try {
      const link = new URL(value);
      if (!["http:", "https:"].includes(link.protocol) || link.username || link.password) return;
    } catch { return; }
  }
  return { key: "import", name, commander,
    deck: draft.kind === "link" ? { name, commander, url: value } : { name, commander, list: value } };
}

export function useStarters() {
  const [decks, setDecks] = useState<Starter[]>([]);
  const [error, setError] = useState("");
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    setError("");
    void request<{ decks: Starter[] }>("/api/v1/local-ai/decks", { signal, cache: "no-store" }).then(result => {
      if (!Array.isArray(result.decks) || result.decks.length < 2) throw new Error("Featured decks are unavailable.");
      if (!signal.aborted) setDecks(result.decks);
    }).catch(() => { if (!signal.aborted) setError("We couldn’t load featured decks. Try Discover or import a list."); });
    return () => controller.abort();
  }, [attempt]);
  return { decks, error, retry: () => retry(n => n + 1) };
}

export function useCollection(publicLists: boolean, owner: string | undefined, query: string, page: number) {
  const discovery = useDeckDiscovery(publicLists, query, page);
  const [attempt, retry] = useState(0);
  const [result, setResult] = useState<{ owner: string; decks: DeckTileData[]; problem?: string }>();
  useEffect(() => {
    if (publicLists || !owner) return;
    const controller = new AbortController();
    const { signal } = controller;
    void api.savedDecks(signal).then(({ decks }) => {
      if (!signal.aborted) setResult({ owner, decks });
    }).catch(cause => {
      if (!signal.aborted) setResult({ owner, decks: [], problem: errorMessage(cause, "Couldn’t load decks.") });
    });
    return () => controller.abort();
  }, [publicLists, owner, attempt]);
  if (publicLists) return {
    decks: discovery.data?.decks, more: discovery.data?.more, retry: discovery.retry,
    problem: discovery.data?.failed ? "Couldn’t load public decks." : undefined,
  };
  const terms = query.trim().toLowerCase().split(/\s+/);
  const visible = result?.owner === owner ? result : undefined;
  const decks = visible?.decks.filter(row => terms.every(term =>
    [row.name, ...row.commanders].join(" ").toLowerCase().includes(term)));
  return { decks, more: false, problem: visible?.problem, retry: () => { setResult(undefined); retry(n => n + 1); } };
}
