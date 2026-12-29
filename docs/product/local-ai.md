---
title: "How Local AI plays Commander"
status: "current"
authoritative_source: "Local pilot, public board evaluator, offline fitting script and table runner"
verified: "2026-12-29"
audience: "players who want to understand and critique Local AI"
maintenance: "hand-maintained"
---

# How Local AI plays Commander

You're playing Commander with Ben, Cara and Dev. At zero life, you're out.

You have three life left. Ben's creature is about to deal you three
damage. Nobody blocked it. Cara has just two life left.

You can afford one spell, Lightning Bolt. It deals three damage to one
target. You can knock Cara out of the game or kill Ben's creature.
Which do you choose?

Suppose nobody responds. Hit Cara and you both lose, a few seconds
apart. Hit the creature and you survive the attack.

Now change one fact. Ben has only three life left. Since he owns the
attacker, knocking him out takes his creature with him. One spell can
save you **and** eliminate a rival.

That's a good test for the person writing a computer player. Does it
notice **whose** creature is about to kill it?

## Who decides what?

The rules engine is the referee. It knows where every card is and what
the rules allow. The computer player, or *pilot*, sees the game from one
chair.

It sees its hand, the public cards, everyone's life and how many cards
each player holds. A card can become known when the game reveals it.
Hidden hands, opponents' private deck lists and the unknown order of
the next draws stay out of sight. Each seat remembers its own view
and gives older plays less weight.

When it's your chance to act, you have *priority*. The referee offers
a menu. You might pass, cast a spell or use an ability on a card already
in play. The pilot gets the same kind of menu. It also gets a description
the computer can use, like “deal three damage to one target.” That's how
one program handles unfamiliar decks the engine supports. Nobody writes
a separate set of instructions for every deck.

## How the pilot keeps score

People wrote rules of thumb and gave them points. For Lightning Bolt,
the pilot faces two separate questions.

**Where should the Bolt go?** A rule for comparing targets gives 120
points to a player the spell could eliminate. Another adds 165 points
for a creature the spell can kill when its attack threatens your life.
That can put Ben's attacker ahead of Cara. Strategist also checks whether
it can eliminate the player sending the attack.

**Should I cast it?** Now the pilot compares that particular use of the
Bolt with its other plays. Passing starts at zero. A useful play earns
points. Losing something valuable to pay for it can cost points.
Some situations get special treatment. A move that prevents a visible
loss can jump ahead of the ordinary scores.

The numbers tell you what the programmer values. They're worth questioning.
If two unblocked creatures would each kill you, how much good does it do
to destroy just one?

The pilot keeps the highest score it finds. In an exact tie, it keeps
the first answer it considered. It checks an available pass early, so a
zero-point play can lose that tie. Even the order of the menu can matter.

## What changes on the slider?

1. **Learner** plays lands and takes straightforward opportunities.
   It often chooses the first of several affordable creatures.
2. **Standard** compares their size, useful abilities, costs and targets.
3. **Tactical** weighs timing and danger. It looks for ways to protect
   a card, stop a lethal attack or finish with two spells.
4. **Strategist** is the default. It can compare groups of up to three
   spells, judge who suffers most when a spell clears the board, and
   leave defenders for a counterattack.
5. **Navigator** is a preview. It reads its own deck for combinations,
   tries more targets and payments, and checks what will still work on
   its next turn. With two players left, it uses a small calculation
   learned from finished games.

Every level follows the same rules. Considering more possibilities can
still lead to a worse move if the pilot values the wrong thing.

## How can it make sense of a hundred unfamiliar cards?

Imagine you empty a deck onto a kitchen table. Put a pencil mark beside
each card that makes a creature. Give a second mark to cards that reward
you whenever a creature arrives. Some cards get both marks. Seeing many
of each gives you a reason to play the reward first.

