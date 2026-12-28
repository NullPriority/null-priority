import { CreatorGallery, type CreatorRecipe } from "./CreatorTemplates";
import { usePersonalModel } from "./PersonalModels";
import { ServiceNotices } from "./ServiceNotices";
import { useEffect, useRef, useState } from "react";
import { ArtworkTemplateRecipe } from "./ArtworkTemplateRecipe";
import { recipeFamilies } from "./artworkCuratedRecipes";
import { ArtworkTemplateGrid, ArtworkTemplateImage, ArtworkTemplateSearch, matchesTemplate, type TemplateCollection } from "./ArtworkTemplateGallery";
import { useArtworkGalleryCatalog } from "./artworkGalleryManagement";
import "./artwork-public-gallery.css";
import nullMark from "../../docs/design/tabletop-ui-v2/null-mark.svg";
import { tableRendererMode } from "./tabletop/tabletopRoute";

const meridian = tableRendererMode(import.meta.env.VITE_TABLETOP_ENABLED, import.meta.env.VITE_TABLETOP_DUAL_RENDERER) !== "classic";

export default function ArtworkPublicGallery({ onChoose, onCreator, onClose, embedded }: { onCreator?: (template: CreatorRecipe) => void; embedded?: boolean; onChoose?: (id: string) => void; onClose?: () => void }) {
  const [query, setQuery] = useState(() => onChoose ? "" : new URLSearchParams(window.location.search).get("q") ?? "");
  const filters = useRef<HTMLDivElement>(null);
  const [family, setFamily] = useState<TemplateCollection>(() => {
    const requested = onChoose ? "" : new URLSearchParams(window.location.search).get("collection");
    return recipeFamilies.find(collection => collection === requested) ?? "";
  });
  const { artwork } = usePersonalModel();
  const [selected, setSection] = useState<"curated" | "community" | "mine">("curated");
  const section = selected === "mine" && !artwork ? "curated" : selected;
  const [activeId, setActiveId] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const { presets, rows } = useArtworkGalleryCatalog();
  const matches = presets.filter(preset => (!family || preset.family === family) && matchesTemplate(preset.searchText, query));
  const position = matches.findIndex(preset => preset.id === activeId);
  const active = matches[position];
  const activeExample = active && (rows.get(active.id)?.published_card ?? active.card);

  useEffect(() => {
    if (onChoose) return;
    const original = document.title;
    document.title = "Artwork template gallery · Null Priority";
    return () => { document.title = original; };
  }, [onChoose]);
  useEffect(() => {
    if (onChoose) return;
    const url = new URL(window.location.href);
    if (query) url.searchParams.set("q", query);
    else url.searchParams.delete("q");
    if (family) url.searchParams.set("collection", family);
    else url.searchParams.delete("collection");
    if (url.href !== window.location.href) window.history.replaceState(window.history.state, "", url);
  }, [family, query, onChoose]);
  function revealResults() {
    if ((filters.current?.getBoundingClientRect().top ?? 1) <= 1) {
      filters.current?.scrollIntoView({ block: "start" });
    }
  }
  useEffect(() => {
    const preview = dialog.current;
    if (activeId && preview && !preview.open) preview.showModal();
  }, [activeId]);

  function navigate(offset: number) {
    const next = matches[position + offset];
    if (next) setActiveId(next.id);
  }

  const Container = embedded || onChoose ? "div" : "main";
  return <Container className="public-artwork-gallery" data-meridian-lobby={meridian || undefined}>
    <header>
      {!embedded && !onChoose && <a className={meridian ? "lobby-brand" : undefined} href={meridian ? "/tabletop" : "/"}>
        {meridian && <img className="meridian-lobby-mark" src={nullMark} alt="" />}Null Priority
      </a>}
      {!embedded && <h1>{onChoose ? "Choose a template" : "Artwork template gallery"}</h1>}
      <p>Browse {presets.length} curated treatments or discover recipes from other creators in Community.</p>
    </header>
    <nav className="creator-tabs" aria-label="Template collections">
      {(["curated", "community", "mine"] as const).map(value => (value !== "mine" || artwork) &&
        <button key={value} type="button" aria-pressed={section === value} className={section === value ? "" : "secondary-button"}
          onClick={() => setSection(value)}>{value === "curated" ? "Curated" : value === "community" ? "Community" : "My templates"}</button>)}
    </nav>
    {section !== "curated" ? <CreatorGallery key={section} mine={section === "mine"} onUse={onCreator} onClose={onClose} /> : <>
    <div className="public-artwork-filters" ref={filters}>
      <ArtworkTemplateSearch query={query} collection={family} onQueryChange={value => { revealResults(); setQuery(value); }}
        onCollectionChange={value => { revealResults(); setFamily(value); }}>
        <span role="status">{matches.length} of {presets.length}</span>
        {(query || family) && <button type="button" className="secondary-button"
          onClick={() => { revealResults(); setFamily(""); setQuery(""); }}>Clear</button>}
        {onClose && <button type="button" onClick={onClose}>Back to card</button>}
      </ArtworkTemplateSearch>
    </div>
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
            image: <ArtworkTemplateImage id={preset.id} published={row?.published}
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
          {onChoose && <button type="button" onClick={() => { dialog.current?.close(); onChoose(active.id); }}>Use this template</button>}
          <button type="button" onClick={() => dialog.current?.close()} autoFocus>Close</button>
        </div>
        <div className="public-artwork-detail">
          <ArtworkTemplateImage full id={active.id} published={rows.get(active.id)?.published}
            alt={activeExample + " rendered as " + active.name} />
          <div>
            <h2 id="public-artwork-active">{active.name}</h2>
            <p>Card example · {activeExample}</p>
            <ArtworkTemplateRecipe template={active} />
          </div>
        </div>
      </>}
    </dialog>
    </>}
    {!embedded && !onChoose && <ServiceNotices />}
  </Container>;
}
