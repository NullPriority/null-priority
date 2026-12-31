import { artworkPath, savedDeckPath, shareDeckPath } from "./lobbyRoutes";
import "./deck-studio.css";
import { usePersonalModel } from "./PersonalModels";

export function DeckTabs({ id, name, artwork = false, sharing = false, archived = false }: {
  id: string; name: string; artwork?: boolean; sharing?: boolean; archived?: boolean;
}) {
  const access = usePersonalModel();
  return <nav className="deck-tabs" aria-label="Deck views">
    <a href={savedDeckPath(id)} aria-current={!artwork && !sharing ? "page" : undefined}>{name}</a>
    {!archived && access.artwork && <a href={artworkPath(id)} aria-current={artwork ? "page" : undefined}>Artwork</a>}
    <a href={shareDeckPath(id)} aria-current={sharing ? "page" : undefined}>Share &amp; export</a>
  </nav>;
}
