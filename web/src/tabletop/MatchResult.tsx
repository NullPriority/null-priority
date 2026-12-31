import { type ReactNode, useContext, useState } from "react";
import { FinalCombat } from "./useFinalCombat";
import type { GameLifecycle } from "../api";
import { CampaignMatchup, campaignLossText, useCampaignDuel } from "../gameSession/CampaignDuel";
import styles from "./finale.module.css";

export type MatchResultDetails = { motion: boolean; turn?: number; step: string; play?: string; actor?: string | null; classic?: boolean };

function Crest({ crowned }: { crowned: boolean }) {
  return <svg className={styles.crest} viewBox="0 0 250 92" aria-hidden="true" fill="none" stroke="currentColor">
    <g transform="translate(125 46)">
      <circle r="38" opacity=".4" />
      <circle r="33" strokeDasharray="1 5.48" />
      <circle r="28" strokeWidth="1.6" />
      {[-1, 1].map(side => <g key={side} transform={`scale(${side} 1)`}>
        <path d="M44 0H114 M70 5H98" opacity=".6" />
        <path d="M87 0l5 -3 5 3 -5 3Z M114 0l3 -3 3 3 -3 3Z" fill="currentColor" />
        <path d="M7 39Q51 40 54 -15" strokeWidth="1.4" />
        <g fill="currentColor" stroke="none">
          <path d="M15 38Q24 38 27 27Q16 29 15 38M23 37Q38 37 40 44Q28 44 23 37" />
          <path d="M31 33Q40 27 36 17Q28 23 31 33M35 31Q47 26 55 32Q44 37 35 31" />
          <path d="M43 23Q50 15 43 5Q38 16 43 23M46 19Q58 18 62 9Q50 9 46 19" />
          <path d="M51 7Q56 -4 47 -11Q46 0 51 7M53 3Q65 -3 64 -13Q54 -10 53 3" />
          <path d="M54 -9Q61 -20 54 -30Q48 -18 54 -9" />
        </g>
      </g>)}
      <path d="M0 -44L4 -38 0 -32 -4 -38Z M0 34L5 39 0 44 -5 39Z" fill="currentColor"/>
      {crowned ? <>
        <path d="M-17 -9L-7 -3 0 -15 7 -3 17 -9 13 7H-13Z" fill="currentColor" strokeLinejoin="round" />
        <path d="M-12 11H12" strokeWidth="2.5" strokeLinecap="round" />
        <path d="M0 -6L3 0 0 5 -3 0Z" stroke="none" fill="#112431" />
      </> : <path d="M0 -18Q2 -2 15 0Q2 2 0 18Q-2 2 -15 0Q-2 -2 0 -18Z" fill="currentColor" />}
    </g>
  </svg>;
}

export function MatchResult({ lifecycle, details, children }: {
  lifecycle: GameLifecycle;
  details?: MatchResultDetails;
  children: ReactNode;
}) {
  const [collapsed, setCollapsed] = useState(false);
  const duel = useCampaignDuel()?.duel;
  const finish = useContext(FinalCombat);
  if (finish) return <button id="match-result" className={"secondary-button " + styles.skip}
    type="button" onClick={finish.skip}>Skip to result</button>;
  const { winner, draw, seat } = lifecycle;
  const win = !draw && !!winner && winner === (duel ? "A" : seat);
  const title = draw ? "The game ended in a draw." : win
    ? <>You win!<small className="stat-accessible"> Seat {winner} wins.</small></>
    : winner ? `Seat ${winner} wins.` : "This match has ended.";
  const tone = draw || !winner ? "draw" : win ? "win" : seat || duel ? "loss" : "watch";
  const heading = duel ? draw ? "Draw" : !winner ? "Duel complete" : win ? "Victory" : "Defeat" : title;
  const play = lifecycle.campaign && details?.actor && details.play
    ? campaignLossText(duel, details.actor, details.play) : details?.play;
  if (!details || details.classic) return <div className="game-over-banner" role="status" data-testid="game-over-banner"
    data-campaign-result={duel ? tone : undefined}>
    <strong>{duel?.objective ?? "Game complete"}</strong><span>{heading}</span>
    {duel && play && <span>{play}</span>}{children}
  </div>;

  const format = lifecycle.practice ? "Practice" : lifecycle.format_profile === "commander_duel" ? "Commander duel"
    : lifecycle.format_profile === "commander_multiplayer" ? "Multiplayer Commander" : "Commander";
  const context = [duel ? null : format, details.turn && `Turn ${details.turn}`, details.step !== "Game setup" && details.step].filter(Boolean);
  const crest = <Crest crowned={tone === "win" || tone === "watch"} />;
  return <div className={styles.finish} data-campaign={!!duel || undefined} data-tone={tone} data-compact={collapsed || undefined} data-motion={details.motion || undefined}>
    <section id="match-result" tabIndex={-1} className={styles.result} data-testid="game-over-banner" aria-label="Match result">
      {!collapsed && (duel ? <CampaignMatchup duel={duel} winner={draw ? null : winner}>{crest}</CampaignMatchup> : crest)}
      <div role="status" className={styles.headline}>
        {!collapsed && <strong>{duel?.objective ?? "Game complete"}</strong>}
        <h2>{heading}</h2>
      </div>
      {!collapsed && <>
        <p className={styles.context}>{context.join(" · ")}</p>
        {play && play.length <= 110 && <p className={styles.play}>{play}</p>}
        {children}
      </>}
      <button type="button" className={styles.toggle} aria-expanded={!collapsed} onClick={() => setCollapsed(value => !value)}>
        {collapsed ? "Show result" : "View final table"}
      </button>
    </section>
  </div>;
}