Navigator does a version of that exercise at the start of a game. It
uses the list you gave **that seat**. It can count the lands and the
cards that cost two mana. It cannot tell which one is on top. It gets
the effects from the same rules descriptions the game uses.

The computer counts several connections at once. Does this deck have
a lot of cheap spells and creatures that reward casting them? Does it
make many small creatures and strengthen them together? Is gaining life
also a way to hurt a rival? A commander matters more in this count
because you can normally cast it from the command zone without drawing it.

**The cards on the table get a louder vote than the cards in the box.**
Suppose your commander makes a flying creature every time you cast an
instant or sorcery. If you have enough mana for both the commander and
a cheap draw spell, playing the commander first earns you a flier.
If you need to draw a land just to afford the commander, waiting can
strand both plays.

Imagine two decks with the same opening hand and a land that lets
you choose a color. Most spells in one deck need red. Most in the other
need black. Navigator can choose differently even before seeing the next
card. If its first land still supplies red, a second choice can cover
black. If that land is gone, it can choose red again. A player reconnecting
can see the color announced for the land that's still on the table.

Navigator also remembers a card it just searched for and put in hand.
For the next couple of turns that card can get extra weight when it
would still be useful. If the plan was to put a sword on a creature and
the last creature dies, the sword loses that extra weight. The pilot
looks again before spending mana.

One way to make this concrete is to imagine two piles. The first has cards
that do something, like making small creatures. The second has cards
that reward that action, like strengthening a whole team. Navigator
looks for *both* piles. It keeps several possible plans at once.
Making a Treasure can help pay for a spell. It does not automatically
mean you have another creature ready for a team attack.

A plan affects which hand to keep, which card to search for and which
to put back. There are more specific checks for important sequences.
Suppose your creature wins the game if your library is small enough.
You hold an instant that can empty it. The pilot should first check
that it can pay both costs. Then it should wait until the creature's
winning ability actually appears on the stack. If a rival stops the
creature before that point, emptying your library can cost you the
game. The same visible sequence can be a reason to spend a counterspell
against someone else at a four-player table.

That is a useful place to criticize the design. A card that *can* make
creatures might require an opponent to cooperate. The computer can
overrate that connection. An unusual combination of three cards might
matter more than all the obvious pairs. The pilot can miss it entirely.

When a play creates a choice later, the pilot has to wait for permission
to make that choice. For example, an enchantment can remove a threat
when it enters play. The opponent may respond while the enchantment
is still a spell. Navigator estimates which threats it could answer,
casts the enchantment with no premature target and then checks the
choices the game actually offers. If the original threat has gone,
it can change its mind.

One weakness we found in a duel was an attack that looked too risky.
The pilot had a 5/5 flier with lifelink. The opponent had nine life
and no flying blocker. Attacking could put the opponent at four while
gaining five life. The old safety check still used nine to decide
whether a second attack could finish the game. It also assumed the one
important blocker would be safe if it stayed home. The newer check asks
whether that same blocker is holding the whole defense together. It
cannot tell if the opponent actually has a removal spell.

## How far ahead does it look?

Mana pays for spells. Imagine you have three mana and one rival left
with five life. You can deal four damage for three mana, three damage
for one mana, or two damage for two mana. The biggest hit leaves your
rival alive. The two smaller hits together win.

Strategist checks whether promising plays fit together, including
whether you have the right colors of mana. It adds their scores and
gives extra weight to a finish. Navigator can also sketch the board
that might result. A sketch can remove a destroyed creature or add two
to a hand count after a draw. It doesn't predict the drawn cards.

Think of a row of index cards, one per move you can make right now.
The computer can give each move a number and draw an arrow from a
creature to a spell that would trigger it. A small Rust routine checks
orders of up to five moves. It favors a good first move, gives less
credit to distant moves and drops orders that spend the same resource
twice. It keeps a few different first moves so one attractive sequence
doesn't crowd out all the alternatives.

