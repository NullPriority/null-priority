import { ArtworkBatchReview } from "./ArtworkBatchReview";
import { findArtworkPreset } from "./artworkCuratedRecipes";
import { artworkGalleryImage } from "./artworkGalleryImages";
import { studioPrintingSource } from "./ArtworkBaseSource";
import { ArtworkRenderTime } from "./ArtworkRenderTime";
import { useEffect, useState } from "react";
import { errorMessage, request } from "./api";
import type { ArtworkCard } from "./deckArtworkWorkspace";
import type { ArtworkInputPrinting } from "./ArtworkBaseSource";
import { artworkTemplateGroups, readArtworkRecipe, type ArtworkRecipe, type ArtworkTemplateGroup, type RecipeIngredient } from "./artworkTemplates";

type IngredientBody = Omit<RecipeIngredient, "id">;
export type SaveArtworkIngredient = (ingredient: IngredientBody) => Promise<RecipeIngredient | undefined>;
type SavedRecipe = { id: string; name: string; brief: string };
const scopes = { all: "All saved cards", creatures: "Creatures", lands: "Lands", spells: "Instants and sorceries",
  artifacts: "Noncreature artifacts", enchantments: "Noncreature enchantments", tokens: "Tokens" } as const;
type Scope = keyof typeof scopes;
export type RecipeSourcePrinting = { oracle: string; face: number; copy_number?: number; source_printing: ArtworkInputPrinting };
type Assignment = { scope: Scope; name: string; brief: string };
type LibraryState = { ingredients: RecipeIngredient[]; recipes: SavedRecipe[]; assignments: Assignment[] };
export type RunFace = { oracle: string; face: number; copy_number?: number; state: "waiting" | "working" | "ready" | "failed" | "skipped"; candidate?: string };
export type Run = { id: string; scope: Scope; counts: Record<string, number>; active: boolean; stopping?: boolean; faces?: RunFace[] };
const empty: LibraryState = { ingredients: [], recipes: [], assignments: [] };

export function useArtworkRecipeLibrary(path: string, revision: string | undefined) {
  const [data, setData] = useState<LibraryState>(empty);
  const [run, setRun] = useState<Run | null>(null);
  const [pending, setPending] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!revision) return;
    const controller = new AbortController();
    void request<LibraryState>(path + "/recipes", { signal: controller.signal }).then((response) => {
      if (!controller.signal.aborted) setData(response);
    }).catch(() => undefined);
    void request<{ run: Run | null }>(path + "/recipes/queue", { signal: controller.signal }).then((response) => {
      if (!controller.signal.aborted) setRun(response.run);
    }).catch(() => undefined);
    return () => controller.abort();
  }, [path, revision]);

  useEffect(() => {
    if (!run?.active && !run?.stopping) return;
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      void request<{ run: Run | null }>(path + "/recipes/queue", { signal: controller.signal, cache: "no-store" })
        .then(({ run: next }) => { if (!controller.signal.aborted) setRun(next); }).catch(() => undefined);
    }, 2600);
    return () => { window.clearInterval(timer); controller.abort(); };
  }, [path, run?.active, run?.stopping]);

  async function perform(operation: () => Promise<void>, message: string) {
    if (pending) return false;
    setPending(true);
    setProblem("");
    setNotice("");
    try { await operation(); setNotice(message); return true; }
    catch (error) {
      setProblem(errorMessage(error, "Couldn’t update the recipe library."));
      return false;
    } finally { setPending(false); }
  }

  async function send<T>(suffix: string, method: string, body?: object) {
    return request<T>(path + "/recipes" + suffix, { method, ...(body ? { body: JSON.stringify(body) } : {}) });
  }

  return { data, run, pending, problem, notice,
    async saveIngredient(ingredient: IngredientBody) {
      let created: RecipeIngredient | undefined;
      await perform(async () => {
        const { created_ingredient, ...next } = await send<LibraryState & { created_ingredient: string }>(
          "/ingredients", "POST", ingredient,
        );
        created = next.ingredients.find(item => item.id === created_ingredient);
        setData(next);
      }, "Ingredient saved.");
      return created;
    },
    async saveBreakdown(parts: IngredientBody[]) {
      await perform(async () => {
        let updated = data;
        for (const piece of parts) {
          if (updated.ingredients.some(row => row.category === piece.category && row.direction === piece.direction)) continue;
          updated = await send<LibraryState>("/ingredients", "POST", piece);
          setData(updated);
        }
      }, "Reference ingredients saved.");
    },
    async saveRecipe(name: string, brief: string) {
      await perform(async () => setData(await send<LibraryState>("/saved", "POST", { name, brief })), "Recipe saved.");
    },
    async assign(scope: Scope, name: string, brief: string, sample?: string) {
      await perform(async () => setData(await send<LibraryState>("/assignment", "PUT", {
        deck_revision: revision, scope, name, brief, sample,
      })), "Recipe assigned to this deck group.");
    },
    async analyze(png: string, onResults: (parts: IngredientBody[]) => void) {
      await perform(async () => {
        const { ingredients } = await send<{ ingredients: IngredientBody[] }>("/analyze", "POST", { deck_revision: revision, png });
        onResults(ingredients);
      }, "Reference analyzed.");
    },
    async queue(scope: Scope) {
      await perform(async () => setRun((await send<{ run: Run | null }>("/queue", "POST", {
        deck_revision: revision, scope,
      })).run), "Draft batch started.");
    },
    queueMissing(brief: string, sourcePrintings: RecipeSourcePrinting[], faces: {oracle: string; face: number}[], missingOnly: boolean) {
      return perform(async () => setRun((await send<{ run: Run | null }>("/queue", "POST", {
        deck_revision: revision, scope: "all", selected_recipe: brief, source_printings: sourcePrintings, faces,
        ...(missingOnly ? { missing_only: true } : {}),
      })).run), "Deck draft queue updated.");
    },
    async startDeckRun(scope: Scope, name: string, brief: string) {
      await perform(async () => {
        if (brief) setData(await send<LibraryState>("/assignment", "PUT", { deck_revision: revision, scope, name, brief }));
        setRun((await send<{ run: Run | null }>("/queue", "POST", { deck_revision: revision, scope })).run);
      }, "Draft batch started.");
    },
    async stop() {
      await perform(async () => setRun((await send<{ run: Run | null }>("/queue/stop", "POST", {
        deck_revision: revision,
      })).run), "The batch will pause after the current card.");
    },
  };
}

