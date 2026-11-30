---
title: "Browser product"
status: "current"
authoritative_source: "web client, projected protocol, server application, and headless browser tests"
verified: "2026-11-24"
audience: "local players, spectators, and product contributors"
maintenance: "hand-maintained"
concern: "browser-product"
---

# Browser product

The Null Priority browser is a projected client for two-, three-, and four-player games under
the current Commander profile. It supports invite-only seats, validated deck
submission, seat-isolated play,
read-only spectators, public history, and restart-safe game lifecycle. It does
not contain a second timing, mana, combat, target, or card-rules engine.

## Join and start a game

A guest chooses a display name before hosting, joining, or watching. If Discord
sign-in is available, you can sign in with Discord or link your current guest
session from the lobby. Linking keeps your saved decks and seats.

When you return in the same browser, a new tab restores your Discord sign-in
while the seven-day Null Priority session is valid. Tabs with an active player
keep that player. If you already have an active Discord session, opening the
lobby in its tab also lets the browser remember it. Null Priority stores its
own session in an HttpOnly cookie. Discord credentials and access tokens stay
out of Null Priority browser storage.

Use **Sign out** in the lobby to end the current session and clear its
remembered sign-in. Another browser or device has its own sign-in. To return
after signing out or when your session expires, sign in again with the same
Discord account to reopen your saved decks and seats.

If Discord sign-in is canceled or expires, Null Priority returns you to a page
where you can retry or continue as a guest. A failed link leaves your guest
session and saved decks available.

Open **Your profile** for recent games and lifetime results. The win rate uses
verified wins, losses, and draws. Completed games with results still being
checked or unavailable are shown separately, alongside unfinished and aborted
games. Use **Check more results** to check the next group of saved games.
A concession counts with the final result of the game.
Recent entries show the format, actual table size, and the deck and commanders
you submitted when that information is available.
**Recorded activity** uses analyzed completed games. It includes combat and
damage to battles, mana abilities, cast origins, and recorded stack copies.
Life gained or lost covers logged effects. Some older records lack detail,
so only available totals appear. If the profile fails to load, use
**Retry loading profile**.

Open an invite link to go directly to the join form after signing in, or paste
an invite link from the current Null Priority site or an invite code into
**Join a table**. Choose **Take seat** to play or **Watch only** to spectate.
The host can share the link or code from the room header.

Under **Host a table**, **Invite only** requires an invite for players and
spectators. **Public spectators** lists the game in **Public games** once it
starts. A signed-in guest can watch it there or open its **Spectator link**.
Players still need an invite to claim a seat.

Players choose a saved deck, submit a public deck URL, or paste a Commander
list. Public URLs can come from Moxfield, Archidekt, or TappedOut. A provider
may reject automated exports. Its text export can still be pasted into the
room. The editor reports Commander legality, card rules support, and match
readiness separately. When all cards pass rules verification, the match-wide
Commander rules check can still be incomplete. Affected cards are visible
only to the person who submitted the list.
For card data mismatches it saves the list as an editable draft and shows every
affected card. Open a card to see the changes in Oracle text or rulings when a
retained snapshot matches the reviewed implementation. The details distinguish
formatting edits from added, removed, or changed text. Technical details include
the diagnostic ID and the program sources.
When every player has submitted a deck and a deck needs a card data review,
the host can choose **Use earlier card data**.
The game starts with one retained snapshot if it matches the earlier
implementations and every submitted deck passes its checks against it. The
selected snapshot applies to the whole match and is pinned for replay.
A four-seat room can start with three players. Every seated player must be
ready, including the fourth player once they join. The owner can rotate the
invite, remove a nonowner before start, or replace an unstarted room.
The host can pick an occupied seat under **Starting player** or leave it on
**Random**. Under **Advanced settings**, the host can set the starting life
total for every player. The default is 40 life.

Use **New deck** or **Edit deck** in **Saved decks** to open the deck
workspace. Search the current catalog by card name or alternate face, choose
the destination section, and adjust quantities from the list. The overview
shows the starting count, commander, colors, nonland mana curve, and colored
pips from catalog mana costs. The pip counts include each starting copy and
group hybrid and Phyrexian pips by their printed symbols.
The mana production section counts each starting copy once per possible output
listed in the catalog, including colorless mana. A card can appear under
multiple colors and its abilities may require conditions.
Open **Opening hand** to sample seven mainboard copies or see the odds of
drawing each number of lands and listed early mana sources. These estimates
use the front type line and catalog-listed outputs on lands and cards with
mana value 0–2. Changing the mainboard clears the sample.
**Save draft** keeps the latest editing revision in the library. **Check deck**
reviews legality and rules support without opening a table. Open the rules
review list to see the reason for each affected entry. Choose a card to reveal
and focus its exact printing in the editor. Editing the list clears its checks.
**Check and submit**
opens a table and starts checking the selected revision as soon as the table
opens. The ordinary deck checks and preview confirmations apply.

