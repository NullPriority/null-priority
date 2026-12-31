import type { CSSProperties, MutableRefObject, ReactNode } from "react";
import { CommanderDamage, SeatManaPool } from "../TableStatus";
import { list, record } from "../choices";
import type { TableObjectSelection } from "../PublicActionDraft";
import { OpponentZones } from "./OpponentZones";
import { DungeonCard } from "../DungeonCard";
import { LanePager } from "./LanePager";
import type { ChoiceNavigation } from "./scene/choiceNavigation";
import { defaultFigure, isFigure } from "./motion/figureCatalog";
import type { SeatAvatarObservation } from "./motion/seatAvatarMotion";
import { boardSeatKey, boardWellsKey } from "./useBattlefieldKeyboard";
import type { BoardMotion } from "./motion/planCues";
import { OpponentHand } from "./OpponentHand";
import { stockSleeve, type Sleeve } from "./sleeveArt";
import { laneLabelHeight, type CardPlacement, type LanePlacement, type Rect, type SeatPlacement } from "./scene/boardLayout";
import { position, SeatName } from "./meridianFrameParts";
import { CampaignOpponent, campaignSeatName, useCampaignDuel } from "../gameSession/CampaignDuel";
import styles from "./meridianFrame.module.css";
import feedback from "./seatFeedback.module.css";

