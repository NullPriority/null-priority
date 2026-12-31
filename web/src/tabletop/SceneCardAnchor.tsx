import { useLayoutEffect, useRef, useState, type CSSProperties, type MouseEvent } from "react";
import { lethalWash, statInk, statReadout } from "./scene/statReadout";
import { placementHasAction, sceneArtworkKey, zoneNames, type CardPlacement, type SceneCard } from "./scene/boardLayout";
import { meridianCardBackImage } from "./cardBack";
import { faceTransform, LibraryWitness, visibleTop, type Witness } from "./LibraryWitness";
import { CounterSymbol } from "../CardConditions";
import { DefenseIcon, LoyaltyIcon } from "../ManaText";
import styles from "./meridianFrame.module.css";
import marks from "./battlefieldCounters.module.css";

function FlatCardFace({ card, className, sleeve }: { card: SceneCard; className?: string; sleeve?: string }) {
  const [failed, setFailed] = useState<readonly string[]>([]);
  if (card.artKey === "waiting-for-print") return null;
  if (card.faceDown) return <img className={[styles.libraryBack, className].filter(Boolean).join(" ")}
    src={sleeve ?? meridianCardBackImage()} alt="" draggable={false} />;
  const source = [card.art, card.fallbackArt].find(url => url && !failed.includes(url));
  if (source) return <img key={source} className={className} src={source} alt="" draggable={false}
    onError={() => setFailed(previous => [...previous, source])} />;
  return <CardNameFace name={card.name} className={className} />;
}

function CardNameFace({ name, className }: { name: string; className?: string }) {
  return <span className={[styles.flatCardName, className].filter(Boolean).join(" ")} aria-hidden="true">
    <span>{name}</span>
  </span>;
}

function compactCount(count: number) {
  return count >= 10_000 ? String(Math.floor(count / 1000)) + "k+" : String(count);
}

// Only the painted counter follows the arriving face. The button's accessible
// name, inspection and all actions always use the current projection.
function PileCount({ count }: { count: number }) {
  const node = useRef<HTMLElement>(null);
  const [held, hold] = useState<number>();
  useLayoutEffect(() => {
    const badge = node.current!;
    let release: (() => void) | undefined;
    function wait(event: Event) {
      const { from, signal } = (event as CustomEvent<{ from: number; signal: AbortSignal }>).detail;
      release?.();
      hold(from);
      const landed = () => hold(undefined);
      signal.addEventListener("abort", landed, { once: true });
      release = () => signal.removeEventListener("abort", landed);
    }
    badge.addEventListener("meridian-pile-flight", wait);
    return () => {
      release?.();
      badge.removeEventListener("meridian-pile-flight", wait);
    };
  }, []);
  return <b ref={node} className={styles.count} aria-hidden="true" data-pile-count>{held ?? count}</b>;
}

