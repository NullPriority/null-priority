import type { Dispatch, FormEvent, SetStateAction } from "react";
import { deckProviderHint, type DeckCardSummary, type EditableDeckEntry, type FollowedDeck, type PreconSummary, type Room, type SavedDeck } from "./api";
import { DeckEditor, deckEditorText } from "./DeckEditor";
import { deckSourceFor, PreconSwap, RoomDeckPicker } from "./RoomDeckPicker";
import type { Collection } from "./RoomDeckPicker";

export type RoomDeckEditorState = {
  id?: string;
  entries: EditableDeckEntry[];
  refs: Record<string, string>;
  details?: Record<string, DeckCardSummary>;
};

export type RoomDeckLibraryState = {
  saved: SavedDeck[];
  followed: FollowedDeck[];
  liked: FollowedDeck[];
  precons: PreconSummary[];
  preconsUnavailable: boolean;
  loading: { saved: boolean; followed: boolean; liked: boolean; precon: boolean };
};

export function RoomDeckFormSection({
  formId,
  mine,
  meridian,
  library,
  savedDeckId,
  collection,
  sharedDeck,
  browsingPrecons,
  alternate,
  visualEditor,
  pasteOpen,
  hasLink,
  name,
  commander,
  decklist,
  sourceUrl,
  editor,
  busy,
  deckBusy,
  onUpload,
  onChooseSavedDeck,
  onBrowsePrecons,
  onAlternateChange,
  onLoadDeckForEditing,
  onEditPublicDeck,
  onNameChange,
  onCommanderChange,
  onDecklistChange,
  onSourceUrlChange,
  onEditorChange,
  onVisualEditorChange,
  onPasteOpenChange,
}: {
  formId: string;
  mine: Room["seats"][number] | undefined;
  meridian: boolean;
  library: RoomDeckLibraryState;
  savedDeckId: string;
  collection: Collection;
  sharedDeck: boolean;
  browsingPrecons: boolean;
  alternate: string;
  visualEditor: boolean;
  pasteOpen: boolean;
  hasLink: boolean;
  name: string;
  commander: string;
  decklist: string;
  sourceUrl: string;
  editor: RoomDeckEditorState | undefined;
  busy: boolean;
  deckBusy: boolean;
  onUpload: (event: FormEvent) => Promise<void>;
  onChooseSavedDeck: (id: string, selectedName?: string) => void;
  onBrowsePrecons: (browsing: boolean) => void;
  onAlternateChange: (next: string) => void;
  onLoadDeckForEditing: (id?: string) => Promise<void>;
  onEditPublicDeck: () => Promise<void>;
  onNameChange: (value: string) => void;
  onCommanderChange: (value: string) => void;
  onDecklistChange: (value: string) => void;
  onSourceUrlChange: (value: string) => void;
  onEditorChange: Dispatch<SetStateAction<RoomDeckEditorState | undefined>>;
  onVisualEditorChange: (value: boolean) => void;
  onPasteOpenChange: (value: boolean) => void;
}) {
  return (
    <section className="panel deck-panel room-deck-picker" aria-labelledby="room-deck-heading">
      <div>
        <div className="eyebrow">SEAT {mine?.seat}</div>
        <h2 id="room-deck-heading">{meridian ? "Choose your deck" : "Validate your deck"}</h2>
        {!meridian && <p>Choose from your library, import a public deck link, or paste a list.</p>}
      </div>
      <form id={formId} onSubmit={onUpload} className="deck-form">
        <RoomDeckPicker library={library} selectedId={savedDeckId} compact={visualEditor || pasteOpen || hasLink}
          meridian={meridian} onChoose={onChooseSavedDeck} onBrowsePrecons={onBrowsePrecons} busy={deckBusy} />
        {collection === "precon" ? <PreconSwap key={savedDeckId} id={deckSourceFor(savedDeckId).precon_id!}
          busy={deckBusy} value={alternate} onChange={onAlternateChange} /> : browsingPrecons ? null : sharedDeck ? <p className="wide">{collection === "discover" ? "Public" : collection === "liked" ? "Liked" : "Followed"} deck · read-only</p> : savedDeckId ?
          <button type="button" className="secondary-button" disabled={busy}
            onClick={() => void onLoadDeckForEditing(savedDeckId)}>Edit saved list</button> : visualEditor && editor ? <>
          <label className="wide">Deck name<input data-testid="deck-name" value={name} onChange={(event) => onNameChange(event.target.value)} required /></label>
          <DeckEditor key={editor.id ?? "new"} entries={editor.entries} cardRefs={editor.refs} cardDetails={editor.details}
            rulesReviewRows={new Set(editor.entries.flatMap((entry, index) =>
              ["commander", "mainboard", "companion"].includes(entry.board)
                && mine?.deck?.preflight?.problem_card_names?.includes(entry.name) ? [index] : []))}
            onDiscover={(card) => onEditorChange(old => old && ({ ...old, details: { ...old.details, [card.name]: card } }))}
            onChange={(entries) => onEditorChange(old => old && ({ ...old, entries }))} />
          <button type="button" className="secondary-button" onClick={() => {
            onDecklistChange(deckEditorText(editor.entries));
            onCommanderChange(editor.entries.find((entry) => entry.board === "commander")?.name ?? "");
            onVisualEditorChange(false);
            onPasteOpenChange(true);
          }}>Edit as text</button>
        </> : <>
          <label className="wide">Public deck URL<input data-testid="deck-source-url" value={sourceUrl}
            autoComplete="off" inputMode="url" disabled={deckBusy}
            onChange={(event) => { onEditorChange(undefined); onSourceUrlChange(event.target.value); }}
            aria-label="Public deck URL" aria-describedby="room-deck-sites" /><small id="room-deck-sites">{deckProviderHint}</small></label>
          {hasLink && <button type="button" className="secondary-button" disabled={busy}
            onClick={() => void onEditPublicDeck()}>Import and edit visually</button>}
          <details open={pasteOpen} onToggle={(event) => onPasteOpenChange(event.currentTarget.open)} className="room-deck-paste wide">
            <summary data-testid="deck-paste-toggle">Paste a deck list</summary>
            <div className="room-deck-paste-fields">
              <label>Deck name<input data-testid="deck-name" value={name} onChange={(event) => onNameChange(event.target.value)} required={pasteOpen && !hasLink} /></label>
              <label>Commander (required for pasted text)<input data-testid="commander-name" value={commander} onChange={(event) => {
                onEditorChange(undefined);
                onCommanderChange(event.target.value);
                onSourceUrlChange("");
              }} /></label>
              <label className="wide">Deck list<textarea data-testid="deck-list" value={decklist} onChange={(event) => {
                onEditorChange(undefined);
                onDecklistChange(event.target.value);
                onSourceUrlChange("");
              }} rows={12} /></label>
              {(editor || (!hasLink && !decklist.trim())) && <button type="button" className="secondary-button"
                onClick={() => {
                  if (!editor) onEditorChange({ entries: [], refs: {} });
                  onVisualEditorChange(true);
                }}>{editor ? "Edit visually" : "Build visually"}</button>}
            </div>
          </details>
        </>}
      </form>
    </section>
  );
}