The game already knows how to calculate some of the hard parts. Navigator
asks that code whether the visible mana can cover a proposed price and
how damage would be assigned in a possible block. It can check what
happens if a first-strike creature kills its blocker before the blocker
can hit back. It supplies a little diagram of that fight, with no hands
or libraries attached. Surprise spells and later triggers can still
make the result different. The pilot makes one move, looks again and
changes course if necessary.

Suppose you have three lands and can spend two mana to put a card
on the table that draws a card whenever you cast an artifact. Your
artifact costs one **blue** mana. With a blue land you can make both
plays this turn. With three green lands, the promised extra card has to
wait. The pilot can count a blue land in its hand when it considers
next turn. It cannot count on drawing one.

A creature that supplies mana can also be your last blocker. If using
it now lets an opponent beat you on the way back, passing may be your
best move. Navigator can compare up to eight short plans in an ordinary
main phase. It can remember a promising pair until the next turn.
If a rival removes the first card, the plan loses its bonus.

Sometimes spending mana in the wrong order ruins a plan. Suppose
you have two Swamps and two Mountains and want to cast two spells.
Each one needs one black mana and one mana of any color. Spending both
Swamps on the first spell leaves you stuck. The pilot can tap a
Mountain first, using a simple mana ability the game offers. It checks
the new choices before actually casting anything.

A creature can also pay for more than one action. Suppose sacrificing it
makes every opponent lose a life. If you can bring it back twice, you
might get three sacrifices. Navigator checks the price each time. It
counts returning the creature separately from losing it and looks for
cards that stop those effects. It considers at most four paid returns
in this kind of plan. It can't assume a rival will let the plan work.

In a duel, it estimates which attacks can get through this turn and
after the next untap. A creature that lets you cast a fast attacker next
turn might be worth playing ahead of the biggest creature you can afford
today. It also checks a rival's visible commander and the extra cost of
casting it again before using up a removal spell.

In a four-player game the bot checks the hardest attack it expects
from any one player. It also asks what could happen if a second rival
attacked after the first killed a blocker. That possibility gets less
weight. Nobody has promised the two rivals will work together. The bot
can miss a surprise response, a chain of effects or a play it discarded
early.

There are limits on time and on how many alternatives to try. For a spell
with twenty possible targets, Strategist might compare just one target
with other plays. Navigator can try several targets and payments for the
same spell. It still has to stop somewhere, so a better choice can drop
out early.

When time runs out, the pilot uses the best complete answer it found.
It sends **one move**. The referee checks it and handles the actual
payment and effects. A rival can respond with a spell that takes effect
first. When the pilot gets another choice, it looks again.

An answer to an old request cannot play a new turn. A rejected choice
can get a second attempt. If a required choice still cannot be completed,
the table pauses with a reason. The pilot can only pass when the referee
offers that option.

## What can a replay teach us?

In a duel against Astra, the local pilot had 15 life and faced 17
damage from four flying creatures. Its ground creatures couldn't block.
It spent mana to make a creature harder to block on the opponent's
turn. Even then, it could still have sacrificed that creature to gain
three life. It passed and lost.

The revised pilot chose the life gain on the recorded board. That
leaves one life if nothing else happens. The opponent can still respond
and the next turn could still be a loss. In a related test with a
trampling attacker, sacrificing a blocker would have let more damage
through than the life gained. The pilot kept that blocker.

In a separate test game, a creature gave a teammate extra strength and *haste*.
Haste lets a newly arrived creature attack right away. The pilot chose
a small creature that could already attack. A much larger teammate had
just arrived.

We replayed the game up to that decision. Changing just the recipient of
the bonus let the larger creature attack that turn. The rest of the pilot
played as usual. The losing game turned into a win.

The lesson was to count the extra attack that haste makes possible.
It would be a mistake to teach the pilot to pick the largest creature every
time. The smaller one might fly past the only blocker.

## What did Navigator learn?

