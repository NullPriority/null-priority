import { useState, useEffect } from "react";
import { api, type DeckTileData } from "../api";

// Discover is paged by the server. Never show results for an older query while typing.
export function useDeckDiscovery(active: boolean, query: string, page: number) {
  const [attempt, retry] = useState(0);
  const [result, setResult] = useState<{ key: string; decks: DeckTileData[]; more: boolean; failed?: boolean }>();
  const key = new URLSearchParams({ query: query.trim(), page: String(page + 1) }).toString();
  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    const { signal } = controller;
    const timer = window.setTimeout(async () => {
      try {
        const { decks, has_more } = await api.publicDecks(new URLSearchParams(key), signal);
        if (!signal.aborted) setResult({ key, decks: decks.map(deck => ({ ...deck, id: "discover:" + deck.id })), more: has_more });
      } catch {
        if (!signal.aborted) setResult({ key, decks: [], more: false, failed: true });
      }
    }, query.trim() ? 220 : 0);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [active, key, attempt]);
  return { data: result?.key === key ? result : undefined, retry: () => { setResult(undefined); retry(n => n + 1); } };
}
