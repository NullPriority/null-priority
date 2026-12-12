import type { JsonValue, LegalAction } from "../../generated/protocol";
import type { TableObjectSelection } from "../../PublicActionDraft";
import type { OpenTableZone } from "../../TableZones";
import type { CardPlacement, SceneCard } from "./boardLayout";

export function boardActivation({ current, disabled, selection, cards, openZone, actionsForCard, choose }: {
  current: () => boolean;
  disabled: boolean;
  selection: TableObjectSelection | null;
  cards: ReadonlyMap<string, JsonValue>;
  openZone: (zone: OpenTableZone) => void;
  actionsForCard: (ref: string) => LegalAction[];
  choose: (actions: LegalAction[], card: JsonValue) => void;
}) {
  return (placement: CardPlacement, picked?: SceneCard) => {
    if (!current()) return;
    if (placement.zone && !picked) {
      if (placement.zone !== "cmd") openZone({
        seat: placement.seat,
        zone: placement.zone === "lib" ? "known_top" : placement.zone,
      });
      return;
    }
    const ref = (picked ?? placement.card)?.id;
    if (!ref || disabled) return;
    if (selection) {
      if (selection.refs.includes(ref)) selection.select(ref);
      return;
    }
    const card = cards.get(ref);
    if (card) choose(actionsForCard(ref), card);
  };
}
