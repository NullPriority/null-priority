import type { Guest } from "../api";
import { linkedMethods } from "../account/auth";
import { Dialog } from "./Collection";
import type { Catalog } from "./types";

export function Rules({ catalog }: { catalog: Catalog }) {
  const { rules } = catalog;
  return <div className="em-rules">
    <b>Campaign duel · {rules.id}</b>
    <p>You play first against one local opponent. Each side starts with {rules.life} life and a 100-card Commander deck.
      {rules.skip_first_draw && " Skip your first draw."} {rules.mulligan} mulligans with {rules.free_mulligans || "no"} free
      mulligans. Commander tax applies. Taking {rules.commander_damage} combat damage from one commander ends the duel.</p>
  </div>;
}

export function FieldGuide({ catalog, guest, onClose, onRestart }: {
  catalog: Catalog; guest: Guest | null; onClose: () => void; onRestart?: () => void;
}) {
  return <Dialog title="Campaign guide" onClose={onClose}>
    <div className="em-stack em-guide">
      <section><h3>Defend the frontier</h3>
        <p>Each crisis sends you to one of two fronts. The friendly town you leave behind falls.
          Victory protects the town you save through the next crisis. An occupied town changes three cards in the final enemy deck.</p></section>
      <section><h3>Choose your next expedition</h3>
        <p>Between crises, liberate a town to undo its upgrades or raid for a focused pack.
          After six expeditions the boss waits until you are ready. Retry freely or set aside all occupation upgrades for one attempt.</p></section>
      {catalog.initial_starters && <section><h3>Meet commanders at {catalog.refuge}</h3>
        <p>With a one-color start, choose a mentor of the same color after expedition 1.
          A two-color ally can join after expedition 2, and a second after expedition 5.
          These choices are free and optional, even after losses. An advanced two-color start skips recruitment.</p>
        <p>Claim pending rewards before switching leaders. Each keeps separate loadouts and shares your collection.
          Field has the full new deck. When available, Siege carries most of your active one-color deck into an alliance.</p></section>}
      <section><h3>Work from {catalog.refuge}</h3>
        <p>You always have a refuge. Try the deck in free practice, buy answers and switch cards between duels.
          Ordinary multiplayer collections stay separate. Packs grant their cards when the duel settles, even if you skip opening them.</p></section>
      <Rules catalog={catalog} />
      <section><h3>Keep your save</h3>
        <p>{guest && linkedMethods(guest).length
          ? "Progress saves to your linked Null Priority account."
          : "This browser remembers your guest. Before signing out, clearing cookies or changing devices, return to Null Priority and link a sign-in method in Account settings. A display name cannot recover a guest."}</p>
        <p>Leaving the table keeps the encounter. A confirmed concession or draw ends a scheduled expedition without a victory.
          Nothing on the map progresses while you are away.</p></section>
      {onRestart && <button type="button" className="em-quiet" onClick={onRestart}>Choose a new campaign</button>}
    </div>
  </Dialog>;
}
