import * as p from "./positions.ts";

export const chapters = ["First hand", "Land & mana", "The stack", "Blocking", "Commander", "Four players", "Final attack"];
type Move = p.Card | p.Seat | "keep" | "mulligan" | "pass" | "next_turn" | "combat" | "confirm" | "next" | "finish" | "all" | "none";
export interface Step {
  chapter: number;
  board: p.Position;
  title: string;
  why: string;
  task: string;
  move: Move;
  alternatives?: Partial<Record<Move, string>>;
  hint?: string;
  selected?: p.Card[];
  targets?: Move[];
  assignments?: Partial<Record<p.Card, p.Seat>>;
  mode?: "block" | "attack" | "target" | "read";
}

const combat = { ...p.swing, phase: "Declare attackers" };
const split = { ...p.raised, phase: "Declare attackers" };
const exits = { pass: "Passing once can reach combat if everyone passes. Use Combat to jump there directly.", next_turn: "Ending the turn skips your chance to attack. Look for damage that can win now." };

export const defenders = { baloth: "C", bear: "B", elf: "D" } as const;
export type Attacker = keyof typeof defenders;
export const team: Attacker[] = ["baloth", "bear", "elf"];

function attacks(order: Attacker[]): Step[] {
  const result: Step[] = [];
  const assigned: Partial<Record<Attacker, p.Seat>> = {};
  const selected: Attacker[] = [];
  for (const attacker of order) {
    const remaining = order.filter(key => !selected.includes(key));
    const common: Step = {
      chapter: 6, board: split, mode: "attack", move: attacker, targets: remaining,
      selected: [...selected], assignments: selected.length ? { ...assigned } : undefined,
      title: ["Split the attack", "Send a second attacker", "One attacker left"][selected.length],
      why: "Each creature can attack a different opponent. Excess damage to one player won’t reach anyone else.",
      task: "Select any unassigned creature.",
      alternatives: { all: "Attack All sends the group toward one defender. One player would take all 16 damage, leaving two rivals alive." },
    };
    result.push(common);
    selected.push(attacker);
    const seat = defenders[attacker];
    const name = p.cards[attacker].name;
    const power = split.A.stats![attacker]!.split("/")[0];
    result.push({
      ...common, title: "Choose a defender", move: seat, targets: ["B","C","D"], selected: [...selected],
      why: name + " has " + power + " power. Compare that to each opponent’s remaining life.",
      task: "Select a rival’s portrait to assign this attack.",
      hint: p.players[seat].name + " has exactly " + power + " life. Send " + name + " there.",
      alternatives: Object.fromEntries((["B","C","D"] as const).map(id => [id,
        selected.slice(0, -1).some(key => defenders[key] === id)
          ? "That rival already faces lethal damage. You need to cover all three."
          : Number(power) > split[id]!.life!
            ? "That would waste damage. You only have enough if every point counts."
            : "That leaves this rival alive. Look for a life total you can match exactly."])),
    });
    assigned[attacker] = seat;
  }
  result.push({
    chapter: 6, board: split, title: "Check all three attacks",
    why: "Everyone is tapped out in this puzzle and no one responds. In a match, consider what a rival could do before you leave yourself without blockers.",
    task: "Confirm all three attackers.", move: "confirm", mode: "attack", selected, assignments: assigned,
  });
  return result;
}

