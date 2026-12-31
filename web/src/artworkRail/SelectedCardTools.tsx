import type { SaveArtworkIngredient } from "../ArtworkRecipeShelf";
import { ArtworkTemplateLab } from "../ArtworkTemplateLab";
import type { CreatorRecipe } from "../CreatorTemplates";
import { applyArtworkIngredient, type ArtworkRecipe, type RecipeIngredient } from "../artworkTemplates";
import { isPending, type Job, type ReuseState, type WorkFace } from "./model";

type Props = {
  focused: WorkFace;
  path: string;
  deckRevision: string;
  toolsOpen: boolean;
  onToggleTools: (open: boolean) => void;
  templateName: string;
  selectedBrief: string;
  selectedRecipe: ArtworkRecipe;
  settingsRecipe?: ArtworkRecipe;
  preset?: string;
  exact?: string;
  original?: string;
  carried?: ReuseState;
  readyToRender: boolean;
  saving: string;
  focusedJob?: Job;
  queueActive: boolean;
  queueStopping: boolean;
  slotLimitReached: boolean;
  templateNotice: string;
  ingredients: RecipeIngredient[];
  saveIngredient: SaveArtworkIngredient;
  onTypographySaved: () => void;
  onCreator: (template: CreatorRecipe) => void;
  onGenerate: (target: WorkFace) => void;
  onAdvanced: (oracle: string, face: number, candidate?: string, recipe?: ArtworkRecipe) => void;
  onRestoreOriginal: (reuse: ReuseState) => void;
  onOpenSaveTemplate: () => void;
  onEditRecipe: (key: string, recipe: ArtworkRecipe, preset?: string) => void;
};

export function SelectedCardTools({
  focused, path, deckRevision, toolsOpen, onToggleTools, templateName, selectedBrief, selectedRecipe, settingsRecipe,
  preset, exact, original, carried, readyToRender, saving, focusedJob, queueActive, queueStopping,
  slotLimitReached, templateNotice, ingredients, saveIngredient, onTypographySaved, onCreator,
  onGenerate, onAdvanced, onRestoreOriginal, onOpenSaveTemplate, onEditRecipe,
}: Props) {
  return <>
    <button type="button" className="studio-toggle-tools secondary-button"
      aria-expanded={toolsOpen} aria-controls="studio-selected-tools" onClick={() => onToggleTools(!toolsOpen)}>
      <span>{focused.name}</span><strong>{toolsOpen ? "Back to cards" : selectedBrief ? templateName + " ▾" : "Choose template ▾"}</strong>
    </button>
    <section id="studio-selected-tools" className="workbench-box studio-design" aria-label="Recipe for selected card">
      <div className="workbench-toolbar studio-test-recipe">
        <h3>{focused.name}</h3>
        {readyToRender && <button type="button" className="secondary-button"
          disabled={!selectedBrief || !!saving || isPending(focusedJob) || queueActive || queueStopping || slotLimitReached}
          onClick={() => onGenerate(focused)} title={"Generate one draft for " + focused.name}>Test recipe</button>}
        <button type="button" className="quiet-button" onClick={() => onAdvanced(focused.oracle, focused.index, focusedJob?.status === "ready" ? focusedJob.id : undefined, settingsRecipe)}>Edit card</button>
      </div>
      {exact ? <small role="status">Using the recipe from {carried?.from ?? focused.name}. Select unprinted cards to reuse it.</small>
        : original && <button type="button" className="quiet-button"
          onClick={() => onRestoreOriginal({ key: focused.key, brief: original, from: focused.name })}>Restore printing recipe</button>}
      <div className="creator-entry">
        <button type="button" className="secondary-button" disabled={!selectedBrief || !!saving}
          onClick={onOpenSaveTemplate}>Save template</button>
        <small>{selectedBrief ? "Keep a style for later or share it in the Community gallery."
          : "Select a card with saved artwork or choose a recipe to save a template."}</small>
      </div>
      {templateNotice && <p role="status">{templateNotice}</p>}
      <ArtworkTemplateLab onCreator={onCreator} key={focused.key} typographyDeck={{ path, revision: deckRevision, onSaved: onTypographySaved }} compact recipe={selectedRecipe} presetName={preset ?? ""} disabled={false} canSave={false}
        savedIngredients={ingredients} saveIngredient={saveIngredient}
        onApplyIngredient={ingredient => onEditRecipe(focused.key, applyArtworkIngredient(selectedRecipe, ingredient))}
        onChange={value => onEditRecipe(focused.key, value, preset)}
        onSelectPreset={(value, nextPreset) => onEditRecipe(focused.key, value, nextPreset)} />
      <button type="button" className="studio-toggle-tools" onClick={() => {
        onToggleTools(false);
        document.querySelector<HTMLButtonElement>(".studio-toggle-tools")?.focus();
      }}>Back to cards</button>
    </section>
  </>;
}
