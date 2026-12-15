import { useEffect, useState } from "react";
import type { DeckCardSummary, EditableDeckEntry } from "./api";
import { printingLabel } from "./CardSurface";

const handSize = 7;
const outputColors = new Set(["W", "U", "B", "R", "G", "C"]);
const formatChance = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });

function combinations(total: number, selected: number) {
  if (selected > total) return 0;
  let result = 1;
  for (let index = 1; index <= selected; index++) {
    result *= (total - index + 1) / index;
  }
  return result;
}

function HandDistribution({ label, unit, quantity, total }: {
  label: string;
  unit: "land" | "early source";
  quantity: number | undefined;
  total: number;
}) {
  const possibleHands = combinations(total, handSize);
  const outcomes = quantity === undefined ? [] : Array.from({ length: handSize + 1 }, (_, count) => ({
    count,
    chance: combinations(quantity, count) * combinations(total - quantity, handSize - count) / possibleHands,
  })).filter(({ chance }) => chance > 0);
  return <section aria-label={label}>
    <h4>{label}</h4>
    {quantity === undefined ? <p>Catalog details are incomplete.</p>
      : <ul className="deck-opening-odds" aria-label={label}>
        {outcomes.map(({ count, chance }) => {
          const label = `${count} ${unit}${count === 1 ? "" : "s"}`;
          const percent = chance < .001 ? "<0.1%" : formatChance.format(chance);
          return <li key={count} aria-label={`${label}, ${percent}`}><span>{label}</span> <strong>{percent}</strong></li>;
        })}
      </ul>}
  </section>;
}

function drawMainboardHand(entries: EditableDeckEntry[], total: number) {
  const counts = entries.map(({ quantity }) => quantity);
  const indices: number[] = [];
  for (let drawn = 0; drawn < handSize; drawn++) {
    let position = Math.min(total - 1, Math.floor(Math.random() * total));
    for (let index = 0; index < counts.length; index++) {
      if (position < counts[index]) {
        counts[index]--;
        indices.push(index);
        break;
      }
      position -= counts[index];
    }
    total--;
  }
  return indices;
}

export function DeckOpeningHand({ entries, details, onSample }: {
  entries: EditableDeckEntry[];
  details: Record<string, DeckCardSummary>;
  onSample?: (hand: EditableDeckEntry[]) => void;
}) {
  const mainboard = entries.filter(({ board }) => board === "mainboard");
  const total = mainboard.reduce((sum, { quantity }) => sum + quantity, 0);
  const valid = Number.isSafeInteger(total) && mainboard.every(({ name, quantity }) =>
    Boolean(name.trim()) && Number.isSafeInteger(quantity) && quantity > 0);
  const canSample = valid && total >= handSize;
  const signature = JSON.stringify(mainboard);
  const [sample, setSample] = useState<{ signature: string; indices: number[] }>();
  const rows = mainboard.map((entry) => {
    const card = details[entry.name];
    if (!card) return { entry, land: undefined, early: undefined };
    const land = card.type_line.split(" // ")[0].split(" — ")[0].split(" ").includes("Land");
    const early = land || card.mana_value <= 2
      ? card.produced_mana?.some((color) => outputColors.has(color)) : false;
    return { entry, land, early };
  });
  const lands = rows.some(({ land }) => land === undefined) ? undefined
    : rows.reduce((sum, { entry, land }) => sum + (land ? entry.quantity : 0), 0);
  const earlySources = rows.some(({ early }) => early === undefined) ? undefined
    : rows.reduce((sum, { entry, early }) => sum + (early ? entry.quantity : 0), 0);
  const hand = sample?.signature === signature && canSample ? sample.indices.map((index) => rows[index]) : null;
  const handLands = hand?.some(({ land }) => land === undefined) ? undefined : hand?.filter(({ land }) => land).length;
  const handSources = hand?.some(({ early }) => early === undefined) ? undefined : hand?.filter(({ early }) => early).length;

  useEffect(() => {
    if (sample && sample.signature !== signature) setSample(undefined);
  }, [sample, signature]);

  return <details className="deck-opening-hand">
    <summary>Opening hand</summary>
    <section aria-label="Opening hand sampler">
      <p>Draw seven mainboard copies before mulligans. Land counts use the front type line.
        Early sources use listed mana outputs from lands and other cards with mana value 0–2.
        Their abilities may have conditions.</p>
      <button type="button" className="secondary-button" disabled={!canSample}
        onClick={() => {
          const indices = drawMainboardHand(mainboard, total);
          setSample({ signature, indices });
          onSample?.(indices.map((index) => mainboard[index]));
        }}>Sample seven cards</button>
      {!valid ? <p>Enter a card name and positive quantity for every mainboard entry.</p>
        : total < handSize && <p>Add at least seven mainboard copies to sample.</p>}
      {hand && <>
        <p role="status">
          {handLands === undefined ? "Land count unavailable" : `${handLands} ${handLands === 1 ? "land" : "lands"}`}
          {" · "}
          {handSources === undefined ? "Early-source count unavailable"
            : `${handSources} possible early ${handSources === 1 ? "source" : "sources"}`}
        </p>
        <ol className="deck-opening-sample" aria-label="Sample hand">
          {hand.map(({ entry }, index) => <li key={index}>
            {entry.name}
            {entry.printing && <small>{printingLabel({ printing: entry.printing })}</small>}
          </li>)}
        </ol>
      </>}
      {canSample && <div className="deck-opening-distributions">
        <HandDistribution label="Land odds" unit="land" quantity={lands} total={total} />
        <HandDistribution label="Early-source odds" unit="early source" quantity={earlySources} total={total} />
      </div>}
    </section>
  </details>;
}
