import type {
  DeckBracket,
  DeckCardSummary,
  EditableDeckEntry,
  SavedDeckPrimer,
  WorkspaceDeckOrigin,
  WorkspaceDeckSave,
} from "../api";
import type { DeckImportInput } from "../DeckWorkspaceImport";

export type LocalDraft = {
  name: string;
  entries: EditableDeckEntry[];
  origin?: WorkspaceDeckOrigin;
  details: Record<string, DeckCardSummary>;
  public: boolean;
  bracket: DeckBracket | null;
  publication: NonNullable<WorkspaceDeckSave["publication"]>;
  primer: SavedDeckPrimer;
  view: "visual" | "transfer";
  transfer?: DeckImportInput;
};

export function readLocalDraft(key: string): LocalDraft | undefined {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? "null");
    if (value && typeof value.name === "string" && Array.isArray(value.entries) && value.details
      && value.publication && typeof value.primer?.markdown === "string") return value;
  } catch {
    // Local drafts may be disabled by the browser or contain an older format.
  }
}

export function writeLocalDraft(key: string, draft?: LocalDraft) {
  try {
    if (draft) localStorage.setItem(key, JSON.stringify(draft));
    else localStorage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}