The training program lets copies of Strategist play each other. It
takes snapshots of the public board and records who eventually won.
It uses games with a clear winner and clean play records. It sets aside
whole games to check its guesses. Each game gets equal total weight,
so a long game doesn't count as dozens of wins.

For each player it measures things like life, lands, creature strength
and ready blockers. Each measurement has a multiplier. Imagine a blocker
were worth two points and a land one. Three blockers and four lands
would give ten points. Those are example numbers. The real calculation
also allows for things like the fifth land helping more than the fifteenth.

The program compares the players' totals and estimates who is ahead.
As it checks those guesses against the winners, it adjusts the multipliers.
Nobody has to tell it which spell the winner should have cast.

The resulting numbers ship with the game. **They stay fixed while you
play.** The current calculation used 46 finished games to learn and
12 different games to check its guesses. Two other games had errors
and were left out.

With two players left, the calculation predicted winners better than
giving both players equal chances in this small check. With four players
left, it did worse than giving each player one chance in four. So
Navigator uses the learned numbers only with two players left. They
can move an ordinary play up or down a few points. With more players
still in, it uses rules people wrote for judging attackers, defenses,
cards in hand and repeated effects.

These estimates cannot tell you your true odds of winning. Players with
many creatures may win because they were already ahead. That doesn't
mean spending your last mana on another creature is wise. And games
between copies of Strategist teach the program about Strategist's habits.
A human may play quite differently.

## What about XMage and Forge?