export function MeridianSeatSection({
  entry,
  lanes,
  size,
  ownSeat,
  watching,
  preview,
  flat,
  motionEnabled,
  selectingOnBoard,
  captured,
  openingSeats,
  reconnectingSeats,
  combatSelection,
  spellTargets,
  seatObservation,
  boardMotion,
  target,
  sourceSeat,
  sleeves,
  navigation,
  anchors,
  tabIndex,
  wells,
  cardsForLane,
  projectRect,
  cardRect,
  cardAnchor,
  setPage,
  targetSeat,
  openEmotes,
  onKnownHand,
}: {
  entry: SeatPlacement;
  lanes: readonly LanePlacement[];
  size: { width: number; height: number };
  ownSeat: string;
  watching: boolean;
  preview?: boolean;
  flat: boolean;
  motionEnabled: boolean;
  selectingOnBoard?: boolean;
  captured: boolean;
  openingSeats?: readonly string[];
  reconnectingSeats?: readonly string[];
  combatSelection?: TableObjectSelection;
  spellTargets?: readonly string[];
  seatObservation?: SeatAvatarObservation;
  boardMotion?: BoardMotion;
  target?: string;
  sourceSeat?: string;
  sleeves: ReadonlyMap<string, Sleeve>;
  navigation?: ChoiceNavigation;
  anchors: MutableRefObject<Map<string, HTMLButtonElement>>;
  tabIndex: (key: string) => number;
  wells?: readonly CardPlacement[];
  cardsForLane: (laneKey: string) => readonly CardPlacement[] | undefined;
  projectRect: (rect: Rect, height?: number) => Rect;
  cardRect: (row: CardPlacement) => Rect;
  cardAnchor: (row: CardPlacement, style: CSSProperties, interactive?: boolean) => ReactNode;
  setPage: (lane: string, page: number) => void;
  targetSeat?: (seat: string) => void;
  openEmotes?: (anchor: HTMLElement) => void;
  onKnownHand?: (seat: string) => void;
}) {
  const { seat, avatar, header, local, zoneDock, dungeonCard, ...rect } = entry;
  const duel = useCampaignDuel()?.duel;
  const name = duel ? campaignSeatName(duel, seat.id, seat.name) : seat.name;
  const encounter = seat.id === "B" ? duel : undefined;
  const visibleAvatar = projectRect(avatar, 2);
  const visibleHeader = projectRect(header);
  const condensed = visibleHeader.width < 460;
  const caption = duel && condensed ? (encounter ? duel.opponent.short : "You · " + duel.hero.short) : name;
  const seatLabel = <SeatName seat={duel ? { ...seat, name: caption } : seat} emote={seatObservation?.online
    ? seatObservation.emotes?.find(event => event.seat === seat.id) : undefined} />;
  const choosingHand = openingSeats?.includes("pilot:" + seat.id);
  const targetable = combatSelection?.refs.includes(seat.id) === true;
  const spellTarget = spellTargets?.includes(seat.id);
  const avatarCenter = visibleAvatar.y + visibleAvatar.height / 2;
  const headerCenter = visibleHeader.y + visibleHeader.height / 2;
  const hitArea = {
    "--seat-target-left": Math.max(0, visibleHeader.x - visibleAvatar.x) + "px",
    "--seat-avatar-width": visibleAvatar.width + "px",
    "--seat-name-half": Math.max(14, visibleHeader.height / 2) + "px",
    minHeight: visibleAvatar.height + 2 * Math.abs(avatarCenter - headerCenter),
  } as CSSProperties;
  const choice = seatObservation?.figures?.[seat.id];
  const model = isFigure(choice) ? choice : defaultFigure(seat.id);
  const portrait = `url(/assets/figures/${model}.webp)`;
  if (seat.retiring) return <div className={styles.retiringSeat} key={seat.id}
    style={position(rect)} aria-hidden="true" data-retiring-seat={seat.id}>
    {flat && <span className={styles.portrait}
      style={{ ...position(visibleAvatar, rect), backgroundImage: portrait }} />}
    <strong style={{
      left: visibleAvatar.x - rect.x, top: visibleAvatar.y + visibleAvatar.height - rect.y - 4,
      width: visibleAvatar.width,
    }}>Out</strong>
  </div>;
  const label = [`Seat ${seat.id}, ${name}, ${seat.life} life, ${seat.hand} in hand`,
    encounter?.faction, encounter?.objective,
    seat.active ? "Active turn" : "", seat.priority ? "Priority" : "", targetable ? "Eligible combat target" : spellTarget ? "Eligible target" : ""]
    .filter(Boolean).join(", ");
  const permanentCount = Object.values(seat.lanes).reduce((sum, lane) => sum + lane.length, 0);
  const seatKey = boardSeatKey(seat.id);
  const gesture = !watching && !preview && seat.id === ownSeat && !selectingOnBoard && !targetable
    && !combatSelection && !captured && !spellTarget ? openEmotes : undefined;
  return <section className={styles.seat} style={{ ...position(rect), "--seat": seat.accent } as CSSProperties}
    data-seat={seat.id} data-has-priority={seat.priority || undefined} data-local-seat={local || undefined} aria-label={"Seat " + seat.id + ", " + name} data-testid={"player-" + seat.id}>
    <div className={styles.header} style={position(visibleHeader, rect)}>
      <button className={styles.seatName} type="button" style={hitArea}
        onClick={event => {
          if (gesture) gesture(event.currentTarget.querySelector<HTMLElement>("[data-meridian-avatar]") ?? event.currentTarget);
          else targetSeat?.(seat.id);
        }} aria-haspopup={gesture ? "dialog" : undefined}
        data-board-nav-key={seatKey} tabIndex={tabIndex(seatKey)}
        ref={node => { if (node) anchors.current.set(seatKey, node); else anchors.current.delete(seatKey); }}
        aria-label={label} aria-description={[choosingHand && "Choosing hand", seat.counterSummary, gesture && "Table emotes"].filter(Boolean).join(". ") || undefined}
        data-seat-target={seat.id} data-spell-target={spellTarget || undefined} data-combat-choice={targetable ? "available" : undefined}>
        <span aria-hidden="true" className={styles.avatarTarget} data-meridian-avatar={seat.id} data-figure-model={model} data-fan-occluder
          title={gesture ? "Table emotes" : seat.counterSummary || undefined} style={position(visibleAvatar, visibleHeader)}>
          {flat && <span className={styles.portrait} data-avatar-portrait={seat.id}
            style={{ backgroundImage: portrait }} />}
        </span>
        <span data-seat-letter className={styles.seatLetter}>{seat.id}</span>
        {encounter ? <CampaignOpponent duel={encounter} compact={condensed}>{seatLabel}</CampaignOpponent> : seatLabel}
        {choosingHand && <small data-choosing-hand>Choosing hand</small>}
        {seat.priority && <small>◆ Priority</small>}
        {!seat.priority && seat.active && <small>Active turn</small>}
      </button>
      {seat.id !== ownSeat && !preview && <small className={styles.seatConnection} role="status"
        aria-label={"Seat " + seat.id + " connection"}>{reconnectingSeats?.includes(seat.id) ? "Reconnecting" : null}</small>}
      <span className={styles.plinth} data-meridian-plinth data-player-ref={seat.id}
        data-volley-target={seat.id === target || undefined}
        onClick={event => { if (!(event.target as Element).closest("[data-known-hand]")) targetSeat?.(seat.id); }}
        data-stack-source={sourceSeat === seat.id || undefined} style={{
          left: visibleAvatar.x - visibleHeader.x, top: visibleAvatar.y + visibleAvatar.height - visibleHeader.y + 1, width: visibleAvatar.width,
        }}>
        <strong aria-label={`${seat.life} life`}>{seat.life}</strong>
        {watching || ownSeat !== seat.id
          ? <OpponentHand count={seat.hand} seat={seat.id} aiming={Boolean(selectingOnBoard || combatSelection || captured)}
            known={list(record(record(boardMotion?.view.state.players)[seat.id]).known_hand)}
            onKnown={onKnownHand} motion={motionEnabled} image={(sleeves.get(seat.id) ?? stockSleeve("Meridian")).image} />
          : <small aria-label={`${seat.hand} cards in hand`}>{seat.hand} in hand</small>}
      </span>
      {Boolean(seat.playerCounters?.length) && <span className={feedback.playerCounters}
        data-player-counters={seat.id} title={seat.counterSummary} role="group" aria-label="Player counters"
        data-animate={motionEnabled || undefined}>
        {seat.playerCounters!.map(({ kind, amount }) => {
          const counterLabel = `${amount} ${kind} ${amount === 1 ? "counter" : "counters"}`;
          return <span className={feedback.playerCounter} key={kind} data-player-counter={kind}
            role="img" aria-label={counterLabel} title={counterLabel}>
            <span>{kind === "experience" ? "XP" : kind}</span>
            <b key={amount}>{amount}</b>
          </span>;
        })}
      </span>}
      {seat.mana && Object.keys(seat.mana).length > 0 && (
        <SeatManaPool seat={seat.id} pool={seat.mana} detail={seat.manaDetail} compact />
      )}
      {seat.dungeon && !dungeonCard && <DungeonCard seat={seat.id} visit={seat.dungeon} />}
      <CommanderDamage seat={seat.id} value={(seat.damage ?? []).map(entry =>
        ({ cid: entry.ref, owner: entry.seat, n: entry.name, amount: entry.amount }))} />
    </div>
    <span aria-hidden="true" className={styles.faceSocket} data-meridian-face={seat.id}
      style={{
        left: visibleAvatar.x - rect.x + visibleAvatar.width / 2,
        top: visibleAvatar.y - rect.y + visibleAvatar.height * .42,
      }} />
    <div className={styles.battlefield} data-testid={local ? "own-battlefield" : "battlefield-" + seat.id}
      data-own-battlefield={local && Boolean(ownSeat) || undefined} data-permanent-count={permanentCount}>
      {seat.dungeon && dungeonCard && <DungeonCard seat={seat.id} visit={seat.dungeon}
        style={position(projectRect(dungeonCard, 2), rect)} />}
      {lanes.filter(lane => lane.seat === seat.id).map(lane => {
        const caption = projectRect({ ...lane, height: laneLabelHeight(local, lane.width) });
        const compactLane = Boolean(lane.stackedHeader);
        const laneTitle = local && !compactLane && !lane.picker && lane.width >= 140 ? lane.label : lane.label === "Other permanents" ? "Other"
          : lane.label === "Planeswalkers" ? "Walkers"
            : compactLane || lane.label.endsWith(" lands") && lane.width < 180 * Math.max(1, size.width / 1350)
              ? lane.label.replace(/ lands$/, "") : lane.label;
        return <div className={styles.lane} key={lane.picker?.key ?? lane.key} style={position(caption, rect)} aria-label={lane.label} role="group"
          data-narrow-lane={compactLane || undefined} data-lane={lane.key}>
          <header>
            <LanePager lane={lane} caption={laneTitle} payment={navigation?.payment}
              combat={navigation?.combat && (navigation.combat === "block"
                ? local ? "blocker" : "attacker" : local ? "attacker" : "defender")} onPage={setPage} />
          </header>
          {cardsForLane(lane.key)?.map(row => cardAnchor(row, position(cardRect(row), caption)))}
        </div>;
      })}
      {!zoneDock && wells && <div className={styles.localZones} role="group" aria-label={"Seat " + seat.id + " zones"}>
        {wells.map(row => cardAnchor(row, position(cardRect(row), rect)))}
      </div>}
      {zoneDock && <OpponentZones dock={zoneDock} seat={seat.id} origin={rect} project={projectRect}
        renderCard={(row, style) => cardAnchor(row, style, true)} />}
    </div>
  </section>;
}

export { boardWellsKey };
