import { asList, asRecord, CardArtworkThumbnail } from "../CardSurface";
import type { LegalAction, JsonValue } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import { ManaText } from "../ManaText";
import { cardActionCost } from "../tablePresentation";
import "./castFaceChoice.css";

type FaceChoice = {
  action: LegalAction;
  name: string;
  price: string;
  face: Record<string, JsonValue>;
  index: number;
  card: Record<string, JsonValue>;
  note: string;
};

export function castFaceChoices(
  offers: LegalAction[],
  cardValue: JsonValue | undefined,
  view: ProjectedView,
): FaceChoice[] | undefined {
  if (offers.length !== 2) return;
  const card = asRecord(cardValue);
  if (!card.id || card.fd || !card.n || card.n === "?" || typeof card.cid !== "string") return;
  const faces = asList(view.definitions[card.cid]?.faces).map(asRecord);
  const options: FaceChoice[] = [];
  for (const action of offers) {
    if (
      action.action !== "cast" ||
      action.card !== card.id ||
      typeof action.face !== "string" ||
      !action.face.trim() ||
      !Array.isArray(action.cost_options) ||
      action.cost_options.length !== 1
    )
      return;
    const price = cardActionCost([action]);
    if (!price || !price.startsWith("{")) return;
    const index = faces.findIndex((f) => f.n === action.face);
    const face = index >= 0 ? faces[index] : action.face === card.n ? card : {};
    const cost = asRecord(action.cost_options[0]);
    const alternate = cost.kind === "alternate" && typeof cost.label === "string" ? cost.label : "";
    const text = [face.o_full, face.o].find((s): s is string => typeof s === "string") ?? "";
    // Derive a short printed line from the matching face. The combined
    // card keyword list can include abilities that belong to the other side.
    const note =
      text
        .split(/\n| \/ /)
        .map((s) => s.trim())
        .find((line) => line.length > 1 && line.length <= 48 && !line.includes("(")) || alternate;
    options.push({ action, price, name: action.face, face, card, index, note });
  }
  if (options[0].name === options[1].name) return;
  return options;
}

export function CastFaceChoice({
  offers,
  view,
  manual,
  choose,
  cancel,
}: {
  offers: FaceChoice[];
  view: ProjectedView;
  manual: boolean;
  choose: (action: LegalAction, button: HTMLButtonElement) => void;
  cancel: () => void;
}) {
  return (
    <div role="group" aria-label="Choose a face to cast" data-face-casts="">
      <div className="face-cast-heading">
        <strong>Cast a face</strong>
        <small>{manual ? "Manual mana" : "Auto-mana"}</small>
      </div>
      {offers.map(({ action, name, face, price, index, card, note }) => {
        const printed = typeof face.t === "string" ? face.t : "";
        const stats = face.p != null && face.q != null ? " " + face.p + "/" + face.q : "";
        return (
          <button
            type="button"
            key={action.id}
            className="face-cast-choice"
            aria-label={["Cast " + name, price, printed + stats, note].filter(Boolean).join(", ")}
            onClick={(e) => choose(action, e.currentTarget)}
          >
            {index >= 0 && (
              <span aria-hidden="true" className="face-cast-image">
                <CardArtworkThumbnail value={{ ...card, n: name, face: index }} view={view} size="small" />
              </span>
            )}
            <span className="face-cast-caption">
              <span className="face-cast-price">
                <ManaText text={price} />
              </span>
              <b>{name}</b>
              {printed && (
                <span>
                  {printed}
                  {stats}
                </span>
              )}
              {note && (
                <span className="face-cast-note">
                  <ManaText text={note} />
                </span>
              )}
            </span>
          </button>
        );
      })}
      <button type="button" className="secondary-button" onClick={cancel}>
        Cancel
      </button>
    </div>
  );
}
