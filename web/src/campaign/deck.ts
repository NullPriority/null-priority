import type { CatalogDeckCard, EditableDeckEntry } from "../api";
import type { Catalog, Deck, Progress, Role } from "./types";
import { roles } from "./Collection";

export function inventory(catalog: Catalog, state: Progress, deck: Deck) {
  const colors = catalog.cards[deck.commander].colors;
  const rows = [...new Set([...Object.keys(state.collection), ...catalog.basics])].flatMap(id => {
    if (deck.commander === id) return [];
    const card = catalog.cards[id];
    const basic = card.basic && catalog.basics.includes(id);
    const compatible = card.colors.every(c => colors.includes(c));
    if (basic && !compatible) return [];
    const supply = basic ? Infinity : Math.min(state.collection[id] ?? 0, card.limit ?? Infinity);
    const available = supply - (deck.cards[id] ?? 0);
    return available > 0 ? [{ card, available, compatible }] : [];
  });
  return rows.sort((a, b) => Number(b.compatible) - Number(a.compatible) ||
    Number(a.card.basic) - Number(b.card.basic) || a.card.name.localeCompare(b.card.name));
}

export function editor(catalog: Catalog, deck: Deck, flexible: string[]) {
  const ids = [deck.commander, ...Object.keys(deck.cards)];
  const cardRefs: Record<string, string> = {};
  const details: Record<string, CatalogDeckCard> = {};
  const entries: EditableDeckEntry[] = ids.map((id, index) => {
    const card = catalog.cards[id];
    cardRefs[card.name] = id;
    details[card.name] = {
      cid: id, name: card.name, mana_cost: card.mana_cost, mana_value: card.mv,
      type_line: card.type_line, color_identity: card.colors,
    };
    return {
      name: card.name, board: index ? "mainboard" : "commander", quantity: deck.cards[id] ?? 1,
      tags: [index ? roles[card.role] : "Commander", ...(flexible.includes(id) ? ["Flexible"] : [])],
    };
  });
  return { entries, cardRefs, cardDetails: details, practiceCatalog: Object.values(details) };
}

export function counts(catalog: Catalog, deck: Deck) {
  const totals: Partial<Record<Role, number>> = {};
  for (const [id, amount] of Object.entries(deck.cards)) {
    const role = catalog.cards[id].role;
    totals[role] = (totals[role] ?? 0) + amount;
  }
  return totals;
}

export function swap(deck: Deck, outgoing: string, incoming: string): Deck {
  const cards = { ...deck.cards };
  if (--cards[outgoing] === 0) delete cards[outgoing];
  cards[incoming] = (cards[incoming] ?? 0) + 1;
  return { ...deck, cards };
}

export function possibleCuts(catalog: Catalog, deck: Deck, flexible: string[], incoming: string) {
  const addition = catalog.cards[incoming];
  const open = new Set(flexible);
  return Object.keys(deck.cards)
    .filter(id => id !== incoming && (open.has(id) || catalog.cards[id].role === addition.role))
    .map(id => catalog.cards[id])
    .sort((a, b) => Number(b.role === addition.role) - Number(a.role === addition.role)
      || Number(open.has(b.id)) - Number(open.has(a.id))
      || Math.abs(a.mv - addition.mv) - Math.abs(b.mv - addition.mv)
      || a.name.localeCompare(b.name))
    .slice(0, 4);
}

export function changes(before: Deck, after: Deck) {
  const keys = new Set([...Object.keys(before.cards), ...Object.keys(after.cards)]);
  return [...keys].flatMap(id => {
    const delta = (after.cards[id] ?? 0) - (before.cards[id] ?? 0);
    return delta === 0 ? [] : [{ id, delta }];
  });
}
