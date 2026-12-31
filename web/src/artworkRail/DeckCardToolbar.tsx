import type { Run } from "../ArtworkRecipeShelf";
import { CardSearchField } from "../CardSearchFields";
import { deckBoardLabels } from "../DeckEditor";
import type { DeckBoard } from "../api";
import { boardOrder, type CardOrder } from "./model";

type Props = {
  shownCount: number;
  railCount: number;
  filtered: boolean;
  readyToRender: boolean;
  selectedBrief: string;
  templateName: string;
  search: string;
  onSearchChange: (value: string) => void;
  filtersOpen: boolean;
  onToggleFilters: (open: boolean) => void;
  boardFilter: DeckBoard | "";
  onBoardFilterChange: (board: DeckBoard | "") => void;
  availableBoards: DeckBoard[];
  typeFilter: string;
  onTypeFilterChange: (type: string) => void;
  availableTypes: string[];
  cardOrder: CardOrder;
  onCardOrderChange: (order: CardOrder) => void;
  cardHeight: number;
  onCardHeightChange: (height: number) => void;
  subset: boolean;
  scopeCount: number;
  canSelectShown: boolean;
  onSelectShown: () => void;
  pickedOnly: boolean;
  onTogglePickedOnly: () => void;
  onClearPicked: () => void;
  missingCount: number;
  missingOnly: boolean;
  onToggleMissing: () => void;
  deckRunUnavailable?: boolean;
  saving: string;
  discardingAll: boolean;
  onPlanGeneration: (missingOnly: boolean) => void;
  heldForTypography: number;
  readyDraftCount: number;
  onOpenBulkApply: () => void;
  discardCount: number;
  onDiscardAllDrafts: () => void;
  queue: Run | null;
  onStop: () => void;
  bulkNotice: string;
  deckRunProblem?: string;
  unresolvedTokens?: string[];
  limit: number | null;
  activeJobs: number;
};

