import { useEffect, useState } from "react";
import { api, type DeckPerformance } from "./api";
import "./profile.css";

const number = new Intl.NumberFormat();
const results = (total: number, unit: string, plural = unit + "s") =>
  number.format(total) + " " + (total === 1 ? unit : plural);
const metrics = [
  ["lands_played", "Lands played"],
  ["spells_cast", "Spells cast"],
  ["mana_paid_for_cast_spells", "Mana paid for spells cast"],
  ["spells_cast_precombat_main", "Spells in your first main phase"],
  ["spells_cast_postcombat_main", "Spells in your second main phase"],
  ["spells_cast_on_other_turns", "Spells on other players’ turns"],
  ["cards_drawn_outside_own_draw_step", "Cards drawn outside your draw step"],
  ["damage_dealt", "Damage dealt to players"],
] as const;

export function DeckPerformancePanel({ deckId }: { deckId: string }) {
  const [activity, setActivity] = useState<DeckPerformance>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void api.deckPerformance(deckId, controller.signal).then((next) => {
      if (!controller.signal.aborted) setActivity(next);
    }, () => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => controller.abort();
  }, [deckId, attempt]);

  function refresh() {
    setFailed(false);
    setAttempt((current) => current + 1);
  }

  if (failed) return <section aria-label="Deck performance" className="profile-stat-group">
    <h3>Deck performance</h3>
    <button type="button" className="secondary-button" onClick={refresh}>Retry loading deck performance</button>
  </section>;
  if (!activity) return null;

  const { totals, analyzed_games: analyzed, pending_games: pending, unavailable_games: unavailable } = activity;
  const wins = totals.games_won;
  const draws = totals.games_drawn;
  const hasResults = analyzed > 0 && typeof wins === "number" && typeof draws === "number" && wins + draws <= analyzed;
  const listed = metrics.filter(([key]) => typeof totals[key] === "number");
  return <section aria-label="Deck performance" className="profile-stat-group">
    <h3>Deck performance</h3>
    {analyzed + pending + unavailable === 0 ? <p>No completed games used this saved list.</p> :
      <p>{number.format(analyzed)} completed {analyzed === 1 ? "game" : "games"} analyzed
        {pending > 0 && " · " + number.format(pending) + " pending"}
        {unavailable > 0 && " · " + number.format(unavailable) + " unavailable"}
      </p>}
    {hasResults && <p>{results(wins, "win")} · {results(analyzed - wins - draws, "loss", "losses")} · {results(draws, "draw")}</p>}
    {listed.length > 0 && <dl>{listed.map(([key, label]) => <div key={key}>
      <dt>{label}</dt><dd>{number.format(totals[key])}</dd>
    </div>)}</dl>}
    {pending > 0 && <button type="button" className="secondary-button" onClick={refresh}>Refresh deck performance</button>}
  </section>;
}
