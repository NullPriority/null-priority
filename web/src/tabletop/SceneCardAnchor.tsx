import { useRef, useState, type CSSProperties, type MouseEvent } from "react";
import { placementHasAction, sceneArtworkKey, zoneNames, type CardPlacement, type SceneCard } from "./scene/boardLayout";
import { meridianCardBackImage } from "./cardBack";
import { faceTransform, LibraryWitness, visibleTop, type Witness } from "./LibraryWitness";
import { LoyaltyIcon } from "../ManaText";
import styles from "./meridianFrame.module.css";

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
  return <span className={[styles.flatCardName, className].filter(Boolean).join(" ")} aria-hidden="true">{name}</span>;
}

function compactCount(count: number) {
  return count >= 10_000 ? String(Math.floor(count / 1000)) + "k+" : String(count);
}

const loreNumerals = ["0", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
function loreMark(count: number) {
  const value = loreNumerals[count] ?? compactCount(count);
  return <span className={styles.loreMark} data-wide={value.length > 2 || undefined}>
    <span>{value}</span>
  </span>;
}

function counterDescription([name, count]: readonly [string, number]) {
  return `${count} ${name} ${count === 1 ? "counter" : "counters"}`;
}

type Props = Readonly<{
  row: CardPlacement;
  sleeve?: string;
  library?: Witness;
  style?: CSSProperties;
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

export function SceneCardAnchor({ row, sleeve, library, style, tabIndex, flat, missingArtwork, interactive, targeted, candidate, payment, stackSource, choiceHighlight, traveling, combat, register, examine, choose }: Props) {
  const hovered = useRef<string | undefined>(undefined);
  const touch = useRef(false);
  const zone = row.zone;
  const zoneLabel = zone === "cmd" ? "Cmd" : zone === "gy" ? "Grave" : zone ? zoneNames[zone] : null;
  const shortZone = zone === "lib" ? "Lib" : zone === "gy" ? "GY" : zone === "ex" ? "Ex" : "Cmd";
  const showCount = zone && !(zone === "cmd" && row.count === 1);
  const playable = placementHasAction(row);
  const abilities = !zone && !row.relation ? row.card?.abilities ?? [] : [];
  const split = Math.max(3, Math.ceil(Math.min(abilities.length,12) / 2));
  const right = abilities.slice(split, abilities.length > 12 ? 11 : 12);
  const overflow = abilities.slice(split + right.length);
  const counters = !zone && !row.relation ? row.card?.counters ?? [] : [];
  const damage = !zone && !row.relation ? row.card?.damage : undefined;
  const stats = !zone ? row.card?.stats : undefined;
  const stackCount = row.stack?.length ?? 0;
  const top = visibleTop(row, library);
  const description = [
    top && top + " · " + row.card?.name,
    combat ? "Combat assignment available" : playable ? "Action available" : "",
    stackCount > 1 ? `${stackCount} copies` : "",
    stats ? "Power and toughness " + stats : "",
    damage ? `${damage} damage marked` : "",
    ...counters.map(counterDescription),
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

  return <button ref={register} className={flat ? styles.flatCard : interactive ? styles.zoneAnchor : styles.anchor} type="button"
    tabIndex={tabIndex} data-board-nav-key={row.key}
    data-testid={zone ? "zone-" + row.seat + "-" + zoneNames[zone].toLowerCase() : undefined}
    data-library-plane={library?.animate ? faceTransform(row, library.projection) : undefined}
    data-card-ref={row.card?.id} data-tapped={row.card?.tapped || undefined} data-marked-damage={damage}
    data-sideways={row.card?.tapped && !zone && !row.relation || undefined}
    data-print-in-flight={traveling || undefined}
    data-print-pending={row.card?.artKey === "waiting-for-print" || undefined}
    data-command-partners={Boolean(row.partner) || undefined}
    data-attachment-placement={row.relation?.placement} data-attachment-host={row.relation?.host}
    data-scene-key={row.key} data-saved-print={row.card?.artKey?.startsWith("approved:") || undefined} data-zone-well={zone || undefined} data-outcome-grouped={(row.stack?.length ?? 0) > 1 || undefined}
    data-empty={zone && !row.count || undefined} data-playable={playable || undefined} data-stack-source={stackSource || undefined}
    data-eligible-target={candidate || undefined} data-payment={payment}
    data-choice-highlight={choiceHighlight || undefined} data-targeted={targeted || undefined}
    data-flying={abilities.some(a=>a.keyword==="flying") || undefined}
    data-protection={abilities.find(a=>a.keyword==="shroud"||a.keyword==="hexproof")?.keyword}
    data-combat-choice={combat} aria-pressed={combat ? combat === "selected" : undefined}
    aria-description={[description,targeted && "Targeted",candidate && !targeted && "Eligible target",payment && (payment === "selected" ? "Selected for payment" : "Eligible for payment")].filter(Boolean).join(", ") || undefined}
    aria-label={abilities.length ? [label, ...abilities.map(({ label }) => label)].join(", ") : label} style={style}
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
    {flat && zone === "lib" && Boolean(row.count) && !row.card &&
      <img className={styles.libraryBack} src={sleeve ?? meridianCardBackImage()} alt="" draggable={false} />}
    {!flat && !traveling && needsName(row.card) && <CardNameFace name={row.card.name} />}
    {!flat && needsName(row.partner) && <CardNameFace name={row.partner.name} className={styles.partnerArt} />}
    {library && <LibraryWitness row={row} witness={library} sleeve={sleeve ?? meridianCardBackImage()} />}
    {zoneLabel && <span className={styles.zoneLabel} aria-hidden="true" data-short={shortZone}>{zoneLabel}</span>}
    {row.relation?.placement === "under" && <span className={styles.linkedExileLabel} aria-hidden="true">Exile</span>}
    {showCount && <b className={styles.count} aria-hidden="true">{row.count ?? 0}</b>}
    {row.taxes && row.taxes.length > 0 && <span className={styles.taxes} aria-hidden="true">
      {row.taxes.map((tax, index) => (tax > 0 || row.count !== 1) && <b key={index}>+{tax}</b>)}
    </span>}
    {abilities.length > 0 && <span className={styles.leftAbilities} aria-hidden="true">
      {abilities.slice(0, split).map(ability => <span key={ability.keyword} data-ability={ability.keyword}>
        {ability.glyph ? <i className={"ms ms-ability-" + ability.glyph} /> : ability.label}
      </span>)}
    </span>}
    {right.length > 0 && <span className={styles.rightAbilities} aria-hidden="true">
      {right.map(ability => <span key={ability.keyword} data-ability={ability.keyword}>
        {ability.glyph ? <i className={"ms ms-ability-" + ability.glyph} /> : ability.label}
      </span>)}
      {overflow.length > 0 && <span>+{overflow.length}</span>}
    </span>}
    {counters.length > 0 && <span className={styles.counterRail} data-battlefield-counters aria-hidden="true"
      data-lore-only={counters.length === 1 && counters[0][0] === "lore" && !abilities.length && stackCount < 2 || undefined}>
      {counters.slice(0, 2).map(([name, count]) => <b key={name} title={counterDescription([name, count])}
        data-battlefield-counter={name}>
        {name === "lore" ? loreMark(count) : <>{compactCount(count)} {name}</>}
      </b>)}
      {counters.length > 2 && <b data-counter-overflow title={counters.slice(2).map(counterDescription).join(", ")}>
        +{counters.length - 2} {counters.length === 3 ? "type" : "types"}
      </b>}
    </span>}
    {damage && <span className={styles.markedDamage} aria-hidden="true" title={`${damage} damage marked`}>{compactCount(damage)}</span>}
    {stats && <span className={styles.stats} aria-hidden="true" data-power-toughness=""
      style={{ "--stat-length": stats.length } as CSSProperties}>{stats}</span>}
    {!zone && row.card?.loyalty !== undefined && <span className={styles.loyalty}><LoyaltyIcon value={row.card.loyalty} current /></span>}
    {stackCount > 1 && <b className={styles.stack} aria-hidden="true" title={`${stackCount} copies`}>×{compactCount(stackCount)}</b>}
  </button>;
}
