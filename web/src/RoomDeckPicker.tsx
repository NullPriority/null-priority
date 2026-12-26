import { useEffect, useId, useMemo, useState } from "react";
import { api, type DeckPreflight, type DeckTileData, type FollowedDeck, type PreconReadiness, type PreconReadinessStatus, type PreconSummary, type RoomDeckSource, type SavedDeck } from "./api";
import { cardImageUrl } from "./CardSurface";
import { savedDeckOptionLabel } from "./deckOptionLabel";
import { preconReadinessDetail, preconReadinessLabel } from "./preconFilters";

const collections = ["saved", "followed", "liked", "discover", "precon"] as const;
export type Collection = typeof collections[number];
const names = { saved: "Saved", followed: "Followed", liked: "Liked", discover: "Discover", precon: "Precons" };
const pageSize = 24;

export type RoomLibrary = {
  saved: SavedDeck[];
  followed: FollowedDeck[];
  liked: FollowedDeck[];
  precons: PreconSummary[];
  preconsUnavailable: boolean;
  loading: Partial<Record<Collection, boolean>>;
};

export function collectionOf(id: string): Collection {
  return collections.find(key => id.startsWith(key + ":")) ?? "saved";
}

export function deckSourceFor(id: string): RoomDeckSource {
  const key = collectionOf(id);
  const value = id.slice(key.length + 1);
  switch (key) {
    case "precon": return { precon_id: value };
    case "discover": return { public_deck_id: value };
    case "followed": return { followed_deck_id: value };
    case "liked": return { liked_deck_id: value };
    case "saved": return id ? { saved_deck_id: id } : {};
  }
}

function sharedOptions(items: FollowedDeck[], source: "followed" | "liked") {
  return items.flatMap(({ id, deck }) => deck ? [{ ...deck, id: source + ":" + id }] : []);
}

export function preconOptions(items: PreconSummary[]): DeckTileData[] {
  return [...items].sort((a, b) =>
    (b.release_date || "").localeCompare(a.release_date || "") || a.name.localeCompare(b.name)
  ).map(precon => ({
    id: "precon:" + precon.id, name: precon.name, commanders: precon.commanders,
    commander_art: precon.commander_art, format: "commander",
    creator: [precon.code, precon.year].filter(Boolean).join(" "),
    readiness: precon.readiness,
  }));
}

function compactReadinessBadge(readiness: PreconReadiness): string {
  if (readiness.status === "ready") return "Fully covered";
  if (readiness.status === "unresolved") return "Unresolved";
  if (readiness.status === "unsupported") return "Needs rules";
  if (readiness.affected_card_count === 1) return "1 needs review";
  if (readiness.affected_card_count > 0) return readiness.affected_card_count + " need review";
  return "Partial";
}

const readinessFilters: readonly { value: "" | PreconReadinessStatus; label: string }[] = [
  { value: "", label: "All" },
  { value: "ready", label: "Ready" },
  { value: "partial", label: "Partial" },
  { value: "unsupported", label: "Needs rules" },
];

