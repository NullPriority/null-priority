import { artworkPath, savedDeckPath } from "./lobbyRoutes";
import "./deck-studio.css";

export function DeckTabs({ id, name, artwork = false }: { id: string; name: string; artwork?: boolean }) {
  return <nav className="deck-tabs" aria-label="Deck views">
    <a href={savedDeckPath(id)} aria-current={!artwork ? "page" : undefined}>{name}</a>
    <a href={artworkPath(id)} aria-current={artwork ? "page" : undefined}>Artwork</a>
  </nav>;
}
