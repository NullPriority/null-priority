import { ServiceNotices } from "./ServiceNotices";
import { useEffect, useRef, useState } from "react";
import { ArtworkTemplateRecipe } from "./ArtworkTemplateRecipe";
import { recipeFamilies } from "./artworkCuratedRecipes";
import { ArtworkTemplateGrid, ArtworkTemplateImage, ArtworkTemplateSearch, matchesTemplate, type TemplateCollection } from "./ArtworkTemplateGallery";
import { templateImage, useArtworkGalleryCatalog } from "./artworkGalleryManagement";
import "./artwork-public-gallery.css";
import nullMark from "../../docs/design/tabletop-ui-v2/null-mark.svg";
import { tableRendererMode } from "./tabletop/tabletopRoute";

const meridian = tableRendererMode(import.meta.env.VITE_TABLETOP_ENABLED, import.meta.env.VITE_TABLETOP_DUAL_RENDERER) !== "classic";

export default function ArtworkPublicGallery() {
  const [query, setQuery] = useState("");
  const [family, setFamily] = useState<TemplateCollection>(() => {
    const requested = new URLSearchParams(window.location.search).get("collection");
    return recipeFamilies.find(collection => collection === requested) ?? "";
  });
  const [activeId, setActiveId] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const { presets, rows } = useArtworkGalleryCatalog();
  const matches = presets.filter(preset => (!family || preset.family === family) && matchesTemplate(preset.searchText, query));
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

  return <main className="public-artwork-gallery" data-meridian-lobby={meridian || undefined}>
    <header>
      <a className={meridian ? "lobby-brand" : undefined} href="/">
        {meridian && <img className="meridian-lobby-mark" src={nullMark} alt="" />}Null Priority
      </a>
      <h1>Artwork template gallery</h1>
      <p>Browse {presets.length} card treatments. Open a card to see the artwork and its recipe.</p>
      <div className="public-artwork-filters">
        <ArtworkTemplateSearch query={query} collection={family} onQueryChange={setQuery} onCollectionChange={setFamily}>
          <span role="status">{matches.length} of {presets.length} templates</span>
        </ArtworkTemplateSearch>
      </div>
    </header>
    {matches.length === 0 && <p>No templates match this search.</p>}
    {recipeFamilies.map(collection => {
      const group = matches.filter(preset => preset.family === collection);
      return group.length > 0 && <section key={collection} aria-label={collection}>
        <h2>{collection}</h2>
        <ArtworkTemplateGrid onOpen={setActiveId} tiles={group.map(preset => {
          const row = rows.get(preset.id);
          const example = row?.published_card ?? preset.card;
          return {
            id: preset.id, name: preset.name, example,
            image: <ArtworkTemplateImage src={templateImage(preset.id, row?.published)}
              alt={example + " rendered as " + preset.name} />,
          };
        })} />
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
          <ArtworkTemplateImage src={templateImage(active.id, rows.get(active.id)?.published)}
            alt={activeExample + " rendered as " + active.name} />
          <div>
            <h2 id="public-artwork-active">{active.name}</h2>
            <p>Card example · {activeExample}</p>
            <ArtworkTemplateRecipe template={active} />
          </div>
        </div>
      </>}
    </dialog>
    <ServiceNotices />
  </main>;
}
