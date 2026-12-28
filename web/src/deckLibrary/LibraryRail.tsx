import { type ReactNode, type RefObject, useState } from "react";
import type { FollowedDeck, SavedDeck } from "../api";
import { ARTWORK_GALLERY_PATH, preconsPath, savedDeckPath } from "../lobbyRoutes";
import { DeckFilters } from "./DeckFilters";
import { usePersonalModel } from "../PersonalModels";
import { DeckTile } from "./DeckTile";
import { type LibrarySection, blankFilters, matchesDeck } from "./types.ts";

export function LibraryRail({ discover, precons, browsing, section, onSection, decks, followed, liked, likedProblem, deckProblem, followedProblem, selected, heading, preload, showWorkspace, showFollowedDecks, unfollow }: {
  browsing?: boolean; discover?: ReactNode; precons?: ReactNode;
  section: LibrarySection;
  onSection: (value: LibrarySection) => void;
  decks?: SavedDeck[]; followed?: FollowedDeck[]; liked?: FollowedDeck[]; likedProblem: string; deckProblem: string; followedProblem: string;
  selected?: string; heading: RefObject<HTMLHeadingElement | null>; preload: (id: string) => void; showWorkspace: () => void;
  showFollowedDecks: () => void;
  unfollow: (id: string) => Promise<void>;
}) {
  const showLiked = section === "Liked";
  const shared = showLiked ? liked : followed;
  const lists = { Saved: decks, Followed: followed, Liked: liked };
  const showShared = showLiked || section === "Followed";
  const [limit, setLimit] = useState(36);
  const [filters, setFilters] = useState(blankFilters);
  const [removing, setRemoving] = useState("");
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const candidates = showShared
    ? (shared ?? []).flatMap((row) => row.deck ? [row.deck] : [])
    : (decks ?? []);
  const options = {
    brackets: [...new Set(candidates.flatMap((deck) => deck.bracket ? [deck.bracket] : []))].sort(),
    creators: showShared ? [...new Set(candidates.flatMap((deck) => deck.creator ? [deck.creator] : []))].sort() : [],
  };
  const currentFilters = {
    ...filters,
    creator: options.creators.includes(filters.creator) ? filters.creator : "",
    bracket: options.brackets.some((bracket) => String(bracket) === filters.bracket) ? filters.bracket : "",
  };
  const rows = candidates.filter((deck) => matchesDeck(deck, currentFilters));
  const unavailable = showShared && !Object.values(currentFilters).some(Boolean)
    ? shared?.filter((entry) => !entry.deck) : undefined;
  const loadProblem = showLiked ? likedProblem : showShared ? followedProblem : deckProblem;
  const loaded = showShared ? Boolean(shared) : Boolean(decks);

  async function removeFollow(id: string) {
    setRemoving(id);
    setProblem("");
    setNotice("");
    try {
      await unfollow(id);
      setNotice(showLiked ? "Like removed." : "Deck unfollowed.");
    } catch {
      setProblem("Couldn’t remove the deck from this list.");
    } finally {
      setRemoving("");
    }
  }

  const gallery = usePersonalModel().artwork && <a className="deck-gallery-shortcut" href={ARTWORK_GALLERY_PATH}>
    Artwork gallery
  </a>;
  return <aside className="deck-rail deck-library-rail" id="deck-library-panel" aria-labelledby="deck-library-heading">
    <header>
      <h2 className={browsing ? "studio-sr" : undefined} ref={heading} id="deck-library-heading" tabIndex={-1}>Your decks</h2>
      {browsing && gallery}
      <a className="deck-create" href="#/decks/new" onClick={showWorkspace}>New deck</a>
    </header>
    <div className="deck-rail-library-tabs" role="group" aria-label="Your deck lists">
      {(["Saved", "Followed", "Liked", "Discover", "Precons"] as const).map((value) => (discover || value !== "Discover") &&
        <button key={value} className="secondary-button" type="button"
        aria-pressed={section === value} onClick={() => {
          if (section !== value) {
            setFilters(blankFilters);
            setLimit(36);
            setNotice("");
            onSection(value);
            if (value === "Followed" || value === "Liked") showFollowedDecks();
          }
        }}>{value}{browsing && value !== "Discover" && value !== "Precons" && lists[value] &&
          <span aria-hidden="true">{lists[value]?.length}</span>}</button>)}
    </div>
    {section === "Discover" ? discover : section === "Precons" ? precons ?? (
      <div className="deck-rail-scroll">
        <p className="precon-subtitle" style={{ padding: "0.5rem 0.25rem" }}>
          Browse canonical MTGJSON Commander preconstructed decklists.
        </p>
        <a className="deck-create" href={preconsPath()} onClick={showWorkspace}>Open Precon Browser</a>
      </div>
    ) : <>
    <DeckFilters label={section + " decks"} options={options} value={currentFilters} onChange={next => { setLimit(36); setFilters(next); }} />
    <div className="deck-rail-scroll">
      {loadProblem && <p role="alert">{loadProblem}</p>}
      {problem && <p role="alert">{problem}</p>}
      {notice && <p role="status">{notice}</p>}
      {!loaded && !loadProblem && <p role="status">Loading your decks…</p>}
      {loaded && !rows.length && !unavailable?.length && <p role="status">
        {candidates.length ? "No decks match your filters." : showLiked ? "No liked decks yet." : showShared ? "You aren’t following any decks yet." : "No saved decks yet."}
      </p>}
      {browsing && loaded && !candidates.length && !unavailable?.length && !loadProblem &&
        <div className="deck-empty-actions">
          {!showShared && <a className="deck-create" href="#/decks/new">Import or build a deck</a>}
          <button type="button" className="secondary-button" onClick={() => onSection("Discover")}>Browse public decks</button>
        </div>}
      <ul className="deck-rail-list" aria-label={section + " decks"}>
        {rows.slice(0, limit).map((deck) => <li key={deck.id}>
          <DeckTile saved={browsing && !showShared ? deck : undefined} deck={showShared ? deck : { ...deck, creator: undefined }} path={savedDeckPath(deck.id)}
            selected={selected === deck.id} showWorkspace={showWorkspace} prepare={showShared ? undefined : () => preload(deck.id)} />
        </li>)}
        {unavailable?.map((entry) => <li key={entry.id} className="deck-rail-unavailable">
          <span>This {section.toLowerCase()} deck is no longer public.</span>
          <button type="button" className="secondary-button" disabled={Boolean(removing)} onClick={() => void removeFollow(entry.id)}>{showLiked ? "Unlike" : "Unfollow"}</button>
        </li>)}
      </ul>
      {rows.length > limit && <button type="button" className="secondary-button" onClick={() => setLimit(n => n + 36)}>
        Show more decks ({limit} of {rows.length})
      </button>}
    </div>
    </>}
    {discover && !browsing && gallery}
  </aside>;
}
