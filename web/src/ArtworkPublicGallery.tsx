import { useEffect, useRef, useState } from "react";
import { artworkEffects, artworkTemplateGroups, artworkTemplates } from "./artworkTemplates";
import { normalizeRecipeSearch, recipeFamilies, type RecipeFamily } from "./artworkCuratedRecipes";
import { templateImage, useArtworkGalleryCatalog } from "./artworkGalleryManagement";
import "./artwork-public-gallery.css";

const ingredientTitles = new Map(artworkTemplates.map(ingredient => [ingredient.id, ingredient.title]));

export default function ArtworkPublicGallery() {
  const [query, setQuery] = useState("");
  const [family, setFamily] = useState<RecipeFamily | "">(() => {
    const requested = new URLSearchParams(window.location.search).get("collection");
    return recipeFamilies.find(collection => collection === requested) ?? "";
  });
  const [activeId, setActiveId] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const { presets, rows } = useArtworkGalleryCatalog();
  const terms = normalizeRecipeSearch(query.trim()).split(/\s+/);
  const matches = presets.filter(preset => (!family || preset.family === family)
    && terms.every(term => preset.searchText.includes(term)));
  const position = matches.findIndex(preset => preset.id === activeId);
  const active = matches[position];
  const activeExample = active && (rows.get(active.id)?.published_card ?? active.card);

  useEffect(() => {
    document.title = "Artwork template gallery · Null Priority";
  }, []);
  useEffect(() => {
    const preview = dialog.current;
    if (activeId && preview && !preview.open) preview.showModal();
  }, [activeId]);

  function navigate(offset: number) {
    const next = matches[position + offset];
    if (next) setActiveId(next.id);
  }

  return <main className="public-artwork-gallery">
    <header>
      <a href="/">Null Priority</a>
      <h1>Artwork template gallery</h1>
      <p>Browse {presets.length} card treatments. Open a card to see the artwork and its recipe.</p>
      <div className="public-artwork-filters">
        <label>Search templates<input type="search" value={query} placeholder="Name, card, or ingredient"
          onChange={event => setQuery(event.currentTarget.value)} /></label>
        <label>Collection<select aria-label="Collection" value={family} onChange={event => setFamily(event.currentTarget.value as RecipeFamily | "")}>
          <option value="">All collections</option>
          {recipeFamilies.map(collection => <option key={collection}>{collection}</option>)}
        </select></label>
        <span role="status">{matches.length} of {presets.length} templates</span>
      </div>
    </header>
    {matches.length === 0 && <p>No templates match this search.</p>}
    {recipeFamilies.map(collection => {
      const group = matches.filter(preset => preset.family === collection);
      return group.length > 0 && <section key={collection} aria-label={collection}>
        <h2>{collection}</h2>
        <div className="public-artwork-grid">
          {group.map(preset => {
            const row = rows.get(preset.id);
            const example = row?.published_card ?? preset.card;
            return <figure key={preset.id}>
              <button type="button" aria-label={"View " + preset.name} onClick={() => setActiveId(preset.id)}>
                <img src={templateImage(preset.id, row?.published)} loading="lazy" width={441} height={616}
                  alt={example + " rendered as " + preset.name} />
              </button>
              <figcaption><strong>{preset.name}</strong><small>{example}</small></figcaption>
            </figure>;
          })}
        </div>
      </section>;
    })}
    <dialog ref={dialog} aria-labelledby="public-artwork-active" onClose={() => setActiveId("")} onKeyDown={event => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      navigate(event.key === "ArrowLeft" ? -1 : 1);
    }}>
      {active && <>
        <div className="public-artwork-dialog-actions">
          <button type="button" disabled={position <= 0} onClick={() => navigate(-1)}>Previous</button>
          <button type="button" disabled={position >= matches.length - 1} onClick={() => navigate(1)}>Next</button>
          <button type="button" onClick={() => dialog.current?.close()} autoFocus>Close</button>
        </div>
        <div className="public-artwork-detail">
          <img src={templateImage(active.id, rows.get(active.id)?.published)} alt={activeExample + " rendered as " + active.name} />
          <div>
            <h2 id="public-artwork-active">{active.name}</h2>
            <p>Card example · {activeExample}</p>
            <dl className="artwork-gallery-style-summary">
              <div><dt>Art and palette</dt><dd>{active.art}</dd></div>
              <div><dt>Frame and text</dt><dd>{active.layout}</dd></div>
            </dl>
            {active.recipe.deckStyle && <p>{active.recipe.deckStyle}</p>}
            {active.caption && <p>{active.caption}</p>}
            <dl>
              {artworkTemplateGroups.map(([group, label]) => {
                const id = active.recipe.choices[group];
                return group !== "overlap" && id && <div key={group}><dt>{label}</dt><dd>{ingredientTitles.get(id)}</dd></div>;
              })}
              {artworkEffects(active.recipe).map(effect => <div key={effect.id}><dt>Overart</dt>
                <dd>{ingredientTitles.get(effect.id)} · {effect.depth} · {effect.strength} · {effect.edge}</dd></div>)}
            </dl>
          </div>
        </div>
      </>}
    </dialog>
  </main>;
}
