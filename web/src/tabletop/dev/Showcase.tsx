import { useCallback, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import mark from "../../../../docs/design/tabletop-ui-v2/null-mark.svg";
import { SeatFigure } from "./SeatFigure";
import { PreviewActivity, PreviewMatchControls, PreviewPhases, PreviewPriority, PreviewPriorityStops, usePreviewTable } from "./PreviewChrome";
import { Fan } from "../Fan";
import { CommanderDamage } from "../../TableStatus";
import { BattlefieldLanes } from "../BattlefieldLanes";
import type { BattlefieldLaneKind } from "../battlefieldLayout";
import { activity, faces, sampleFan, seats, type Face, type SampleEntry, type Seat, type Tile } from "./fixtures";
import illustrations from "./illustrations.webp";
import styles from "./showcase.module.css";

function Illustration({ index }: { index: number }) {
  const style = {
    backgroundImage: `url(${illustrations})`,
    backgroundPosition: `${(index % 6) * 20}% ${Math.floor(index / 6) * 100 / 3}%`,
  };
  return <span aria-hidden="true" className={styles.illustration} style={style}/>;
}

function CardFace({ face }: { face: Face }) {
  return <span className={styles.cardFace}>
    <strong>{face.name}<img src={mark} alt="" /></strong>
    <Illustration index={face.art} />
    <b>{face.type}</b>
    <span className={styles.rules}>{face.rules}{face.stats && <b>{face.stats}</b>}</span>
  </span>;
}

function CardBack() {
  return <span className={styles.cardBack} aria-hidden="true"><img src={mark} alt="" /></span>;
}

function SampleTile({ tile, preview }: { tile: Tile; preview: (face: Face | null) => void }) {
  const face = faces[tile.art];
  return <button className={styles.tile} type="button" data-tapped={tile.tapped || undefined}
    onPointerEnter={() => preview(face)} onPointerLeave={() => preview(null)}
    onFocus={() => preview(face)} onBlur={() => preview(null)}
    aria-label={`${face.name}${tile.stats ? ", " + tile.stats : ""}${tile.tapped ? ", tapped" : ""}`}>
    <span className={styles.tileFace}>
      {tile.missing ? <span className={styles.missing}>No artwork</span> : <Illustration index={face.art} />}
    </span>
    {tile.stats && <b className={styles.stats}>{tile.stats}</b>}
    {tile.count && <b className={styles.tileCount}>{tile.count}</b>}
  </button>;
}

type OpenPile = {
  seat: Seat;
  pile: Seat["zones"][number];
  launcher: HTMLButtonElement;
  x: number;
  y: number;
};

function SampleBoard({
  seat, inspect, onOpen, dense = false, handSize,
}: {
  seat: Seat;
  inspect: (face: Face | null) => void;
  onOpen: (pile: OpenPile) => void;
  dense?: boolean;
  handSize?: number;
}) {
  const own = seat.id === "A";
  const zoneSlots = { Exile: "exile", Command: "command", Library: "library", Graveyard: "graveyard" };
  const style = { "--seat": seat.color } as CSSProperties;
  const sampleMana = ["W", "U", "B", "G", "B", "U", "R"];
  const labelTiles = (kind: BattlefieldLaneKind, tiles: readonly Tile[]) =>
    tiles.map((tile, ordinal) => ({
      ...tile,
      count: kind === "lands" ? undefined : tile.count,
      id: [seat.id, kind, ordinal].join("-"),
      landProfile: kind === "lands" ? {
        mana: [sampleMana[tile.art % sampleMana.length]], equivalence: String(tile.art),
      } : undefined,
    }));
  const support = [{ art: 12 }, { art: 2 }, { art: 20 }, { art: 21 }];
  const lanes = {
    creatures: labelTiles("creatures", seat.creatures),
    support: labelTiles("support", dense ? Array.from({ length: 36 }, (_, index) => support[index % support.length]) : support.slice(0, own ? 3 : seat.id === "C" ? 0 : 1)),
    planeswalkers: labelTiles("planeswalkers", own ? [{ art: 16, count: "4" }] : [{ art: 13, count: "3" }]),
    lands: labelTiles("lands", dense || own ? [...seat.resources, ...seat.resources.slice(0, 3)] : seat.resources),
  };
  return <section className={styles.board} style={style} data-seat={seat.id} aria-label={`Seat ${seat.id}, ${seat.name}`}>
    <header className={styles.seat}>
      <SeatFigure portrait={seat.portrait} life={seat.life} hand={own ? handSize : seat.hand} />
      <span className={styles.seatId}>{seat.id}</span>
      <span className={styles.seatName}>{seat.name}{own && <small>◆ Priority</small>}</span>
      <CommanderDamage seat={seat.id} value={seat.damage ?? []} />
    </header>
    <div className={styles.piles} aria-label={`Seat ${seat.id} zones`}>
      {seat.zones.map(pile => <button key={pile.kind} type="button" className={styles.well}
        data-zone-well data-zone-slot={zoneSlots[pile.kind]} data-empty={pile.count === 0 || undefined}
        aria-label={`Seat ${seat.id} ${pile.kind}, ${pile.count}`}
        aria-haspopup={pile.count > 0 ? "dialog" : undefined} disabled={pile.count === 0}
        onClick={event => {
          if (!pile.count) return;
          const launcher = event.currentTarget;
          const bounds = launcher.getBoundingClientRect();
          onOpen({ seat, pile, launcher, x: bounds.right, y: bounds.top });
        }}>
        <span className={styles.pieces}>
          {pile.occupants.map((part, index) => <span className={styles.pilePart} key={index}
            onPointerEnter={() => inspect(part.art == null ? null : faces[part.art])}
            onPointerLeave={() => inspect(null)}>
            {part.art == null ? <CardBack /> : <Illustration index={part.art} />}
            {part.tax != null && <b className={styles.tax}>+{part.tax}</b>}
          </span>)}
        </span>
        <span className={styles.pileName}>{pile.kind === "Command" ? "Cmd" : pile.kind === "Graveyard" ? "Grave" : pile.kind}</span>
        {(pile.kind !== "Command" || pile.count !== 1) &&
          <b className={styles.pileCount} data-zone-count>{pile.count}</b>}
      </button>)}
    </div>
    <div className={styles.boardLanes}>
      <BattlefieldLanes lanes={lanes} local={own} render={tile => <SampleTile tile={tile} preview={inspect} />} />
    </div>
  </section>;
}

export default function Showcase() {
  const [count, setCount] = useState(7);
  const [offers, setOffers] = useState(true);
  const [reduced, setReduced] = useState(false);
  const [dense, setDense] = useState(false);
  const [hover, setHover] = useState<Face | null>(null);
  const [pin, setPin] = useState<SampleEntry>();
  const [chosen, setChosen] = useState<SampleEntry>();
  const [log, setLog] = useState(activity);
  const preview = usePreviewTable(true, entry => setLog(rows => [entry, ...rows]));
  const [pile, setPile] = useState<OpenPile>();
  const popover = useRef<HTMLDivElement>(null);
  const entries = useMemo(() => sampleFan(count, offers), [count, offers]);
  const inspectFan = useCallback((entry: SampleEntry | null) => setHover(entry?.face ?? null), []);
  const selected = entries.find(entry => entry.id === chosen?.id);
  const pinned = entries.find(entry => entry.id === pin?.id);
  const inspected = hover ?? pinned?.face ?? selected?.face ?? faces[8];

  useLayoutEffect(() => {
    const panel = popover.current;
    if (!panel || !pile) return;
    panel.showPopover();
    panel.querySelector<HTMLElement>("button")?.focus();
  }, [pile]);

  function setSampleCount(next: number) {
    setCount(next);
    setChosen(undefined);
    setPin(undefined);
  }

  function toggleOffers() {
    setOffers(!offers);
    if (chosen?.offered) setChosen(undefined);
    if (pin?.offered) setPin(undefined);
  }

  return <div className={styles.showcase}>
    <header className={styles.top} data-fan-occluder>
      <span className={styles.brand}><img src={mark} alt="" /><strong>Null Priority</strong></span>
      <PreviewPhases table={preview} />
      <span className={styles.scenario}>Sample table · no server</span>
      <details className={styles.fixtureControls}>
        <summary>Sample options</summary>
        <div className={styles.controls}>
        <label>Hand <select aria-label="Physical hand size" value={count} onChange={event => setSampleCount(Number(event.target.value))}>
          {[0, 1, 7, 15, 30].map(size => <option key={size}>{size}</option>)}
        </select></label>
        <button type="button" aria-pressed={offers} onClick={toggleOffers}>Offers</button>
        <button type="button" aria-pressed={dense} onClick={() => setDense(!dense)}>Crowded field</button>
        <button type="button" aria-pressed={reduced} onClick={() => setReduced(!reduced)}>Reduce motion</button>
      </div>
      </details>
      <PreviewMatchControls table={preview} />
    </header>
    <div className={styles.table}>
      <main className={styles.field} aria-label="Null Priority sample table">
        <div className={styles.engraving} aria-hidden="true"><img src={mark} alt="" /></div>
        <div className={styles.opponents}>
          {seats.slice(1).map(seat => <SampleBoard key={seat.id} seat={seat} inspect={setHover} onOpen={setPile} />)}
        </div>
        <div className={styles.divider}>{preview.available && (preview.visit.held ? "Holding priority" : "Your priority")}</div>
        <div className={styles.local}><SampleBoard seat={seats[0]} inspect={setHover} onOpen={setPile} dense={dense} handSize={count} /></div>
        <div className={styles.previewHand}>
        <Fan entries={entries} physicalCount={count} epoch={`${count}:${offers}`} reducedMotion={reduced}
          selectedId={selected?.id} onInspect={inspectFan}
          onActivate={entry => setChosen(current => current?.id === entry.id ? undefined : entry)}
          onPin={entry => setPin(current => current?.id === entry.id ? undefined : entry)}
          renderFace={entry => <CardFace face={entry.face} />}
        />
        </div>
        <div className={styles.previewHandTools} data-fan-occluder><PreviewPriorityStops table={preview} /></div>
      </main>
      <aside className={styles.dock} aria-label="Table controls" data-fan-occluder>
        <section className={styles.viewer} aria-label="Card viewer">
          <div className={styles.sectionTitle}>Card viewer {pinned && <button type="button" onClick={() => setPin(undefined)}>Unpin</button>}</div>
          <div className={styles.portrait}><CardFace face={inspected} /></div>
          <h2>{inspected.name}</h2>
          <p>{inspected.type}</p>
          {inspected.rules && <p>{inspected.rules}</p>}
        </section>
        <PreviewActivity events={log} />
        <PreviewPriority table={preview} />
      </aside>
    </div>
    {pile && <div ref={popover} className={styles.gallery} popover="auto" role="dialog" aria-label={`${pile.seat.name} · ${pile.pile.kind}`}
      data-fan-occluder
      style={{
        "--gallery-x": `${Math.min(pile.x + 8, window.innerWidth - 360)}px`,
        "--gallery-y": `${Math.max(12, Math.min(pile.y, window.innerHeight - 305))}px`,
      } as CSSProperties}
      onToggle={event => {
        if (event.newState === "closed") {
          setPile(undefined);
          pile.launcher.focus({ preventScroll: true });
        }
      }}>
      <h2>{pile.seat.name} · {pile.pile.kind}</h2>
      <div className={styles.galleryCards}>
        {pile.pile.occupants.map((part, index) => <div key={index}>
          {part.art == null ? <div className={styles.galleryBack}><CardBack /></div> : <CardFace face={faces[part.art]} />}
          {part.tax != null && <p>Commander tax +{part.tax}</p>}
        </div>)}
      </div>
      <button type="button" onClick={() => popover.current?.hidePopover()}>Close</button>
    </div>}
  </div>;
}
