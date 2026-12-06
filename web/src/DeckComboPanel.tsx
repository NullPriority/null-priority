import { useMemo } from "react";
import type { EditableDeckEntry } from "./api";

type KnownCombo = {
  id: string;
  cards: string[];
  setup: string;
  result: string;
  followThrough: string;
};
const reference: KnownCombo[] = [
  { id: "147-1235", cards: ["Dualcaster Mage", "Twinflame"],
    setup: "Have a creature to target and 2RRR. Flash in Dualcaster with Twinflame on the stack.",
    result: "Each copied Twinflame creates a hasty Dualcaster and another copy trigger.",
    followThrough: "Choose a finite number of tokens. Attack before the delayed exile or use a sacrifice or damage payoff." },
  { id: "1368-1414-4856", cards: ["Underworld Breach", "Lotus Petal", "Brain Freeze"],
    setup: "Resolve Breach. Seed your graveyard and use repeated Petal casts to pay for Brain Freeze.",
    result: "Self-mill supplies more escape cards. Additional copies can mill opponents or support cast triggers.",
    followThrough: "The loop depends on graveyard resources and remaining cards. Empty libraries only lose on a draw unless another effect wins." },
  { id: "1368-3518-4856", cards: ["Underworld Breach", "Lion's Eye Diamond", "Brain Freeze"],
    setup: "Resolve Breach with Brain Freeze available in the graveyard and enough material to pay both escape costs.",
    result: "Diamond makes blue mana. Brain Freeze replenishes escape material and increases storm output.",
    followThrough: "Plan how to win from the storm count, milling, or a separate payoff. Graveyard exile can end the line." },
  { id: "4821-5261", cards: ["Isochron Scepter", "Dramatic Reversal"],
    setup: "Imprint Reversal. Have untapped nonland permanents that generate at least three mana per cycle.",
    result: "Spend two mana on each Scepter activation, then untap Scepter and the other nonland permanents.",
    followThrough: "Convert repeated casts, untaps, or mana into a win with an available outlet." },
  { id: "1089-2353", cards: ["Niv-Mizzet, Parun", "Curiosity"],
    setup: "Enchant Niv-Mizzet and cause a draw or have Niv-Mizzet damage an opponent.",
    result: "The damage and optional card draw can repeat while there are cards in your library.",
    followThrough: "Count the opponents' life totals and your library. Stop the optional draws before they become lethal to you." },
  { id: "742-1295", cards: ["Demonic Consultation", "Thassa's Oracle"],
    setup: "Resolve Oracle and hold its trigger on the stack. Cast Consultation naming a card absent from the deck.",
    result: "An empty library satisfies the trigger's win condition.",
    followThrough: "Countering the trigger or Consultation stops the line. Exiling the library puts you at risk from forced draws." },
  { id: "4131-4235", cards: ["Basalt Monolith", "Rings of Brighthearth"],
    setup: "Control both artifacts. Have two additional mana after tapping Monolith for the first time.",
    result: "Copy the untap activation and tap between resolutions for a net colorless mana each cycle.",
    followThrough: "Have a colorless mana outlet. Arbitrarily large colorless mana has no winning effect on its own." },
  { id: "3519-3705", cards: ["Food Chain", "Squee, the Immortal"],
    setup: "Control Food Chain and Squee, then alternate exiling Squee and casting it from exile.",
    result: "Each cycle adds creature-spell mana and another creature cast.",
    followThrough: "Use a creature payoff. The First Sliver can spend the mana for repeated commander casts and cascade." },
];

function normalize(name: string) {
  return name.normalize("NFKC").toLowerCase().replaceAll("’", "'").trim();
}

export function DeckComboPanel({ entries }: { entries: EditableDeckEntry[] }) {
  const matches = useMemo(() => {
    const names = new Set(entries.filter(({ board, quantity }) =>
      (board === "commander" || board === "mainboard") && quantity > 0).map(({ name }) => normalize(name)));
    return reference.filter(({ cards }) => cards.every((name) => names.has(normalize(name))));
  }, [entries]);
  return <section className="deck-primer-panel deck-combo-panel" aria-label="Known combo matches">
    <h3>Known combo matches</h3>
    {matches.length ? <div className="deck-combo-matches">
      {matches.map(({ id, cards, setup, result, followThrough }) => <details key={id}>
        <summary>{cards.join(" + ")}</summary>
        <dl><div><dt>Setup</dt><dd>{setup}</dd></div><div><dt>Result</dt><dd>{result}</dd></div>
          <div><dt>How to finish</dt><dd>{followThrough}</dd></div></dl>
        <a href={"https://commanderspellbook.com/combo/" + id + "/"} target="_blank" rel="noreferrer">Commander Spellbook line</a>
      </details>)}
    </div> : <p>No match in the built-in reference set.</p>}
    <small>Matches check the commander and mainboard against a curated reference set. Use the setup requirements to test a match for your list.</small>
  </section>;
}
