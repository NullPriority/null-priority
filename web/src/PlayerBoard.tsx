import { type CSSProperties, type DragEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { asList, asRecord, cardName, CardTile } from "./CardSurface";
import { CardPages } from "./CardPages";
import { CampaignObjective, useCampaignDuel } from "./gameSession/CampaignDuel";
import { DungeonCard } from "./DungeonCard";
import { dungeonVisit } from "./dungeonVisit";
import { BattlefieldCardPages, sharedBattlefieldPacking } from "./BattlefieldCardPages";
import { type TableZone, ZonePiles } from "./TableZones";
import { CommanderDamage, PlayerCounters, SeatManaPool } from "./TableStatus";
import type { JsonValue, LegalAction } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import type { TableObjectSelection } from "./PublicActionDraft";
import type { BattlefieldAttackDraft } from "./BattlefieldAttacks";

import { BATTLEFIELD_LANES, type BattlefieldLane } from "./tablePreferences";
import { battlefieldStackShape } from "./tablePresentation";
type BattlefieldStack = { key: string; cards: JsonValue[] };
const nonlandLabels = { creatures: "Creatures", support: "Other permanents", planeswalkers: "Planeswalkers" } as const;

export function attachedBattlefieldCards(players: Record<string, JsonValue>) {
  const cards = Object.values(players).flatMap((player) => asList(asRecord(player).bf));
  const refs = new Set(cards.map((card) => asRecord(card).id));
  const byTarget = new Map<string, JsonValue[]>();
  const hiddenFromLanes = new Set<string>();
  for (const card of cards) {
    const { id, at } = asRecord(card);
    if (typeof id !== "string" || typeof at !== "string" || !refs.has(at) || at === id) continue;
    if (!byTarget.has(at)) byTarget.set(at, []);
    byTarget.get(at)!.push(card);
    hiddenFromLanes.add(id);
  }
  const exiledCards = new Map<string, JsonValue>();
  for (const player of Object.values(players)) {
    for (const card of asList(asRecord(player).ex)) {
      const { id, fd, n } = asRecord(card);
      if (typeof id === "string" && !fd && n !== "?") exiledCards.set(id, card);
    }
  }
  for (const source of cards) {
    const { id, linked_exile } = asRecord(source);
    if (typeof id !== "string" || !Array.isArray(linked_exile)) continue;
    const held = linked_exile.flatMap((ref) => {
      const card = typeof ref === "string" ? exiledCards.get(ref) : undefined;
      return card === undefined ? [] : [card];
    });
    if (held.length) byTarget.set(id, [...(byTarget.get(id) ?? []), ...held]);
  }
  const byHost = new Map<string, JsonValue[]>();
  const placed = new Set<string>();
  for (const [target, attached] of byTarget) {
    if (hiddenFromLanes.has(target)) continue;
    const children = [...attached];
    const cardsBelow = [];
    while (children.length > 0) {
      const card = children.pop()!;
      const ref = String(asRecord(card).id);
      if (placed.has(ref)) continue;
      placed.add(ref);
      cardsBelow.push(card);
      for (const child of byTarget.get(ref) ?? []) children.push(child);
    }
    byHost.set(target, cardsBelow);
  }
  for (const ref of hiddenFromLanes) if (!placed.has(ref)) hiddenFromLanes.delete(ref);
  return { byTarget: byHost, hiddenFromLanes, exiledCards };
}

export function PlayerBoard({
  seat,
  player,
  active,
  priority,
  mine,
  hidden,
  reconnecting, windowLinks,
  view,
  labelFor,
  cardActions,
  attachments,
  onCardIntent,
  onManaIntent,
  onInspectCard,
  onOpenInspector,
  highlightedTargets,
  combatPriorityRefs,
  selection,
  attack,
  selectedCardRef,
  onOpenZone,
  dropEnabled,
  onCardDrop,
  onCardDrag,
  getDraggedCard,
  dragRelease,
  battlefieldScale = 1,
  battlefieldLaneScale,
}: {
  seat: string;
  player: Record<string, JsonValue>;
  active: boolean;
  priority: boolean;
  mine: boolean;
  hidden: boolean;
  reconnecting?: boolean;
  windowLinks?: React.ReactNode;
  view: ProjectedView;
  labelFor: (ref: string) => string;
  cardActions: LegalAction[];
  attachments: ReturnType<typeof attachedBattlefieldCards>;
  onCardIntent?: (actions: LegalAction[], card: JsonValue) => void;
  onManaIntent?: (actions: LegalAction[], card: JsonValue) => void;
  onInspectCard: (card: JsonValue) => void;
  onOpenInspector?: (card: JsonValue) => void;
  highlightedTargets: string[];
  combatPriorityRefs?: ReadonlySet<string>;
  battlefieldScale?: number;
  battlefieldLaneScale?: Partial<Record<BattlefieldLane, number>>;
  selection?: TableObjectSelection | null;
  attack?: BattlefieldAttackDraft | null;
  selectedCardRef: string;
  onOpenZone?: (seat: string, zone: TableZone) => void;
  dropEnabled: boolean;
  onCardDrop?: (cardRef: string) => void;
  onCardDrag?: (cardRef: string | null) => void;
  getDraggedCard: () => string;
  dragRelease: number;
}) {
  const [dragActive, setDragActive] = useState(false);
  const duel = useCampaignDuel()?.duel;
  const [arranging, setArranging] = useState(false);
  const [arrangement, setArrangement] = useState<string[]>([]);
  const [laneOverrides, setLaneOverrides] = useState<Record<string, BattlefieldLane>>({});
  const [expandedGroup, setExpandedGroup] = useState("");
  useEffect(() => setDragActive(false), [dragRelease]);
  const battlefield = useMemo(() => asList(player.bf), [player.bf]);
  const battlefieldRefs = useMemo(() => battlefield.map((card) => String(asRecord(card).id ?? "")).join(","), [battlefield]);
  const battlefieldRef = useRef<HTMLDivElement>(null);
  const [sharedSpace, setSharedSpace] = useState({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const field = battlefieldRef.current;
    const window = field?.ownerDocument.defaultView;
    if (!field || !window) return;
    function measure() {
      if (!field || !window) return;
      const css = window.getComputedStyle(field);
      const number = (value: string) => Number.parseFloat(value) || 0;
      const width = Math.floor(field.clientWidth - number(css.paddingLeft) - number(css.paddingRight));
      const height = Math.floor(field.clientHeight - number(css.paddingTop) - number(css.paddingBottom));
      const next = window.innerWidth >= 1160 && window.innerHeight >= 650 && width >= 850 ? { width, height } : { width: 0, height: 0 };
      setSharedSpace((previous) => previous.width === next.width && previous.height === next.height ? previous : next);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(field);
    window.addEventListener("resize", measure);
    measure();
    return () => { observer.disconnect(); window.removeEventListener("resize", measure); };
  }, []);
  useEffect(() => {
    const current = new Set(battlefieldRefs.split(","));
    setArrangement((prior) => {
      const retained = prior.filter((ref) => current.has(ref));
      return prior.length === retained.length ? prior : retained;
    });
    setLaneOverrides((prior) => Object.keys(prior).some((ref) => !current.has(ref))
      ? Object.fromEntries(Object.entries(prior).filter(([ref]) => current.has(ref))) : prior);
  }, [battlefieldRefs]);
  const groups = useMemo(() => {
    const result: Record<BattlefieldLane, JsonValue[]> = { creatures: [], planeswalkers: [], support: [], lands: [] };
    const positions = new Map(arrangement.map((ref, index) => [ref, index]));
    const ranks = new Map<JsonValue, number>();
    const landMana = new Map<JsonValue, string>();
    for (const card of battlefield) {
      const data = asRecord(card);
      const ref = String(data.id ?? "");
      if (attachments.hiddenFromLanes.has(ref)) continue;
      const definition = view.definitions[String(data.cid ?? "")];
      const types = String(data.t ?? definition?.t ?? "").split(" — ")[0].split(" ");
      const group = laneOverrides[ref] ?? (types.includes("Planeswalker") ? "planeswalkers"
        : types.includes("Creature") ? "creatures" : types.includes("Land") ? "lands" : "support");
      ranks.set(card, positions.get(ref) ?? Number.MAX_SAFE_INTEGER);
      if (group === "lands") landMana.set(card, [...new Set(asList(definition?.produced_mana).map(String))].sort().join(","));
      result[group].push(card);
    }
    for (const [groupName, group] of Object.entries(result)) group.sort((left, right) =>
      (!arranging ? Number(combatPriorityRefs?.has(String(asRecord(right).id)) ?? false)
        - Number(combatPriorityRefs?.has(String(asRecord(left).id)) ?? false) : 0)
      || ranks.get(left)! - ranks.get(right)! || (groupName === "lands"
        ? (landMana.get(left) ?? "").localeCompare(landMana.get(right) ?? "") : 0));
    return result;
  }, [arrangement, arranging, attachments, battlefield, combatPriorityRefs, laneOverrides, view.definitions]);
  const actionsByRef = new Map<string, LegalAction[]>();
  for (const action of cardActions) {
    const ref = String(action.card ?? action.source ?? "");
    if (!actionsByRef.has(ref)) actionsByRef.set(ref, []);
    actionsByRef.get(ref)!.push(action);
  }
  const command = asList(player.cmd);
  const mana = asRecord(player.mana);
  const landPlays = Number(player.lands ?? 0);
  const selectableRefs = useMemo(() => new Set(selection?.refs), [selection?.refs]);
  const highlighted = useMemo(() => new Set(highlightedTargets), [highlightedTargets]);
  const groupedLanes = useMemo(() => Object.fromEntries(Object.entries(groups).map(([group, cards]) => {
    const stacks = new Map<string, BattlefieldStack>();
    const copiesByShape = new Map<string, number>();
    for (const card of cards) {
      const row = asRecord(card);
      const ref = String(row.id);
      const canStack = !arranging && row.cid && row.n !== "?" && (row.tok || group === "lands")
        && !row.fd && !row.cmd && !row.at && !row.atk && !row.ctr && !row.dmg && !row.phased_out
        && !attachments.byTarget.has(ref)
        && !combatPriorityRefs?.has(ref) && !selectableRefs.has(ref) && !highlighted.has(ref) && selectedCardRef !== ref
        && !(attack?.actor === seat && attack.isSource(ref)) && !attack?.isTarget(ref);
      const shape = canStack ? battlefieldStackShape(row) : ref;
      // A stack of identical permanents can split into a tapped and an untapped stack.
      copiesByShape.set(shape, (copiesByShape.get(shape) ?? 0) + 1);
      const key = canStack ? JSON.stringify([shape, Boolean(row.tap)]) : ref;
      if (!stacks.has(key)) stacks.set(key, { key, cards: [] });
      stacks.get(key)!.cards.push(card);
    }
    const capacity = [...copiesByShape.values()].reduce((count, copies) => count + Math.min(copies, 2), 0);
    return [group, { stacks, capacity }];
  })) as Record<BattlefieldLane, { stacks: Map<string, BattlefieldStack>; capacity: number }>,
  [arranging, attack, attachments, combatPriorityRefs, groups, highlighted, seat, selectedCardRef, selectableRefs]);
  const isZoneTarget = (cards: JsonValue[]) => cards.some((card) => {
    const ref = String(asRecord(card).id ?? "");
    return selection?.refs.includes(ref) || highlighted.has(ref);
  });
  function moveInRow(row: JsonValue[], index: number, offset: number) {
    const refs = row.map((card) => String(asRecord(card).id));
    const to = index + offset;
    if (to < 0 || to >= refs.length) return;
    [refs[index], refs[to]] = [refs[to], refs[index]];
    setArrangement((prior) => [...prior.filter((ref) => !refs.includes(ref)), ...refs]);
  }
  function attackProps(ref: string) {
    if (!attack) return {};
    const source = attack.actor === seat && attack.isSource(ref);
    const staged = source && Object.hasOwn(attack.staged, ref);
    const defender = attack.staged[ref];
    return {
      attackDrop: attack.dropHandlers(ref),
      attackSource: source ? {
        description: staged ? defender ? `Staged to attack ${labelFor(defender)}` : "Staged. Choose a defender." : "",
        enabled: attack.enabled,
        staged,
        onDragStart: (event: DragEvent<HTMLElement>) => attack.startDrag(ref, event),
        onDragEnd: attack.finishDrag,
      } : undefined,
      choice: source && attack.enabled ? { verb: "Stage attacker", selected: staged, select: (keyboard?: boolean) => attack.choose(ref, keyboard) }
        : attack.canChooseTarget(ref) ? { verb: "Attack", selected: false, select: () => attack.assignTo(ref) }
          : undefined,
    };
  }

  function permanent(card: JsonValue, index: number, row: JsonValue[], group: BattlefieldLane,
    stack: BattlefieldStack) {
    const data = asRecord(card);
    const ref = String(data.id ?? "");
    const attached = typeof data.at === "string" && data.at ? labelFor(data.at) : "";
    const actions = !arranging && !selection ? actionsByRef.get(ref) ?? [] : [];
    const manaOnly = actions.length > 0 && actions.every((action) =>
      action.mana_ability === true || action.action === "undo_mana");
    const attachedCards = attachments.byTarget.get(ref) ?? [];
    const combat = attackProps(ref);
    return <div className={`battlefield-card-slot${attachedCards.length ? " has-attached-cards" : ""}${stack.cards.length > 1 ? " stacked-cards" : ""}`}
      key={ref}>
      <CardTile value={card} view={view} table="battlefield" actions={actions} onOpenInspector={onOpenInspector}
        showPrintedCost={false}
        inspectOnActivate={!selection && !arranging}
        attachment={attached}
        onIntent={arranging || selection ? undefined : manaOnly ? onManaIntent : onCardIntent} onInspect={onInspectCard}
        manualMana={manaOnly} selected={selectedCardRef === ref || selection?.selected.includes(ref)}
        explainUnavailable={mine && !arranging && !selection}
        attackSource={combat.attackSource} attackDrop={combat.attackDrop}
        choice={combat.choice ?? (selection?.refs.includes(ref) ? { selected: selection.selected.includes(ref), select: () => selection.select(ref) } : undefined)}
        highlight={highlightedTargets.includes(ref) || attack?.highlights(ref)} />
      {stack.cards.length > 1 && <button type="button" className="battlefield-stack-count"
        aria-label={`Show all ${stack.cards.length} ${cardName(card)} cards`}
        onClick={() => setExpandedGroup(stack.key)}>×{stack.cards.length.toLocaleString()}</button>}
      {attachedCards.length > 0 && <div className="attachment-rail">
        <span className="attachment-connector" aria-hidden="true" />
        <div className="permanent-attachments" role="group" aria-label={attachedCards.some((item) => attachments.exiledCards.has(String(asRecord(item).id)))
          ? `Cards associated with ${cardName(card)}` : `Attached to ${cardName(card)}`}>
          {attachedCards.map((attachment) => {
            const attachedRef = String(asRecord(attachment).id);
            const available = !selection && !arranging ? actionsByRef.get(attachedRef) ?? [] : [];
            const manaOnly = available.length > 0 && available.every((action) =>
              action.mana_ability === true || action.action === "undo_mana");
            if (attachments.exiledCards.has(attachedRef)) {
              return <div key={attachedRef} className="linked-exile-card">
                <CardTile value={attachment} view={view} compact showPrintedCost={false} onInspect={onInspectCard}
                  onOpenInspector={onOpenInspector} inspectOnActivate />
                <small>Exiled</small>
              </div>;
            }
            const combat = attackProps(attachedRef);
            return <CardTile key={attachedRef} value={attachment} view={view} compact showPrintedCost={false}
              attachment={cardName(card)} highlight={highlighted.has(attachedRef) || attack?.highlights(attachedRef)} selected={selectedCardRef === attachedRef}
              actions={available} manualMana={manaOnly} onIntent={onCardIntent} onOpenInspector={onOpenInspector}
              onInspect={onInspectCard} inspectOnActivate
              attackSource={combat.attackSource} attackDrop={combat.attackDrop}
              choice={combat.choice ?? (selection?.refs.includes(attachedRef) ? {
                selected: selection.selected.includes(attachedRef), select: () => selection.select(attachedRef),
              } : undefined)} />;
          })}
        </div>
      </div>}
      {arranging && !selection
        ? <div className="layout-moves">
          <button type="button" className="link-button" disabled={index === 0}
            aria-label={`Move ${cardName(card)} earlier`} onClick={() => moveInRow(row, index, -1)}>←</button>
          <button type="button" className="link-button" disabled={index === row.length - 1}
            aria-label={`Move ${cardName(card)} later`} onClick={() => moveInRow(row, index, 1)}>→</button>
          <select aria-label={`Lane for ${cardName(card)}`} value={group}
            onChange={(event) => setLaneOverrides((prior) => ({ ...prior, [ref]: event.target.value as BattlefieldLane }))}>
            {BATTLEFIELD_LANES.map(([lane, label]) => <option key={lane} value={lane}>{label}</option>)}
          </select>
        </div>
        : null}
    </div>;
  }
  const nonlandLanes = (["creatures", "support", "planeswalkers"] as const).filter((group) => groupedLanes[group].capacity > 0);
  const combineLanes = nonlandLanes.length > 0 && (mine || sharedSpace.width > 0);
  const hasLands = groups.lands.length > 0;
  const inlineLands = combineLanes && hasLands && sharedSpace.width > 0 && sharedSpace.height < 132;
  const columns: BattlefieldLane[] = inlineLands
    ? mine ? [...nonlandLanes, "lands"] : ["lands", ...nonlandLanes]
    : nonlandLanes;
  const preferHeight = (group: BattlefieldLane) => 190
    * battlefieldScale * (battlefieldLaneScale?.[group] ?? 1);
  const reserved = combineLanes && sharedSpace.width > 0 && !expandedGroup ? sharedBattlefieldPacking(columns.map((group) => ({
    id: group, label: group === "lands" ? "Lands" : nonlandLabels[group], preferredHeight: preferHeight(group),
    count: groupedLanes[group].capacity,
    attachments: groups[group].filter((card) => attachments.byTarget.has(String(asRecord(card).id))).length,
  })), sharedSpace.width, sharedSpace.height, hasLands && !inlineLands) : undefined;
  const laneColumns = columns.map((group) => reserved
    ? `${reserved.get(group)!.width}px`
    : `minmax(112px, ${groupedLanes[group].capacity * (battlefieldLaneScale?.[group] ?? 1)}fr)`).join(" ");

  function lane(group: keyof typeof groups, label: string) {
    const cards = groups[group];
    const { stacks, capacity } = groupedLanes[group];
    const combatFocus = cards.filter((card) => combatPriorityRefs?.has(String(asRecord(card).id)))
      .map((card) => String(asRecord(card).id)).join(",");
    const expanded = combatFocus ? undefined : stacks.get(expandedGroup);
    const items = expanded ? expanded.cards.map((card) => ({ key: String(asRecord(card).id), cards: [card] })) : [...stacks.values()];
    const hasAttachmentRails = cards.some((card) => attachments.byTarget.has(String(asRecord(card).id ?? "")));
    const rows = Math.min(3, Math.ceil(Math.max(1, items.length) / 5));
    const attackable = group === "creatures" || group === "planeswalkers";
    const laneWeight = attackable ? 2.35 + rows * 0.4
      : group === "lands" ? 0.82 + rows * 0.15 : 1.1 + rows * 0.19;
    const heading = expanded
      ? <button type="button" className="link-button" onClick={() => setExpandedGroup("")}>Back to {label.toLowerCase()}</button>
      : <span className="battlefield-lane-label">
          {group === "support" ? <><span className="support-lane-full">{label}</span>
            <span className="support-lane-short" aria-hidden="true">Other</span></> : label}
        </span>;
    const style = { "--battlefield-default-lane-weight": laneWeight } as CSSProperties;
    const trackClass = `battlefield-row battlefield-${group}${hasAttachmentRails ? " has-attachment-rails" : ""}`;
    function representative(stack: BattlefieldStack) {
      return (actionsByRef.size > 0 && !selection
        ? stack.cards.find((card) => actionsByRef.has(String(asRecord(card).id))) : undefined) ?? stack.cards[0];
    }
    function render(stack: BattlefieldStack, index: number) {
      return permanent(representative(stack), index, cards, group, stack);
    }
    if (cards.length === 0) return null;
    if (group === "lands") {
      const landSlots = mine && !expanded ? capacity : items.length;
      return <div className="card-pages battlefield-lane lane-lands" role="group" aria-label={label} style={style}>
        <div className="card-page-heading">{heading}</div>
        <div className={`card-page-track ${trackClass} battlefield-land-grid`} style={{
          "--land-card-count": landSlots,
          "--land-card-gaps": Math.max(0, landSlots - 1),
          "--land-width-weight": mine ? landSlots : items.reduce((weight, stack) => weight
            + (stack.cards.some((card) => Boolean(asRecord(card).tap)) ? 1 : 63 / 88), 0),
        } as CSSProperties}>{items.map(render)}</div>
      </div>;
    }
    return <BattlefieldCardPages key={group} items={items} label={label} heading={heading} className={`battlefield-lane lane-${group}`}
      footprints={items.map((stack) => {
        const card = asRecord(representative(stack));
        const ref = String(card.id);
        const staged = attack?.actor === seat && attack.isSource(ref) && Object.hasOwn(attack.staged, ref);
        return { tapped: Boolean(card.tap || staged), attached: attachments.byTarget.has(ref) };
      })}
      preferredHeight={preferHeight(group)} reserved={reserved?.get(group)} reserveTapWidth={Boolean(combineLanes && sharedSpace.width)}
      style={style} trackClassName={trackClass} focusKey={combatFocus} render={render} />;
  }
  const lands = lane("lands", "Lands");
  const dungeon = dungeonVisit(player);
  return (
    <article className={`player-board${active ? " active-player" : ""}${priority ? " has-priority" : ""}${mine ? " own-board" : ""}`}
      hidden={hidden} data-seat={seat} data-testid={`player-${seat}`}
      data-attack-target={attack?.highlights(seat)} {...attack?.dropHandlers(seat)}>
      <header>
        <span className="seat-letter small">{seat}</span>
        <div className="player-name">
          <strong>{duel ? (seat === "B" ? duel.opponent.name : duel.hero.name) : "Seat " + seat}</strong>
          {duel && seat === "B" && <CampaignObjective duel={duel} />}
          {mine && <span className="you-chip">You</span>}
          {reconnecting && !mine && Number(player.in ?? 1) !== 0 && <small role="status">Reconnecting</small>}
          <CommanderDamage seat={seat} value={player.cmd_dmg ?? []} />
          <PlayerCounters value={player.counters} poison={player.poison} energy={player.energy} />
          <small>{String(player.hand_n ?? 0)} in hand</small>
          {!mine && onOpenZone && asList(player.known_hand).length > 0 && <button type="button" className="link-button"
            aria-label={`View revealed cards in Seat ${seat}'s hand`} onClick={() => onOpenZone(seat, "known_hand")}>
            Revealed hand
          </button>}
          {dungeon && <DungeonCard seat={seat} visit={dungeon} />}
          {windowLinks}
        </div>
        {attack?.canChooseTarget(seat) ? <button type="button" className="life player-selection" data-player-ref={seat}
          aria-label={`Attack Seat ${seat} on the battlefield`} onClick={() => attack.assignTo(seat)}>
          <span>{String(player.life ?? 0)}</span><small>Attack</small>
        </button> : selection?.refs.includes(seat) ? <button type="button" className="life player-selection" data-player-ref={seat}
          aria-label={`Select Seat ${seat}, ${String(player.life ?? 0)} life`} aria-pressed={selection.selected.includes(seat)}
          onClick={() => selection.select(seat)}><span>{String(player.life ?? 0)}</span><small>LIFE</small></button>
          : <div className={`life${highlightedTargets.includes(seat) ? " target-highlight" : ""}`} data-player-ref={seat} aria-label={`${String(player.life ?? 0)} life`}><span>{String(player.life ?? 0)}</span><small>Life</small></div>}
      </header>
      {(active || priority) && <div className="turn-flags" aria-label={`Seat ${seat} turn status`}>{active && <span className="active-flag"><span aria-hidden="true">▶</span> Active turn</span>}{priority && <span className="priority-flag"><span aria-hidden="true">◎</span> Priority</span>}</div>}
      <div className={`card-strip command-zone${isZoneTarget(command) ? " zone-target" : ""}`} data-target-zone={`${seat}-cmd`} aria-label={`Seat ${seat} command zone`}>
        <CardPages items={command} label="Command zone" layout="column" trackClassName="command-cards"
          heading={<span className="command-zone-label">Command zone</span>}
          render={(card, index) => {
        const ref = String(asRecord(card).id ?? "");
        const actions = mine && !selection ? actionsByRef.get(ref) ?? [] : [];
        return <CardTile key={ref || index} value={card} view={view} compact actions={actions}
          commandZone showPrintedCost onOpenInspector={onOpenInspector} inspectOnActivate={false}
          onIntent={onCardIntent} onInspect={onInspectCard} onDragCard={onCardDrag} onDropCard={onCardDrop}
          selected={selectedCardRef === ref || selection?.selected.includes(ref)} explainUnavailable={mine && !selection}
          highlight={highlightedTargets.includes(ref)}
          choice={selection?.refs.includes(ref) ? { selected: selection.selected.includes(ref), select: () => selection.select(ref) } : undefined} />;
      }} />
        {!command.length && <em>Empty</em>}
      </div>
      <div
        ref={battlefieldRef}
        className={`card-strip battlefield${mine && dropEnabled ? " drop-target" : ""}${dragActive ? " drag-active" : ""}`}
        data-testid={mine ? "own-battlefield" : undefined}
        data-own-battlefield={mine ? "true" : undefined}
        data-permanent-count={battlefield.length}
        onDragOver={(event) => {
          if (!mine || !dropEnabled) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
        }}
        onDragEnter={(event) => {
          if (!mine || !dropEnabled) return;
          event.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={(event) => {
          if (event.relatedTarget && event.currentTarget.contains(event.relatedTarget as Node)) return;
          setDragActive(false);
        }}
        onDrop={(event: DragEvent<HTMLDivElement>) => {
          if (!mine || !dropEnabled) return;
          event.preventDefault();
          setDragActive(false);
          const ref = event.dataTransfer.getData("application/x-commander-card") || event.dataTransfer.getData("text/plain") || getDraggedCard();
          if (ref) onCardDrop?.(ref);
        }}
        onPointerUp={(event) => {
          if (!mine || !dropEnabled || event.button !== 0) return;
          const ref = getDraggedCard();
          if (ref) onCardDrop?.(ref);
        }}
      >
        {battlefield.length ? <div className="battlefield-lanes" data-lane-layout={combineLanes ? "combined" : undefined}
          data-reserved-battlefield={reserved ? "true" : undefined} data-inline-lands={inlineLands || undefined}
          style={combineLanes ? {
            "--combined-lane-columns": reserved ? laneColumns + " minmax(0, 1fr)" : laneColumns,
            ...(reserved ? { "--combined-lane-height": `${Math.max(...Array.from(reserved.values(), (lane) => lane.blockSize))}px` } : {}),
          } as CSSProperties : undefined}>
          {!mine && lands}
          {combineLanes ? nonlandLanes.map((group) => lane(group, nonlandLabels[group])) : <>
            {lane("creatures", nonlandLabels.creatures)}
            {lane("planeswalkers", nonlandLabels.planeswalkers)}
            {lane("support", nonlandLabels.support)}
          </>}
          {mine && lands}
        </div> : <em>{mine && dropEnabled ? "Drop a playable card here" : "Empty battlefield"}</em>}
      </div>
      <footer className="zone-summary">
        {!mine && onOpenZone && <ZonePiles seat={seat} player={player} view={view} hidden={hidden} selection={selection}
          highlightedTargets={highlightedTargets} onOpen={onOpenZone} />}
        {(mine || (active && landPlays > 0)) && <span>Land plays left <strong>{landPlays}</strong></span>}
        {!mine && Object.keys(mana).length > 0 && (
          <SeatManaPool
            seat={seat}
            pool={player.mana}
            detail={Array.isArray(player.mana_detail) ? (player.mana_detail as unknown as import("./generated/protocol").PublicManaLot[]) : undefined}
            compact
          />
        )}
        {mine && <button type="button" className="link-button" aria-pressed={arranging} disabled={Boolean(selection)}
          onClick={() => setArranging((active) => !active)}>{arranging ? "Done arranging" : "Arrange"}</button>}
        {mine && (arranging || arrangement.length > 0 || Object.keys(laneOverrides).length > 0) && <button type="button" className="link-button"
          onClick={() => { setArrangement([]); setLaneOverrides({}); }}>Reset layout</button>}
      </footer>
    </article>
  );
}