Use **Text and import** to review a pasted list or a public Moxfield, Archidekt,
or TappedOut deck before adding or replacing entries. Adding a public list to a
new, empty draft records its source link. **Changes if replaced**
shows additions and removals by section and printing. Download Null Priority JSON
for a portable copy with quantities, sections, tags, printing details, and
public import provenance. Use **Open text or JSON file** to reopen that copy.
Choose **Remove** in **Saved decks** or **Remove saved deck** in the editor.
Confirm to remove the list from the library. Cancel keeps the draft open with
your edits. Existing tables and rematches keep their submitted deck.

Open **Compare saved drafts** from a saved draft to review its working list
against another saved draft. The comparison lists quantity changes by section
and printing. Your working list stays open while you compare.

**Share saved revision** creates a read-only link to the saved list. Anyone
with the link can open the list or download its Null Priority JSON. It stays private
until you create a link. Rotating or revoking the link disables the previous
URL. Archiving the linked revision also disables it.

In the visual editor, choose **Artwork** beside a saved card to open its exact
face. The row names the selected artwork revision, and the panel shows its
approved alternate. Save deck changes before managing artwork for the new
revision.

Open **Alternate artwork** on a saved deck to choose a card face and import an
original PNG or generate an illustration. When the server offers Codex, enter
the pairing code from your server operator and choose **Pair Codex**. Pairing
lasts for your browser session. If the operator rotates the code, enter the
new code when prompted. Save a deck theme, optionally describe the illustration,
and choose **Generate with Codex**. The finished image opens in the candidate
preview for review. On a server configured for API generation, the generation
and retry buttons show that they use API credits.

The preview uses a portrait card frame and fills in the exact face’s name, mana cost, type,
rules and printed stats. Review that card before approving its illustration.
An optional alternate title appears above a smaller canonical name. The deck
still uses the card’s canonical name, printing and rules. Choose **Complete
card** to import a 5:7 PNG with its own frame and typography. The prompt
includes both names when specified, exact canonical fields and the saved
theme. With Windows text verification enabled, the server reads the image
locally and checks both titles, numeric costs, type, rules and printed stats.
Wrapping may differ. Symbols the reader cannot distinguish require a visual
check. Compare the image and canonical fields, transcribe the symbols you
see and confirm legibility and complete edges before approval. Approval is
tied to those exact image bytes and that saved face.

Save approved faces as an artwork revision. When you select it for a match, the
card viewer shows illustrations inside the Null Priority frame and complete designs
as whole images. Complete designs require the same canonical fields in the
match’s retained card data. The compact board tiles use their ordinary image
when they need an illustration crop. Server operators can opt in to offline
English OCR on Windows by setting `QUORUNE_FULL_CARD_OCR=windows` before
launch. This mode prepares a prompt and imports the result. It runs without
an artwork provider.

Choose **Edit visually** to see counts by board, sort by mana value or tag,
and change the cards, boards, and printings. Use **Filter by tag** to show one
exact group. Imported `#Ramp` and manually entered `ramp` share a filter
group. Each entry keeps its original tag text. **Browse printings** shows card art
and set details for the selected card. Choose a printing to apply it to that
entry. Use **Compare printings** to keep the current version visible beside an
alternative. Choose **Use this printing** to apply the comparison. Closing the
gallery leaves the current printing in place. The gallery shows English
printings by default and can include other languages.
**Advanced printing options** accepts manual set, collector, and
finish details. Checking and submitting saves the edited list. The host can
use **Decks and games** from the editor to return to saved lists and recent games.

Preview-card exceptions use an exact confirmation fingerprint and never waive
banned, missing, already-released illegal, or unsupported semantic behavior.
Other seats see only that an override exists, not the implicated private deck
entries.

## Use the table

The table renders only the current projected state:

- each player sees their own hand while opposing hands remain counts;
- graveyards, exile, command zones, battlefield objects, the stack, life, and
  commander damage use public projected data;
- card inspection follows hover, keyboard focus, or an explicit compact-layout
  dialog and falls back to projected text when art is unavailable;
