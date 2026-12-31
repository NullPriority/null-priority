import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { GameLifecycle, PublicGameEvent } from "../api";
import { campaignApi } from "../campaign/api";
import type { CampaignSave, Catalog } from "../campaign/types";
import { cardImageUrl } from "../cardSurface/cardSurfaceArtwork";
import styles from "./campaignDuel.module.css";

type Commander = { name: string; short: string; portrait?: string };
type Duel = {
  objective: string;
  faction: string;
  hero: Commander;
  opponent: Commander;
};
const CampaignDuel = createContext<{ opening: boolean; duel?: Duel } | null>(null);

function commander(catalog: Catalog, id: string | undefined): Commander | undefined {
  const card = id && catalog.cards[id];
  if (!card || !card.name) return;
  return {
    name: card.name,
    short: card.name.split(",")[0],
    portrait: cardImageUrl({ cid: card.id, n: card.name }, "art_crop", 0, { preview: true }) || undefined,
  };
}

function identity(save: CampaignSave, catalog: Catalog): Duel | undefined {
  const active = save.state?.active;
  if (!save.state || !active || (save.state.content_version && catalog.version !== save.state.content_version)) return;
  const enemy = catalog.enemies[active.enemy];
  const hero = commander(catalog, save.state.loadouts[save.state.selected]?.deck.commander);
  const opponent = commander(catalog, enemy?.commander);
  if (!hero || !opponent || !enemy || !active.title) return;
  const site = active.kind === "boss" ? enemy.name : active.town && catalog.towns[active.town]?.name;
  const objective = site && !active.title.includes(site) ? site + " · " + active.title : active.title;
  return { hero, opponent, faction: enemy.name, objective: active.assisted ? objective + " · Assisted" : objective };
}

/** Read the guest's active, allow-listed encounter. Returning to the map owns settlement. */
export function CampaignDuelScope({ gameId, guestId, lifecycle, opening, children }: {
  gameId: string; guestId: string; lifecycle: GameLifecycle | null; opening: boolean; children: ReactNode;
}) {
  const enabled = lifecycle?.campaign && lifecycle.owner && lifecycle.game_id === gameId;
  const scope = enabled ? JSON.stringify([guestId, gameId]) : null;
  const [data, setData] = useState<{ scope: string; duel: Duel }>();
  useEffect(() => {
    if (!scope) return;
    const request = new AbortController();
    const { signal } = request;
    campaignApi.read(signal).then(async save => {
      if (signal.aborted) return;
      // A resumed duel keeps its original roster even after a catalog update.
      const duel = save.game_id === gameId && save.state?.active
        ? identity(save, await campaignApi.catalog(signal, save.state.content_version)) : undefined;
      if (!signal.aborted) setData(duel ? { scope, duel } : undefined);
    }).catch(() => {
      // The ordinary table and return control stay available if the optional identity is offline.
      if (!signal.aborted) setData(undefined);
    });
    return () => request.abort();
  }, [gameId, scope]);
  const value = useMemo(() => scope ? { opening, duel: data?.scope === scope ? data.duel : undefined } : null,
    [scope, opening, data]);
  return <CampaignDuel.Provider value={value}>{children}</CampaignDuel.Provider>;
}

export function useCampaignDuel() {
  return useContext(CampaignDuel);
}

// The campaign contract reserves A for the guest and B for the defending commander.
export function campaignSeatName(duel: Duel, id: string, fallback: string): string {
  if (id === "B") return duel.opponent.name;
  if (id !== "A") return fallback;
  const player = fallback && fallback !== "Seat A" ? fallback : "You";
  return player + " · " + duel.hero.name;
}

export function CampaignObjective({ duel }: { duel: Duel }) {
  return <span data-testid="campaign-duel-objective" className={styles.objective} title={duel.objective}>
    <svg viewBox="0 0 16 18" fill="none" stroke="currentColor" strokeWidth="1.45" aria-hidden="true">
      <path strokeLinecap="round" d="M2 1v16" />
      <path strokeLinejoin="round" d="M2 3c4-4 8 3 12-1v8c-4 4-8-3-12 1Z" fill="currentColor" fillOpacity=".25" />
    </svg>
    <span>{duel.objective}</span>
  </span>;
}

export function CampaignOpponent({ duel, compact, children }: { duel: Duel; compact: boolean; children: ReactNode }) {
  return <span className={styles.challenge} data-condensed={compact || undefined}>
    {children}
    <CampaignObjective duel={duel} />
  </span>;
}

function Portrait({ card, side, winner }: { card: Commander; side: string; winner: boolean }) {
  const [failed, setFailed] = useState(false);
  return <span className={styles.contender} data-winner={winner || undefined} title={card.name}>
    <span className={styles.portrait} aria-hidden="true">
      {card.portrait && !failed
        ? <img src={card.portrait} alt="" onError={() => setFailed(true)} />
        : card.short.charAt(0)}
    </span>
    <b>{card.short}</b>
    <small>{side}</small>
  </span>;
}

export function CampaignMatchup({ duel, winner, children }: {
  duel: Duel; winner: string | null; children: ReactNode;
}) {
  return <div data-testid="campaign-matchup" className={styles.matchup}>
    <Portrait card={duel.hero} side="You" winner={winner === "A"} />
    {children}
    <Portrait card={duel.opponent} side={duel.faction} winner={winner === "B"} />
  </div>;
}

export function campaignLossEvent(event: PublicGameEvent, lifecycle: GameLifecycle): boolean {
  return !lifecycle.draw && !!lifecycle.winner && event.actor !== lifecycle.winner
    && (event.actor === "A" || event.actor === "B") && event.code === "player.eliminated"
    && /^(?:Conceded the game\.|Lost the game after )/.test(event.summary);
}

export function campaignLossText(duel: Duel | undefined, actor: string, reason: string) {
  const rival = duel && duel.hero.short !== duel.opponent.short ? duel.opponent.short : "Your opponent";
  const subject = actor === "A" ? "You" : rival;
  return subject + " " + reason.charAt(0).toLowerCase() + reason.slice(1);
}