type Library = ReturnType<typeof useArtworkRecipeLibrary>;

export function ArtworkIngredientEditor({ saveIngredient, disabled, onApply }: {
  saveIngredient: SaveArtworkIngredient; disabled: boolean; onApply?: (ingredient: RecipeIngredient) => void;
}) {
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<ArtworkTemplateGroup>("medium");
  const [direction, setDirection] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const blocked = disabled || saving;

  async function submit() {
    setSaving(true);
    setError("");
    try {
      const created = await saveIngredient({ name: title.trim(), category, direction: direction.trim() });
      if (!created) {
        setError("Couldn’t save this ingredient. Your entry is still here.");
        return;
      }
      onApply?.({ ...created, id: "user-" + created.id });
      setTitle("");
      setDirection("");
    } finally {
      setSaving(false);
    }
  }

  return <details>
    <summary>{onApply ? "Add custom ingredient" : "Make an ingredient"}</summary>
    <div className="artwork-recipe-fields">
      <label>Ingredient name<input value={title} maxLength={80} disabled={blocked}
        onChange={event => setTitle(event.currentTarget.value)} /></label>
      <label>Category<select aria-label="Ingredient category" value={category} disabled={blocked}
        onChange={event => setCategory(event.currentTarget.value as ArtworkTemplateGroup)}>
        {artworkTemplateGroups.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
      </select></label>
    </div>
    <label>Visual instruction<textarea value={direction} rows={2} maxLength={300} disabled={blocked}
      onChange={event => setDirection(event.currentTarget.value)} placeholder="E.g. Add a fine silver grain to the illustration." /></label>
    <button type="button" className="secondary-button" disabled={blocked || !title.trim() || !direction.trim()}
      onClick={() => void submit()}>{onApply ? "Save and apply ingredient" : "Save ingredient"}</button>
    {error && <p role="alert">{error}</p>}
  </details>;
}

export function ArtworkRecipeShelf({ library, brief, onUse, onIngredient, readPng, referencePng, allowAnalysis, allowQueue,
  sample, counts, disabled }: {
  library: Library; brief: string; onUse: (recipe: ArtworkRecipe) => void;
  onIngredient: (ingredient: RecipeIngredient) => void; readPng: (file: File) => Promise<string>;
  referencePng: () => Promise<string>; allowAnalysis: boolean; allowQueue: boolean; sample?: string;
  counts: Partial<Record<Scope, number>>; disabled: boolean;
}) {
  const [name, setName] = useState("");
  const [scope, setScope] = useState<Scope>("all");
  const [file, setFile] = useState<File>();
  const [parts, setParts] = useState<IngredientBody[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [reading, setReading] = useState(false);
  const blocked = library.pending || disabled || reading;
  const group = library.data.assignments.find(item => item.scope === scope);
  const chosen = parts.filter(item => selected.includes(item.category));
  const total = counts[scope] ?? 0;

  async function analyze() {
    setError("");
    setReading(true);
    try {
      const png = file ? await readPng(file) : await referencePng();
      await library.analyze(png, (result) => {
        setParts(result);
        setSelected(result.map(row => row.category));
      });
    } catch (err) {
      setError(errorMessage(err, "Couldn’t read this reference image."));
    } finally { setReading(false); }
  }

  return <section className="artwork-recipe-shelf" aria-label="Reusable recipes">
    <div className="artwork-recipe-save">
      <label>Recipe name<input value={name} maxLength={80} placeholder="e.g. Fired porcelain" disabled={blocked}
        onChange={event => setName(event.currentTarget.value)} /></label>
      <button type="button" className="secondary-button" disabled={blocked || !name.trim() || !brief}
        onClick={() => void library.saveRecipe(name.trim(), brief)}>Save recipe</button>
      {library.data.recipes.length > 0 && <label>Saved recipes<select value="" disabled={blocked} onChange={event => {
        const recipe = library.data.recipes.find(item => item.id === event.currentTarget.value);
        if (recipe) { setName(recipe.name); onUse(readArtworkRecipe(recipe.brief)); }
      }}>
        <option value="">Choose a recipe</option>
        {library.data.recipes.map(row => <option value={row.id} key={row.id}>{row.name}</option>)}
      </select></label>}
    </div>
    <ArtworkIngredientEditor saveIngredient={library.saveIngredient} disabled={blocked} />
    {allowAnalysis && <details>
      <summary>Break down a reference image</summary>
      <label>Reference image<input type="file" accept="image/png,image/jpeg" disabled={blocked}
        onChange={event => setFile(event.currentTarget.files?.[0])} /></label>
      <div className="deck-artwork-actions">
        <button type="button" className="secondary-button" disabled={blocked} onClick={() => void analyze()}>
          {file ? "Analyze uploaded image" : "Analyze current source"}
        </button>
      </div>
      {parts.length > 0 && <div className="artwork-breakdown-pieces" aria-label="Reference ingredients">
        {parts.map((piece) => <label key={piece.category} className="deck-artwork-check">
          <input type="checkbox" disabled={blocked} checked={selected.includes(piece.category)} onChange={event =>
            setSelected(event.currentTarget.checked ? [...selected, piece.category] : selected.filter(id => id !== piece.category))} />
          <span><strong>{piece.name}</strong> <small>{piece.category}</small><span>{piece.direction}</span></span>
        </label>)}
        <div className="deck-artwork-actions">
          <button type="button" className="secondary-button" disabled={blocked || !chosen.length} onClick={() => {
            const ingredients = chosen.map(piece => ({ ...piece, id: "user-" + crypto.randomUUID().replaceAll("-", "") }));
            const choices = Object.fromEntries(ingredients.map(piece => [piece.category, piece.id]));
            onUse({ choices, ingredients, override: "" });
          }}>Use selected pieces as recipe</button>
          <button type="button" className="secondary-button" disabled={blocked || !chosen.length}
            onClick={() => void library.saveBreakdown(chosen)}>Save selected ingredients</button>
        </div>
      </div>}
    </details>}
    {library.data.ingredients.length > 0 && <details>
      <summary>Saved ingredients</summary>
      <div className="deck-artwork-actions">
        {library.data.ingredients.map(piece => <button type="button" className="secondary-button" key={piece.id} disabled={blocked}
          onClick={() => onIngredient({ ...piece, id: "user-" + piece.id })}>{piece.name}</button>)}
      </div>
    </details>}
    <details>
      <summary>Apply a recipe to the deck</summary>
      <label>Card group<select aria-label="Card group" value={scope} disabled={blocked}
        onChange={event => setScope(event.currentTarget.value as Scope)}>
        {Object.entries(scopes).map(([key,label]) => <option key={key} value={key}>{label} ({counts[key as Scope] ?? 0})</option>)}
      </select></label>
      {group && <p>Assigned recipe <strong>{group.name}</strong></p>}
      <div className="deck-artwork-actions">
        <button type="button" className="secondary-button" disabled={blocked || !brief || !total}
          onClick={() => void library.assign(scope, name.trim() || "Studio recipe", brief, sample)}>Assign current recipe</button>
        {group && <button type="button" className="secondary-button" disabled={blocked}
          onClick={() => onUse(readArtworkRecipe(group.brief))}>Load assigned recipe</button>}
        {group && allowQueue && <button type="button" disabled={blocked || !total || Boolean(library.run?.active)}
          onClick={() => void library.queue(scope)}>Generate drafts for {scopes[scope].toLowerCase()}</button>}
        {library.run?.active && <button type="button" className="secondary-button" disabled={blocked}
          onClick={() => void library.stop()}>Pause batch</button>}
      </div>
      {group && allowQueue && <small>New drafts are saved for review. Selected deck artwork changes when you approve and choose a draft.</small>}
      {library.run && <p role="status">{scopes[library.run.scope]} · {library.run.counts.ready ?? 0} ready
        · {(library.run.counts.waiting ?? 0) + (library.run.counts.working ?? 0)} remaining
        · {library.run.counts.failed ?? 0} failed</p>}
    </details>
    {(error || library.problem) && <p role="alert">{error || library.problem}</p>}
    {library.notice && <p role="status">{library.notice}</p>}
  </section>;
}

function groupContains(scope: Scope, card: ArtworkCard) {
  if (scope === "all") return true;
  return card.type_lines?.some(line => {
    const words = line.split("—")[0].toLowerCase().split(/\s+/);
    const token = words.includes("token") || card.boards?.includes("tokens");
    const creature = words.includes("creature");
    if (scope === "tokens") return token;
    if (scope === "lands") return words.includes("land");
    if (scope === "creatures") return creature && !token;
    if (scope === "spells") return words.includes("instant") || words.includes("sorcery");
    return !token && !creature && words.includes(scope === "artifacts" ? "artifact" : "enchantment");
  });
}

export function ArtworkDeckRun({ library, cards, draftIds, recipe, name, onDraft, onChooseTemplate, onReviewCards }: {
  onReviewCards: () => void;
  draftIds: ReadonlySet<string>;
  onChooseTemplate: () => void;
  library: Library; cards: ArtworkCard[]; recipe: string; name: string;
  onDraft: (oracle: string, face: number, candidate: string, copyNumber?: number) => void;
}) {
  const [scope, setScope] = useState<Scope>("all");
  const [useSaved, setUseSaved] = useState(false);
  const { run, pending } = library;
  const [reviewBatch, setReviewBatch] = useState(false);
  const [filter, setFilter] = useState<RunFace["state"] | "">("");
  const skipped = run?.counts.skipped ?? 0;
  const total = Object.values(run?.counts ?? {}).reduce((sum, count) => sum + count, 0) - skipped;
  const ready = run?.counts.ready ?? 0;
  const failed = run?.counts.failed ?? 0;
  const assignment = library.data.assignments.find(item => item.scope === scope);
  const busy = Boolean(pending || run?.active || run?.stopping);
  const brief = useSaved || !recipe ? "" : recipe;
  const title = brief ? name : assignment?.name;
  const example = title && findArtworkPreset(title);
  const thumbnail = example && artworkGalleryImage(example.id);
  const matches = cards.filter(card => groupContains(scope, card));
  return <section className="workbench-box studio-batch" aria-label="Deck-wide artwork run">
    {reviewBatch && <ArtworkBatchReview title="Generate group drafts?" scope={scopes[scope]}
      items={matches.map(card => card.name)} disabled={busy || !(brief || assignment)}
      detail={`${title} · Each eligible face may use a render. ${brief ? "This saves the template for this group." : "This uses the saved group template."} You'll review drafts before applying them.`}
      action="Generate group drafts" onCancel={() => setReviewBatch(false)} onConfirm={() => {
        setReviewBatch(false);
        setFilter("");
        void library.startDeckRun(scope, title || "Studio recipe", brief);
      }} />}
    <div className="studio-batch-setup">
    {thumbnail && <img className="studio-example" src={thumbnail} alt={title + " template example"} />}
    <div className="studio-batch-controls">
    <h3>Generate artwork for a group</h3>
    <p>Choose a card group, then review the scope before rendering.</p>
    <div className="workbench-toolbar">
      <strong>{title || "No template selected"}</strong>
      <button className="quiet-button" type="button" onClick={onChooseTemplate}>{title ? "Change template" : "Choose template"}</button>
    </div>
    <div className="workbench-toolbar">
      <label>Card group<select value={scope} disabled={busy} onChange={event => { setScope(event.currentTarget.value as Scope); setUseSaved(false); }}>
        {Object.entries(scopes).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
      </select></label>
      {recipe && assignment && <label><input type="checkbox" checked={useSaved} disabled={busy}
        onChange={event => setUseSaved(event.currentTarget.checked)} /> Use saved group recipe</label>}
      {run?.active
        ? <button type="button" className="secondary-button" disabled={pending} onClick={() => void library.stop()}>Stop after current card</button>
        : <button type="button" disabled={busy || !matches.length || !(brief || assignment)} onClick={() => setReviewBatch(true)}>
          {run?.stopping ? "Stopping…" : "Review group"}</button>}
    </div>

    </div>
    <div className="studio-batch-cards">
      <h3>{scopes[scope]} · {matches.length}</h3>
      <div>{matches.slice(0, 5).map(card => {
        const src = studioPrintingSource(card.name, card.oracle, 0, card.printing, "small");
        return src ? <img key={card.oracle} src={src} alt={card.name} title={card.name} /> : <small key={card.oracle}>{card.name}</small>;
      })}</div>
      {matches.length > 5 && <small>+ {matches.length - 5} more</small>}
    </div>
    </div>
    {library.problem && <p className="error-banner" role="alert">{library.problem}</p>}
    {run && <>
      {total > 0 && <label>{ready} of {total} ready{failed ? " · " + failed + " failed" : ""}<progress value={ready} max={total} /></label>}
      {skipped > 0 && <p role="status">{skipped} {skipped === 1 ? "face already uses" : "faces already use"} this recipe.</p>}
      {run.stopping && <p role="status">Finishing the current render. Remaining cards will stay queued.</p>}
      <button type="button" className="secondary-button" disabled={pending} onClick={onReviewCards}>
        Review ready drafts and missing cards
      </button>
      <div className="workbench-toolbar" role="group" aria-label="Filter batch by status">
        {([["", "All"], ["working", "Rendering"], ["waiting", "Queued"], ["ready", "Ready"], ["failed", "Failed"], ["skipped", "Skipped"]] as const)
          .map(([key, label]) => <button key={key} type="button" className="secondary-button" aria-pressed={filter === key}
            onClick={() => setFilter(key)}>{label} · {key ? run.counts[key] ?? 0 : total + skipped}</button>)}
      </div>
      {filter && !run.counts[filter] && <p role="status">No cards with this status.</p>}
      <ul className="workbench-render-list">
        {run.faces?.filter(row => !filter || row.state === filter).map(row => {
          const card = cards.find(item => item.oracle === row.oracle);
          return <li key={row.oracle + "/" + row.face + "/" + (row.copy_number ?? 0)}>
            <strong>{card?.faces[row.face] ?? "Card face"}{row.copy_number && " · Copy " + row.copy_number}</strong>
            <span>{row.state === "working"
              ? <ArtworkRenderTime key={run.id} name={card?.faces[row.face] ?? "Card face"} />
              : row.state === "ready" ? (row.candidate && draftIds.has(row.candidate) ? "Ready" : "No longer a draft")
              : row.state === "failed" ? "Needs attention" : row.state === "skipped" ? "Skipped" : "Waiting"}</span>
            {row.candidate && row.state === "ready" && draftIds.has(row.candidate) && <button type="button" className="quiet-button"
              onClick={() => onDraft(row.oracle, row.face, row.candidate!, row.copy_number)}>Review draft</button>}
          </li>;
        })}
      </ul>
    </>}
  </section>;
}