// Discover is paged by the server. Never show results for an older query while typing.
function useDiscovery(active: boolean, query: string, page: number) {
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

function DeckChoice({ deck, selected, busy, choose }: {
  deck: DeckTileData; selected: boolean; busy: boolean; choose: (id: string) => void;
}) {
  const meta = deck.id.startsWith("precon:") ? "" : [deck.creator, deck.bracket && "Bracket " + deck.bracket].filter(Boolean).join(" · ");
  const badge = deck.readiness ? compactReadinessBadge(deck.readiness) : "";
  const tooltip = deck.readiness?.status === "unsupported" ? "Full card coverage could not be verified." : deck.readiness
    ? deck.name + " — " + preconReadinessLabel(deck.readiness.status) + ": " + preconReadinessDetail(deck.readiness)
    : savedDeckOptionLabel(deck);
  return <button type="button" className="room-deck-choice" aria-pressed={selected}
    disabled={busy} onClick={() => choose(deck.id)} title={tooltip}>
    <span className="room-deck-choice-art" aria-hidden="true">
      {deck.commander_art?.map(({ cid, name }) => <img key={cid} alt="" loading="lazy"
        src={cardImageUrl({ n: name, cid }, "art_crop")} onError={event => { event.currentTarget.hidden = true; }} />)}
    </span>
    <span className="room-deck-choice-copy">
      <strong>{deck.name}</strong>
      {deck.commanders?.length > 0 && <small>{deck.commanders.join(" · ")}</small>}
      {(meta || badge) && <small className="room-deck-choice-meta">
        {meta}
        {meta && badge ? " · " : ""}
        {badge && <span className={"precon-readiness-badge precon-readiness-" + deck.readiness!.status}
          title={tooltip}>{badge}</span>}
      </small>}
    </span>
  </button>;
}

export function PreconSwap({ id, busy, value, onChange }: {
  id: string; busy: boolean; value: string; onChange: (commander: string) => void;
}) {
  const [options, setOptions] = useState<{ original: string; choices: string[]; gaps?: DeckPreflight['affected_cards'] }>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.precon(id, signal).then(detail => {
      if (!signal.aborted) setOptions({
        original: detail.commanders.join(" + "), choices: detail.alternate_commanders ?? [],
        gaps: detail.readiness?.status === "partial" ? detail.preflight?.affected_cards : undefined,
      });
    }).catch(() => { if (!signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [id, attempt]);
  if (failed) return <div className="wide">Couldn’t check alternate commanders.{" "}
    <button type="button" disabled={busy} onClick={() => {
      setFailed(false);
      setAttempt(n => n + 1);
    }}>Retry</button></div>;
  if (!options) return <small className="wide" role="status">Checking legal commanders…</small>;
  return <div className="wide room-precon-swap">
    {options.choices.length > 0 && <label>Swap commander
      <select value={value} disabled={busy} onChange={event => onChange(event.target.value)}>
        <option value="">{options.original} (original)</option>
        {options.choices.map(name => <option key={name} value={name}>{name}</option>)}
      </select>
    </label>}
    <small aria-live="polite">Command zone · {value || options.original}
      {value && <> · In the 99 · {options.original}</>}
    </small>
    {!!options.gaps?.length && <details className="room-deck-paste">
      <summary>Review gameplay coverage ({options.gaps.length})</summary>
      <p>These cards have abilities the game hasn’t verified for play. Swapping commanders keeps every card in the list.</p>
      <ul>{options.gaps.map(card => <li key={card.name}>
        <strong>{card.name}</strong> · {card.reasons.join(" · ")}
      </li>)}</ul>
    </details>}
  </div>;
}

export function RoomDeckPicker({ library, selectedId, onChoose, busy, meridian, compact = false, savedLabel, onBrowsePrecons }: {
  library: RoomLibrary;
  selectedId: string;
  onChoose: (id: string, name?: string) => void;
  busy: boolean;
  meridian: boolean;
  compact?: boolean;
  savedLabel?: string;
  onBrowsePrecons?: (active: boolean) => void;
}) {
  const [source, setSource] = useState(() => collectionOf(selectedId));
  const [query, setQuery] = useState("");
  const [readinessFilter, setReadinessFilter] = useState<"" | PreconReadinessStatus>("");
  const [page, setPage] = useState(0);
  const status = useId();
  const { saved, followed, liked, precons, loading } = library;
  const local = useMemo(() => ({
    saved, followed: sharedOptions(followed, "followed"),
    liked: sharedOptions(liked, "liked"), precon: preconOptions(precons),
  }), [saved, followed, liked, precons]);
  const active = selectedId ? collectionOf(selectedId) : source;
  const gallery = active === "precon";
  useEffect(() => { onBrowsePrecons?.(gallery); }, [gallery, onBrowsePrecons]);
  const discover = active === "discover";
  const { data, retry } = useDiscovery(discover, query, page);
  const decks = discover ? data?.decks ?? [] : local[active];
  const fetching = discover ? !data : loading[active];
  const terms = query.trim().toLowerCase().split(/\s+/);
  const matches: DeckTileData[] = !discover ? decks.filter(deck => {
    if (active === "precon" && readinessFilter && deck.readiness?.status !== readinessFilter) return false;
    if (!query.trim()) return true;
    const text = [deck.name, ...(deck.commanders ?? []), deck.creator].join(" ").toLowerCase();
    return terms.every(term => text.includes(term));
  }) : decks;
  const index = selectedId ? matches.findIndex(deck => deck.id === selectedId) : -1;
  const current = gallery ? 0 : discover ? page : index >= 0 ? Math.floor(index / pageSize)
    : Math.min(page, Math.max(0, Math.ceil(matches.length / pageSize) - 1));
  const start = current * pageSize;
  const visible = gallery || discover ? matches : matches.slice(start, start + pageSize);
  const selected = matches[index];
  const more = discover ? data?.more : start + pageSize < matches.length;
  const paged = !gallery && (current > 0 || more);
  const collectionName = discover ? "public" : active;

  function changePage(next: number) {
    if (selectedId) onChoose("");
    setPage(next);
  }

  function changeSource(next: Collection) {
    if (next === active) return;
    if (next === "precon" && !selectedId && compact) onChoose("");
    setSource(next);
    setQuery("");
    setReadinessFilter("");
    changePage(0);
  }

  function choose(id: string) {
    setSource(active);
    setPage(current);
    onChoose(id, visible.find(deck => deck.id === id)?.name);
  }

  return <div className="wide room-collection">
    <div className="room-collection-sources" role="group" aria-label="Deck collections">
      {collections.map(key => <button key={key} type="button" aria-pressed={active === key}
        className="secondary-button" disabled={busy} onClick={() => changeSource(key)}>
        {names[key]} {key !== "discover" && <span>{loading[key] ? "…" : local[key].length}</span>}
      </button>)}
    </div>
    <div className="room-collection-tools">
      {(discover || decks.length > 7 || query) && <input type="search" disabled={busy} value={query} maxLength={200}
        placeholder={gallery ? "Find a precon, commander or set" : discover ? "Find a deck or commander" : "Find a deck, commander or creator"}
        aria-label={"Search " + active + " decks"}
        onKeyDown={event => {
          if (event.key === "Enter") {
            event.preventDefault();
            if (matches.length === 1) choose(matches[0].id);
          }
        }}
        onChange={event => { setQuery(event.target.value); changePage(0); }} />}
      {!gallery && <select disabled={busy || !matches.length} value={selectedId} aria-describedby={status}
        aria-label={active === "saved" && savedLabel || "Select " + collectionName + " deck"} onChange={event => choose(event.target.value)}>
        <option value="">{fetching ? "Loading decks…" : matches.length ? "Choose a " + collectionName + " deck"
          : query ? "No matches" : "No " + collectionName + " decks"}</option>
        {visible.map(deck => <option key={deck.id} value={deck.id}>
          {meridian ? savedDeckOptionLabel(deck) : deck.name}{deck.creator ? " · " + deck.creator : ""}{deck.readiness ? " [" + compactReadinessBadge(deck.readiness) + "]" : ""}
        </option>)}
      </select>}
    </div>
    {active === "precon" && local.precon.length > 0 && <div className="room-collection-sources" role="group" aria-label="Precon readiness filter">
      {readinessFilters.map(item => <button key={item.value || "all"} type="button" className="secondary-button"
        aria-pressed={readinessFilter === item.value} disabled={busy}
        onClick={() => { setReadinessFilter(item.value); changePage(0); }}>
        {item.label}
      </button>)}
    </div>}
    <div className="room-collection-summary">
      <small id={status} aria-live="polite">
        {discover && data?.failed ? <>Couldn’t load public decks. <button type="button" className="quiet-button" onClick={retry}>Retry</button></>
          : active === "precon" && library.preconsUnavailable ? "The precon catalog is unavailable. Try another collection."
          : gallery && fetching ? "Checking precon card coverage…"
          : gallery && matches.length ? (matches.length === 1 ? "1 precon" : matches.length + " precons · Newest first")
          : selected ? [...(selected.commanders ?? []), selected.bracket && "Bracket " + selected.bracket].filter(Boolean).join(" · ")
          : fetching ? "" : paged && matches.length ? discover ? "Page " + (page + 1) : (start + 1) + "–" + (start + visible.length) + " of " + matches.length
          : query ? matches.length ? matches.length + " matching " + (matches.length === 1 ? "deck" : "decks")
            : "No matching decks. Try a different name."
          : meridian && !matches.length && "Try another collection or import a deck."}
      </small>
      {paged && <div className="room-collection-pages">
        <button type="button" className="secondary-button" aria-label="Previous decks" disabled={busy || !current}
          onClick={() => changePage(current - 1)}>‹</button>
        <button type="button" className="secondary-button" aria-label="Next decks" disabled={busy || !more}
          onClick={() => changePage(current + 1)}>›</button>
      </div>}
    </div>
    {(gallery || (!compact && (meridian || discover))) && visible.length > 0 &&
      <div className="room-deck-choices" key={active + current + query + readinessFilter} role="group"
        aria-label={active === "precon" ? "Commander precons" : names[active] + " decks"}>
        {visible.map(deck => <DeckChoice key={deck.id} deck={deck} selected={deck.id === selectedId} busy={busy} choose={choose} />)}
      </div>}
  </div>;
}