- tapping, counters, attachments, combat assignments, and terminal results
  update only after an authoritative packet. The printed face rotates when a
  card is tapped, and the card’s accessibility description reports its state;
- an Equipment or Aura sits beside its attached permanent and opens in the
  card viewer on hover or focus. An attachment to a player stays on its board.
- your draws and mills appear together when they arrive in the same update.
  Draws animate from your library to your hand, and mills highlight your
  library. Lands and spells committed from your hand move toward the
  battlefield or stack. Public combat damage highlights the visible recipient,
  and the public result notice pulses when a player is eliminated. Reduced
  motion turns off these effects and keeps the text notices visible.
- the complete public log is paginated from the durable record through
  spectator visibility filtering. Filter **Recent activity** by game turn,
  seat, or action. The turn filter uses turn starts in the recent window, and
  **Full log** opens the durable history. Recent activity links publicly
  visible cards to the viewer. Destruction entries show the outcome and, when
  the recorded event identifies it, the spell or nearby combat damage involved.

Highlighted cards and the action tray are two presentations of the same
server-issued action IDs. Click or drag can select an action but cannot bypass
timing, priority, cost, target, semantic, fidelity, or capability validation.
Versioned generic forms render server-issued modes, targets, ordering,
assignments, private selections, and confirmations. Unknown forms remain
unavailable rather than being guessed.

Use **All opponents** to see the opposing boards or select a seat to
give that opponent the full upper row. In **Table settings**, use
**Opponent board widths** to change how the boards share the row. Use
**Detach boards** to move selected opponents to a second window, stacked
vertically beside a copy of the stack. The second window uses your current
projection for inspection and selection from offered targets. Confirm actions
on the main table. Closing the second window returns its boards to the table. Seat buttons show eligible
targets while a target choice is open. On short or narrow screens,
**Your board** switches back to your own battlefield.

Each board separates lands, creatures, and other permanents. Opposing lands
go above their other permanents. Your lands sit below yours. A permanent
with a current Creature type appears in the creature group. Lands with the
same projected printing mana output sit together and overlap, even when their
names differ. The lanes use the available space before paging.
Repeated lands and tokens share a count that opens their individual cards.
Use the page buttons in a crowded group to browse the rest of its cards.
**Arrange** changes the order and lane of permanents on your board.
**Reset layout** restores the automatic arrangement.

**Table card size** scales the card displays together. Open **Game menu**,
then **Table settings** and **Card sizes by zone** to adjust one zone
relative to that size. Card pages recalculate as the available space changes.
**Table colors** sets the accent and background tint. Null Priority saves the
selected opponent, card sizes, layout, and colors for the sign-in shown in
**Table settings**. The current layout and colors stay applied while a new
room checks the saved settings for your account. You can restore them by
signing in again with a linked Discord account when Discord is configured.

Click a permanent with an offered activated ability to use it. The picker shows
the effect and available cost information when more than one action is offered.
The decision dock highlights offered targets and payments on the table when
those objects are visible there. Choose a target and a payment separately, then
confirm the commitment. Cancel closes the draft.

When choosing targets, hover or focus an eligible player or card to see an
arrow from the source. If a target is in the graveyard or exile, the highlighted
zone opens a picker for its eligible cards. The arrow stays on the selected
target while you finish the remaining choices. Target lists group cards under
their controller’s seat label and color. The battlefield gives creatures more
space than the land and other permanent rows. A creature shows its current power
and toughness below the art. Green marks a temporary increase and red marks a
temporary decrease, separately for each value. Lore and wish counts appear in
the center of their cards. Focus a card or open its viewer for marked damage
and all counter counts and types. Right-click a battlefield card or press **I**
while it has focus to open the full card view.

Click an eligible creature on the battlefield to stage it as an attacker.
Drag it onto a defender, or choose one of its highlighted defenders from
the action tray. A detached seat also has a target in the main tray.
Staged attackers turn sideways and keep their current power and toughness.
Click a staged creature to remove it. Use **Declare attackers** to send
the displayed count or **No attacks** to pass through the declaration.
The table applies tapping and Vigilance when it accepts the declaration.

Block choices show current power and toughness below the artwork. Select a
creature and choose a highlighted incoming attacker, or drag the creature
to its destination. The assignments below each attacker can be removed
individually. **Expand choice** gives the grids more room and keeps
confirmation below the scrolling list. For larger groups, use the page
buttons beside that group.

