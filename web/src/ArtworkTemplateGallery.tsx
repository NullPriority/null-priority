import type { ReactNode } from "react";
import { useTemplatePreviews } from "./artworkGalleryManagement";
import { useArtworkHover } from "./ArtworkHover";
import { CardSearchField, CardSearchFields } from "./CardSearchFields";
import { normalizeRecipeSearch, recipeFamilies, type RecipeFamily } from "./artworkCuratedRecipes";
import "./artwork-template-gallery.css";

export type TemplateCollection = RecipeFamily | "";

export function matchesTemplate(searchText: string, query: string) {
  return normalizeRecipeSearch(query.trim()).split(/\s+/).every(term => searchText.includes(term));
}

export function ArtworkTemplateSearch({ query, collection, onQueryChange, onCollectionChange, children }: {
  query: string;
  collection: TemplateCollection;
  onQueryChange: (value: string) => void;
  onCollectionChange: (value: TemplateCollection) => void;
  children?: ReactNode;
}) {
  return <CardSearchFields className="artwork-template-search">
    <CardSearchField label="Search templates" placeholder="Name, card, or ingredient"
      value={query} onQueryChange={onQueryChange} />
    <label>Collection<select value={collection}
      onChange={event => onCollectionChange(event.currentTarget.value as TemplateCollection)}>
      <option value="">All collections</option>
      {recipeFamilies.map(family => <option key={family}>{family}</option>)}
    </select></label>
    {children}
  </CardSearchFields>;
}

export type ArtworkTemplateTile = {
  id: string;
  name: string;
  example: string;
  image: ReactNode;
  status?: ReactNode;
};

export function ArtworkTemplateImage({ id, published, alt, full }: { id: string; published?: string | null; alt: string; full?: boolean }) {
  const previewFor = useTemplatePreviews();
  const { url: src, onError } = previewFor(id, published, !full);
  const hover = useArtworkHover(src);
  return src ? <><img src={src} onError={onError} alt={alt} loading="lazy" decoding="async" width={441} height={616} {...hover.pointerHandlers} />
    {hover.preview}</>
    : <span className="artwork-template-image-pending">Preview pending</span>;
}

export function ArtworkTemplateGrid({ tiles, onOpen }: {
  tiles: ArtworkTemplateTile[];
  onOpen: (id: string) => void;
}) {
  return <div className="artwork-template-grid">
    {tiles.map(tile => <figure key={tile.id}>
      <button type="button" className="artwork-template-tile" aria-label={"View " + tile.name}
        onClick={() => onOpen(tile.id)}>{tile.image}</button>
      <figcaption>
        {tile.status}
        <strong>{tile.name}</strong>
        <small>{tile.example}</small>
      </figcaption>
    </figure>)}
  </div>;
}
