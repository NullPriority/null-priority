import { HoverPreviewContext, useInspectionAnchor } from "./table/inspection/InspectionProvider";
import { intersectPreviewBounds, placeInspectionPreview, type PreviewBounds } from "./table/inspection/previewPlacement";
import { battleSeats, faceKeywords, landscapePrint } from "./table/inspection/ruleChanges";
import { visibleCardRules } from "./table/inspection/visibleCardRules";
import {
  KeyboardEvent as ReactKeyboardEvent,
  type CSSProperties,
  type ReactNode,
  type RefObject,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";

import type { JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import type { AttackDropHandlers, AttackSourceDrag } from "./BattlefieldAttacks";
import { ManaText, spokenMana } from "./ManaText";
import { CardDesignations, cardDesignations, heldDrawLabel, maskedOrder, PrintedSides } from "./CardDesignations";
import { battlefieldAbilities, BattlefieldAbilityBadges, CardConditions, effectiveCardKeywords, InspectionRules, InspectorCardBadges, printedKeywordBaseline } from "./CardConditions";
import { ArtworkCardFace } from "./ArtworkCardFace";
import { useMatchArtwork, useMatchPreview, useOriginalArtworkWarmup } from "./MatchArtwork";
import { useArtworkPreload } from "./cardArtworkPreload";
import type { ArtworkPreviewWidth } from "./artworkPreview";
import { artworkCropStyle } from "./artwork-frame";
import { actionTitle, cardActionCost, isCardDropAction } from "./tablePresentation";


export function asRecord(value: JsonValue | undefined): Record<string, JsonValue> {
  return value && !Array.isArray(value) && typeof value === "object" ? value : {};
}

export function asList(value: JsonValue | undefined): JsonValue[] {
  return Array.isArray(value) ? value : [];
}

export function cardName(value: JsonValue): string {
  const card = asRecord(value);
  const name = card.n ?? card.name ?? card.label;
  if (name === "?") return card.foretold ? "Foretold card" : "Face-down card";
  return String(name ?? "Unknown card");
}

const languageNames = new Intl.DisplayNames(["en"], { type: "language", fallback: "none" });
const printingLanguages: Record<string, string> = {
  zhs: "Simplified Chinese", zht: "Traditional Chinese", ph: "Phyrexian",
};

function printingLanguage(language: JsonValue): string {
  if (typeof language !== "string" || !/^[a-z]{2,3}$/i.test(language)) return "";
  const key = language.toLowerCase();
  return printingLanguages[key] ?? languageNames.of(key) ?? "";
}

export function printingLabel(value: JsonValue): string {
  const printing = asRecord(asRecord(value).printing);
  const edition = String(printing.set_code ?? "").toUpperCase();
  const finishes: Record<string, string> = { foil: "Foil", nonfoil: "Nonfoil", etched: "Etched foil" };
  const finish = String(printing.finish ?? "");
  return [
    edition && printing.collector_number ? `${edition} #${printing.collector_number}` : edition,
    printingLanguage(printing.language),
    finishes[finish.toLowerCase()] ?? finish,
  ].filter(Boolean).join(" · ");
}

export function cardImageUrl(value: JsonValue, size: string, face = Number(asRecord(value).face ?? 0),
    { allowDefault = true, tokenArt, preview = false, previewWidth }: {
      allowDefault?: boolean;
      tokenArt?: ProjectedView["tokenArt"];
      preview?: boolean;
      previewWidth?: ArtworkPreviewWidth;
    } = {}): string | undefined {
  const card = asRecord(value);
  if (card.tok === 1 && card.fd) return undefined;
  const existingCid = typeof card.cid === "string" ? card.cid : "";
  // Generated tokens have a synthetic identifier even when the creating
  // object carries printing coordinates. Only a real print can use those.
  const tokenName = card.tok === 1 && !card.fd && (!card.printing || !/^[0-9a-fA-F-]{8,36}$/.test(existingCid))
    && typeof card.n === "string" && card.n !== "?" ? card.n : undefined;
  const cid = tokenName && !/^[0-9a-fA-F-]{8,36}$/.test(existingCid) ? "token" : existingCid;
  if (!cid || card.n === "?") return undefined;
  const fullSourcePreview = previewWidth === 976 && size === "png";
  const variant = preview && size !== "art_crop" && !fullSourcePreview ? "normal" : size;
  const query = new URLSearchParams({ size: variant, face: String(face) });
  if (preview) {
    query.set("preview", "true");
    if (previewWidth === 976) query.set("preview_width", String(previewWidth));
  }
  if (tokenName) {
    query.set("token_name", tokenName);
    const art = typeof card.id === "string" ? tokenArt?.[card.id] : undefined;
    if (art && /^[0-9a-f]{24}$/.test(art)) query.set("token_art", art);
  }
  const printing = asRecord(cid === "token" ? undefined : card.printing);
  // Use the same coordinates as the displayed printing when the import
  // supplies both coordinates and a potentially stale provider UUID.
  if (typeof printing.set_code === "string" && typeof printing.collector_number === "string") {
    query.set("edition", printing.set_code);
    query.set("collector", printing.collector_number);
    if (typeof printing.language === "string") query.set("language", printing.language);
  } else if (typeof printing.scryfall_id === "string") query.set("printing", printing.scryfall_id);
  if (allowDefault && (query.has("edition") || query.has("printing"))) query.set("fallback", "true");
  return `/api/v1/cards/${cid}/image?${query}`;
}

export function visibleCardImageUrl(value: JsonValue | undefined, size: string, view: Pick<ProjectedView, "tokenArt">,
  previewWidth?: ArtworkPreviewWidth) {
  const projected = asRecord(value);
  return value && !projected.fd && projected.n !== "?"
    ? cardImageUrl(value, size, undefined, { tokenArt: view.tokenArt, preview: true, previewWidth }) : undefined;
}

export function useCardArtworkWarmup(view: ProjectedView) {
  const warmOriginal = useOriginalArtworkWarmup();
  return (card: JsonValue | undefined, size: string) => card !== undefined && warmOriginal(card)
    ? visibleCardImageUrl(card, size, view) : undefined;
}

export function CardArtworkThumbnail({ value, size = "small", view, preloadSeat, absolute = false, className, previewWidth }: {
  value: JsonValue; size?: string; view?: Pick<ProjectedView, "tokenArt">; preloadSeat?: string; absolute?: boolean; className?: string; previewWidth?:488|976;
}) {
  const [failed, setFailed] = useState<string>();
  const face = Number(asRecord(value).face ?? 0);
  const { artwork, pending } = useMatchArtwork(value, face, preloadSeat,previewWidth);
  const preview = useMatchPreview();
  const original = () => cardImageUrl(value, size, face, { tokenArt: view?.tokenArt, preview, previewWidth });
  const src = pending ? undefined : artwork && artwork.src !== failed ? artwork.src : original();
  return src && src !== failed ? <img key={artwork?.asset ?? src} src={absolute && src.startsWith("/") ? new URL(src, window.location.origin).href : src}
    alt="" className={className} loading={artwork && previewWidth === 976 ? "eager" : "lazy"} decoding={artwork ? "sync" : undefined}
    draggable={false} onError={() => setFailed(src)} /> : null;
}

export function GameCardImageWarmup({ view, includeBoard = true }: { view: ProjectedView; includeBoard?: boolean }) {
  const warmOriginal = useOriginalArtworkWarmup();
  const players = Object.values(asRecord(view.state.players)).map(asRecord);
  const battlefield = includeBoard ? players.flatMap((player) => asList(player.bf)).filter(warmOriginal) : [];
  const zones = includeBoard ? ["cmd", "hand", "known_hand", "known_top", "gy", "ex"] : ["hand", "known_hand"];
  const visible = players.flatMap((player) =>
    zones.flatMap((zone) => asList(player[zone]).slice(-12))
  ).filter(warmOriginal);
  useArtworkPreload([...battlefield.slice(0, 48), ...visible.slice(0, 48),
    ...asList(view.state.stack).filter(warmOriginal).slice(0, 8)]
    .map((card) => visibleCardImageUrl(card, "normal", view)));
  return null;
}

function currentStats(card: Record<string, JsonValue>, definition: Record<string, JsonValue> = {}) {
  const power = card.p ?? (card.fd ? undefined : definition.p);
  const toughness = card.q ?? (card.fd ? undefined : definition.q);
  return power != null && toughness != null ? `${power}/${toughness}` : "";
}

export function CombatCardFace({ value, view, statsId, assigned = 0 }: {
  value: JsonValue;
  view: ProjectedView;
  statsId: string;
  assigned?: number;
}) {
  const card = asRecord(value);
  const definition = typeof card.cid === "string" && card.n !== "?" ? view.definitions[card.cid] : undefined;
  const stats = currentStats(card, definition);
  const face = Number(card.face ?? 0);
  const { artwork, pending: artworkPending } = useMatchArtwork(value, face);
  const [loadedImage, setLoadedImage] = useState<string>();
  const [failedImage, setFailedImage] = useState<string>();
  const image = artwork && artwork.src !== failedImage ? artwork.src
    : artworkPending ? undefined : cardImageUrl(value, "art_crop", face, { tokenArt: view.tokenArt, preview: true });
  const name = cardName(value);
  const hasArt = Boolean(image && image === loadedImage && image !== failedImage);
  return <span className="combat-card-face">
    <span className="combat-card-art" aria-hidden="true">
      {image && image !== failedImage && <img src={image} alt="" loading="lazy" draggable={false}
        style={artwork && image === artwork.src ? artwork.card.artwork_kind === "full_card" ? { objectFit: "contain" }
          : artworkCropStyle(artwork.card.crop) : undefined} onLoad={() => setLoadedImage(image)} onError={() => setFailedImage(image)} />}
      {!hasArt && <strong className="combat-fallback">{name}</strong>}
    </span>
    <span id={statsId} className="combat-assignment-description">{stats ? "Current power and toughness " + stats : ""}</span>
    {(stats || assigned > 0) && <span className="combat-card-footer" aria-hidden="true">
      {assigned > 0 && <span className="combat-source-status">{assigned === 1 ? "✓" : assigned}</span>}
      {stats && <span className="combat-card-stats" data-testid="combat-card-stats">{stats}</span>}
    </span>}
  </span>;
}

const floatingCardPreviewOwners = new WeakMap<Document, (anchor: HTMLElement | null) => void>();

function useFloatingCardPreview() {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const ownerDocument = useRef<Document | null>(null);
  function release() {
    const current = ownerDocument.current;
    if (current && floatingCardPreviewOwners.get(current) === setAnchor) {
      floatingCardPreviewOwners.delete(current);
    }
    ownerDocument.current = null;
  }
  useLayoutEffect(() => () => release(), []);

  function show(next: HTMLElement) {
    const document = next.ownerDocument;
    const previous = floatingCardPreviewOwners.get(document);
    if (previous !== setAnchor) previous?.(null);
    floatingCardPreviewOwners.set(document, setAnchor);
    ownerDocument.current = document;
    setAnchor(next);
  }
  function hide() {
    release();
    setAnchor(null);
  }
  return { anchor, show, hide };
}

export function CardTile({
  value,
  view,
  compact = false,
  targetLabel,
  table = false,
  actions = [],
  onIntent,
  onInspect,
  onOpenInspector,
  inspectOnActivate = true,
  onDragCard,
  onDropCard,
  manualMana = false,
  selected = false,
  explainUnavailable = false,
  highlight = false,
  previewOnHover = true,
  artCrop = false,
  highResolution = false,
  origin,
  attachment,
  showPrintedCost = true,
  reserveManaCost = false,
  commandZone = false,
  showFaceStatus = false,
  choice,
  attackSource,
  attackDrop,
}: {
  value: JsonValue;
  view: ProjectedView;
  compact?: boolean;
  targetLabel?: (ref: string) => string;
  table?: boolean | "battlefield";
  actions?: LegalAction[];
  onIntent?: (actions: LegalAction[], card: JsonValue) => void;
  onInspect?: (card: JsonValue) => void;
  onOpenInspector?: (card: JsonValue) => void;
  inspectOnActivate?: boolean;
  onDragCard?: (cardRef: string | null) => void;
  onDropCard?: (cardRef: string) => void;
  manualMana?: boolean;
  selected?: boolean;
  explainUnavailable?: boolean;
  highlight?: boolean;
  previewOnHover?: boolean;
  artCrop?: boolean;
  highResolution?: boolean;
  origin?: string;
  attachment?: string;
  showPrintedCost?: boolean;
  reserveManaCost?: boolean;
  commandZone?: boolean;
  showFaceStatus?: boolean;
  choice?: { selected: boolean; select: (keyboard?: boolean) => void; label?: string; verb?: string };
  attackSource?: AttackSourceDrag;
  attackDrop?: AttackDropHandlers;
}) {
  const card = asRecord(value);
  const targetRefs = asList(card.targets);
  const counterShares = asList(card.counter_shares);
  const shares = counterShares.length ? counterShares : asList(card.damage_shares);
  const allocationDetail = shares.map((share, slot) => {
    const ref = targetRefs[slot];
    const label = typeof ref === "string" ? targetLabel?.(ref) ?? "Target" : "Unavailable target";
    return `${share}${counterShares.length ? " +1/+1" : ""} to ${label}`;
  }).join(" · ");
  const cid = typeof card.cid === "string" && card.n !== "?" ? card.cid : "";
  const definition = cid ? view.definitions[cid] : undefined;
  const [failedImages, setFailedImages] = useState<string[]>([]);
  const [loadedImage, setLoadedImage] = useState<string>();
  const { anchor: previewAnchor, show: showPreview, hide: hidePreview } = useFloatingCardPreview();
  const maskedStatus = heldDrawLabel(card) || maskedOrder(card, view.state);
  const statusId = useId();
  const costDescription = useId();
  const loyaltyDescription = useId();
  const attachmentDescription = useId();
  const tappedDescription = useId();
  const attackDescription = useId();
  const abilityDescription = useId();
  const interactive = Boolean(choice) || Boolean(onIntent) && (actions.length > 0 || explainUnavailable);
  const actionable = Boolean(choice) || Boolean(onIntent) && actions.length > 0;
  const inspectable = Boolean(onInspect || onOpenInspector);
  const ref = String(card.id ?? "");
  const face = Number(card.face ?? 0);
  const { artwork, pending: artworkPending } = useMatchArtwork(value, face);
  const preview = useMatchPreview();
  const flipped = card.flip === 1 && !card.fd;
  const imageSizes = preview ? (artCrop && !flipped ? ["art_crop", "normal"] : ["normal"]) : flipped ? ["normal", "small"] : artCrop ? ["art_crop", "normal"] : highResolution ? ["large", "normal", "small"]
    : compact || table ? ["small", "normal"] : ["normal"];
  const imageSource = artwork && !failedImages.includes(artwork.src)
    ? { size: artwork.card.artwork_kind === "full_card" ? "normal" : "art_crop", url: artwork.src }
    : artworkPending ? undefined : imageSizes.map((size) => ({ size, url: cardImageUrl(value, size, face, { tokenArt: view.tokenArt, preview }) }))
      .find(({ url }) => url !== undefined && !failedImages.includes(url));
  const image = imageSource?.url;
  const battlefield = table === "battlefield";
  const liveInspection = useInspectionAnchor(ref, choice ? "choice" : battlefield ? "field" : "zone",
    choice ? "private-choice" : undefined);
  const abilities = battlefield && !card.fd ? battlefieldAbilities(card.k) : [];
  const printedImage = image && (
    <img
      key={image}
      src={image}
      alt=""
      loading={highResolution ? "eager" : "lazy"}
      decoding={artwork ? "sync" : highResolution ? "async" : undefined}
      data-image-size={imageSource?.size}
      style={artwork && image === artwork.src ? artwork.card.artwork_kind === "full_card" ? { objectFit: "contain" }
        : artworkCropStyle(artwork.card.crop) : undefined}
      onLoad={(event) => { if (event.currentTarget.naturalWidth > 0) setLoadedImage(image); }}
      onError={() => setFailedImages((failed) => failed.includes(image) ? failed : [...failed, image])}
    />
  );
  const stats = currentStats(card, definition);
  const counters = asRecord(card.ctr);
  const loyalty = typeof counters.loyalty === "number" ? counters.loyalty : undefined;
  const otherCounters = Object.entries(counters).filter(([key]) => key !== "loyalty" && key !== "+1/+1");
  const plusCounters = Number(counters["+1/+1"] ?? 0);
  const counterDescription = useId();
  const statDescription = useId();
  const captionCounters = battlefield ? otherCounters.filter(([name]) => name === "lore" || name === "burden") : [];
  const centerCounter = battlefield && otherCounters.find(([name]) => name === "wish");
  const remainingCounters = otherCounters.filter((counter) => counter !== centerCounter && !captionCounters.includes(counter));
  const battlefieldCounters = [
    ...(plusCounters > 0 ? [["+1/+1", plusCounters] as const] : []),
    ...remainingCounters,
  ];
  const describedBattlefieldCounters = [
    ...captionCounters, ...(centerCounter ? [centerCounter] : []), ...battlefieldCounters,
  ];
  const describeCounter = ([name, amount]: readonly [string, JsonValue]) =>
    `${amount} ${name} ${Number(amount) === 1 ? "counter" : "counters"}`;
  const damage = Number(card.dmg ?? 0);
  const [power, toughness] = stats.split("/");
  const { p: temporaryPower, q: temporaryToughness } = asRecord(card.temp_pt);
  const temporaryDescription = [["power", temporaryPower], ["toughness", temporaryToughness]]
    .flatMap(([stat, delta]) => typeof delta === "number" && delta !== 0
      ? [`Temporary ${stat} ${delta > 0 ? "+" : ""}${delta}`] : []);
  const statsDescription = stats ? ["Current power and toughness " + stats, ...temporaryDescription].join(", ") : "";
  const statusDescription = [statsDescription, damage > 0 ? `${damage} damage marked` : ""]
    .filter(Boolean).join(", ");
  const canDrag = interactive && !choice && actions.some(isCardDropAction);
  const actionKinds = new Set(actions.map((action) => action.action));
  const offerCost = !choice && actionable ? cardActionCost(actions) : "";
  const commanderTax = commandZone && showPrintedCost ? Number(card.cmd_tax ?? 0) : 0;
  const printedCost = showPrintedCost ? String(card.m ?? definition?.m ?? "") : "";
  const visibleCost = !battlefield && !commandZone ? offerCost || printedCost : "";
  const actionHint = choice || !actionable ? "" : manualMana
    ? actionKinds.has("undo_mana") ? "Untap" : "Tap"
    : actions.length > 1
      ? "Choose"
      : actionKinds.has("cast")
        ? "Cast"
        : actionKinds.has("activate")
          ? "Activate"
        : "Play";
  const plusBadge = plusCounters > 0 && <span id={counterDescription} className="plus-counters" data-testid="plus-counters"
    aria-label={plusCounters + " +1/+1 counters"}>{plusCounters} × +1/+1</span>;
  const loyaltyBadge = loyalty !== undefined
    && <strong id={loyaltyDescription} aria-label={loyalty + " loyalty"} data-testid="card-current-loyalty"
      className={battlefield ? "battlefield-loyalty" : undefined}>
      {battlefield ? <>
        <i className="ms ms-loyalty-start" aria-hidden="true" data-value={loyalty} />
        <span hidden>{loyalty} loyalty</span>
      </> : <>{loyalty} loyalty</>}
    </strong>;
  const statNumber = (value: string, name: string, delta: JsonValue | undefined) =>
    <span className="battlefield-stat-number" data-stat={name}
      data-direction={typeof delta !== "number" || delta === 0 ? undefined : delta > 0 ? "increase" : "decrease"}
      style={value.length > 3 ? { fontSize: `${3 / value.length}em` } : undefined}>{value}</span>;
  const statsBadge = !battlefield && (stats || loyalty !== undefined || damage > 0) && <div className="card-stats">
    {stats && <strong data-testid="card-current-stats" aria-label={"Current power and toughness " + stats}>{stats}</strong>}
    {loyaltyBadge}
    {damage > 0 && <span className="card-marked-damage" data-testid="card-marked-damage"
      aria-label={damage + " damage marked"} title={damage + " damage marked"}>{damage} <small>dmg</small></span>}
  </div>;
  function activate(keyboard = false) {
    onInspect?.(value);
    hidePreview();
    if (choice) choice.select(keyboard);
    else if (interactive) onIntent?.(actions, value);
    else if (inspectOnActivate) onOpenInspector?.(value);
  }
  function keydown(event: ReactKeyboardEvent<HTMLElement>) {
    if (onOpenInspector && event.key.toLowerCase() === "i" && !event.altKey && !event.ctrlKey && !event.metaKey) {
      event.preventDefault();
      hidePreview();
      onOpenInspector(value);
      return;
    }
    if ((!interactive && !inspectable) || !["Enter", " "].includes(event.key)) return;
    event.preventDefault();
    activate(true);
  }
  return (
    <article
      className={`card-tile${compact ? " compact" : table ? " table-card" : " hand-card"}${battlefield ? " battlefield-card" : ""}${image ? " has-image" : ""}${image && image === loadedImage ? " has-loaded-art" : ""}${card.tap ? " tapped" : ""}${actionable ? " actionable" : ""}${inspectable ? " inspectable" : ""}${manualMana ? " mana-source" : ""}${selected ? " selected-card" : ""}${highlight ? " target-highlight" : ""}${offerCost ? " has-offered-cost" : ""}`}
      role={interactive || inspectable ? "button" : undefined}
      tabIndex={interactive || inspectable ? 0 : undefined}
      aria-label={choice ? `${choice.verb ?? "Select"} ${choice.label ?? cardName(value)}` : actionable
        ? [actions.map((action) => spokenMana(action.label ? actionTitle(action) : `${actionHint} ${cardName(value)}`)).join(" or "), origin].filter(Boolean).join(" · ")
        : interactive || inspectable ? `Inspect ${cardName(value)}` : undefined}
      aria-describedby={[
        maskedStatus ? statusId : "",
        visibleCost || commandZone && showPrintedCost ? costDescription : "",
        (battlefield ? describedBattlefieldCounters.length > 0 : plusCounters > 0) ? counterDescription : "",
        loyalty === undefined ? "" : loyaltyDescription, battlefield && statusDescription ? statDescription : "",
        attachment ? attachmentDescription : "", card.tap && table ? tappedDescription : "",
        attackSource?.description ? attackDescription : "", abilities.length ? abilityDescription : "",
      ].filter(Boolean).join(" ") || undefined}
      aria-pressed={choice?.selected}
      aria-keyshortcuts={onOpenInspector ? "I" : undefined}
      draggable={canDrag || Boolean(attackSource?.enabled)}
      data-card-ref={ref}
      data-zone-offer={origin ? "true" : undefined}
      data-choice-candidate={choice ? "true" : undefined}
      data-tapped={card.tap ? "true" : "false"}
      data-phased-out={battlefield && card.phased_out ? "true" : undefined}
      data-flipped={flipped ? "true" : undefined}
      data-attack-source={attackSource ? "true" : undefined}
      data-staged-attack={attackSource?.staged ? "true" : undefined}
      data-concealed={showFaceStatus && card.n === "?" ? "true" : undefined}
      onClick={() => activate()}
      onKeyDown={keydown}
      onContextMenu={onOpenInspector ? (event) => {
        event.preventDefault();
        hidePreview();
        onOpenInspector(value);
      } : undefined}
      onMouseEnter={(event) => {
        liveInspection.enter(event.currentTarget, "hover");
        if (!liveInspection.channel || choice) onInspect?.(value);
        if (inspectable && previewOnHover && !choice) showPreview(event.currentTarget);
      }}
      onMouseLeave={() => {
        liveInspection.leave("hover");
        hidePreview();
      }}
      onFocus={(event) => {
        liveInspection.enter(event.currentTarget, "focus");
        if (!liveInspection.channel || choice) onInspect?.(value);
        if (inspectable && previewOnHover && !choice) showPreview(event.currentTarget);
      }}
      onBlur={() => {
        liveInspection.leave("focus");
        hidePreview();
      }}
      onPointerDown={(event) => {
        if (canDrag && event.button === 0) onDragCard?.(ref);
      }}
      onDragStart={(event) => {
        if (attackSource) { attackSource.onDragStart(event); return; }
        if (!canDrag) return;
        onDragCard?.(ref);
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("application/x-commander-card", ref);
        event.dataTransfer.setData("text/plain", ref);
      }}
      onDragEnd={(event) => {
        if (attackSource) { attackSource.onDragEnd(); return; }
        const battlefield = document.querySelector<HTMLElement>("[data-own-battlefield='true']");
        const bounds = battlefield?.getBoundingClientRect();
        if (
          canDrag
          && ref
          && bounds
          && event.clientX >= bounds.left
          && event.clientX <= bounds.right
          && event.clientY >= bounds.top
          && event.clientY <= bounds.bottom
        ) {
          onDropCard?.(ref);
        }
        window.setTimeout(() => onDragCard?.(null), 0);
      }}
      onDragOver={attackDrop?.onDragOver}
      onDrop={attackDrop?.onDrop}
    >
      {battlefield ? <div className="battlefield-card-art">
        <div className="battlefield-printed-face" aria-hidden="true">{printedImage}</div>
        {centerCounter && <div className="battlefield-art-counter-area" aria-hidden="true">
          <span className="battlefield-art-counter-marker" data-counter-type={centerCounter[0]} title={describeCounter(centerCounter)}>
            <span className="battlefield-art-counter-name">{centerCounter[0]}</span>
            <span className="battlefield-art-counter-initial">W</span>
            <strong>{String(centerCounter[1])}</strong>
          </span>
        </div>}
        <BattlefieldAbilityBadges abilities={abilities} id={abilityDescription} />
        {card.phased_out && <span className="battlefield-phased-label">Phased out</span>}
      </div> : printedImage ?? (card.kind === "emblem" && <span className="emblem-placeholder" aria-hidden="true">◆</span>)}
      {battlefield && describedBattlefieldCounters.length > 0 && <span hidden id={counterDescription}>
        {describedBattlefieldCounters.map(describeCounter).join(", ")}
      </span>}
      {attackSource?.description && <span hidden id={attackDescription}>{attackSource.description}</span>}
      <div className="card-copy">
        <strong>{cardName(value)}</strong>
        {maskedStatus ? <small id={statusId} className="zone-face-status">{maskedStatus}</small>
          : showFaceStatus && card.fd && card.n !== "?" && <small className="zone-face-status">Face down</small>}
        {attachment && <small id={attachmentDescription} className="attachment-label" title={`Attached to ${attachment}`}>
          <span className="attachment-prefix">Attached to </span>{attachment}
        </small>}
        {allocationDetail && <span>{allocationDetail}</span>}
        {!compact && (card.t ?? definition?.t) && <span>{String(card.t ?? definition?.t)}</span>}
        {!battlefield && otherCounters.length > 0 && <span>{otherCounters.map(([key, amount]) => `${key} ${amount}`).join(" · ")}</span>}
        {Boolean(card.prepared) && <span>PREPARED</span>}
      </div>
      {battlefield ? <>
        {(stats || loyaltyBadge || captionCounters.length > 0) && <div className="battlefield-card-footer">
          {captionCounters.map((counter) => <span key={counter[0]}
            className={counter[0] === "lore" ? "battlefield-lore-badge" : "battlefield-burden-badge"}
            title={describeCounter(counter)} aria-hidden="true">
            {counter[0] === "lore" ? <span className="battlefield-lore-icon" /> : <span>Burden</span>}
            <strong>{String(counter[1])}</strong>
          </span>)}
          {stats ? <strong className="battlefield-current-stats" data-testid="card-current-stats"
            aria-label={statsDescription} title={statsDescription}>
            {statNumber(power, "power", temporaryPower)}
            <span>/</span>
            {statNumber(toughness, "toughness", temporaryToughness)}
          </strong> : loyaltyBadge}
        </div>}
        {stats && loyalty !== undefined && <span hidden id={loyaltyDescription}>{loyalty} loyalty</span>}
        {statusDescription && <span hidden id={statDescription}>{statusDescription}</span>}
      </> : <>{plusBadge}{statsBadge}</>}
      {card.tap && table && <span hidden id={tappedDescription}>Tapped</span>}
      {origin ? <span className="card-origin" title={origin}>{origin}</span> : actionHint && !battlefield && <span className="card-action-hint">{actionHint}</span>}
      {(visibleCost || commandZone && showPrintedCost) && <span id={costDescription} hidden>
        {commandZone ? <>Base cost {spokenMana(printedCost)}
          {commanderTax > 0 && ` · Commander tax ${commanderTax}`}
        </> : spokenMana(visibleCost)}
      </span>}
      {(visibleCost || reserveManaCost) && <span className="card-cost-overlay"
        data-testid={offerCost ? "card-offer-cost" : undefined} aria-hidden="true">
        {visibleCost && <ManaText text={visibleCost} className="mana-cost" />}
      </span>}
      {commandZone && showPrintedCost && <div className="command-price" aria-hidden="true">
        <span className="command-card-cost" title="Base commander cost">
          <ManaText text={printedCost || "—"} className="mana-cost" />
        </span>
        {commanderTax > 0 && <span className="commander-tax" title={`Commander tax +${commanderTax}`}>Tax +{commanderTax}</span>}
      </div>}
      {previewAnchor && <FloatingCardPreview anchor={previewAnchor} value={value} view={view} />}
    </article>
  );
}

function PrintedFacePreload({ url, inspector }: { url: string; inspector: RefObject<HTMLElement | null> }) {
  useEffect(() => {
    const document = inspector.current?.ownerDocument;
    const window = document?.defaultView;
    if (!window) return;
    let image: HTMLImageElement | undefined;
    // A brief dwell lets the visible face start first and avoids warming cards
    // the inspector only passes over.
    const timer = window.setTimeout(() => {
      image = window.document.createElement("img");
      image.fetchPriority = "low";
      image.src = url;
    }, 100);
    return () => {
      window.clearTimeout(timer);
      image?.removeAttribute("src");
    };
  }, [inspector, url]);
  return null;
}

export type CardViewerContents = "both" | "text" | "card";

export function CardInspector({
  value,
  view,
  onExpand,
  expanded = false,
  previewOnly = false, pinnedPreview = false,
  imageSize = "large",
  boardPrint = false,
  artworkWidth,
  showCurrentKeywords = false,
  foldRepeatedKeywords = false,
  scrollable = false,
  activations,
  contents = "both",
  onShowDetails,
}: {
  value: JsonValue | null;
  view: Pick<ProjectedView, "definitions" | "events" | "tokenArt"> & Partial<Pick<ProjectedView, "state">>;
  onExpand?: () => void;
  expanded?: boolean;
  previewOnly?: boolean;
  pinnedPreview?: boolean;
  imageSize?: "large" | "normal";
  boardPrint?: boolean;
  artworkWidth?: 488 | 976;
  showCurrentKeywords?: boolean;
  foldRepeatedKeywords?: boolean;
  scrollable?: boolean;
  activations?: import("./table/inspection/InlineActivation").ActivationControls;
  contents?: CardViewerContents;
  onShowDetails?: () => void;
}) {
  const card = asRecord(value ?? undefined);
  const cid = typeof card.cid === "string" && card.n !== "?" ? card.cid : "";
  const definition = cid ? view.definitions[cid] : undefined;
  const faces = asList(definition?.faces).map(asRecord);
  const projectedFace = Number(card.face ?? 0);
  const identity = showCurrentKeywords ? JSON.stringify([card.id ?? cid, cid, projectedFace, Boolean(card.fd)])
    : `${String(card.id ?? cid)}:${projectedFace}`;
  const [faceChoice, setFaceChoice] = useState<{ identity: string; index: number } | null>(null);
  const [failedImage, setFailedImage] = useState<string | null>(null);
  const [failedBoardPrint, setFailedBoardPrint] = useState<string>();
  const inspector = useRef<HTMLElement>(null);
  const warmOriginal = useOriginalArtworkWarmup();
  const preview = useMatchPreview();
  const faceIndex = faceChoice?.identity === identity ? faceChoice.index : projectedFace;
  const showArt = contents !== "text";
  const { artwork, pending: artworkPending } = useMatchArtwork(showArt ? value : undefined, faceIndex, undefined, artworkWidth ?? (boardPrint ? 976 : 488));
  const themed = artwork && artwork.src !== failedImage ? artwork : undefined;
  const fieldImage = boardPrint && showArt && !artworkPending && faceIndex === projectedFace
    ? visibleCardImageUrl(value ?? undefined, "png", view, 976) : undefined;
  const image = fieldImage && fieldImage !== failedBoardPrint ? fieldImage
    : value == null || !showArt || artworkPending ? undefined
      : cardImageUrl(value, imageSize, faceIndex, { tokenArt: view.tokenArt, preview });
  const hasImage = Boolean(themed || (image && image !== failedImage));
  useLayoutEffect(() => {
    if (scrollable && inspector.current) {
      inspector.current.scrollTop = 0;
      const rules = inspector.current.querySelector(".inspector-text");
      if (rules) rules.scrollTop = 0;
    }
  }, [scrollable, identity, faceIndex, contents]);

  if (!value || !Object.keys(card).length) {
    return (
      <section className={`card-inspector-panel${expanded ? " expanded" : ""}`} data-testid={expanded ? "card-inspector-expanded" : "card-inspector"}>
        <div className="card-inspector-empty">
          <span className="eyebrow">CARD VIEWER</span>
          <strong>Point at a card</strong>
          <p>Hover, focus, or select any visible card to read it here.</p>
        </div>
      </section>
    );
  }

  const face = faces[faceIndex] ?? {};
  const isCurrentFace = faceIndex === projectedFace;
  const name = isCurrentFace ? cardName(value) : String(face.n ?? cardName(value));
  const mana = String((isCurrentFace ? card.m : undefined) ?? face.m ?? definition?.m ?? "");
  const commanderTax = isCurrentFace ? Number(card.cmd_tax ?? 0) : 0;
  const emblem = card.kind === "emblem";
  const emblemEvent = emblem && !card.o ? view.events?.find((event) =>
    event.c === "emblem.create" && event.pub === true && asRecord(event.d).object === card.id) : undefined;
  const emblemRules = asList(asRecord(emblemEvent?.d).abilities).filter((line): line is string => typeof line === "string").join("\n");
  const typeLine = String((isCurrentFace ? card.t : undefined) ?? face.t ?? definition?.t ?? (emblem ? "Emblem" : ""));
  const landscape = hasImage && (!themed || themed.card.artwork_kind === "full_card") && landscapePrint(card, face, definition);
  const seats = isCurrentFace && battleSeats(card, view);
  const visibleRules = showCurrentKeywords ? visibleCardRules(card, definition, faceIndex) : undefined;
  const display = visibleRules?.display ?? {};
  const printed = visibleRules?.printed ?? String(face.o_full ?? face.o ?? definition?.o_full ?? definition?.o ?? "");
  const legacyText = isCurrentFace && card.o !== (face.o ?? definition?.o) ? card.o : undefined;
  const oracle = visibleRules ? visibleRules.oracle || emblemRules || (definition?.o==="" ? "" : "No rules text available.")
    : (card.n === "?" ? "This card’s identity is hidden." :
    String(legacyText ?? (printed || emblemRules || "No rules text available.")));
  const stats = isCurrentFace && (!showCurrentKeywords || /\bCreature\b/.test(typeLine)) ? currentStats(card, definition) : "";
  const showKeywords = isCurrentFace && (showCurrentKeywords || (card.tok && !card.fd && card.n !== "?"));
  const keywords = showKeywords ? faceKeywords(card, definition, effectiveCardKeywords(card, face.k ?? definition?.k)) : undefined;
  const counters = asRecord(card.ctr);
  const temporaryStats = asRecord(card.temp_pt);
  const designations = isCurrentFace ? cardDesignations(card, view.state) : [];
  const changed = isCurrentFace && Boolean(designations.length || card.summoning_sick || card.tap || card.dmg || Object.keys(counters).length
    || Object.keys(temporaryStats).length || Object.keys(display).length
    || card.o && (face.o ?? definition?.o) && card.o !== (face.o ?? definition?.o));

  return (
    <section ref={inspector} className={`card-inspector-panel${expanded ? " expanded" : ""}`}
      tabIndex={scrollable ? 0 : undefined} aria-label={scrollable ? "Card details" : undefined}
      data-viewer-contents={contents !== "both" ? contents : undefined}
      data-testid={pinnedPreview ? "pinned-permanent" : previewOnly ? "hover-card-preview" : expanded ? "card-inspector-expanded" : "card-inspector"}>
      <header>
        <div className="inspector-heading"><strong>{name}</strong>{mana && <ManaText text={mana} className="mana-cost" />}</div>
        {onExpand && (!showCurrentKeywords || !showArt) && <button type="button" className="link-button" onClick={onExpand}>{showCurrentKeywords ? "View card" : "Enlarge"}</button>}
      </header>
      {showArt && <div className="inspector-art" aria-busy={artworkPending || undefined}
        role={onExpand && showCurrentKeywords ? "button" : undefined}
        tabIndex={onExpand && showCurrentKeywords ? 0 : undefined}
        aria-label={onExpand && showCurrentKeywords ? "View " + name : undefined}
        onClick={showCurrentKeywords ? onExpand : undefined}
        onKeyDown={event => {
          if (showCurrentKeywords && onExpand && (event.key === "Enter" || event.key === " ")) {
            event.preventDefault();
            onExpand();
          }
        }}
        data-landscape={landscape || undefined}
        data-flipped={isCurrentFace && card.flip === 1 && !card.fd ? "true" : undefined}>
        {themed ? (
          <ArtworkCardFace key={themed.asset} face={themed.card} src={themed.src} frameSpec={themed.frame}
            onError={() => setFailedImage(themed.src)} />
        ) : image && image !== failedImage ? (
          <img
            key={image}
            src={image}
            alt=""
            onError={() => image === fieldImage ? setFailedBoardPrint(image) : setFailedImage(image)}
          />
        ) : artworkPending ? (
          <div className="artwork-card-face" aria-hidden="true" style={{ visibility: "hidden" }} />
        ) : (
          <div className="inspector-art-fallback">{emblem
            ? <span className="emblem-placeholder" aria-hidden="true">◆</span> : <span>Card art unavailable</span>}</div>
        )}
        {hasImage && showCurrentKeywords && isCurrentFace && <InspectorCardBadges keywords={keywords} counters={counters} stats={stats} damage={card.dmg} />}
      </div>}
      {showArt && !previewOnly && cid && !card.fd && card.tok !== 1 && warmOriginal(value) && faces.map((_, index) => {
        if (index === projectedFace) return null;
        const url = cardImageUrl(value, imageSize, index, { preview });
        return url && <PrintedFacePreload key={url} url={url} inspector={inspector} />;
      })}
      {(!previewOnly || pinnedPreview) && !card.fd && faces.length > 1 && (
        <div className="face-switcher" aria-label="Card faces">
          {faces.map((candidate, index) => (
            <button
              type="button"
              key={`${String(candidate.n ?? index)}-${index}`}
              className={faceIndex === index ? "active" : ""}
              aria-pressed={faceIndex === index}
              onClick={() => { setFaceChoice({ identity, index }); setFailedImage(null); }}
            >
              {String(candidate.n ?? `Face ${index + 1}`)}
            </button>
          ))}
        </div>
      )}
      {contents === "card" && (hasImage || artworkPending) ? <div className="inspector-card-footer">
        {changed && <span>Changed</span>}
        {onShowDetails && <button type="button" className="link-button" onClick={onShowDetails}>Show current details</button>}
      </div> : <div className="inspector-text">
        {showCurrentKeywords && !isCurrentFace && <small>Printed face</small>}
        {typeLine && <small>{typeLine}</small>}
        {seats && <div className="inspector-battle-seats">
          {seats.controller && <span>Controller • Seat {seats.controller}</span>}
          <span>Protector • Seat {seats.protector}</span>
        </div>}
        {commanderTax > 0 && <small>Commander tax +{commanderTax}</small>}
        {!showCurrentKeywords && printingLabel(value) && <small className="printing-label">{printingLabel(value)}</small>}
        <CardDesignations facts={designations} />
        {isCurrentFace && (!previewOnly || pinnedPreview) && <PrintedSides key={identity} card={card}
          state={view.state} hasFaceSwitcher={!card.fd && faces.length > 1} />}
        {isCurrentFace && <CardConditions view={view} stats={stats} sick={card.summoning_sick === 1} damage={card.dmg} damageSources={card.damage_sources} tapped={Boolean(card.tap)}
          counters={counters} temporaryStats={temporaryStats} statDetails={display.stats} compact={previewOnly} />}
        <InspectionRules activations={isCurrentFace ? activations : undefined} key={identity+":"+faceIndex} view={view} display={display}
          oracle={Array.isArray(keywords) && keywords.length && oracle === "No rules text available." && !card.fd ? "" : oracle}
          printed={printed} keywords={keywords} picker={foldRepeatedKeywords}
          baseline={showCurrentKeywords && isCurrentFace ? printedKeywordBaseline(card, definition) : undefined}
          loyalty={/\bPlaneswalker\b/.test(typeLine)} />
      </div>}
    </section>
  );
}

export function FloatingTablePreview({
  anchor, children, point, className = "", fullPrint = false, interactive = false, pinned = false,
}: {
  anchor: HTMLElement;
  children: ReactNode;
  point?: { x: number; y: number };
  interactive?: boolean;
  pinned?: boolean;
  className?: string;
  fullPrint?: boolean;
}) {
  const [position, setPosition] = useState({ left: 0, top: 0, width: 0, maxHeight: 0 });
  const previewRef = useRef<HTMLDivElement>(null);
  const overlay = anchor.closest("dialog[open], [popover]:popover-open");
  const shell = anchor.closest(".game-shell");
  const meridian = shell?.hasAttribute("data-tabletop") ?? false;
  const options = useContext(HoverPreviewContext);
  const mode = pinned && options?.mode === "off" ? "card-and-text" : meridian ? options?.mode : undefined;
  const scale = meridian ? options?.scale ?? 1 : 1;
  useLayoutEffect(() => {
    if (mode === "off") return;
    const window = anchor.ownerDocument.defaultView!;
    const dialog = anchor.closest("dialog:modal");
    const field = shell?.querySelector("#meridian-battlefield");
    const foreground = dialog ?? field;
    const protectedElements = meridian ? (dialog
      ? Array.from(dialog.querySelectorAll("footer, [data-testid='submit-choice']"))
      : [shell?.querySelector("[data-meridian-rail]"), shell?.querySelector("#decision-tray"), overlay]
        .filter((node): node is Element => Boolean(node))) : [];
    let frame = 0;
    function update(next: typeof position) {
      setPosition(current => current.left === next.left && current.top === next.top
        && current.width === next.width && current.maxHeight === next.maxHeight ? current : next);
    }
    function place() {
      frame = 0;
      const bounds = anchor.getBoundingClientRect();
      const viewportHeight = window.innerHeight - 24;
      const contentHeight = previewRef.current?.scrollHeight || viewportHeight;
      if (meridian) {
        const viewport = { left: 12, top: 12, right: window.innerWidth - 12, bottom: window.innerHeight - 12 };
        const safe = foreground ? intersectPreviewBounds(viewport, foreground.getBoundingClientRect()) : viewport;
        const exclusions: PreviewBounds[] = [];
        for (const node of protectedElements) {
          const rect = node.getBoundingClientRect();
          if (rect.width > 0 && rect.height > 0 && window.getComputedStyle(node).visibility === "visible") exclusions.push(rect);
        }
        const preferredWidth = Math.max(180, (fullPrint ? 740 : window.innerHeight > 850 ? 380 : 285) * scale);
        update(placeInspectionPreview(safe, bounds, exclusions, preferredWidth, contentHeight, point)
          ?? { left: 0, top: 0, width: 0, maxHeight: 0 });
        return;
      }
      const width = Math.max(0, Math.min(280, window.innerWidth - 24));
      const height = Math.min(contentHeight, viewportHeight);
      const right = point ? point.x + 16 : bounds.right + 10;
      const left = point ? point.x - width - 16 : bounds.left - width - 10;
      const x = right + width + 12 <= window.innerWidth ? right : left;
      const y = point ? point.y + 14 : bounds.top - 12;
      update({
        left: Math.min(window.innerWidth - width - 12, Math.max(12, x)),
        top: Math.max(12, Math.min(window.innerHeight - height - 12, y)),
        width,
        maxHeight: Math.max(0, viewportHeight),
      });
    }
    function schedulePlacement() {
      if (!frame) frame = window.requestAnimationFrame(place);
    }
    const observer = new ResizeObserver(schedulePlacement);
    if (previewRef.current) observer.observe(previewRef.current);
    if (meridian) {
      observer.observe(anchor);
      if (foreground) observer.observe(foreground);
      for (const node of protectedElements) observer.observe(node);
    }
    place();
    window.addEventListener("resize", schedulePlacement);
    window.addEventListener("scroll", schedulePlacement, true);
    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("resize", schedulePlacement);
      window.removeEventListener("scroll", schedulePlacement, true);
    };
  }, [anchor, point, fullPrint, meridian, shell, overlay, mode, scale]);
  if (mode === "off") return null;
  const style = { ...position, visibility: position.width > 0 ? undefined : "hidden",
    "--floating-preview-room": meridian ? position.maxHeight + "px" : undefined,
    "--floating-preview-scale": meridian ? scale : undefined } as CSSProperties;
  return createPortal(<div ref={previewRef} className={("floating-card-preview " + className).trim()}
    data-full-print={fullPrint || undefined} data-preview-text-first={mode === "text-first" || undefined}
    data-interactive={interactive || undefined} style={style} aria-hidden={interactive ? undefined : true}>
    {children}
  </div>, anchor.closest("dialog[open], [popover]:popover-open") ?? anchor.closest(".game-shell") ?? anchor.ownerDocument.body);
}

export function FloatingCardPreview({ activations, anchor, value, view, fullPrint, showCurrentKeywords, interactive }: {
  activations?: import("./table/inspection/InlineActivation").ActivationControls;
  interactive?: boolean;
  anchor: HTMLElement;
  value: JsonValue;
  view: ProjectedView;
  fullPrint?: boolean;
  showCurrentKeywords?: boolean;
}) {
  return <FloatingTablePreview anchor={anchor} fullPrint={fullPrint} interactive={interactive}>
    <CardInspector activations={activations} value={value} view={view} showCurrentKeywords={showCurrentKeywords} previewOnly
      boardPrint={Boolean(fullPrint && anchor.closest("[data-field-renderer]"))} />
  </FloatingTablePreview>;
}
