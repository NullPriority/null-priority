import { useId, useMemo, useState } from "react";
import type { DeckTileData, FollowedDeck, PreconSummary, SavedDeck } from "./api";
import { cardImageUrl } from "./CardSurface";
import { savedDeckOptionLabel } from "./deckOptionLabel";

const collections = ["saved", "followed", "liked", "precon"] as const;
type Collection = typeof collections[number];
const names = { saved: "Saved", followed: "Followed", liked: "Liked", precon: "Precons" };
const pageSize = 24;

export function collectionOf(id: string): Collection {
  if (id.startsWith("precon:")) return "precon";
  return id.startsWith("followed:") ? "followed" : id.startsWith("liked:") ? "liked" : "saved";
}

function sharedOptions(items: FollowedDeck[], source: "followed" | "liked") {
  return items.flatMap(({ id, deck }) => deck ? [{ ...deck, id: source + ":" + id }] : []);
}

export function preconOptions(items: PreconSummary[]): DeckTileData[] {
  return items.map((precon) => ({
    id: "precon:" + precon.id,
    name: precon.name,
    commanders: precon.commanders,
    commander_art: precon.commander_art,
    format: "commander",
    creator: [precon.code, precon.year].filter(Boolean).join(" "),
  }));
}

export function RoomDeckPicker({ saved, followed, liked, precons = [], selectedId, onChoose, busy, meridian, loading }: {
  saved: SavedDeck[];
  followed: FollowedDeck[];
  liked: FollowedDeck[];
  precons?: PreconSummary[];
  selectedId: string;
  onChoose: (id: string, name?: string) => void;
  busy: boolean;
  meridian: boolean;
  loading: Partial<Record<Collection, boolean>>;
}) {
  const [source, setSource] = useState(() => collectionOf(selectedId));
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);
  const status = useId();
  const library = useMemo(() => ({
    saved,
    followed: sharedOptions(followed, "followed"),
    liked: sharedOptions(liked, "liked"),
    precon: preconOptions(precons),
  }), [saved, followed, liked, precons]);
  const active = selectedId ? collectionOf(selectedId) : source;
  const decks = library[active];
  const terms = query.trim().toLowerCase().split(/\s+/);
  const matches: DeckTileData[] = query.trim() ? decks.filter(deck => {
    const text = [deck.name, ...(deck.commanders ?? []), deck.creator].join(" ").toLowerCase();
    return terms.every(term => text.includes(term));
  }) : decks;
  const index = selectedId ? matches.findIndex(deck => deck.id === selectedId) : -1;
  const current = index >= 0 ? Math.floor(index / pageSize)
    : Math.min(page, Math.max(0, Math.ceil(matches.length / pageSize) - 1));
  const start = current * pageSize;
  const visible = matches.slice(start, start + pageSize);
  const selected = matches[index];

  function changePage(next: number) {
    if (selectedId) onChoose("");
    setPage(next);
  }

  function changeSource(next: Collection) {
    if (next === active) return;
    setSource(next);
    setQuery("");
    changePage(0);
  }

  function choose(id: string) {
    setSource(active);
    setPage(current);
    onChoose(id, visible.find(deck => deck.id === id)?.name);
  }

  return <div className="wide room-collection">
    <div className="room-collection-sources" role="group" aria-label="Deck source">
      {collections.map(key => <button key={key} type="button" aria-pressed={active === key}
        className="secondary-button" disabled={busy} onClick={() => changeSource(key)}>
        {names[key]} <span>{loading[key] ? "…" : library[key].length}</span>
      </button>)}
    </div>
    {(decks.length > 7 || query) && <input type="search" disabled={busy} value={query}
      placeholder="Find a deck, commander or creator" aria-label={"Search " + active + " decks"}
      onKeyDown={event => {
        if (event.key === "Enter") {
          event.preventDefault();
          if (matches.length === 1) choose(matches[0].id);
        }
      }}
      onChange={event => { setQuery(event.target.value); changePage(0); }} />}
    <label>Select {active} deck
      <select disabled={busy || !matches.length} value={selectedId} aria-describedby={status}
        onChange={event => choose(event.target.value)}>
        <option value="">{loading[active] ? "Loading decks…" : matches.length ? "Choose a " + active + " deck"
          : query ? "No matches" : "No " + active + " decks"}</option>
        {visible.map(deck => <option key={deck.id} value={deck.id}>
          {meridian ? savedDeckOptionLabel(deck) : deck.name}{deck.creator ? " · " + deck.creator : ""}
        </option>)}
      </select>
    </label>
    <div className="room-collection-summary">
      <small id={status} role="status">
        {selected ? [...(selected.commanders ?? []),
          selected.bracket && "Bracket " + selected.bracket].filter(Boolean).join(" · ")
          : matches.length > pageSize ? (start + 1) + "–" + (start + visible.length) + " of " + matches.length
          : query && (matches.length ? matches.length + " matching " + (matches.length === 1 ? "deck" : "decks")
            : "No matching decks. Try a different name.")}
      </small>
      {matches.length > pageSize && <div className="room-collection-pages">
        <button type="button" className="secondary-button" aria-label="Previous decks" disabled={busy || !current}
          onClick={() => changePage(current - 1)}>‹</button>
        <button type="button" className="secondary-button" aria-label="Next decks" disabled={busy || start + pageSize >= matches.length}
          onClick={() => changePage(current + 1)}>›</button>
      </div>}
    </div>
    {active === "precon" && visible.length > 0 && (
      <div className="room-precon-tiles" role="list" aria-label="Commander precons">
        {visible.map(deck => {
          const isSelected = deck.id === selectedId;
          return <button
            key={deck.id}
            type="button"
            className="room-precon-tile"
            aria-pressed={isSelected}
            disabled={busy}
            onClick={() => choose(deck.id)}
          >
            <span className="room-precon-tile-art" aria-hidden="true">
              {deck.commander_art && deck.commander_art.length > 0
                ? deck.commander_art.map(({ cid, name }) => (
                  <img
                    key={cid}
                    alt=""
                    loading="lazy"
                    src={cardImageUrl({ n: name, cid }, "art_crop")}
                    onError={(event) => { event.currentTarget.hidden = true; }}
                  />
                ))
                : <span className="room-precon-tile-placeholder">{deck.creator || "Precon"}</span>}
            </span>
            <span className="room-precon-tile-copy">
              <strong>{deck.name}</strong>
              {deck.commanders.length > 0 && <small>{deck.commanders.join(" · ")}</small>}
              {deck.creator && <small className="room-precon-tile-meta">{deck.creator}</small>}
            </span>
          </button>;
        })}
      </div>
    )}
  </div>;
}