[XMage's simulation bot](https://github.com/magefree/mage/blob/3be7f624c3b3154d96cc4ba8433f24c8c4cf835e/Mage.Server.Plugins/Mage.Player.AI.MAD/src/mage/player/ai/ComputerPlayer6.java)
can try simulated moves. [Forge's spell planner](https://github.com/Card-Forge/forge/blob/master/forge-ai/src/main/java/forge/ai/simulation/SpellAbilityPicker.java)
can plan a sequence and reconsider it when a play becomes unavailable.
Both are useful ideas.

Our approach makes two questions easy to test here. Did the pilot see
only what a player at that seat could know? Did it change its plan for
a good reason? We can leave the hand and table alone, change the mix
of spells in the pilot's own starting deck and see whether the plan
changes. We can also rearrange a rival's hidden cards and check that
nothing changes.

The price of using small forecasts is that we can miss an interaction
a detailed simulation would catch. We haven't played a fair tournament
across those three programs. These tests cannot tell us which would win.

## How do you score a pilot?

Use a separate score for each question. A single average can hide a
bot that plays well for five turns and then gets stuck.

| Question | What to measure |
| --- | --- |
| Can the game run the deck? | Check every card and the complete deck before the pilot gets a turn. |
| Does it keep playing? | Count actual finishes, rejected moves, retries, pauses and timeouts. |
| Does it play fairly? | Change only cards it cannot see. Its choice and explanation should stay the same. |
| Does it understand a position? | Set a goal like surviving combat. Allow every legal way to meet it. Change one fact and test again. |
| Is it stronger? | Keep the same decks and starting deal. Switch seats. In a group of four, change just one pilot at a time. |
| Is it fast enough? | Time the choice and the wait until the next move appears separately. |

A good test includes unfamiliar decks. Once we use a mistake to improve
the bot, that position is useful for checking whether the mistake comes
back. It stops being a surprise exam. Winning against another bot also
leaves open how a human would do.

## How to criticize a move

Try to find the first question the pilot answered badly.

- **Was the move available?** A missing option calls for a rules or
  card-support check. A rejected payment calls for inspecting how the
  pilot filled in the move.
- **Did it pick a useful target?** A +1/+1 counter is a marker that makes
  a creature stronger and harder to kill. Doubling six counters on your
  creature adds six. Doubling zero on a rival's creature adds nothing.
  Both targets can be legal.
- **Did it count the cost?** Giving up a mana-producing artifact to draw
  a card might leave the next spell unaffordable. Would that change if
  someone were already trying to destroy the artifact?
- **Who benefits next?** Trading your best creature for Ben's may leave
  Cara a clear path to victory. What if her biggest creature were gone?

Change one fact at a time, as we did with Ben's life total. That gives
the people writing the pilot a decision they can test.

## Ten four-player tables

If ten tables each run four local pilots, the app tracks ten games and
forty separate seat memories. Each table normally handles one answer at a
time. Different tables can be working at the same time. The seats share
the installed code and fixed numbers.

Local decisions use no language model and carry no per-call model fee.
The computer still checks decks, prepares card rules, finds legal plays,
scores them, resolves effects and saves games. Browser windows also draw
the tables and card art. Simultaneous games compete for processor time
and memory, and the computer uses electricity. Timing the scoring
calculation alone misses much of that work.

**All ten concurrent games finished in a load test.** On a Ryzen 5900X
Navigator build 12 played all forty seats on one local server.
The server accepted 3,447 moves in about 54 minutes of play. Each game
ended with a winner. No pilot used a fallback, had a move rejected or
tried to contact a provider. The process peaked at about 1 GiB. This
test included saving the games. It excluded drawing the screen and
loading card images. Other experiments were running on the computer.

The difference between thinking time and waiting time matters. Half
of the choices took at most 1.4 milliseconds. For 95 in 100 it was
under 6.7 milliseconds. At a given table the gap between accepted moves
was about 7.7 seconds in the middle of the distribution and 14.4
seconds at the 95th percentile. Rules, saving and time spent waiting
for other jobs all count toward that gap. The test shows the machine can
finish ten unattended games. A human waiting to take a turn might
reasonably find that pace frustrating.

Earlier attempts had stopped five tables, then two, because the clock
started while the system was still preparing a choice. The server now
times preparation separately. It still stops a pilot that takes too long.

A separate, opt-in comparison can put **GPT-6.3-Astra Low** in an
opponent's seat. That seat sends requests to a provider and can consume
account usage. Local pilots still make their own choices, including on
retries. You can [play with Local AI](browser.md#play-with-local-ai)
without connecting a model provider.

## Sources of the pressure in a game

There are two separate kinds of waiting. In one, a pilot thinks about
a choice. In the other, the server checks how the world changes and
who can act next. When a land is already tapped, its normal tap ability
is unusable. We can rule out that particular payment early. The same
land may have a different ability that sacrifices it. We still have
to check that ability. This small example shows why a fast shortcut
needs a test for the move it could accidentally hide.

The [table measurement tool](../../scripts/local_ai_parallel.py)
spreads rooms across processes. Its second exercise gives every seat
a copy of a decision it really received, at the same time. It measures
how long the last person in each queue waits. Those replays cannot
change a game. The [testing guide](../testing/strategy.md#local-ai-evaluation)
explains how to run it and how to read the results.

## Where to look in the code

- [Choosing one move](../../quorune/local_ai.py) and [giving it points](../../quorune/local_ai_scoring.py)
- [Reading a deck](../../quorune/local_ai_profile.py) and [adjusting the plan](../../quorune/local_ai_strategy.py)
- [Ordering projected offers in Rust](../../rust/rules-runtime/src/navigator_search.rs) and [checking the results](../../quorune/local_ai_preview.py)
- [Comparing sequences](../../quorune/local_ai_lines.py) and [anticipating a return attack](../../quorune/local_ai_race.py)
- [Paying for a plan](../../quorune/local_ai_budget.py) and [checking the next turn](../../quorune/local_ai_horizon.py)
- [Choosing attacks and blocks](../../quorune/local_ai_next_combat.py) and [checking rival attacks](../../quorune/local_ai_replies.py)
- [Learning from outcomes](../../scripts/train_local_ai.py) and [the saved numbers](../../quorune/local_ai_weights.py)
- [Running the seats at a table](../../server/local_ai.py)