Cards with available actions use a visible outline. Mana symbols wrap onto
additional lines as needed. The command zone shows the printed cost below
the card. Any commander tax appears on its own line beneath the whole cost.
At compact widths, use the card viewer button by your hand for the full
price and rules text.

The stack opens for everyone while it has items. **Minimize** returns that
space to the battlefield and keeps the stack count in the toolbar. A new
stack-targeting draft opens the stack again. Each item has a numbered
position, with the next to resolve at the top. Select an eligible spell to
target it, then confirm your cast. Page buttons appear when the stack fills
its rail. A response's target link opens the page containing that exact
entry and that entry links back to the response. An arrow connects relevant stack items to their targets by default. Hover or
focus a stack item to trace its own targets.

Seat colors match across the battlefield, priority status, stack, and
player-specific dialogs. Seat labels identify players alongside the colors.
A player's board shows a chip for each commander that has dealt combat damage
to that player. The chip uses the commander's original owner's seat color.
Hover or focus a chip to see the commander's name.

The desktop table puts turn, phase and game controls in one header. At
narrow widths the phase controls sit below the turn summary. On phones, the
top-level phase labels stay on one line and routine actions scroll horizontally
when needed to leave the game menu visible. The Stack button sits beside the
battlefield controls. When the stack panel, recent activity and card viewer
are closed or collapsed, the battlefield spans the table width and the reopen
controls stay above it. **Right rail width** in **Table settings** adjusts the
expanded rail on desktop. Battlefield card faces turn 90 degrees when tapped,
with their names and game state kept upright.

In narrow or very short windows, the table-wide card size slider is
available in **Table settings** in the game menu. In compact layouts the lane
labels sit beside the cards. Collapse your hand to give the battlefield
more room while using the opponent views, zones, or current decision.

Each seat’s library, graveyard, and exile appear beside the battlefield.
Hover or focus a zone for a preview, and open it to page through its cards.
The zone browser fills the available rows before paging and keeps the focused
card’s details in view. **Collapse zones** keeps the counts and links in a
smaller area. The library
view shows the library count. Top cards appear when an effect grants visibility.
Public top-card reveals show the card to every seat. Private looks show its
identity to the permitted viewer. Exile uses a card back for concealed cards
and marks a visible face-down card with its status.

