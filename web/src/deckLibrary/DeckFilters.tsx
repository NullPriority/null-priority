import type { FormEvent } from "react";
import type { DeckDirectoryFilters } from "../api";
import { CommanderBracketGuide } from "../CommanderBracketGuide";
import { type Filters, blankFilters } from "./types.ts";

export function DeckFilters({ label, options, value, onChange, onSearch }: {
  label: string;
  options: DeckDirectoryFilters;
  value: Filters;
  onChange: (value: Filters) => void;
  onSearch?: () => void;
}) {
  function search(event: FormEvent) {
    event.preventDefault();
    onSearch?.();
  }

  return <form className="deck-rail-filters" onSubmit={search} role="search" aria-label={label}>
    <label className="deck-rail-search">Name or commander
      <input type="search" maxLength={200} value={value.query} placeholder="Search decks"
        onChange={(event) => onChange({ ...value, query: event.target.value })} />
    </label>
    {onSearch && Boolean(options.commanders?.length || value.commander) && <label>Commander
      <select value={value.commander ?? ""} onChange={event => onChange({...value, commander:event.target.value})}>
        <option value="">All commanders</option>
        {options.commanders?.map(name => <option key={name}>{name}</option>)}
      </select>
    </label>}
    <div className="bracket-field"><label>Bracket
      <select value={value.bracket} onChange={(event) => onChange({ ...value, bracket: event.target.value })}>
        <option value="">All brackets</option>
        {options.brackets.map((bracket) => <option key={bracket} value={bracket}>Bracket {bracket}</option>)}
      </select>
    </label><CommanderBracketGuide selected={Number(value.bracket)} /></div>
    {options.creators.length > 0 && <label>Creator
      <select value={value.creator} onChange={(event) => onChange({ ...value, creator: event.target.value })}>
        <option value="">All creators</option>
        {options.creators.map((creator) => <option key={creator}>{creator}</option>)}
      </select>
    </label>}
    {onSearch && <label>Sort by
      <select value={value.mostLiked ? "likes" : value.alphabetical ? "az" : "recent"} onChange={event =>
        onChange({...value, alphabetical:event.target.value === "az", mostLiked:event.target.value === "likes"})}>
        <option value="recent">Newest first</option><option value="likes">Most liked</option><option value="az">Deck name A–Z</option>
      </select>
    </label>}
    {(value.query || value.commander || value.creator || value.bracket || value.alphabetical || value.mostLiked) &&
      <button type="button" className="link-button" onClick={()=>onChange(blankFilters)}>Clear filters</button>}
  </form>;
}