export function lessons(order = team): Step[] {
  return [
    { chapter: 0, board: p.opening, title: "Meet your hand",
      why: "You’re A, at the bottom. Both players start at 40 life. Get Pip to zero while keeping yourself alive. Your seven cards are in the fan below. This is a scripted table. Every move is reversible.",
      task: "Select a Forest in your hand to see your first source of mana.", move: "forest", mode: "read" },
    { chapter: 0, board: p.opening, title: "Keep or redraw?",
      why: "Lands supply mana, the resource you spend on spells. Three Forests and a one-mana creature give you a turn-one play and room to grow.",
      task: "Keep this hand, or try a mulligan to see the trade-off.", move: "keep",
      alternatives: { mulligan: "A mulligan redraws seven. In this duel you’d put one card on the bottom of your library after keeping. Worth it with no lands, costly with this start. Try keeping." } },
    { chapter: 1, board: p.first, title: "Play a land",
      why: "You’re first, so you skip your first draw in this duel. During your main phase with an empty stack, you can normally play one land per turn. It costs nothing.",
      task: "Play a Forest from your hand.", move: "forest",
      alternatives: { elf: "You need one green mana first. Play a Forest to make that possible." } },
    { chapter: 1, board: p.land, title: "Tap the Forest",
      why: "Your Forest is now a permanent. It stays on the battlefield. Tapping turns it sideways to show you’ve used it. It normally untaps as your next turn starts.",
      task: "Select the Forest in your Lands row to add one green mana.", move: "forest",
      alternatives: { elf: "Auto-mana can tap lands for you in a match. Try making the mana by hand once." } },
    { chapter: 1, board: p.mana, title: "Spend one green",
      why: "The tree symbol means green mana. A number in a cost can be paid with any type of mana. Unspent mana normally disappears at the end of each step and phase.",
      task: "Cast Llanowar Elves from your hand.", move: "elf",
      alternatives: { bear: "Runeclaw Bear needs two mana. One must be green. You have just one.", growth: "Giant Growth needs a creature to target. Put one on the battlefield first." } },
    { chapter: 1, board: p.cast, title: "From spell to creature",
      why: "A spell waits on the stack while players get a chance to respond. Priority is that chance. Resolve passes your priority. If everyone passes in a row, the top spell takes effect.",
      task: "Choose Resolve. Pip will pass too.", move: "pass" },
    { chapter: 1, board: p.resolved, title: "Give the Elves a turn",
      why: "Your 1/1 can block, but can’t attack or use its tap ability until you’ve controlled it since your turn began. Haste bypasses this delay. Next turn it can make extra mana. That’s called ramp.",
      task: "Choose End turn to skip optional attacks and move on.", move: "next_turn",
      alternatives: { pass: "That passes once. With an empty stack, everyone passing advances the step or phase. End turn is the shortcut here.", combat: "You could visit combat, but your only creature can’t attack yet." } },
    { chapter: 2, board: p.threat, title: "Respond to a threat",
      why: "Later, Pip aims Lightning Bolt at your 2/2 Bear. Three damage would kill it. An instant can be cast on another player’s turn when you have priority.",
      task: "Save the Bear. Cast Giant Growth before Bolt resolves.", move: "growth",
      alternatives: { pass: "Bolt would resolve for 3 damage against 2 toughness. Losing the Bear can be fine if you’re saving Growth for a bigger threat. Here, protect it." } },
    { chapter: 2, board: p.threat, title: "Pick the target",
      why: "The first number is power, the damage a creature deals in combat. The second is toughness. When damage marked on a creature reaches its toughness, it normally dies.",
      task: "Target Runeclaw Bear to give it +3/+3 this turn.", move: "bear", mode: "target", targets: ["bear", "elf"],
      alternatives: { elf: "The Elves would grow, but Bolt would still kill the Bear. Check the spell’s target." } },
    { chapter: 2, board: p.response, title: "Last in, first out",
      why: "Auto-mana tapped one Forest. Giant Growth went on top of Lightning Bolt. Only the top spell resolves each time everyone passes.",
      task: "Resolve Giant Growth. Watch the Bear’s numbers.", move: "pass" },
    { chapter: 2, board: p.boosted, title: "Now take the hit",
      why: "Your Bear is 5/5. Giant Growth went to the graveyard, the pile for used spells and creatures that die. Bolt still has its target.",
      task: "Resolve Lightning Bolt.", move: "pass" },
    { chapter: 2, board: p.saved, title: "Three damage, still alive",
      why: "The Bear has 3 damage marked against 5 toughness. At cleanup the damage and bonus disappear together. The Bear returns to 2/2.",
      task: "Pass priority back to Pip. The next position skips ahead to combat.", move: "pass" },
    { chapter: 3, board: p.defend, title: "Survive the attack",
      why: "Pip’s Goblin Piker attacks for 2. You have 2 life. Aggro decks try to end games early with cheap attacks. Block with a creature that will survive.",
      task: "Select your 4/4 Rumbling Baloth as a blocker.", move: "baloth", mode: "block", targets: ["baloth", "elf"],
      alternatives: { elf: "Trading the Elves for the Goblin saves you too. The Baloth keeps both your creatures alive.", confirm: "An unblocked hit puts you at zero. Assign a blocker before confirming." } },
    { chapter: 3, board: p.defend, title: "Choose what to block",
      why: "An untapped creature can usually block one attacker. Blocking doesn’t tap it. Both creatures normally deal damage to each other at the same time.",
      task: "Select the attacking Goblin Piker on Pip’s side.", move: "piker", mode: "block", selected: ["baloth"], targets: ["piker"] },
    { chapter: 3, board: p.defend, title: "Check the assignment",
      why: "The Baloth will take 2 damage and deal 4. Without trample, the Goblin won’t hurt you through a block.",
      task: "Confirm blockers to see combat damage.", move: "confirm", mode: "block", selected: ["baloth"] },
    { chapter: 3, board: p.defended, title: "Hold at two life",
      why: "Pip’s Goblin died. Your Baloth stays. This is a midrange plan. Weather early attacks, then use bigger creatures to win fights.",
      task: "Move ahead to a late duel with your commander.", move: "next" },
    { chapter: 4, board: p.recast, title: "Bring back Goreclaw",
      why: "Your commander leads a 100-card deck. Its color identity limits which cards can join it. Goreclaw returned to the command zone after dying. Each previous cast from there adds two mana to the next one from there.",
      task: "Open your Command pile and choose Goreclaw. Four mana plus two tax uses all six Forests.", move: "gore" },
    { chapter: 4, board: p.recasting, title: "Plan next turn",
      why: "Goreclaw is on the stack. Like the Elves, it needs a turn before it can attack. Pip has already taken 16 combat damage from this same commander.",
      task: "Resolve Goreclaw. We’ll skip to your next turn after Pip passes.", move: "pass" },
    { chapter: 4, board: p.swing, title: "Spot a winning attack",
      why: "A player loses at 21 total combat damage from one commander, even with life left. Goreclaw attacks as a 4/3 and its triggered ability makes it a 5/4. Pip has no blockers.",
      task: "Advance to Combat. Five more commander damage wins.", move: "combat", alternatives: exits },
    { chapter: 4, board: combat, title: "Declare an attacker",
      why: "Attacking usually taps a creature, leaving it unable to block next turn. There’s only one defender in this duel, so selecting Goreclaw assigns it to Pip.",
      task: "Select Goreclaw on your battlefield.", move: "gore", mode: "attack", targets: ["gore"],
      alternatives: { all: "With just one attacker, Attack All works too. Practice selecting the creature directly for a larger table." } },
    { chapter: 4, board: combat, title: "Commit the attack",
      why: "You can still change the assignment before you confirm. After attackers are declared, players can respond before blockers and again before damage.",
      task: "Confirm one attacker. Pip has no response.", move: "confirm", mode: "attack", selected: ["gore"], assignments: { gore: "B" } },
    { chapter: 4, board: p.duelWon, title: "You won the duel",
      why: "Pip has 10 life left but took 21 combat damage from Goreclaw. Count each commander separately. Other damage, including spell damage, doesn’t count toward 21.",
      task: "Take a seat at a four-player free-for-all.", move: "next" },
    { chapter: 5, board: p.hold, title: "Spend or save?",
      why: "A fresh game, three rivals. Vela’s upkeep comes before the draw and main phase. Pip has an artifact that makes mana. Vela’s enchantment punishes you when Vela gains life. Neither is ending the game yet.",
      task: "You have one instant that destroys artifacts or enchantments. Use it now or pass priority?", move: "pass", targets: ["answer"],
      hint: "An instant can wait. Pass priority once to see what Vela tries next.",
      alternatives: { answer: "Taking out Sanguine Bond early can be reasonable, especially if you need to spend your mana soon. Here you can wait for more information. Try passing once." } },
    { chapter: 5, board: p.combo, title: "Who can win first?",
      why: "Pip has an attacker and extra mana. Vela casts Exquisite Blood, gaining life when a rival loses it. Finn has five cards and four tapped Islands. Inspect the permanents before choosing.",
      task: "Select the portrait of the player with the most urgent threat.", hint: "Vela’s Sanguine Bond turns life gain into life loss. Now read Exquisite Blood again.", move: "C", mode: "read", targets: ["B","C","D"],
      alternatives: { B: "Pip is applying pressure, but a 2-power attacker won’t end the game at once.", D: "A full hand can matter later. Don’t assume Finn can stop the combo with no untapped lands." } },
    { chapter: 5, board: p.combo, title: "Spend your answer",
      why: "Vela is playing combo. Together the enchantments can turn one loss of life into a repeating loop of gain and loss. Finn’s control deck may have answers, but all four Islands are tapped.",
      task: "Do you pass again or use removal now?", hint: "Cast Naturalize while the second enchantment is still on the stack.", move: "answer",
      alternatives: { pass: "Waiting sometimes saves a spell if a rival acts first. If everyone passes here, Vela gets priority with both pieces ready.", overrun: "Overrun is a sorcery. Normally cast it during your own main phase with the stack empty." } },
    { chapter: 5, board: p.combo, title: "Remove the right piece",
      why: "Naturalize destroys an artifact or enchantment on the battlefield. It can’t counter a spell on the stack. One of these permanents is part of the combo.",
      task: "Select the permanent to destroy.", hint: "Destroy Sanguine Bond before Exquisite Blood enters.", move: "bond", mode: "target", targets: ["bond","ring"],
      alternatives: { ring: "Removing Sol Ring would slow Pip down, but Vela would still have both pieces. Save removal for a threat that can end the game." } },
    { chapter: 5, board: p.removal, title: "Break the loop",
      why: "Priority goes around all four seats. Everyone else passes. Naturalize is above Exquisite Blood, so it can remove Sanguine Bond first.",
      task: "Resolve Naturalize.", move: "pass" },
    { chapter: 5, board: p.broken, title: "Let the rest resolve",
      why: "Vela can still gain life, but the feedback loop is gone. A control player doesn’t need to answer every spell. Keep track of which ones change the outcome.",
      task: "Resolve Exquisite Blood, then jump to a different late-game puzzle.", move: "pass" },
    { chapter: 6, board: p.finale, title: "Count before combat",
      why: "You’re at 2 life with three ready attackers, five Forests and no opposing blockers. You need enough damage to eliminate every rival in one turn.",
      task: "Choose a spell or move straight to combat.", hint: "Overrun adds 3 power to every creature. Cast it before combat.", move: "overrun", targets: ["overrun", "dino"],
      alternatives: { dino: "Six mana is out of reach. Even if cast, Dreadmaw couldn’t attack this turn.", combat: "Your creatures have only 7 power. Once combat starts, you can’t normally cast a sorcery until your next main phase." } },
    { chapter: 6, board: p.rally, title: "Power up",
      why: "Overrun gives each of your three creatures +3/+3 and trample. Trample can carry excess damage past blockers. Here the added power is what matters.",
      task: "Resolve Overrun.", move: "pass" },
    { chapter: 6, board: p.raised, title: "Find sixteen damage",
      why: "Your attackers now have 5, 4 and 7 power. That exactly matches the opponents’ combined life. You must divide attacks carefully.",
      task: "Advance to Combat.", move: "combat", alternatives: exits },
    ...attacks(order),
    { chapter: 6, board: p.victory, title: "Last player standing",
      why: "All three rivals reached zero together. You stopped a combo, built a board and found exactly enough damage. In your next game, look for a land, a first play and a reason to save your answers.",
      task: "Choose a practice match or return home.", move: "finish" },
  ];
}

export function selectAttacker(step: Step, key: string, order: Attacker[]) {
  if (step.board !== split || !step.targets?.includes(key as Move) || !team.includes(key as Attacker)) return;
  const first = order.slice(0, step.selected?.length ?? 0);
  return [...first, key as Attacker, ...order.filter(other => !first.includes(other) && other !== key)];
}

export function feedback(step: Step, move: string) {
  return step.alternatives?.[move as Move] ??
    (move === "none" ? "Holding back is sensible if you need blockers. Here you can win the game this turn." :
      move === "pass" ? "Passing gives other players a chance to act. For this exercise, take your action first." :
      "That’s outside this exercise. Try the highlighted choice or use Back to revisit the previous move.");
}
