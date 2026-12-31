import type { ProfileActivity } from "./api";
import "./profile.css";

const number = new Intl.NumberFormat();
const sections = [
  { title: "Combat", stats: [
    ["damage_dealt", "Damage dealt"], ["damage_received", "Damage received"],
    ["combat_damage_dealt", "Combat damage dealt"], ["combat_damage_received", "Combat damage received"],
    ["commander_damage_dealt", "Commander damage dealt"], ["commander_damage_received", "Commander damage received"],
    ["attack_declarations", "Attack declarations"], ["block_declarations", "Block declarations"],
    ["creatures_declared_attacking", "Creatures declared attacking"], ["creatures_declared_blocking", "Creatures declared blocking"],
    ["damage_prevented", "Incoming damage prevented"], ["battle_damage_dealt", "Damage dealt to battles"],
  ] },
  { title: "Spells", stats: [
    ["spells_cast", "Spells cast"], ["commander_casts", "Commanders cast"], ["creatures_cast", "Creatures cast"],
    ["mana_paid_for_cast_spells", "Mana paid for spells cast"],
    ["spells_cast_from_hand", "Spells cast from hand"], ["spells_cast_from_graveyard", "Spells cast from graveyard"],
    ["spells_cast_from_exile", "Spells cast from exile"], ["spells_cast_from_library", "Spells cast from library"],
    ["stack_copies", "Recorded stack copies"],
  ] },
  { title: "Board", stats: [
    ["lands_played", "Lands played"], ["tokens_created", "Tokens created"],
    ["abilities_activated", "Abilities activated"], ["mana_abilities_activated", "Mana abilities activated"],
    ["battle_protector_assignments", "Times assigned as battle protector"],
  ] },
  { title: "Turn timing", stats: [
    ["spells_cast_precombat_main", "Spells in your first main phase"],
    ["spells_cast_postcombat_main", "Spells in your second main phase"],
    ["spells_cast_on_other_turns", "Spells on other players’ turns"],
    ["cards_drawn_in_own_draw_step", "Cards drawn in your draw step"],
    ["cards_drawn_outside_own_draw_step", "Cards drawn outside your draw step"],
  ] },
  { title: "Play", stats: [
    ["turns_played", "Turns played"], ["extra_turns_played", "Extra turns played"], ["cards_drawn", "Cards drawn"],
    ["mulligans_taken", "Mulligans taken"], ["opening_cards_bottomed", "Opening cards put on bottom"], ["concessions", "Concessions"],
    ["life_gained_by_logged_effects", "Life gained from logged effects"],
    ["life_lost_by_logged_effects", "Life lost from logged effects"],
  ] },
];

export function ProfileActivityView({ activity, checking, onCheckMore }: {
  activity: ProfileActivity;
  checking?: boolean;
  onCheckMore?: () => void;
}) {
  const { analyzed_games, pending_games, unavailable_games, progression, totals } = activity;
  const { level, xp, level_start_xp, next_level_xp } = progression;
  const levelRange = next_level_xp - level_start_xp;
  return <>
    <section className="profile-progression" aria-labelledby="profile-progression-title">
      <div>
        <h3 id="profile-progression-title">Progression</h3>
        <strong>Level {number.format(level)}</strong>
      </div>
      <div>
        <p>{number.format(xp)} XP</p>
        {levelRange > 0 && <>
          <progress aria-label="Progress to next level" max={levelRange}
            value={Math.max(0, Math.min(xp - level_start_xp, levelRange))} />
          <small>{number.format(Math.max(0, next_level_xp - xp))} XP to level {number.format(level + 1)}</small>
        </>}
      </div>
    </section>
    <section className="profile-activity" aria-labelledby="profile-activity-title">
      <header>
        <h3 id="profile-activity-title">Recorded activity</h3>
        <span>{number.format(analyzed_games)} completed {analyzed_games === 1 ? "game" : "games"} analyzed
          {pending_games > 0 && " · " + number.format(pending_games) + " pending"}
          {unavailable_games > 0 && " · " + number.format(unavailable_games) + " unavailable"}
        </span>
        {pending_games > 0 && onCheckMore && <button type="button" className="secondary-button" disabled={checking} onClick={onCheckMore}>
          {checking ? "Refreshing activity…" : "Refresh activity"}
        </button>}
      </header>
      {analyzed_games > 0 && <p>Available totals depend on the details in each analyzed game. Battle damage is listed separately.</p>}
      {analyzed_games === 0 ? <p>Activity appears after a completed game is analyzed.</p> : <div className="profile-stat-groups">
        {sections.map(({ title, stats }) => {
          const available = stats.filter(([key]) => typeof totals[key] === "number" && Number.isFinite(totals[key]));
          return available.length > 0 && <section className="profile-stat-group" key={title} aria-label={title}>
            <h4>{title}</h4>
            <dl>{available.map(([key, label]) => <div key={key}>
              <dt>{label}</dt>
              <dd>{number.format(totals[key])}</dd>
            </div>)}</dl>
          </section>;
        })}
      </div>}
    </section>
  </>;
}