When your offered actions include a card in another zone, the hand area shows
a shortcut marked with its source zone. The acting player sees the offered mana
cost on the shortcut. Select the card to choose an action or inspect its full text. The mana symbols
are bundled with the browser. [Mana by Andrew Gioia](https://mana.andrewgioia.com/icons.html)

The hand shows complete printed faces when tall and art crops when short.
The mana cost stays visible in both layouts. A card shows its name when artwork
is unavailable. Cards shrink when the row fills, and page controls reach the
remaining cards. Hover or focus a card for a full-face preview. Drag the hand's
resize handle or focus it and press the Up or Down arrow. The battlefield uses
the remaining space. **Use art crops at medium hand height** in **Table
settings** changes when the hand switches to art crops.
On desktop, the zone buttons, action tray and priority controls share the
column beside the hand. At narrow widths, larger decision forms use the full
width below the hand. Phone-width layouts put the zone buttons and priority
controls across the dock so their labels fit. When Pass is the only routine
action, it moves below the full-width hand. Hover or focus a shortened action
to read its full label. **Hand
width** and **Hand height** set the preferred size within the viewport.
Card previews use the copy’s imported printing when available. Faces printed
on the same side share the artwork for that physical side. Current power and
toughness stays upright below a creature’s full printed face when it taps.
**Table card size** also scales the command zone. The table restores saved
sizes when opened. Choose a preset or customize the accent and background tint
in **Table colors**. Null Priority saves these colors for the current guest in this
browser.

Lands use smaller cards that wrap into rows and scroll when needed.
The land lane groups lands by printed mana output where that data is
available. Matching unmarked lands and tokens can share a stack.
Choose its count to act on an individual card. **Arrange** lets you
change a permanent's lane or order for your view. Equipment and Auras
appear beside their permanent with a connector. Hover or focus any attachment
to inspect it. Adjust **Battlefield lane sizes** in table settings to give
lands, creatures, or other permanents more room. A wide battlefield with a
few permanents places lands and other permanents beside the taller creature lane.

Click an eligible attacker and its defender, or drag the attacker onto the
defender. Blockers work the same way. Multiple blockers on one attacker appear
in one group. Incoming attackers show **Blocked** or **Unblocked** as you
assign blockers. Choose **Confirm no blockers** when no assignments are
made. Declared attacks draw arrows from the attackers to their defenders.
Remove an assignment or clear the draft before confirming.
Battle lanes identify the protector, and planeswalker lanes identify the
controller. Choose a protector in the decision dock when a Siege enters.

Choose spell modes in the decision dock. The modes stay in printed order,
and each target group identifies its mode. Select eligible targets on the
table for the active group. Changing modes keeps targets that are still
legal for the selected modes. Open **Spell text** to read the printed
effects when an offer identifies modes by number.

Target-dependent prices update from the server's quotes for the selected
objects, players and modes. Distinct-target prices count a repeated selection
once. An unavailable target combination or a value of X above its quoted
maximum cannot be submitted as a payable choice. For spells that allow up to
X targets, enter X and select the highlighted cards on the table. The action
tray shows the selection count and offers **Choose from list** to select
eligible cards by seat, including cards behind another board or page.
**Cast with no targets** identifies an allowed empty selection before submission.

The search picker presents the offered card copies, selection count, and
destination. **Find no card** completes a search when the rules permit an
empty result. **Decline** answers the preceding optional-effect decision.
When a fetched land can enter untapped by paying life, the payment appears
after choosing that land. A commander-zone choice names the commander and the
two possible destinations.
Imported printing details follow each card copy, including through a search.
The picker shows the set and collector number when available. If that art is
unavailable, the copy keeps its printing label and readable card details.

Ordered Scry and Surveil label the cards from the player’s private
projection. Hover or focus a choice to see its full card in the viewer.
Drag a card between destinations or use its destination
menu. Drag within a destination or use the arrow buttons to reorder.
The trays identify the next card drawn and the order at the bottom of
the library or in the graveyard. Other seats see only cards that move
to a public zone.

## Mana, priority, and turn controls

Phyrexian casting prices show the mana symbols and the life amount for
each available payment. Choose one before confirming the spell.

Automatic mana selects from authoritative mana abilities and routine payment;
manual mana lets the player choose the activation order and exact issued modes.
Choose **Use manual mana** on a prepared spell, tap mana sources, then choose
**Resume cast**. The current offer keeps still-available choices and refreshes
the spell’s payment options before commitment.
Only an unchanged pure tap-for-mana activation can be undone before spending or
passing. Costs with sacrifice, life payment, restrictions, or other side
effects are not locally reversible.

**Pass priority** or **Resolve** passes once from your seat. **Pass turn** at
the bottom right keeps passing your priority during the current turn, even
when a spell or ability is available. It declares no attackers whenever an
empty declaration is legal. Required attacks, blocker declarations, and other
required choices wait for you and end the turn yield. The turn yield also
ends when the next turn begins or you refresh. **Cancel pass turn** holds your
next priority. **Resolve stack** passes your priority while the current stack
resolves. A required choice, a new stack item, or a changed response offer
returns control to you.

Open **Priority stops** beside **Pass turn** to hold at specific steps, for a
new stack item, or for graveyard activity. Auto-pass honors these stops,
including in fast mode. A manual pass acknowledges the current
stack and graveyard activity. Choose **End step before my turn** to hold during
the end step that precedes your currently scheduled turn. Extra turns and
whole-turn skips are included in that schedule. Choose a phase on the turn
rail to edit its holds. During combat, the rail shows each step and lets you
set its stop directly. To hold only during a selected opponent’s turn,
choose that seat in **Priority stops**, then select its steps. Use **After
attackers are declared** to hold for a declared attack. Before the first
main phase, choose **Main 1** and **Advance to first main** to pass your
priority until that boundary. Required decisions and any selected earlier
holds can interrupt the advance.

Auto-pass handles routine priority, including a window with only ordinary
mana abilities, while keeping meaningful spell and land offers available. After manually passing through a window with only optional
activations, Auto-pass remembers those unchanged offers for the current turn.
Use **Auto-pass through optional activations** for all such offers, or choose
**Skip unchanged this game** for one ability in **Priority stops**. The
individual setting lasts until refresh and holds again if the offer changes.
**Full control** holds your priority at each window.

Open **Loop shortcut** to record your accepted actions until the same visible
priority window returns. Choose a finite repeat count and whether to hold
your next priority or resume your usual settings. You can also hold
immediately. Each repeated action uses a fresh offer and each other player
retains their ordinary response windows. An observed response, changed offer,
or required choice can interrupt playback.

Combat forms use the current legal assignment maps. Damage shows the assigned
and remaining amounts beside each source and its recipients. Use **Assign
remaining attackers** beside a defender to set all remaining eligible
attackers to that defender. The server still validates the complete
declaration. Concession uses a
true-only confirmation on an active player decision. The player stays at the
table as a spectator while play continues. A completed game removes
gameplay controls and preserves the result after restart. Choose **Decks and
games** to open your saved lists or recent matches. The host can choose
**Play again with these decks** to prepare a fresh table. Players can join
that table, change their deck, and start a new match. The original game remains
available in **Recent games**.

## Inspect, stop, and resume

The card viewer follows hover and focus on the table. Press **Alt** to pin the
current card and select its rules text. Press **Alt** again or choose **Unpin**
to close it. **Pop out viewer** moves inspection to a second window. Recent
activity opens by default and includes attack destinations, damage and loss
reasons. Choose **Enlarge** for more room or **Full log** for earlier events.
The list collapses when you open the viewer window. Choose **Show recent
activity** to reopen it. Your library, graveyard, and exile are next to your hand. Opponents’
hand counts are public. **Revealed hand** opens the cards the current seat is
allowed to see.

Use **Filter cards by name** to narrow the cards offered in a search. The
filter keeps your selection. Creature-type choices start with types in your
deck. Search or choose **Show all types** to find any other legal type.
Scroll through options in the decision pane. The confirmation controls sit
below the choices. **Expand choice** opens a larger panel and preserves your
selections.

During resolution, choose **Pay** or **Decline** and confirm in the action tray. If you remember
a response, the browser uses it only for the matching trigger in this game
when the answer is legal. The game menu clears remembered responses.
For a simple Cascade choice, **Yes, cast** and **No, decline** each submit
directly. When casting requires additional decisions, **Yes, choose how to
cast** opens the offered targets, payments, or options. Priority windows
before and after the choice still use your priority controls.

Hover, focus, or use **Inspect** to see current power and toughness, marked
damage, counters, and the active face. Planeswalker cards show their current
loyalty on the table. Select a planeswalker to see the loyalty abilities
available in the current decision window. **Game menu** contains playtest
feedback, build details, the public log, and match controls.

Every game member can inspect safe lifecycle metadata. The view contains no
record path, checkpoint, private zone, capability, or analyst artifact. Only
the room owner can request an administrative stop or resume. The stop is
durable and disables actions for every seat; resume returns to the preserved
decision after refresh or process restart. During reconnect, the table remains
available for reading. Actions become available after the browser validates
a fresh projection. A retry after uncertain delivery uses the original
command.

Administrative resume cannot clear a rules, semantic, fidelity, abort,
corruption, or completion boundary. A stale tab that loses game access stops
reconnecting and returns to the lobby.

When a required choice uses a newer format, the browser explains the update
and keeps the action’s submit control disabled.

A pending choice with one available action opens directly in the decision
dock. This includes triggered targets, ordering cards after Scry, and damage
assignment. Minimize the choice to inspect the table and reopen it with the
selection preserved.

The card picker shows which cards you can put on the bottom after a
mulligan or discard at cleanup. During a legend choice, it distinguishes
commanders from same-name token copies. When you control several triggers
waiting to go on the stack, drag their cards or use the arrow buttons to order
them by resolution. The first and last labels describe your group. The
active player's group goes on first, then the other players' groups follow in
turn order. The last group placed resolves first.


## Card data and images

The server owns the local Oracle/rulings database and image cache. The browser
never receives a bulk export or arbitrary database query. Visible projected
cards request one constrained same-origin image route; the server accepts only
the pinned Scryfall image reference and caches the response locally. Hidden
libraries and opposing hands do not enter another seat's DOM or image request
set.

Card art is optional presentation. Projected text remains the functional
fallback, and cached bytes are ignored runtime data rather than repository or
package assets. See the [content boundary](../LEGAL_CONTENT_BOUNDARY.md).

## Current product boundary

The current client is a single-node local-development application. Production
accounts, password recovery, rate limiting, hosted operations, multi-process
game ownership, general restricted-mana allocation, every future choice schema,
and a complete accessibility audit are not implemented. Current rules and card
support is bounded by generated [rules status](../RULES_COMPLETENESS_STATUS.md)
and [compiler status](../COMPILER_COVERAGE_STATUS.md).

Use [local operations](../operations/local-app.md) to run the application,
[protocol reference](../reference/protocol.md) for client contracts, and
[visibility](../architecture/visibility.md) for privacy ownership.
