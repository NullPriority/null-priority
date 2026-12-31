import type { DeckTileData } from "../api";
import { cardImageUrl } from "../cardSurface/cardSurfaceArtwork";
import "./deckChoice.css";

type CommanderArt = NonNullable<DeckTileData["commander_art"]>[number];

// Some catalog defaults are showcase frames with foil numbers, dates or
// a printed title inside art_crop. Use a clean composition on the picker only.
// The image route verifies the Oracle identity and falls back to the catalog.
const coverPrints: Record<string, [string, string]> = {
  "7e00b0cd": ["aer", "23"],  // Sram
  "befb211f": ["m19", "186"], // Goreclaw
  "388168b3": ["eld", "75"],  // Ayara
  "8c3495bf": ["eld", "147"], // Torbran
  "761021ce": ["aer", "122"], // Rishkar
};

export function artCrop({ name, cid }: CommanderArt) {
  const cover = coverPrints[cid.slice(0, 8)];
  const card = { n: name, cid };
  if (!cover) return cardImageUrl(card, "art_crop", 0, { preview: true });
  const printing = { set_code: cover[0], collector_number: cover[1] };
  return cardImageUrl({ ...card, printing }, "art_crop", 0, { preview: true });
}

/** The crop belongs to the requested printing. Partners split the pane and
 * a failed portrait releases its space to the remaining artwork. */
export function DeckArt({ faces, className = "", eager = false }: {
  faces?: CommanderArt[]; className?: string; eager?: boolean;
}) {
  return <span className={"deck-art " + className} aria-hidden="true">
    {faces?.map((face, i) => <img key={face.cid + i} alt="" decoding="async" loading={eager ? "eager" : "lazy"}
      src={artCrop(face)} onError={e => { e.currentTarget.hidden = true; }} />)}
  </span>;
}