const loreNumerals = ["0", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
function loreMark(count: number) {
  const value = loreNumerals[count] ?? compactCount(count);
  return <span className={marks.loreMark} data-wide={value.length > 2 || undefined}>
    <span>{value}</span>
  </span>;
}

function adjustment(name: string) {
  return name === "+1/+1" ? "+" : name === "-1/-1" ? "−" : undefined;
}

function counterDescription([name, count]: readonly [string, number]) {
  return `${count} ${name} ${count === 1 ? "counter" : "counters"}`;
}

type Props = Readonly<{
  row: CardPlacement;
  sleeve?: string;
  library?: Witness;
  style?: CSSProperties;
  projection?: Witness["projection"];
  tabIndex?: number;
  flat?: boolean;
  missingArtwork: ReadonlySet<string>;
  interactive?: boolean;
  stackSource?: boolean;
  targeted?: boolean;
  candidate?: boolean;
  payment?: "eligible" | "selected";
  choiceHighlight?: boolean;
  traveling?: boolean;
  combat?: "available" | "selected";
  register?: (node: HTMLButtonElement | null) => void;
  examine: (row: CardPlacement, entered: boolean, anchor: HTMLButtonElement, member?: SceneCard) => void;
  choose: (row: CardPlacement, anchor: HTMLButtonElement, touch: boolean, detail: number) => void;
}>;

export function SceneCardAnchor({ row, sleeve, library, projection, style, tabIndex, flat, missingArtwork, interactive, targeted, candidate, payment, stackSource, choiceHighlight, traveling, combat, register, examine, choose }: Props) {
  const hovered = useRef<string | undefined>(undefined);
  const touch = useRef(false);
  const zone = row.zone;
  const zoneLabel = zone === "cmd" ? "Cmd" : zone === "gy" ? "Grave" : zone ? zoneNames[zone] : null;
  const shortZone = zone === "lib" ? "Lib" : zone === "gy" ? "GY" : zone === "ex" ? "Ex" : "Cmd";
  const showCount = zone && !(zone === "cmd" && row.count === 1);
  const playable = placementHasAction(row);
  const sick = !zone && !row.relation && row.card?.summoningSick;
  const abilities = !zone && !row.relation ? row.card?.abilities ?? [] : [];
  const split = Math.max(3, Math.ceil(Math.min(abilities.length,12) / 2));
  const right = abilities.slice(split, abilities.length > 12 ? 11 : 12);
  const overflow = abilities.slice(split + right.length);
  const counters = !zone && !row.relation ? row.card?.counters ?? [] : [];
  const damage = !zone && !row.relation ? row.card?.damage : undefined;
  const actualStats = !zone ? row.card?.stats : undefined;
  const baseStats = actualStats ? row.card?.baseStats : undefined;
  const plate = actualStats ? statReadout(actualStats, baseStats, damage) : undefined;
  const stats = plate?.text;
  const marked = plate?.remaining !== undefined;
  const statDetails = [
    actualStats && "Power and toughness " + actualStats,
    baseStats && "Base " + baseStats,
    damage && damage + " damage marked",
    marked && plate?.remaining + " remaining",
  ].filter(Boolean).join(" · ");
  // Below the 9px minimum text size, keep the digits at full height and
  // use the already projected width. A CSS-only fit must not read layout
  // while a board resize or regroup is in flight.
  const width = typeof style?.width === "number" ? style.width : row.width;
  const statFit = stats && width <= 74 ? Math.min(1, Math.max(1, width - 7) / (5.4 * stats.length)) : 1;
  const statBadge = plate && <span key={"stats:" + stats} className={styles.stats}
    data-slab-stats={!flat && !row.card?.pendingAttack || undefined} aria-hidden="true"
    data-power-toughness="" data-current-stats={actualStats} data-base-stats={baseStats} title={statDetails}
    style={{ "--stat-length": plate.text.length, "--stat-fit": statFit } as CSSProperties}>
    <span>
      <span data-power-tone={plate.powerTone} style={{ color: statInk[plate.powerTone] }}>{plate.left}</span>
      {plate.slash}
      <span data-toughness-tone={plate.toughnessTone} data-remaining-toughness={marked ? "" : undefined}
        style={{ color: statInk[plate.toughnessTone], background: plate.toughnessTone === "lethal" ? lethalWash : undefined,
          textDecoration: marked ? "underline" : undefined }}>{plate.right}</span>
    </span>
  </span>;
  const stackCount = row.stack?.length ?? 0;
  const height = typeof style?.height === "number" ? style.height : row.height;
  // A sideways card has space for a single row above its stats. Reserve
  // a second line only if damage and the stats leave enough space for it.
  const short = height < (damage ? 86 : 62);
  // Dense rails also need room for the overflow label.
  const compact = width < (counters.length > 2 ? 120 : 88) || short;
  const shown = compact && counters.length > 1 && (short || counters.length > 2) ? 1 : 2;
  const top = !traveling && visibleTop(row, library);
  const known = top ? library?.top?.known : undefined;
  const description = [
    top && top + " · " + row.card?.name,
    known && known > 1 && "Inspect " + known + " known cards in order from the top",
    combat ? "Combat assignment available" : playable ? "Action available" : "",
    stackCount > 1 ? `${stackCount} copies` : "",
    actualStats ? "Power and toughness " + actualStats : "",
    damage ? `${damage} damage marked` : "",
    row.card?.defense!==undefined ? `${row.card.defense} defense` : "",
    ...counters.map(counterDescription),
    baseStats && "Base " + baseStats,
    marked && plate?.remaining + " remaining",
  ].filter(Boolean).join(". ");
  const label = zone ? zoneNames[zone] + " " + (row.count ?? 0)
    : "Inspect " + (row.card?.name ?? "card") + (row.card?.tapped ? ", tapped" : "")
      + (row.relation ? (row.relation.placement === "under" ? ", in exile, linked to " : ", attached to ") + row.relation.hostName : "");

  function needsName(card: SceneCard | undefined): card is SceneCard {
    if (!card || card.faceDown || card.artKey === "waiting-for-print") return false;
    const key = sceneArtworkKey(card);
    return key === undefined || missingArtwork.has(key);
  }

  function inspectFace(event: MouseEvent<HTMLButtonElement>) {
    const anchor = event.currentTarget;
    const member = row.partner && event.clientX > anchor.getBoundingClientRect().left + anchor.offsetWidth / 2
      ? row.partner : row.card;
    if (hovered.current === member?.id) return;
    hovered.current = member?.id;
    examine(row, true, anchor, member);
  }

  if (row.card?.pendingAttack) {
    const card = row.card;
    const pending = row.card.pendingAttack;
    const name = (pending.copyOf ? "Copy of " : "") + card.name;
    const action = pending.defender ?? "Choose defender";
    return <button ref={register} type="button" className={styles.flatCard} style={style}
      tabIndex={tabIndex} data-board-nav-key={row.key} data-entering-attacker={card.id}
      data-tapped={card.tapped || undefined} data-sideways={card.tapped || undefined}
      data-assigned-target={pending.target} data-fan-occluder="" disabled={!pending.enabled}
      aria-label={["Attacker " + pending.number, name, statDetails, card.tapped && "Tapped", action].filter(Boolean).join(" · ")}
      title={name + " · " + action} aria-pressed={pending.active}
      onClick={event => choose(row, event.currentTarget, false, event.detail)}>
      <span className="attacker-card" aria-hidden="true">
        <FlatCardFace card={card} key={card.art ?? card.id} />
        {statBadge}
      </span>
    </button>;
  }

  return <button ref={register} className={flat ? styles.flatCard : interactive ? styles.zoneAnchor : styles.anchor} type="button"
    tabIndex={tabIndex} data-board-nav-key={row.key}
    data-testid={zone ? "zone-" + row.seat + "-" + zoneNames[zone].toLowerCase() : undefined}
    data-zone-plane={projection && faceTransform(row, projection)}
    aria-haspopup={known ? "dialog" : undefined}
    data-library-plane={library?.animate ? faceTransform(row, library.projection) : undefined}
    data-card-ref={row.card?.id} data-tapped={row.card?.tapped || undefined} data-marked-damage={damage}
    data-sideways={(row.card?.tapped || row.card?.landscape) && !zone && !row.relation || undefined}
    data-landscape={row.card?.landscape || undefined}
    data-print-in-flight={traveling || undefined}
    data-print-pending={row.card?.artKey === "waiting-for-print" || undefined}
    data-command-partners={Boolean(row.partner) || undefined}
    data-attachment-placement={row.relation?.placement} data-attachment-host={row.relation?.host}
    data-attachment-refs={row.relation?.placement === "side" ? row.stack?.map(card => card.id).join(" ") : undefined}
    data-attachment-moving={row.relation && row.transferLift ? row.card?.id : undefined}
    data-scene-key={row.key} data-saved-print={row.card?.artKey?.startsWith("approved:") || undefined} data-zone-well={zone || undefined} data-outcome-grouped={(row.stack?.length ?? 0) > 1 || undefined}
    data-empty={zone && !row.count || undefined} data-playable={playable || undefined} data-stack-source={stackSource || undefined}
    data-eligible-target={candidate || undefined} data-payment={payment}
    data-choice-highlight={choiceHighlight || undefined} data-targeted={targeted || undefined}
    data-summoning-sick={sick || undefined}
    data-flying={abilities.some(a=>a.keyword==="flying") || undefined}
    data-protection={abilities.find(a=>a.keyword==="shroud"||a.keyword==="hexproof")?.keyword}
    data-combat-choice={combat} aria-pressed={combat ? combat === "selected" : undefined}
    aria-description={[description,targeted && "Targeted",candidate && !targeted && "Eligible target",payment && (payment === "selected" ? "Selected for payment" : "Eligible for payment")].filter(Boolean).join(", ") || undefined}
    aria-label={[label, ...(sick ? ["Summoning sickness"] : []), ...abilities.map(a => a.label)].join(", ")} style={style}
    onFocus={event => examine(row, true, event.currentTarget)}
    onBlur={event => examine(row, false, event.currentTarget)}
    onMouseEnter={flat || interactive ? inspectFace : undefined}
    onMouseMove={(flat || interactive) && row.partner ? inspectFace : undefined}
    onMouseLeave={flat || interactive ? event => { hovered.current = undefined; examine(row, false, event.currentTarget); } : undefined}
    onPointerDown={event => { touch.current = event.pointerType === "touch"; }}
    onClick={event => {
      if (flat || interactive || event.detail === 0) choose(row, event.currentTarget, event.detail > 0 && touch.current, event.detail);
    }}>
    {flat && !traveling && row.card && <FlatCardFace sleeve={sleeve} card={row.card}
      key={JSON.stringify([row.card.id, row.card.faceDown, row.card.art, row.card.fallbackArt])} />}
    {flat && row.partner && <FlatCardFace sleeve={sleeve} card={row.partner} className={styles.partnerArt}
      key={JSON.stringify([row.partner.id, row.partner.faceDown, row.partner.art, row.partner.fallbackArt])} />}
    {flat && !traveling && zone === "lib" && Boolean(row.count) && !row.card &&
      <img className={styles.libraryBack} src={sleeve ?? meridianCardBackImage()} alt="" draggable={false} />}
    {!flat && !traveling && needsName(row.card) && <CardNameFace name={row.card.name} />}
    {!flat && needsName(row.partner) && <CardNameFace name={row.partner.name} className={styles.partnerArt} />}
    {library && <LibraryWitness key={library.top?.id} row={row} witness={library} traveling={traveling}
      sleeve={sleeve ?? meridianCardBackImage()} />}
    {zoneLabel && <span className={styles.zoneLabel} aria-hidden="true" data-short={shortZone}>{zoneLabel}</span>}
    {row.relation?.placement === "under" && <span className={styles.linkedExileLabel} aria-hidden="true">Exile</span>}
    {showCount && (!flat && (zone === "ex" || zone === "gy")
      ? <PileCount key={row.card?.id} count={row.count ?? 0} />
      : <b className={styles.count} aria-hidden="true">{row.count ?? 0}</b>)}
    {row.taxes && row.taxes.length > 0 && <span className={styles.taxes} aria-hidden="true">
      {row.taxes.map((tax, index) => (tax > 0 || row.count !== 1) && <b key={index}>+{tax}</b>)}
    </span>}
    {flat && sick && !traveling && <svg aria-hidden="true" viewBox="0 0 100 100" className={styles.flatVortex}>
      {[0, 180].map(angle => <g key={angle} transform={`rotate(${angle} 50 50)`} fill="none" strokeLinecap="round">
        <path d="M50 50 C62 36 66 67 43 67 S10 26 46 17 Q70 12 83 32" stroke="#100e26" strokeWidth="12" opacity=".54"/>
        <path d="M50 50 C62 36 66 67 43 67 S10 26 46 17 Q70 12 83 32" stroke="#d2d9fa" strokeWidth="3" opacity=".69"/>
      </g>)}
    </svg>}
    {abilities.length > 0 && <span className={styles.leftAbilities} aria-hidden="true">
      {abilities.slice(0, split).map(ability => <span key={ability.keyword} data-ability={ability.keyword}>
        {ability.glyph ? <i className={"ms ms-ability-" + ability.glyph} /> : ability.label}
      </span>)}
    </span>}
    {right.length > 0 && <span className={styles.rightAbilities} data-side-pucks="" aria-hidden="true">
      {right.map(ability => <span key={ability.keyword} data-ability={ability.keyword}>
        {ability.glyph ? <i className={"ms ms-ability-" + ability.glyph} /> : ability.label}
      </span>)}
      {overflow.length > 0 && <span>+{overflow.length}</span>}
    </span>}
    {counters.length > 0 && <span className={marks.counterRail} data-battlefield-counters aria-hidden="true"
      data-abbreviated={compact || undefined} data-single-row={short || undefined}
      data-stat-only={counters.length === 1 && !right.length && Boolean(adjustment(counters[0][0])) || undefined}
      data-lore-only={counters.length === 1 && counters[0][0] === "lore" && !abilities.length && stackCount < 2 || undefined}>
      {counters.slice(0, shown).map(([name, count]) => <b key={name + ":" + count} title={counterDescription([name, count])}
        data-battlefield-counter={name} data-dense-count={compact && count >= 100 || undefined}>
        {name === "lore" ? loreMark(count) : <><CounterSymbol name={name}/>{compactCount(count)}</>}
      </b>)}
      {counters.length > shown && <b data-counter-overflow title={counters.slice(shown).map(counterDescription).join(", ")}>
        +{counters.length - shown}{!compact && (counters.length === 3 ? " type" : " types")}
      </b>}
    </span>}
    {damage && !marked && <span data-damage-badge="" className={styles.markedDamage} aria-hidden="true" title={`${damage} damage marked`}>{compactCount(damage)}</span>}
    {statBadge}
    {!zone && row.card?.defense !== undefined && <span key={"defense:" + row.card.defense} data-stat-shield="" className={styles.defense}><DefenseIcon value={row.card.defense} /></span>}
    {!zone && row.card?.loyalty !== undefined && <span key={"loyalty:" + row.card.loyalty} data-stat-shield="" className={styles.loyalty}><LoyaltyIcon value={row.card.loyalty} current /></span>}
    {stackCount > 1 && <b className={styles.stack} aria-hidden="true" title={`${stackCount} copies`}>×{compactCount(stackCount)}</b>}
  </button>;
}
