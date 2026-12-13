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
      why: "You’re Seat A, at the bottom. Your opponent is Seat B, at the top. The number under each portrait is life. You both start at 40. Reduce your opponent to 0 to win.",
      task: "Your hand holds the seven cards below. Hover over a card to read it, then select a highlighted Forest. You’re only inspecting it for now.", move: "forest", mode: "read",
      alternatives: { elf: "The Elves are a creature. Find a Forest first. Its type line says Basic Land.",
        bear: "That’s a creature. Look for a card named Forest.", growth: "That’s a spell called an instant. Find a Forest first." } },
    { chapter: 0, board: p.opening, title: "Match a land to a spell",
      why: "Mana is what you spend to cast spells. You normally play one land each turn for free. A Forest can tap to make one green mana {G}. Tapping means turning the card sideways to use it.",
      task: "Look above the cards in your hand. Find Llanowar Elves and select it. Its cost is one green mana {G}.", move: "elf", mode: "read",
      alternatives: { forest: "Forest makes the mana. Now find the creature that costs one green mana.",
        bear: "Runeclaw Bear costs {1}{G}. That’s one mana of any kind plus one green, so one Forest alone can’t pay for it.",
        growth: "Giant Growth also costs {G}, but it needs a creature to help. Find Llanowar Elves first.",
        dino: "The 4 means four mana of any kind, plus the two green symbols. Find a creature you can cast with one Forest." } },
    { chapter: 0, board: p.opening, title: "Keep or redraw?",
      why: "Your first Forest can pay for Llanowar Elves this turn. The other two Forests give you a land to play on each of your next two turns. That’s a good reason to keep these seven cards.",
      task: "Choose Keep this hand to start. To try for a different hand, choose Take a mulligan.", move: "keep",
      alternatives: { mulligan: "A mulligan redraws seven. In this duel you’d put one card on the bottom of your library after keeping. Your library is the deck you draw from. Try keeping this hand." } },
    { chapter: 1, board: p.first, title: "Play a land",
      why: "We’ve reached your first main phase, when you can play a land. Playable cards in your hand are highlighted. Choose any one Forest. It goes directly onto the battlefield, the table where cards stay in play.",
      task: "Select a highlighted Forest in your hand to play it for free.", move: "forest",
      alternatives: { elf: "The Elves cost {G}. Play one Forest first, then tap it to make that mana." } },
    { chapter: 1, board: p.land, title: "Tap the Forest",
      why: "The Forest is now a permanent, a card that stays on the battlefield. It’s upright, or untapped, so it’s ready to use. You’ve played your land for this turn. The other Forests must wait.",
      task: "Select the Forest in your Lands row. It will turn sideways and add {G} to your mana pool.", move: "forest",
      alternatives: { elf: "In a match, Auto-mana can tap lands for you. Here, select the Forest on the table to see how paying works." } },
    { chapter: 1, board: p.mana, title: "Spend one green mana",
      why: "Your mana pool holds {G}. That pays the full cost of Llanowar Elves. Casting means paying for a spell and putting it on the stack, where players can respond. Unspent mana normally goes away when a step or phase ends.",
      task: "Select Llanowar Elves in your hand to cast it. Watch your pool and the stack.", move: "elf",
      alternatives: { bear: "Runeclaw Bear needs {1}{G}. One mana of any kind plus one green makes two total. You have one.", growth: "Giant Growth needs a creature to target. Put one on the battlefield first." } },
    { chapter: 1, board: p.cast, title: "From spell to creature",
      why: "The mana is spent. The Elves are a spell on the stack. Priority is your chance to act. Passing gives your opponent a chance. When everyone passes in a row, the top spell resolves and takes effect.",
      task: "Choose Resolve to pass priority. Your opponent will pass too. Watch the Elves enter the Creatures row.", move: "pass" },
    { chapter: 1, board: p.resolved, title: "Give the Elves a turn",
      why: "The Elves are a 1/1 creature. The first number is power, the damage it deals in combat. The second is toughness, how much damage it takes to kill it. It can block now. Summoning sickness keeps it from attacking or using its tap ability this turn.",
      task: "Choose End turn. On your next turn the Forest untaps, and the Elves can tap for another {G}.", move: "next_turn",
      alternatives: { pass: "Pass priority gives the other player one chance to act. End turn moves through the rest of your turn unless something needs your attention.", combat: "Combat is when creatures attack. A creature with haste could attack right away, but these Elves need to wait." } },
    { chapter: 2, board: p.threat, title: "Respond to a threat",
      why: "A few turns later, your opponent casts Lightning Bolt. The arrow in the stack points to its target, your 2/2 Bear. Three damage would kill it. Giant Growth is an instant, a spell you can cast even on another player’s turn when you have priority.",
      task: "Save the Bear. Cast Giant Growth before Bolt resolves.", move: "growth",
      alternatives: { pass: "Bolt would resolve for 3 damage against 2 toughness. Losing the Bear can be fine if you’re saving Growth for a bigger threat. Here, protect it." } },
    { chapter: 2, board: p.threat, title: "Pick the target",
      why: "Choosing a target tells the spell what to affect. Giant Growth gives one creature +3 power and +3 toughness. Your Bear would go from 2/2 to 5/5, enough to survive 3 damage.",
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
      task: "Choose Pass priority to give your opponent the next action. The next position skips ahead to combat.", move: "pass" },
    { chapter: 3, board: p.defend, title: "Survive the attack",
      why: "Your opponent attacks with Goblin Piker. If you do nothing, its 2 power deals 2 damage to you. You have 2 life. An untapped creature can block, stepping in to fight the attacker instead.",
      task: "Select your 4/4 Rumbling Baloth as a blocker.", move: "baloth", mode: "block", targets: ["baloth", "elf"],
      alternatives: { elf: "Trading the Elves for the Goblin saves you too. The Baloth keeps both your creatures alive.", confirm: "An unblocked hit puts you at zero. Assign a blocker before confirming." } },
    { chapter: 3, board: p.defend, title: "Choose what to block",
      why: "An untapped creature can usually block one attacker. Blocking doesn’t tap it. Both creatures normally deal damage to each other at the same time.",
      task: "Select the attacking Goblin Piker on your opponent’s battlefield.", move: "piker", mode: "block", selected: ["baloth"], targets: ["piker"] },
    { chapter: 3, board: p.defend, title: "Check the assignment",
      why: "The Baloth will take 2 damage and deal 4. Without trample, the Goblin won’t hurt you through a block.",
      task: "Confirm blockers to see combat damage.", move: "confirm", mode: "block", selected: ["baloth"] },
    { chapter: 3, board: p.defended, title: "Hold at two life",
      why: "The Goblin died and went to your opponent’s graveyard. Your Baloth survived. An aggro deck attacks early with cheap creatures. A midrange deck like yours survives that pressure, then wins fights with larger creatures.",
      task: "Move ahead to a late duel with your commander.", move: "next" },
    { chapter: 4, board: p.recast, title: "Bring back Goreclaw",
      why: "Your commander leads your 100-card deck. It starts in the command zone, labeled Cmd. Goreclaw died and returned there. Each time you’ve cast it from that zone adds {2} to the next cast. That extra cost is commander tax.",
      task: "Select Cmd, then Goreclaw. Its cost of {3}{G} plus {2} tax uses all six Forests.", move: "gore" },
    { chapter: 4, board: p.recasting, title: "Plan next turn",
      why: "Goreclaw is on the stack. Like the Elves, it needs a turn before it can attack. Your opponent has already taken 16 combat damage from this same commander.",
      task: "Resolve Goreclaw. We’ll skip to your next turn after your opponent passes.", move: "pass" },
    { chapter: 4, board: p.swing, title: "Spot a winning attack",
      why: "A player loses at 21 total combat damage from one commander, even with life left. Goreclaw attacks as a 4/3 and its triggered ability makes it a 5/4. Your opponent has no blockers.",
      task: "Advance to Combat. Five more commander damage wins.", move: "combat", alternatives: exits },
    { chapter: 4, board: combat, title: "Declare an attacker",
      why: "Attacking usually taps a creature, leaving it unable to block next turn. There’s only one defender in this duel, so selecting Goreclaw assigns it to your opponent.",
      task: "Select Goreclaw on your battlefield.", move: "gore", mode: "attack", targets: ["gore"],
      alternatives: { all: "With just one attacker, Attack All works too. Practice selecting the creature directly for a larger table." } },
    { chapter: 4, board: combat, title: "Commit the attack",
      why: "You can still change the assignment before you confirm. After attackers are declared, players can respond before blockers and again before damage.",
      task: "Confirm one attacker. Your opponent has no response.", move: "confirm", mode: "attack", selected: ["gore"], assignments: { gore: "B" } },
    { chapter: 4, board: p.duelWon, title: "You won the duel",
      why: "Your opponent has 10 life left but took 21 combat damage from Goreclaw. Count each commander separately. Other damage, including spell damage, doesn’t count toward 21.",
      task: "Take a seat at a four-player free-for-all.", move: "next" },
    { chapter: 5, board: p.hold, title: "Spend or save?",
      why: "Now you face three opponents in Seats B, C and D. It’s Vela’s upkeep, the step before drawing a card. Seat B has Sol Ring, an artifact that makes mana. Vela has Sanguine Bond, an enchantment that makes an opponent lose life when she gains life.",
      task: "You have one instant that destroys artifacts or enchantments. Use it now or pass priority?", move: "pass", targets: ["answer"],
      hint: "An instant can wait. Pass priority once to see what Vela tries next.",
      alternatives: { answer: "Taking out Sanguine Bond early can be reasonable, especially if you need to spend your mana soon. Here you can wait for more information. Try passing once." } },
    { chapter: 5, board: p.combo, title: "Who can win first?",
      why: "Seat B has an attacker and extra mana. Vela casts Exquisite Blood, gaining life when a rival loses it. Finn has five cards and four tapped Islands. Inspect the permanents before choosing.",
      task: "Select the portrait of the player with the most urgent threat.", hint: "Vela’s Sanguine Bond turns life gain into life loss. Now read Exquisite Blood again.", move: "C", mode: "read", targets: ["B","C","D"],
      alternatives: { B: "Seat B is applying pressure, but a 2-power attacker won’t end the game at once.", D: "A full hand can matter later. Don’t assume Finn can stop the combo with no untapped lands." } },
    { chapter: 5, board: p.combo, title: "Spend your answer",
      why: "A combo is a set of cards that work together. If Vela gains life, Sanguine Bond makes an opponent lose life. Exquisite Blood then gives Vela that much life, starting the loop again. Removal is a spell that takes a threat off the battlefield.",
      task: "Do you pass again or use removal now?", hint: "Cast Naturalize while the second enchantment is still on the stack.", move: "answer",
      alternatives: { pass: "Waiting sometimes saves a spell if a rival acts first. If everyone passes here, Vela gets priority with both pieces ready.", overrun: "Overrun is a sorcery. Normally cast it during your own main phase with the stack empty." } },
    { chapter: 5, board: p.combo, title: "Remove the right piece",
      why: "Naturalize destroys an artifact or enchantment on the battlefield. It can’t counter a spell on the stack. One of these permanents is part of the combo.",
      task: "Select the permanent to destroy.", hint: "Destroy Sanguine Bond before Exquisite Blood enters.", move: "bond", mode: "target", targets: ["bond","ring"],
      alternatives: { ring: "Removing Sol Ring would slow Seat B down, but Vela would still have both pieces. Save removal for a threat that can end the game." } },
    { chapter: 5, board: p.removal, title: "Break the loop",
      why: "Priority goes around all four seats. Everyone else passes. Naturalize is above Exquisite Blood, so it can remove Sanguine Bond first.",
      task: "Resolve Naturalize.", move: "pass" },
    { chapter: 5, board: p.broken, title: "Let the rest resolve",
      why: "Vela can still gain life, but the feedback loop is gone. A control player doesn’t need to answer every spell. Keep track of which ones change the outcome.",
      task: "Resolve Exquisite Blood, then jump to a different late-game puzzle.", move: "pass" },
    { chapter: 6, board: p.finale, title: "Count before combat",
      why: "Your creatures can attack for 7. You need 16 damage. A sorcery like Overrun normally needs your main phase and an empty stack. This is your chance to cast one before combat. Tapping the Elves for mana would leave you with only two attackers.",
      task: "Choose a spell or move straight to combat.", hint: "Overrun adds 3 power to every creature. Cast it before combat.", move: "overrun", targets: ["overrun", "dino"],
      alternatives: { dino: "Five Forests and the Elves can pay six mana. But tapping the Elves costs you an attacker, and Dreadmaw has no haste. It can’t attack this turn.", combat: "Your creatures have only 7 power. Once combat starts, you can’t normally cast a sorcery until your next main phase." } },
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