export function DeckCardToolbar({
  shownCount, railCount, filtered, readyToRender, selectedBrief, templateName, search, onSearchChange,
  filtersOpen, onToggleFilters, boardFilter, onBoardFilterChange, availableBoards, typeFilter, onTypeFilterChange,
  availableTypes, cardOrder, onCardOrderChange, cardHeight, onCardHeightChange, subset, scopeCount, canSelectShown,
  onSelectShown, pickedOnly, onTogglePickedOnly, onClearPicked, missingCount, missingOnly, onToggleMissing, deckRunUnavailable, saving,
  discardingAll, onPlanGeneration, heldForTypography, readyDraftCount, onOpenBulkApply, discardCount,
  onDiscardAllDrafts, queue, onStop, bulkNotice, deckRunProblem, unresolvedTokens, limit, activeJobs,
}: Props) {
  const queueBlocked = Boolean(!selectedBrief || deckRunUnavailable || saving || (limit !== null && activeJobs >= limit));
  return <>
    <div className="workbench-toolbar">
      <h3>Deck cards · {shownCount}{filtered && " of " + railCount}</h3>
      <span>{!readyToRender ? "Use Upload art to add your own illustrations." : selectedBrief
        ? "Generate with " + templateName : "Choose a template to enable generation."}</span>
    </div>
    <div className="workbench-toolbar workbench-deck-toolbar" data-filters={filtersOpen}>
      <CardSearchField label="Find a card" value={search} onQueryChange={onSearchChange} />
      <button type="button" className="secondary-button studio-toggle-filters" aria-expanded={filtersOpen}
        onClick={() => onToggleFilters(!filtersOpen)}>Filters{boardFilter || typeFilter ? " · On" : ""}</button>
      <label className="studio-filter">Show board<select value={boardFilter} onChange={event => onBoardFilterChange(event.currentTarget.value as DeckBoard | "")}>
        <option value="">All boards</option>
        {boardOrder.filter(board => availableBoards.includes(board)).map(board => <option key={board} value={board}>{deckBoardLabels[board]}</option>)}
      </select></label>
      <label className="studio-filter">Filter by type<select value={typeFilter} onChange={event => onTypeFilterChange(event.currentTarget.value)}>
        <option value="">All types</option>
        {availableTypes.map(type => <option key={type}>{type}</option>)}
      </select></label>
      <label className="workbench-card-order studio-filter">Order cards<select value={cardOrder} onChange={event => onCardOrderChange(event.currentTarget.value as CardOrder)}>
        <option value="default">Commander first, then type and name</option>
        <option value="list">List order</option><option value="board">Board</option><option value="type">Card type</option>
        <option value="mana">Mana value low to high</option><option value="mana-desc">Mana value high to low</option>
        <option value="name">Name A–Z</option><option value="name-desc">Name Z–A</option>
      </select></label>
      <label className="studio-filter">Card size<input type="range" min="145" max="310" value={cardHeight}
        onChange={event => onCardHeightChange(Number(event.currentTarget.value))} /></label>
    </div>
    <div className="studio-actions" role="group" aria-label="Deck artwork actions">
      <div className="studio-scope">
        <strong>{subset ? scopeCount + " selected" : shownCount + (filtered ? " matching" : " in list")}</strong>
        <button type="button" className="quiet-button" disabled={!canSelectShown}
          onClick={onSelectShown}>Select shown</button>
        <button type="button" className="quiet-button" aria-pressed={missingOnly} onClick={onToggleMissing}>
          {missingOnly ? "Show all artwork" : "Show missing only"}
        </button>
        {subset && <>
          <button type="button" className="quiet-button" aria-pressed={pickedOnly}
            onClick={onTogglePickedOnly}>{pickedOnly ? "Show deck" : "Show selected"}</button>
          <button type="button" className="quiet-button" onClick={onClearPicked}>Clear selection</button>
        </>}
      </div>
      {readyToRender && <>
        <button type="button" disabled={!missingCount || queueBlocked}
          title="Include discarded or failed drafts with no artwork. Keep existing artwork and pending renders."
          onClick={() => onPlanGeneration(true)}>Generate missing <span aria-hidden="true">{missingCount}</span></button>
        {!missingOnly && <button type="button" className="secondary-button" disabled={!scopeCount || queueBlocked}
          onClick={() => onPlanGeneration(false)}>{subset ? "Generate selected" : "Generate all"}</button>}
      </>}
      {heldForTypography > 0 && <small role="status">{heldForTypography} need individual review. Check the image or updated typography settings.</small>}
      {readyDraftCount > 0 && <>
        <button type="button" className="secondary-button" disabled={!!saving} onClick={onOpenBulkApply}>
          {subset ? "Approve selected" : "Approve all"} <span aria-hidden="true">{readyDraftCount}</span>
        </button>
      </>}
      {discardCount > 0 && <button type="button" className="quiet-button studio-discard" disabled={!!saving}
        onClick={onDiscardAllDrafts}>{discardingAll ? "Discarding…" : subset ? "Discard selected" : "Discard all"}
        <span aria-hidden="true"> {discardCount}</span></button>}
    </div>
    {queue && (queue.active || queue.stopping || queue.counts.ready || queue.counts.failed || queue.counts.skipped) ?
      <div className="studio-progress">
        <span role="status">{queue.stopping ? "Finishing the current render. " : ""}
          {queue.active || queue.stopping ? "Current run · " : "Last run · "}{queue.counts.ready ?? 0} ready · {queue.counts.skipped ?? 0} skipped · {queue.counts.failed ?? 0} failed
          {queue.active && " · " + ((queue.counts.waiting ?? 0) + (queue.counts.working ?? 0)) + " left"}
        </span>
        {queue.active && <button type="button" className="quiet-button" onClick={onStop}>Stop after current card</button>}
      </div> : null}
    {readyToRender && !selectedBrief && missingCount > 0 && <small>Choose a template before generating missing artwork.</small>}
    {missingOnly && <small>Includes discarded and failed drafts without artwork. Approved art, existing drafts and pending jobs are kept.</small>}
    {bulkNotice && <p role="status">{bulkNotice}</p>}
    {deckRunProblem && <p role="alert">{deckRunProblem}</p>}
    {Boolean(unresolvedTokens?.length) && <p role="status">
      Choose the exact printing in the deck editor for {unresolvedTokens?.join(", ")} to show it here.
    </p>}
    {!shownCount && <p role="status">No cards match the filters.</p>}
    {limit !== null && activeJobs >= limit && <p role="status">All {limit} pending render slots are in use.</p>}
  </>;
}
