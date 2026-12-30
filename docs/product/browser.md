---
title: "Browser product"
status: "current"
authoritative_source: "web client, projected protocol, server application, and headless browser tests"
verified: "2026-12-01"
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

## Review committed results

Use **Results** to review public rolls, flips, completed ballots and revealed
numbers. A modified roll shows its natural face, signed adjustment, final
result and any disclosed life payment. A flip can report only a win or loss.
Open **Individual results** for batches or **Ballots by seat** for votes. Use the
game log to page back through older activity. A required choice takes priority.
Skip and replay affect only the local decoration. Reduced motion keeps the same
text and controls for reviewing details. If a receipt lacks a natural face,
only the reported result is known.

When a designation or dungeon is active, open **Table status** to see the
holder, current room, paths and completed journeys. The dungeon card beside
each adventurer’s battlefield marks the current room. On a small board,
select its compact map beside the player’s name. Open the card for a larger
map and a list of exits. Only the separate venture prompt can select a room.
The map closes when the visit ends.

Generic decisions use the smallest measured dock that fits the controls.
Dense selections expand within the viewport. The fields scroll independently
of confirmation. Large lists support local filtering and keyboard paging.
Selecting a match updates the draft. Confirm explicitly to send it.
Use the row selector to review a large assignment, distribution or set of
copies. Changing pages preserves the original target positions and shared
budget. A counter-removal offer shows the quantity available of each kind.
When you control another seat, its choice starts with a fresh draft.

The inspector shows relative order for face-down cards when comparable
positions are available in the current zone. A deferred draw remains
unidentified. Printed sides for merged components depend on the current
authorized battlefield object. Unavailable slots remain unnamed.

For development, start Vite with `npm run dev` in `web` and open
`/tabletop-showcase` with both `showcase` and `lab` query parameters set to `1`. The interaction lab uses synthetic
views and an in-memory submission adapter. Choose a fixture, viewport,
perspective, motion preference and lifecycle to inspect a form or result.
The production build omits this route.

To review an interaction in its game context, add `&audit=1`. The local
explorer reuses the game screen and accepts synthetic decisions without
sending commands to a live game. Captured examples preserve the issued
choices. Surrounding seats and the hand can include cards from public
precons for layout review. Diagnostics also includes representative forms
and artificial test cards. Review the narrow and crowded views using the
same case link. **Issue notes** stores feedback in this browser and exports
it by category or for all cases.

For a shared review, open **Administration → Animations** at
`/#/admin/animations`. Search by scene or card and filter by animation type.
**Engine captures** replay public events from seeded matches. **Staged
examples** isolate individual movements, effects and figure reactions.
Choose a map and use **Focus board** to enlarge the preview. For a capture,
change **Perspective** to see the same public event from another seat.
Hands stay private. **From the stack** starts after casting. **Full action**
includes events delivered together. Individual resolutions let you inspect
a repeated trigger one hit at a time.

**Sound cues** identifies the planned effects and indicates muted audio.
Save a note under the preview to share it with the other administrators.
Choose **With notes** in the type filter to return to saved feedback.
Each playback variant keeps its own note, including the selected map and
perspective. If another reviewer saved a change, compare it with your
draft before choosing which to keep. **Export saved notes** downloads
the nonempty notes as JSON. Unsaved drafts stay in this tab.

Developers can also use the local viewer described in
[the interaction coverage guide](../testing/interaction-coverage.md).
Select a card movement, effect or figure action and choose **Play**.
Switching examples keeps the table loaded. The first load prepares the
shaders for the table's lighting. To review a life change, try **Each
opponent loses life** on Cinder Vault or search for **Revitalize**.
White light travels from the spell or ability source to the player gaining
life. Violet light travels outward to each player losing life. If the
source is gone or cannot be identified, the effect stays at the life total.
These lights indicate resolved changes and are independent of target selection.

A library animation can reveal only what the current viewer may see.
Opponents draw sleeves. Milling and face-up exile reveal the destination
prints during flight. A shuffle plays on the affected player's deck and
clears previous knowledge of the top card unless the game reveals it again.
For legal gameplay checks, use an isolated game with the rules engine.

For a priced cast that fixes every mode, the form shows each mode once
with its repeat count. Choose targets separately for each use, then confirm.
Large mana pools and combat assignments keep edits when changing pages.
In long orders, activate a row number and enter a new position. Enter moves
the row and Escape cancels. The arrow buttons also work across pages.
When an effect calls for a named card, type at least two characters for
suggestions. Arrow keys and Enter select a name. Confirm separately.

When a group enters the graveyard together and the game requests an order,
arrange the cards from bottom to top. Each owner finishes privately before
the batch appears. For random selection from an exile pile, choose the pile by
its position and counts. The game chooses the card.

For tokens entering combat, drag each card from the battlefield’s creature
row to an eligible defender. Copies use the visible original’s artwork.
The arrow shows your pending assignment. Escape cancels a drag. You can
also use the keyboard to select a token and then a seat or permanent.
Open **Defenders** beside the confirmation button for offscreen choices.
Assignments stay local until you confirm. The original attackers keep
their arrows.

For Myriad, select the opposing seats that should receive copies. Confirm
the number of copies or decline all. If the game then asks where the copies
attack, each card offers only its own legal defenders. Myriad copies appear
sideways because they enter tapped and attacking. Once they enter,
the copies are creatures on the battlefield. Players can target them as
usual when they have priority. The Myriad trigger exiles the copies when
it resolves at end of combat.

An optional search has two separate steps. Declining skips the search.
Starting a search and choosing **Find no card** still completes the search
and any required shuffle. Required searches only offer legal selections.
When a public offer goes around the table, the next player can see previous
public answers. The game applies the shared effect after the final answer.

When a creature must fight, choose an eligible fighter on the battlefield,
then its opponent. **Show choices** lets you review or edit pairs across
pages. For a spell that keeps one permanent of each type, the table shows
your earlier selections. The same permanent can fill another role if it
appears again in the server’s offer. Choose battle protectors and opponents
for transforming permanents by selecting their seats.

When several hits compete for a prevention shield, assign the available
points among the listed hits. Changing shields clears the old split.
Only the final assignment goes to the game. A die that can roll again
offers **Roll again** and **Stop**. Use **Older results** to revisit the
first roll after continuing.

## Join and start a game

Under **Play as a guest**, enter a display name and choose **Continue as guest**.
The browser remembers your guest for up to a year. Returning in the same
browser profile while the session is active can renew it for another year.
Before signing out, clearing cookies or switching devices, open
**Account settings** and choose **Link Discord account** or another available method.
Linking keeps your decks and seats. A display name alone cannot recover them.

When the returning guest notice is enabled, **Welcome back!** can appear on
the home page after the browser restores your guest. If available,
**Link a sign-in method** opens account settings. Choose **Not now** to dismiss
it or **Not you?** to review sign-out. Anyone using the unlocked browser profile
can access that guest. On shared devices use a private window and sign out.

The packaged browser opens Meridian at `/` and also accepts `/tabletop`. Home shows
**Resume a game** for one active or paused game you can reopen.
The room shows seat portraits, deck readiness, and **Room rules** beside the
seats on wide screens. Opening an eligible game loads the 3D scene when the
**3D battlefield** option is on.

When you return in the same browser, a new tab restores your Discord sign-in
while the seven-day Null Priority session is valid. Tabs with an active player
keep that player. If you already have an active Discord session, opening the
lobby in its tab also lets the browser remember it. Null Priority stores its
own session in an HttpOnly cookie. Discord credentials and access tokens stay
out of Null Priority browser storage.

The **Discord** button in the lobby opens the community invite. If your
linked account is a confirmed server member, it opens **#looking-for-game**
directly. This button does not link accounts. To link your guest, open
**Account settings**.

Choose **Account and tools → Sign out** to end the current session and clear
its remembered sign-in. Guests see a warning before they lose access.
**Cancel** keeps the session. **Link Discord account**, when available,
keeps the guest and its decks. **Sign out anyway** ends it. A display name
cannot recover an unlinked guest. Another browser or device has its own sign-in. To return
after signing out or when your session expires, sign in again with the same
Discord account to reopen your saved decks and seats.

If Discord sign-in is canceled or expires, Null Priority returns you to a page
where you can retry or continue as a guest. A failed link leaves your guest
session and saved decks available.

Open **Your profile** for **Recent games** and **Lifetime results**.
**Table settings** opens a dialog. In Meridian, **Default deck style** opens
a separate dialog for your character and sleeve. Only the site owner can
equip the Null Keeper character.

The win rate uses verified wins, losses, and draws. Completed games with results still being
checked or unavailable are shown separately, alongside unfinished and aborted
games. Use **Check more results** to check the next group of saved games.
A concession counts with the final result of the game.
Recent entries show the format, actual table size, and the deck and commanders
you submitted when that information is available. The Games directory
and profile history show summaries while the app checks saved
rules builds. Open and watch controls appear after that check.

Your profile shows **Recorded activity** in full. When games are pending,
choose **Refresh activity**. Totals from analyzed completed games include
incoming damage prevented, damage dealt to battles, recorded stack copies,
battle protector assignments, and life gained or lost from logged effects.
The totals available depend on the details in each analyzed game.
The recorded mana total counts payments for spells you cast, including mana
other players contributed with Assist. This total appears when the analyzed
games contain the required cast payment records. **Turn timing** shows spells
cast in your first and second main phases or on other players’ turns, plus
cards drawn in and outside your own draw step. These are recorded action counts.
If a completed record lacks the required timing fields, the corresponding totals
are unavailable. Saved games are analyzed in the background, including older games.
If the profile fails to load, use **Retry loading profile**.
Administrators with **View game performance profiles** can open
**Game performance** under **Administration**. Choose a game, turn, and activity
or select the slowest capture in the filtered results. Click a flamegraph block
to zoom. **Measured calls** shows elapsed time and thread CPU for instrumented
boundaries. **Sampled Python stacks** shows the distribution of samples within
each phase. The summary and activity list show queue time and server work.
For captured browser commands, HTTP intake covers the time from the server
receiving the request to submitting it to the match actor. The flamegraph
shows the actor's authorization check separately from its queue wait.
Hover **Server to stream** to see the time before stream work began, the actor's
observation time, and the stream's remaining setup time when those measurements are available.
**Delivery estimate** is the decision wait left after subtracting server work
before sending the projection, browser rendering, time from render to
submission, and HTTP intake. It includes stream serialization, transport in
both directions, and browser scheduling before the projection is handled.
The estimate is unavailable when one of those measurements is missing.
Earlier games may have no captured data. A resumed game starts collecting when
its actor processes new work.

Profiles are discoverable by default. Turn off **Make my profile discoverable**
to hide your profile and recorded activity from other players.

Open **Find players**, choose a profile, and select **Add friend**. Manage
incoming requests, outgoing requests, and friendships in **Your profile**
under **Friends**. A request becomes a friendship when the other player
accepts it. Either friend can remove it.

Open **Inbox** under **More** in Meridian or from the Classic lobby to review
table invitations and friend requests. You can accept or decline a request,
cancel one you sent or remove a friend. Requests expire after seven days.
A friend request link opens a prompt for the intended account. Sign out and
sign in as that player in the same tab if the request is unavailable.

A player must be available here or confirmed online on Discord when you
invite them. **Account settings → Let friends invite me when I’m online on
Discord** is on by default for linked accounts. Turn it off to hide from
friends' pickers while away from the app. Both users must be linked members
and confirmed friends. Only **Online** counts for the Discord route. Idle,
Do Not Disturb, offline, invisible and unconfirmed status do not. A fresh
in-app availability listing remains sufficient on its own. Muting Discord
notifications does not change either availability setting. A sent invitation
expires after five minutes even if presence changes.

The account manager can open **Find players**, expand **Manage system accounts**,
search by display name, and toggle **System account**. These accounts can
still use tables and shared links. The player directory and online invite
picker omit them. Codex seats are managed as system accounts automatically.

Open a table invite link and sign in if prompted. To join as a guest, enter
a display name and choose **Continue with invite**. You can also paste a link
from this site or an invite code into **Join by invite** in Meridian or
**Join a table** in Classic. Select a seat and choose **Take seat** to play.
Choose **Watch only** to watch a public game. The host can share the link or code from
the room header.

Open **Invite** in a Meridian room to choose **Invite to play** or
**Invite to watch** for an available player. The list refreshes while open.
The lobby header has an **Available for invites** switch. It starts on for
public profiles and remembers when you turn it off. Private profiles can
opt in with the same switch. Classic uses **Available for invitations** under
**Table invitations**. An invitation gives you
**Accept** and **Decline** on the lobby, room, or game screen. Accept opens the
invited table and keeps any seat you already hold. An invitation to watch
opens spectator access.

Linked players receive eligible Discord notices by default when the server
has enabled delivery. Under **Account settings → Private Discord notifications**,
clear **Send me Discord notifications** to mute them. Online game invitations
and friend requests also have separate controls. The mute cancels queued
notices without cancelling the in-game invitations.

Each new notice opens a separate private thread under **#looking-for-game**.
Only the intended account can act on the link. Thread managers and server
administrators can see private threads. Addressed or invalid notices are
archived. The default limit is seven days from creation. A five-minute game
invitation expires sooner. Archive history can be reopened.

In Classic, open **Ready for a pod** under **Table invitations**. Choose a preferred
format and session length, then select **Mark ready**. People inviting a
player to a seat can see the preference while the browser is available.
**Clear readiness** removes it from the invite picker.

New tables start public. **Games** lists active and paused matches. Completed
matches appear in game history. A saved game that needs its original rules
build shows that status in place of its open controls. Guests can join a vacant
seat at a public lobby. **Invite only** requires an
invitation to play. Use **Watch game** from **Games** or the spectator link
once a public game starts. For an invite-only game, use **Request to watch**.
The host reviews requests from the game and can revoke approved access.
In the spectator view, use **Board view** to follow a seat's public battlefield
or return to the table overview. The view shows whose public turn or decision
is pending.

A spectator can request the hand or submitted deck from a particular player.
That player approves or denies each request and can revoke it at any time.
Spectators open **Shared hand and deck** to request access and view approved
cards. Players review their own requests under **Card sharing requests**.
Each other player's hand and submitted deck retain their own permissions.

Open **Games** and then **AI games** for recorded Codex matches across hosts.
Match rows appear while the app checks saved games. Pending results are shown
separately, and **View game** appears for matches that pass the build check.
The match win rate uses verified results and counts each game once. Results
by model show the win rate per Codex seat for each format. Winning decks
link to an available matching public list. The host can also see the game’s
frozen winning deck name and commanders.

The host can remove a player from an unstarted room. After three consecutive
removals, that player's next attempt sends a request to the host. In **Join
requests**, the host can allow the player to join once more or ban them from
that room. The player can retry joining after approval. Lobbies close after
two minutes without a seated human or the watching host present. Even with
a connected browser, an open lobby closes after the configured period
without a seat or setup action. The default is one hour. A host who is the only
human at the table can also close the lobby from the room header.

Open **Room rules** before starting. The host can set the Commander bracket
and add house rules, such as a restriction on extra turns. Seated players
can read both in the lobby. Use **Clear room rules** to reset them.

In **Game setup**, the host can browse the available maps or keep the shared
random map. The lobby shows the same selection to the other seats. Changing it
before Start replaces the pending terrain and music. The soundtrack follows the
map. Volume, mute, reduced motion and the 2D option stay local to each player.

Choose a saved deck or enter a public deck URL. Open **Paste a deck list**
to enter a deck name, commander, and list. Public URLs can come from Moxfield,
Archidekt, TappedOut, MTGGoldfish, MTGTop8, or MTG.WTF. Paste the deck page
link, including the deck ID (`d`) for MTGTop8 events. MTGGoldfish imports
use the Arena list for card counts and commander assignments. Printing
details are added when the paper export has a unique matching row.
If a provider blocks import, paste its text export. When the list marks
each commander, leave the separate commander field empty or enter either
listed partner. Enter a commander name for a list without a marked leader.
**Import and edit visually** opens the imported cards in the editor. Editing
a saved or submitted deck opens the visual editor too. **Check and submit
deck** stays above the room start controls while you work. The editor shows
**All cards passed rules verification.** in green
when the check passes. Affected cards in a rules review are visible only to
the person who submitted the list.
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

### Pair a personal model

Link Discord and open **Account settings → Personal AI**. Use a trusted
client that supports Streamable HTTP MCP, bearer authentication and repeated
tool calls. A text-only chat cannot connect by pasting a prompt. The
configured Discord-linked bootstrap administrator uses local Codex only.

1. Choose **Pair my model** and name the device. In the client's MCP
   settings, add the server URL and paste the token into its private bearer
   field. Keep the token out of prompts and chat history.
2. Copy the setup prompt into that client. Enter the six-digit code it
   returns in Account settings and confirm within five minutes.
3. Take a seat in an open room. Choose **Use my model**, select one of
   your saved decks and choose **Replace my seat and watch**. The host
   can also fill an empty seat with **Assign pilot**. Copy the prompt
   into your paired client. Keep the chat open and approve tool calls
   as your client requires.

Each player can bring their own pilot. Your client sees your selected
list, your seat’s private choices and its view of the table. Your browser
shows the spectator view. Other players see a **Personal AI** badge.
Until the game starts, **Reclaim my seat** restores your position and
previous table deck. The host can remove a player and their pilot.

Disconnecting stops new moves but leaves the seat reserved. Only the
player who assigned that pilot can reconnect it. Pair again after signing
in, reconnect the seat from Account settings and copy the new prompt.
The host can start once every personal pilot is connected. A paused game
also needs to be resumed.

For another task, finish or disconnect the current one. Open a saved deck
and choose **Review or write a primer with my model**, or open **Artwork →
Illustrate with my model**. Prepare and copy the prompt. Review the result
before using it. An image-capable client can return a PNG or provide one for
**Upload art**. A returned illustration is a private draft until approved
and applied. You can replace your primer draft and save it yourself.
Clear the result when finished. Deck tasks expire after 30 minutes.

**Remove** in Account settings disconnects the named device and clears its
tasks. Sign-out, session expiry or a server restart also ends access. Pair
again after signing in. Remove saved credentials and chat history from
the client separately. Your provider may keep shared content and charge
for its use. Server-funded generation requires a separate grant, including
on servers configured to use OpenAI for artwork.

### Play Commander Campaign

Visit `/campaign` directly. When enabled by the operator, **Commander Campaign** also appears on Home. A new
guest chooses a name and a commander. Use **Deck & reserves** to inspect
the starting list and **Preview a pack** to see the reveal without
collecting anything. Choose **Begin campaign** to start *The Ember March*.

- Sram draws cards from Equipment and Auras. Kemba turns Equipment into Cats.
- Goreclaw develops mana for large creatures that can trample over blockers.
- Talrand rewards well-timed instants and sorceries with flying Drakes.
- Ayara trades creatures for cards and life swings.
- Torbran rewards repeated red damage.
- Tatyova uses green and blue to turn land drops into more cards and life.

The campaign uses one-on-one Commander with 40 life. You take the first
turn and skip its draw. London mulligans have no free redraw. Your
commander and 99 library cards obey the normal construction checks.

**Frontier.** Compare both fronts before you commit. Expand a town's
occupation risk to see exactly which cards the boss gains. Ignoring a
friendly town loses it even if you win elsewhere. A successful rescue
protects the town from the next crisis. Between crises you can reclaim
a town, raid for a focused pack or take a themed expedition. Free
practice keeps the current choice open and pays no rewards.

**Deck.** Start with a complete deck and twelve reserves. Select a card,
choose a replacement, check the pair and save it to Field, Siege or Boss.
You can mark flexible cards for later changes. These names are saved
configurations of one collection. Basic lands and editing are free.
The collection never limits your ordinary multiplayer decks.

**Rewards.** Pack contents are already saved. Open the wrapper, skip the
animation or use reduced motion. Inspect the cards and go straight to
the editor. Extra copies beyond your allowed supply turn into gold once.
Finish any pending card choice to unlock the next expedition. Replaying
an opening doesn't reroll it. The essentials shop at Emberwatch stays open
when all four towns are occupied.

**Return.** Closing the tab does not concede. Reopen the campaign in the
same browser profile and resume the duel. A confirmed surrender or a
rules draw spends a scheduled expedition and earns the one-time defeat
stipend. A technical interruption preserves the expedition. Use the
offered recovery action before choosing another encounter.

**Siege.** After six expeditions you can prepare and retry the final
assault. No new expeditions or repeat stipends are available. Inspect
every enemy substitution. The assisted attempt removes all occupation
packages for that attempt and records an assisted clear. Restoring the
starter and practicing are free.

Campaign progress lives on this server under your guest identity.
Keep the browser sign-in or link an account before clearing browser
storage. Opening the link as a different guest starts a separate
adventure. Account recovery depends on the sign-in methods enabled
on that installation.

### Recruiting a second color

After your second expedition, visit Emberwatch with a mono-color commander.
Each leader has two possible allies. Inspect the color, mana base and cards
that would enter or leave the deck. You can wait or continue with your
current commander. Confirming a recruit chooses one ally for this chapter.

The new commander makes the additional color legal. Your original leader
keeps all three saved decks. You can switch freely between leaders in the
refuge once pending choices are settled. A switch never awards a second
kit or refills the shop. Future rewards follow your active commander.
Starting as Tatyova already gives you two colors.

Select a mono-color starter and open **Meet your allies** to see both
routes before starting a save. At recruitment, choose which deck to use
first. **Siege** is preselected when a gradual rebuild is available. It
keeps most of your current deck, changes some basic lands and adds a few
spells of similar cost and role. **Field** gives you the ally’s complete
deck. Review the swaps and the starting loadout before you confirm.
The suggested spells leave your own edits and flex marks intact. If that
mana base or card combination cannot be adapted safely, use Field and
make the changes yourself. Your original deck stays available either way.

| Start | One possible ally | Another possible ally |
| --- | --- | --- |
| Isamaru | Elas il-Kor adds black | Emmara adds green |
| Goreclaw | Emmara adds white | Tatyova adds blue |
| Talrand | Tatyova adds green | Balmor adds red |
| Torbran | Balmor adds blue | Juri adds black |
| Ayara | Juri adds red | Elas il-Kor adds white |

### Play with Local AI

Open **Play a bot** or visit `/duel`. Choose a featured commander, browse
**Discover**, select **My decks** with your current account or use **Import**
for a pasted list, text file or supported public link. Mark your commander
in the list or enter it separately. **Choose bot deck** uses the same choices.
Imports in this mode stay with the private table. Browsing creates no account
or game. Fresh solo links check for a remembered sign-in even when a lobby
is open in another tab. Check **Playing as** before starting. If you’re a new
guest, type your name to enable **Start duel**. To return to an existing
account, sign in from the home screen instead of creating another guest.
Signed-in players keep the normal navigation and account controls during
duel setup. Use **Tables** or **Decks** to leave and **Duel a bot** to return.

The featured lists come from the authored starter catalog. The mono-color
lists were built offline with the commander-only deck builder and reviewed
before inclusion. Tatyova carries forward an earlier two-color list.
The pilot can also play unfamiliar lists that pass normal room checks.

The direct duel defaults to 40 life and Navigator. Choose 20 life for a shorter
game. To set up a pod, observe a game, or create a custom table, open
**Four-player & observer modes** in the [local demo](../operations/local-app.md#local-commander-demo).
That launcher's **1v1 duel** defaults to 20 life and Strategist and also
offers 40. Both use the app's Commander duel profile and deck checks.
The separate tournament Duel Commander ban list is outside this preset.

- **Start duel** gives you seat A. Try Sram against Goreclaw to compare
  equipment pressure with large creatures, or Talrand against Torbran to
  practice timing a response.
- **You + 3 AI** gives you seat A and three independent opponents at 40 life.
- **Watch 4 AI** hands the host's seat to the last pilot. Watch public actions
  and combat as a spectator. The host keeps the stop and resume controls.

Set **AI difficulty** before starting. The slider applies to all AI seats
in a preset match. For mixed levels, assign seats separately at a custom
table. The levels describe how the pilot evaluates choices, without a
promised win rate.

| Level | What changes |
| --- | --- |
| 1 · Learner | Develops mana and takes straightforward plays in offer order. |
| 2 · Standard | Compares board value, color needs, costs and potential targets. |
| 3 · Tactical | Weighs removal, protection, evasion, trades and finishing attacks. |
| 4 · Strategist | Also compares short sequences, evaluates board-wide effects and keeps defenders against counterattacks. This is the default. |
| 5 · Navigator | Looks for connections in its own deck, checks alternate targets and payments, and estimates combat on the return turn. |

All levels use the same rules and deck checks. None can inspect opponents’
hidden hands or see future draws. Navigator can use its own submitted list,
without the draw order. Read [how the pilots make decisions](local-ai.md)
for examples and limits. Levels describe behavior and do not guarantee a win rate.

For another deck, choose **Open custom table**, then **Add Local AI** in
the lobby. Select an open seat or explicitly hand over your seat. Use a demo
list, saved deck, pasted list or public deck link. Wait for the same deck
review as for a human player. Replace seats before starting. During play use
**Priority stops** for your own responses and **Game menu** to stop or
resume. Allow time for setup and for the engine to resolve each stack item.

When the pilot cannot answer a required choice, the table pauses with the
seat and revision. Save the game identifier and revision for reproduction.
Resume retries the current decision. It cannot supply missing card rules.

### Configure local Codex seats

If your account has permission to configure Codex seats, open **Add Codex
seat**. The next open seat is selected automatically. You can choose any
other open seat. Select **Saved deck** under **Deck source**
to use your own library. The host can also choose **Use Codex for my seat** and confirm **Replace my seat with Codex** after
entering the deck and model settings. The host gives up that seat and watches
the match. The host can still configure other open seats and start the game
once the Codex decks are ready.

In Meridian, **Fill vacant seats with Codex** picks defaults at random from
your saved decks. Each seat has a deck selector labeled **Deck name — Commander**.
Deck checks run independently, so the host can submit a deck or invite people
while another seat is being checked. In an open lobby with this setup, a
joining player takes the lowest available seat, including a seat occupied by
one of these Codex pilots. If that player leaves before the game starts,
the prepared Codex pilot returns while the host's permission remains active.
Open **Invite** to find players and choose **Invite to play** or **Invite to watch**
where the table allows it.

The host can pick an occupied seat under **Starting player** or leave it on
**Random**. Under **Advanced settings**, the host can set the starting life
total for every player. The default is 40 life.

In Meridian, **Tables** puts **Host a table** above **Join by invite** on the
left, with public listings in the taller right column. The list refreshes while the lobby
is visible and offers **Join table** for open seats and **Watch game** for
public matches.

In Classic, under **Games**, choose **Play** to host, join or resume a game.
**Public tables** lists open tables and visible games.

## Build and save decks

In Meridian, open **Decks** to browse **Saved**, **Followed**, **Liked**,
**Discover** and **Precons** in the same directory. Choose **New deck** to
create or import a list. Select a saved deck to edit it, then use **All decks**
to return to the directory. On wide screens, open **Discover** in the editor
to browse public decks alongside your work.

Choose **Precons** to search ready-made decks. Open a deck to review it
and choose **Save to My Decks** to keep a copy. **Back to Precons** returns
to the list with your filters intact.

In Classic, **Discover** shows public lists on the left, the editor sits in
the center and **Your decks** appears on the right. On narrow screens, use
the panel controls to switch between them. Choose **Focus mode** to hide
both side panels and **Exit focus** to restore them.

To import from ManaBox, choose **Deck text or JSON**. Paste the list or
use **Open text or JSON file** to select a `.txt` or `.csv` file, then
choose **Review import**.

- For deck text, keep both partners together under `// COMMANDER`. A blank
  line after that block starts the mainboard. Keep the companion under
  `// COMPANION`. Sideboard, maybeboard and token sections stay separate.
  Custom text can use bracketed sections such as `[COMMANDER]` and
  `[CREATURES]`. The editor preserves distinct printings, starred collector
  numbers, `*F*` foil finishes and `*E*` etched finishes when supplied.
- A ManaBox collection CSV contains printing details but omits deck roles.
  Export one list at a time. After importing, select each leader and change
  **Board** to **Commander**. Check companions and other sections before saving.
- For a shared ManaBox link, download the deck as text first. Review the
  commander assignments and card counts before replacing a draft.

Import a public deck from any of the supported sites above, or choose **Build from
scratch** to start with an empty list. In the visual editor, **Card grid** shows
multiple card images alongside their names. The selected card keeps its
printing and editing controls in both views. Commander and Mainboard are
selected on open. Toggle any of the section counts to show those sections
together. The default order puts commanders first, then groups cards by type
and sorts names alphanumerically within each group. PDF exports and manual
print sheets use this default order, with tokens last, regardless of the
selected display sort. Sort by name, mana value, card type, quantity, board,
or first tag.
**Filter by tags** requires every selected tag. **Group by tags** shows a card
in each matching group. To create tags, select a card and enter comma-separated
labels in **Tags**, or use a quick-tag button.
In Artwork, older List and Mystery Booster references can resolve by card,
language and collector number when the catalog has one matching printing.
If the selected image is unavailable, a labeled default image appears in
the card grid. This preview leaves the saved printing and generation input
unchanged. Choose **Printing** to select a different edition.

Choose **Browse printings** for the current artwork, approved custom
alternatives, official printings, and available foil finishes. Custom artwork
appears first. The current card has a dedicated preview beside the choices.
The set menu filters by set code or name. Use the arrow keys to focus a choice,
Enter to select it, Page Up and Page Down to change pages, and Escape to close.
Use **Compare printings** to see both cards and choose a finish. **Tokens** includes the catalog-linked tokens
created by deck cards. Selected token printings are saved as deck accessories
outside the starting deck. Open **Keyboard controls** for the editor shortcuts.
From a card row, use the arrow keys, Home, or End to select cards. Press `/`
to filter the deck, **A** to search for a card to add, and **P** to browse printings.
Use the arrow keys and Enter to choose a catalog search result. **Group by tags**
organizes the view using authored tags and the latest review's role assignments.
Search the current catalog
by card name or alternate face, choose
the destination section, and adjust quantities from the list. The overview
shows the starting count, commander, colors, nonland mana curve, and colored
pips from catalog mana costs. The pip counts include each starting copy and
group hybrid and Phyrexian pips by their printed symbols. The mana production section counts each starting copy once per possible output
listed in the catalog, including colorless mana. A card can appear under
multiple colors and its abilities may require conditions.
Open **Opening hand** to sample seven mainboard copies or see the odds of
drawing each number of lands and listed early mana sources. These estimates
use the front type line and catalog-listed outputs on lands and cards with
mana value 0–2. Changing the mainboard clears the sample.
**Deck performance** in the visual editor shows your completed games with the
same saved Commander list. Edits to the commanders or main deck can change
which games match. These results are visible only to you, including when you
share a deck.

**Save draft** keeps the latest editing revision in the library.
**Check legality and card coverage** shows construction, legality, and rules issues above Export.
Choose a flagged entry to focus its exact printing. Editing the list clears the results.
Checks also queue identified coverage gaps for implementation, even before you save the deck.
In the lobby, the host sees how many submitted decks have full card coverage and which
seats have missing or unverified coverage. Only the submitting player sees the card names.
**Check and start a lobby** opens a lobby and starts checking the selected revision as soon as it
opens. The ordinary deck checks and preview confirmations apply.

A public link import into an empty draft shows cards in the editor while
Commander legality and rules coverage run. The draft keeps its source link.
Use **Text and import** to add entries or preview a replacement. **Changes if
replaced** shows additions and removals by section and printing. Confirm a full
replacement to change the draft before saving. Open **Export** for TXT, CSV,
clipboard, or a portable Null Priority JSON copy with quantities, sections,
tags, printings, and public import provenance. Use **Open text or JSON file** to
reopen the JSON copy.

**Export PDF** defaults to nine upright 63 × 88 mm cards on US Letter
with 2 mm gaps and no bleed. For two columns of four rotated cards, select
**2 × 4 sideways**. Choose Letter or A4. Set **Bleed per edge** in 0.1 mm
steps, up to 2 mm on nine-up Letter sheets or 3 mm on the other layouts.
Choose mirrored artwork or black for the bleed. The gaps widen automatically
when adjacent bleeds need more room. Trim using the marks on the front.
The PDF requests Actual Size in viewers that honor its print settings. Selected full-card artwork
uses its original PNG. Entries with illustration-only artwork use the
chosen card printing. Choose fronts only, a playtest card back, or a PNG
or JPEG from your computer. Fit the whole back to the card or crop to fill.
Two-sided exports pair each front sheet with
its mirrored back for a long-edge flip. The default includes commander, mainboard, sideboard, and listed token
printings with their quantities. Set individual **Token copies** as needed.
Choose **Include Maybeboard** to print optional cards.
Use **First sheet only** to test alignment and **Adjust back alignment** to correct a measured offset.
In your PDF viewer, verify Actual Size and the printer's paper settings.
The PDF requests single-sided printing so you can feed the back manually.

On a Windows host with a local print profile, open the app through
localhost to use **Direct print with manual flip**. Allow the app to print
this deck, then submit the test front and back individually. Wait for ink
to dry, flip on the long edge, and reload the same sheet with its unprinted
side up and the same short edge first. Confirm the alignment to unlock the
remaining sheets. The app requests the chosen paper size, Actual Size, color and
single-sided jobs. Epson media type, quality, and color management use the
Windows printing preferences for that queue.
The **Tokens** section keeps listed token printings for reference outside the
playable deck. Deck checks exclude those entries.
Choose **Remove saved deck** in the editor and confirm to remove the list from
the library. Existing tables and rematches keep their submitted deck.

When leaving an editor with unsaved changes, use **Save and leave** to commit a
revision, **Discard changes** to clear the local draft, or **Keep local draft**
to continue from this browser later. Reloading restores the local draft for
that account and selected revision. Review and apply an import before saving
its contents.

The **Revision summary** at the bottom of a saved deck shows additions,
removals, printing changes, and primer changes where both revisions have a
recorded primer. You can open the previous revision in a read-only editor.
**Check Commander legality** evaluates both saved lists against the current
catalog and shows the check date.

Use **Discover** to filter public lists by name, commander, bracket, or creator.
**Your decks** can filter saved lists by name, commander, or bracket. The
followed lists also offer a creator filter. Bracket choices reflect the labels
set by deck owners.
Discover opens decks in the read-only visual editor. **Follow** adds the deck
to **Followed** and keeps it current with the creator's public edits. You can
play the latest public revision or open an earlier published revision with
**Deck revision**. **Add to Saved decks** makes a private, editable copy of
the revision you’re viewing. Choose **Unfollow** on the deck or in your library.
If the creator takes the deck private, the card lists become unavailable. The
creator sees how many signed-in players opened the public deck.
**MTG format** sets the saved list's actual format label. Null Priority tables
and Commander deck checks currently run Commander. **Discover label** is an
optional Curated list or Challenge list label with a creator note.
**Export deck** offers decklist text and a portable file for the current public revision.

New drafts start with public listing checked. The first save and any change
to visibility ask you to choose **Save as public** or **Save as private**.
Later edits keep your saved preference. Public listings let others discover
the list, view its selected art and copy the deck.

When importing a link or pasted list directly into a lobby, choose either
save option or **Use without saving**. The last option keeps the submission
available at that table without adding a deck to your library. Choosing an
existing saved deck does not change its visibility.

The **Deck primer** opens as a reader with a table of contents built from its
headings. Choose **Edit primer** to change and save Markdown. Primers on listed decks
start public. Set **Primer visibility** to **Private** for owner-only access or
**Followers only** for the players who follow that deck. A private deck keeps
its primer visible only to the owner. During a game, choose **Primer** next to
the library. The same contents navigation opens the submitted deck's primer
and any opponent primers you can read. Wrap an exact card name as `[[Card Name]]`
to preview its art and rules in a primer or review. Hover or focus
a reference for a quick preview, or select it to open the card viewer.

When granted access to **Codex deck tools**, choose a review bracket and
playstyle, or give a brief for this draft, and use **Review deck with Codex**.
Review and Primer use separate model and reasoning selections. If the
server cannot load its model list, use **Refresh models**. Each action
still requires its own permission and an available model.
A short Commander list receives suggestions to fill its open slots alongside
swaps for existing cards. **Apply all changes** loads the validated packages
into the editor. Save the draft when the new list is ready. The current brief
takes precedence over the saved bracket and general preferences. The review
leads with the deck's plan and
limiting problems, followed by paired card changes. Each package explains
the setup, first return, alternative, and tradeoff. Open **Engine and stress
analysis** for the commander, supply, conversion, replenishment, support,
finish, and other findings.

Reviews of an unchanged saved list appear under **Deck reviews** for that
revision. Open an older revision to read its reviews and decisions. Approve or
reject each set of paired changes, then choose **Stage approved changes** to
validate that subset together and load it into the editor. **Save draft**
creates the next revision. Review tags use `archetype:<slug>` and `role:<slug>`.
**Suggest replacement** limits the analysis to a selected mainboard slot.
**Known combo matches** checks the starting list against a curated reference
set and shows setup, output, and ways to finish.

Select a commander to enable the Codex deck action. With only a commander in
the starting list, the button says **Build deck with Codex** and builds the
mainboard. Adding a mainboard card changes it to **Review deck with Codex**. Enter a playstyle and target
bracket, or leave the playstyle blank to let Codex infer one. The proposal
must pass catalog construction checks and the selected bracket's Game Changer
limit before you can apply it.

A generated primer covers piloting, card roles, and tutor targets. If the saved
deck has an empty primer, the first result saves automatically and keeps the
existing visibility. A replacement opens as a draft for you to review and save.
Generation continues while you navigate, and each editor can run a review and a
primer independently. Choose **Expand primer** for a larger reader with the same
table of contents in the editor, Discover, and during a game.

The **Tokens** section lists token variants from cards in the deck and names the
cards that produce them. Select a token to check its color, type, stats, and rules
text. **Browse printings** shows editions of that specific token. To use custom
artwork, add the token to the deck and save the revision, then open its artwork
manager.

In **Alternate artwork**, the **Card workspace** shows the saved deck and its catalog-linked tokens on an adjustable card rail.
Opening it from a saved card row selects that card. The rail starts with the commander, then orders cards by type and alphanumeric name. Use the board and type filters to narrow the list.
Choose a template and adjust the recipe for the selected card. An unconfigured card without artwork inherits the recipe when selected.
Choose **Save template** to reuse the selected recipe across decks. Give it
a name and choose an applied card or matching draft, or generate a new sample
on a chosen card. **Use this sample** confirms the preview without changing
your applied deck artwork. Review the recipe and visibility before saving.
Public sharing starts checked and requires explicit confirmation. It shares
your display name, preview and written recipe, even if the deck is private.

In **Browse gallery**, choose **Curated**, **Community** or **My templates**.
Search by creator, sample card or template name. **Use this template** loads
the recipe into your current editor. From the standalone gallery, choose
a saved deck first. Loading a recipe starts no render. You can make your own
templates private or delete them without undoing other people's previous uses.

Click a card image to choose the printing used as input for future renders.
**Generate** on any card uses the currently selected recipe. **Generate all** queues that recipe for the saved deck, skips matching applied artwork when there is no newer mismatched draft, and reuses the latest draft when its recipe and selected printing match. **Review & apply** shows the
deck’s current artwork beside the new draft before you confirm the replacement.
Expand **Check the printed text against the card** to compare its rules, mana cost, and stats on any draft.
For one draft, review any text warning and click **Approve & apply**. You can keep the draft without approving it.
**Approve all** lists the ready drafts in the current scope, including cards outside the viewport. Confirm **Approve and apply** to include text warnings and manual-review layouts in one private revision.
**Discard all drafts** clears finished, unapproved drafts in scope. It keeps applied artwork and lets active renders finish.

For duplicate cards, use **Split copies** to give each copy its own numbered tile. Existing numbered drafts and applied copies open separately.
Choose **Printing** on a tile to change that copy’s input for future renders. **Use shared printing** restores the common input.
If a copy has several drafts, choose the one to apply on that tile before approving the group. Each slot takes one draft. A shared-print card uses one tile per copy for both halves.
The private artwork archive includes the copy number.
For flip cards, import one portrait with both orientations. Uploads opened from either half use the same artwork slot.
Returning to the deck keeps unapplied drafts, input printings, and recipes in this browser.
Use **Generate again** on a draft or applied card to describe a correction.
The edit starts from that image and its saved recipe. When you select a
different recipe, you can leave the correction blank and start a new draft.
**Discard draft** deletes an unapplied draft after confirmation.
Applying artwork saves the image with its artwork revision. The artwork
archive includes the recipe used by each applied face when it is available.
The render list distinguishes queued and active work and shows when the image
provider declined a request.
The default pending limit is five. The **Queue artwork without the pending-render limit**
permission lifts that account limit while the renderer continues to queue work against provider capacity.

**Advanced tools** keeps source printing selection, uploads, frame inspectors, and image repair tools together.
Finished studio cards use 63 × 88 mm trim (63:88). Template previews preserve the original full-bleed compositions.
The optional alternate title leaves the original name on the card. Flavor text is a separate paragraph after the rules.

In **Template library**, search the starting templates by name, example card,
or ingredient. Choose **All templates** under **Preview collection** to browse
the complete image gallery in collection groups. Hover a tile to enlarge it and click the tile to select its recipe. **Artwork gallery** in the main navigation opens
the public gallery for players with artwork access. Visitors can still read
published examples at `/artwork/templates/`. Null Priority Local also serves the public
showcase at `/proxies/artwork-templates/`.
Under **Administration → Artwork templates**, browse a scrollable gallery by
template name, example card, ingredient, collection, or draft status.
**Generate all drafts** queues a new preview for every template. A successful
render replaces its saved draft. Approved previews continue serving the gallery
until a replacement is approved. **Retry failed** queues only failures in the
current batch, and both actions report progress above the gallery. Thumbnails and statuses update as work finishes. **Drafts** shows
generated and uploaded previews, and **Needs attention** surfaces failed jobs
and drafts whose recipes changed. **Cancel generation** stops queued work
and keeps finished drafts. **Abandon and discard all drafts** stops the batch
and clears every draft and its pending recipe edits.

Open a card to compare its public preview, draft, and source printing alongside
the canonical card fields. Use **Previous** and **Next** to work through the
filtered gallery. **Edit recipe** changes the example card, exact printing,
ingredients, and visual direction. **Lettering integration** controls how
closely the title and rules follow the artwork. At lower settings they use
defined panels, while higher settings place lettering on quiet surfaces
within the art. Use **Focal subject** to describe what the image depicts.
**Save recipe with draft** stages edits until approval. Regenerate the draft to
see those edits in the rendered artwork. Draft generation
uses the latest published preview or the bundled example as a visual reference
for the recipe’s treatment.

Choose **Generate draft** or **Retry draft** for an individual template, or
upload a complete preview PNG. **Approve and publish preview** publishes the
displayed draft. **Discard draft** removes it from the review gallery. **Approve
all drafts** publishes all current drafts and their staged recipe edits together. The public gallery displays
the latest approved preview or the bundled example. The previous approved preview
is available in the review dialog until a newer approval replaces it.

**Inscribed legends** combines
lettering with surfaces such as tapestry, carved stone, or printed banners.
**Special layouts** shows treatments for forms such as Aftermath, Prototype,
Spacecraft, and transforming Sagas. **Poster editions** uses hand-cut type,
open reading areas, and limited print palettes.
Complete cards with integrated lettering or a structured layout use manual
review of the printed text and symbols instead of OCR. The comparison shows
the exact fields, including both parts of a split, Adventure, Room, or flip
card, or the selected side of a double-faced card. Select a template or click
**Use recipe** on a collection card to fill the recipe form for the current card.
The preview illustrates the treatment on its example subject. Template names
describe the visual style. The selected template summarizes the art, palette,
framing, and text treatment. A recipe carries
the art technique, palette, frame, and lettering across cards while each card
has its own subject. Use **Creative distance** to restyle the source, recompose
around it, start a new scene, or interpret the subject more freely. New template
selections start at **New scene**. Fresh complete-card drafts use the deck’s
saved printing unless you choose another base. Use the printing picker to choose
an alternate. In the detailed studio, you can explicitly choose applied artwork,
upload a reference, or turn the reference off for the selected face. Creative distance controls how
closely the renderer follows the reference. A correction with written feedback
starts from the exact draft or applied image you opened.
Under **Adjust recipe**, **Browse ingredient descriptions** offers reusable
ingredients first. Search or show specialty ingredients to find directions
loaded by other recipes. Changing a preset’s ingredients uses your selected
directions in place of the starting preset’s combined style notes. Pin any direction
to keep it while remixing. Blend a secondary style into the background,
subject, or print texture. Up to three effects can sit behind, over, or
through the frame, each with its own strength and placement.

**Add custom ingredient** in the recipe editor saves and immediately applies
your visual instruction. You can select it in other recipes or decks.
**Make an ingredient** saves one to the library for later use.
**Break down a reference image** proposes reusable ingredients from the
current base or an uploaded image. Review the pieces before using or saving
them. Store a named recipe or assign it to a group such as creatures or lands.
**Deck runs** takes the selected card's recipe or a saved group recipe and shows progress for each card face.
**Stop after current card** pauses the run before starting the next face. Completed drafts remain available for review and application.

Layered artwork uses a shared canvas for the art, frame, foreground, and
transparent lettering. Art-led layouts can continue the illustration beneath
the rules or set the rules in an offset caption. **Inspect seams and trim**
enlarges the rails, header, and lower printed area. Refining a draft keeps an
earlier version available alongside the original printing.
**Manage artwork storage** lists unused candidates and their cleanup dates.
Keep a candidate to protect it, or explicitly confirm removal of selected unused
items. **Download this deck’s artwork folder** exports a private archive grouped
by owner and deck with a JSON manifest.

**Copy deck URL** copies the saved revision's address. The owner opens the editor
at that address. Other visitors can open the read-only view while the deck is public.
**Share saved revision** creates a read-only link to the saved list. Anyone
with the link can open the list or download its Null Priority JSON. The link
has its own access control. Rotating or revoking it disables the previous URL.
Archiving the linked revision also disables it.

In the visual editor, choose **Artwork** beside a card or **Browse custom artwork**
from the printings gallery. An approved candidate can be applied to a single
face. The editor shows the alternate title. Compare using **Show original
printing**, or remove a custom face with **Use original printing for this card**.
The selected Magic printing and custom artwork are separate presentation choices.

**Alternate artwork** opens a separate page for the saved revision. Use the
browser’s Back button or the deck link to return to the editor. Choose a card
face and import an original PNG or generate an illustration. If your account has permission to
use Codex artwork, save a deck theme, optionally describe the illustration,
and choose **Generate with Codex**. The finished image opens in the candidate
preview for review. On a server configured for API generation, the generation
and retry buttons show that they use API credits.

With Codex and complete-card verification enabled, first import your source
as an **Illustration** and review its artwork. On that preview, enter the
alternate title and a specific visual change, then choose **Compose complete
card with Codex**. For the next pass, open that candidate and choose **Edit
this complete card with Codex**. Codex edits the selected image. Each pass
creates a candidate for the same canonical face and preserves the earlier
image for comparison. When the automatic text check finds a mismatch, the
candidate shows a warning. Compare the printed text with the canonical face
in the preview. If it matches, acknowledge the warning and choose **Approve
for face**. If the image needs a correction, request another edit. An edit can
request a bracketed type label such as **[Legendary Creature/Sliver]**.

When a source has an embossed Overframe title band, select **Overframe title
band** under **Complete-card layout**. The preset gives the main title the band
and puts the canonical subtitle and mana cost in the row beneath it. Set
**Subtitle and mana row (% from top)** to set that row's target center. The
default is 12%, as used for the White Phantom Beast proof. The preset asks
Codex to retain a matching source title and its cap height, and it specifies
the bracketed type, small caps, and compact rules style. The subtitle is
printed directly over the existing artwork. Compose or edit
with an authorized source image. Review the generated lettering and
placement before approving the candidate.

Use the YGOPRODeck card database link to look up a specific Yu-Gi-Oh!
artwork. For a layout based on a printing, retain the authorized full-card
source image and its variant. A cropped artwork image omits the original
frame. Import the source JPG or PNG as an Illustration using **Original image**.

To extend a standard printing into overart, open **Alternate artwork** for
the destination MTG face. Choose **Yu-Gi-Oh! overart** as the image format,
enter the alternate display name, and select the cropped illustration or
full printing. Cropped illustration is the default. Enter a YGOPRODeck
artwork ID to open the exact cropped image, save it once, and import the
local JPG or PNG. Codex receives the cropped picture and the reusable
Amber Overframe layout as separate references. Choose
**Extend artwork into a blank with Codex** and describe what should come
forward, such as a large recognizable part of the subject in front of a
copper rail. The first pass asks for a uniform 25% foreground enlargement
relative to a conventional fit in the picture window. Inspect the saved
blank at card size. Use **Refine the overart
blank** if the silhouette still reads as a framed picture.

For a view beyond the card edge, open **Refine the overart blank** and use
**Extend artwork 10% beyond trim**. Codex continues the existing subject and
effects into the added area. The app places the lettering inside the print
trim and keeps an expanded export alongside the trimmed card.

On the blank, choose **Apply MTG lettering**. Null Priority takes the mana,
type, rules, and stats from the selected MTG face and puts those fields above
the art, including the translucent underprint in the paper panel. The app
suggests lettering positions from the blank's title strip, light paper,
and dark divider. Open **Fit lettering to the blank** to fine-tune them.
The gold title is left-aligned and vertically centered in the emboss. A soft
bevel shades the contours of the letters. The MTG subtitle shares its left
inset and fits between the emboss and the inner art border. Mana anchors to
the right of that row. The app samples the artwork around the entire mana
group and applies one muted, contrasting outline to all pips. The type and
rules share a single left inset and use compact leading. When the paper panel
has a clear divider with excess room below it, the divider and stats move down
together. The title, subtitle, mana, and rules margins can each be adjusted.
Use **Preserve the original picture** when a generated pass drifts from the
source. Align the original cropped illustration to the blank as a separate
layer and blend its outer edges into the extension.
Download the blank, individual layers,
or print proof. **Import for MTG text verification** creates a separate
complete-card candidate for review when a local verifier is available.
Reviewers confirm the visible mana and rules symbols before approval,
including isolated numerals that the text reader may skip.

If a render adds a block behind a subtitle, open **Restore artwork behind
the subtitle** in its preview and select the matching source image. The
app restores the source and places the canonical subtitle as a separate
transparent PNG. Ivory ink with a thin navy outline stays legible over
light and dark artwork. Adjust the downward offset for clearance beneath
the title band. Download the subtitle layer or the assembled draft.

For separate print layers, open **Transparent PNG lettering** on a card
preview. Choose a text-free backing or ask Codex to prepare one from the
selected image. You can add a matching foreground PNG. The workspace
typesets the title, subtitle, mana, type, full rules, and stats as separate
transparent PNGs, with lettering above both artwork layers in the
composite. The PNGs contain only their printed marks and glyph outlines.
Download any layer independently, export the composite draft for review,
or download a 609.6 ppi proof at exact 63 × 88 mm print trim.
An optional rules underprint PNG must match the backing dimensions. The
editor clips it to the rules interior and exports the subject and uniform
84% paper layers separately, below the printed fields.

When the alternate title matches an existing dark-outlined gold title, add
the matching full-card source under **Original printing for the gold title**.
The app lifts the printed letter shapes into the title PNG at their source
position. Use **Adjust original title crop** to keep adjacent emblems out of
the layer, and inspect the preview and the exported title PNG.

In a verified complete-card preview, **Download 609.6 ppi print PNG** exports
1,512 × 2,112 pixels at 24 pixels per millimetre for 63 × 88 mm trim.
A legacy 5:7 preview is cropped symmetrically before a single uniform resize.
The reviewed candidate keeps its original image and dimensions.
For a complete PNG with a slightly different aspect ratio, **Fit PNG to 5:7
with outside margins** adds a narrow matte before the existing text check.
The image pixels are placed at their original size inside that trim.

Use **Reference / franchise** and a **Theme brief** of up to 200 words for a
saved deck. **Theme template and example** has a copyable ChatGPT prompt and
a Zimone and Dina example you can load as a draft. Save the theme and choose
**Generate commander sample** in **Themed deck artwork**. Preview the sample
to edit its alternate title or revise the theme and generate a new sample.
The framed preview displays the original name and renders rules and mana
symbols from the printed face. The optional enamel frame line sets edge,
metal, inlay and paper colors. **Preview rules treatment** switches between
paper, frosted glass and text over art with the same illustration. Glass and
over-art extend one crop beneath the illustration window, type bar and rules.
The saved frame travels with the approved artwork revision into the deck
preview and the match card viewer. Save a new artwork revision to change the
frame for an existing illustration. A tall illustration with a quieter lower
third gives the overlay room to read.
Imported illustration candidates use the frame from the saved theme as well.

Open **Deck direction and private reference** to edit a proposed palette,
motifs, framing, and ideas for the actual commander, resources, creatures,
and spells in your saved deck. You can save the guide and an optional
reference PNG and notes before connecting a provider. When the sample button
says **with reference PNG**, it submits the saved image and notes to the
configured provider. Replace the image, edit its notes, or choose
**Remove reference** from the same section.

Approve the commander sample once. Choose **Generate remaining artwork** to
create the rest with the same theme and the saved guide or sample brief. A
batch covers distinct commander, mainboard, and companion faces, including
alternate faces. Repeated copies and printings share artwork.

Use **Edit crop and title** in an illustration preview to change the placement
or alternate title against the same PNG. Save and approve the adjustment, then
use it in the themed batch or create a new selected artwork revision. Match
viewers and deliberately shared artwork use the approved crop and title.

Use **Review generated artwork** to open an individual face. When image
editing is available, **Feedback for this image** sends the open illustration
and your requested changes to the artwork provider. Compare the new image
with **Earlier illustration**, then approve the edit if you want to use it.
**Use edit in themed artwork** changes the chosen face before applying the
batch. **Use edit in selected artwork** creates a new selected revision
with that one face replaced, keeping the earlier revision available.

Use **Cancel remaining artwork** while it runs. The queue stops and retains
completed images and artwork already applied to the deck. **Resume deck
generation** picks up unfinished faces from the same batch, including after a
restart. For a failed face, you can retry the batch or import an illustration.
Choose **Apply themed artwork** to select the completed revision for the deck.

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

Save and select an approved artwork revision to see it when playing your saved
deck. Your own hand, commander, and battlefield cards can show the complete
proxy. Match artwork settings let you share the approved public faces with
other players or choose original artwork. Complete designs require the same
canonical fields in the match’s retained card data. Server operators can opt in to offline
English OCR on Windows by setting `QUORUNE_FULL_CARD_OCR=windows` before
launch. This mode prepares a prompt and imports the result. It runs without
an artwork provider.

Choose **Edit visually** to see counts by board, sort by mana value or tag,
and change the cards, boards, and printings. Use **Filter by tag** to show one
exact group. Imported `#Ramp` and manually entered `ramp` share a filter
group. Each entry keeps its original tag text. Select a card and use **Ramp**,
**Interaction**, or **Draw** to toggle that tag. **Browse printings** shows card art
and set details for the selected card. Choose a printing to apply it to that
entry. Use **Compare printings** to keep the current version visible beside an
alternative. Choose **Use this printing** to apply the comparison. Closing the
gallery leaves the current printing in place. The gallery shows English
printings by default and can include other languages.
**Advanced printing options** accepts manual set, collector, and
finish details. Checking and submitting saves the edited list. The host can
use **Decks and games** from the editor to return to saved lists.

Preview-card exceptions use an exact confirmation fingerprint and never waive
banned, missing, already-released illegal, or unsupported semantic behavior.
Other seats see only that an override exists, not the implicated private deck
entries.

## Learn to play

Choose **Tutorials → Learn to play** for a private duel or four-player game.
Both use the normal match, phases, stack and rules. The fixed opening teaches
one land play, manual mana and a creature spell. Inspect a Forest and Llanowar
Elves, then keep the hand. The lesson disables mulligans. After the guided
opening, play continues with the usual legal choices. **Continue playing**
keeps the current table. Leaving a tutorial closes that attempt and preserves
its record. **Retry** and **Next chapter** close the outgoing lesson before
starting another. If closing fails, retry from the current lesson. Refreshing
the page or briefly losing the connection can reconnect you to the same
attempt. Closing a browser window may interrupt the exit request. Use the
in-game exit to finish a lesson. Ordinary practice games remain resumable.

A click selects a hand card. Click the same card again or drag onto the open
play area to play it. You can also press Enter on a focused hand card.
With **Manual mana**, double-click a mana source to use it. Single clicks
still select targets and assign creatures in combat.

Drag sideways or use Shift and the arrow keys to rearrange your hand.
Press **R** to shuffle the display with shortcuts enabled. This never moves
cards between zones, changes the library or reveals your hand.

## Solo practice

Open **Practice**, choose a saved Commander deck, and set who plays first.
**Save setup and start** opens a private duel against a passing opponent.
**Start again** uses the saved deck revision and opening seed in a new game.
The saved setup stays available after you edit or remove the original deck.

Recent practice games can be reopened from the same page. A paused run uses
the table’s ordinary resume control. The opponent keeps its opening hand,
passes priority, and declines optional attacks and blocks. If the rules require
a choice outside that script, the table shows the hold. Use **Return to
practice** to start a new run. Practice games stay out of the public directory
and competitive results.

## Use the table

The opening screen waits for the selected terrain and visible cards.
**Building cache…** means the browser is preparing card images. If a
print is slow, choose **Play while artwork loads** after eight seconds.
A timeout releases the controls after 30 seconds. The rest of your deck can
continue loading during play.

Open **Cmd** to see each commander with its current tax and available
actions. In Meridian, the commander moves from that well to the stack and
then to the battlefield when it resolves.

When a visible combat hit ends a game, the blow lands and the figures react
before the result fades in. Choose **Skip to result** to go straight to the
summary. Reduced motion, amount-only combat and reopening a completed game
also go straight to the result. Recent activity stays available on the right.
Use **View final table** to inspect the board without the summary covering it.


In Meridian, open **Chat** and select **Preview** beside **Your figure**.
Use **All figures** to compare the roster. Previewing a gesture sends
nothing to other players. Choose **Use figure** to apply your selection.
On a narrow screen, open the game menu to find the chat controls.

Use **Account settings → System colors** to preview the main and accent
colors, active and inactive buttons, hover and keyboard focus before saving.
The saved palette follows your account. **Game audio** changes this device’s
master volume, mute and six channel levels. The game and account controls
share the same mix. On a phone, scroll to the audio section and expand
**Music and effects** for individual channels.

The speaker control adjusts master volume and mute. Open **Audio** in
the game settings for individual channels. To suppress movement, use
reduced motion. The current turn, priority and results remain visible
without the animation.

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
- use **Full screen** in **Recent activity**, or open **Recent activity** from
  **Game menu**. **Filters** expands the turn, seat, and action controls, and
  their selections carry between the panel and full-screen view. The stack
  appears below the activity list while it has items. Expanded activity and
  **Full log** open with the newest entries first. Scroll down to load older
  events and reach the beginning of the game. **Load older events** also opens
  the next page. **Show routine entries** includes
  priority passes and other detailed steps. Recorded public reveals and
  discards include card links and the responsible source when available.
  In Meridian, **Open log in window** keeps the public log in a separate window
  while the main table stays usable. Its default view emphasizes plays and
  outcomes. New entries leave your place in the list intact. Choose **Latest**
  to return to the newest entries.
  Destruction entries include the spell or nearby combat damage when the
  recorded event identifies it.

Choose **Trace** on a stack item to highlight its visible source and targets
and see any recorded payment. Use **Clear trace** to close the detail.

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
Turn on **High-contrast seat patterns** to give seat badges and commander
damage marks a distinct pattern alongside their seat color.
Under **Saved layouts**, save your current visual settings to **Laptop**,
**Phone**, or **Spectator**. Choose **Use layout** to restore that setup.

Click a permanent to pin it in the card viewer. Hover or focus an activated
ability in its rules text to inspect the cost. Select the row to prepare the
action in the bottom right. A simple mana activation can resolve immediately.
If an ability has no matching rules paragraph, look below the text for the
additional controls. The **Pinned** marker means the window stays open
while you move the pointer. Select the marker, click outside the window or
press Escape to dismiss it.
The hand uses the space its cards need, up to your hand-width setting. The
decision dock uses the remaining width above the bottom table controls.
The decision dock highlights offered targets and payments on the table when
those objects are visible there. Choose a target and a payment separately, then
confirm the commitment. Cancel closes the draft.

An aiming arrow points from the visible source of a spell or ability.
For a triggered ability, it starts at the permanent if available, otherwise
at the stack item. Click a highlighted target or use the list in the dock.
Both edit the same selection. Confirm any outstanding choices in the dock.
If a target is in the graveyard or exile, the highlighted
zone opens a picker for its eligible cards. The arrow stays on the selected
target while you finish the remaining choices. When a spell allows up to
several optional targets in one group, the draft shows the limit and the
selected count. Use **Choose from list** to reach cards outside the current
battlefield view or **Cast with no targets** to choose zero. Target lists group cards under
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

Block choices show current power, toughness, Flying and Reach where applicable.
**Unblockable** marks an incoming creature that currently has an unconditional
restriction preventing blocks. The highlighted options show which assignments
the current offer allows. Select a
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

On the tabletop, **Commander** shows your commanders while they are in the
command zone. A graveyard or exile card stays beside your hand while its zone
permission or ability still applies, even without priority or enough mana.
These shortcuts do not count toward hand size. Hover or focus one to inspect
it. The blue glow and offered cost reflect only the current playable actions.
A shortcut disappears when its permission expires or the card changes zones.
Other zones show a shortcut when the server offers an action. The mana symbols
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
appear beside their permanent. Hover over a permanent or its attachment
pile on desktop to spread multiple cards out beside it. Move to any card
and select it to inspect or use it. Open the pile by click, tap or keyboard
to see a gallery named for the permanent. Cards linked in exile stay separate.
Adjust **Battlefield lane sizes** in table settings to give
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

The browser preselects a sole required option. When a mandatory modal form
has exactly one complete supported response, the browser submits it through
the current game offer. Optional responses, payments, and choices with
multiple possible arrangements remain under player control.

Target-dependent prices update from the server's quotes for the selected
objects, players and modes. Distinct-target prices count a repeated selection
once. An unavailable target combination or a value of X above its quoted
maximum cannot be submitted as a payable choice. For spells that allow up to
X targets, enter X and select the highlighted cards on the table. The action
tray shows the selection count and offers **Choose from list** to select
eligible cards by seat, including cards behind another board or page.
**Cast with no targets** identifies an allowed empty selection before submission.

The search picker presents the offered card copies, selection count, and
destination. Hover or focus an offered card to read it in the card viewer.
On short windows the choices use smaller cards and the confirmation controls
stay below the scrollable list. **Find no card** completes a search when the rules permit an
empty result. **Decline** answers the preceding optional-effect decision.
When a fetched land can enter untapped by paying life, the payment appears
after choosing that land. A commander-zone choice names the commander and the
two possible destinations.
Imported printing details follow each card copy, including through a search.
The picker shows the set and collector number when available. If that art is
unavailable, the copy keeps its printing label and readable card details.

Scry and Surveil open an in-app dialog for the player making the decision.
Minimize it or press Escape to inspect the table, then choose **Show choice**
to resume the same arrangement. The cards come from the player’s private
projection. Hover or focus a choice to see its full card in the viewer.
Drag a card between destinations or use its destination
menu. Drag within a destination or use the arrow buttons to reorder.
The trays identify the next card drawn and the order at the bottom of
the library or in the graveyard. Confirm the arrangement when ready. Other seats see only cards that move
to a public zone.

## Mana, priority, and turn controls

Phyrexian casting prices show the mana symbols and the life amount for
each available payment. Choose one before confirming the spell.
A required mana-color choice shows the offered symbols, each with an
accessible color name. Use the arrow keys to move between colors before
confirming.

Automatic mana selects from authoritative mana abilities and routine payment;
manual mana lets the player choose the activation order and exact issued modes.
Choose **Use manual mana** on a prepared spell, tap mana sources, then choose
**Resume cast**. The current offer keeps still-available choices and refreshes
the spell’s payment options before commitment.
Only an unchanged pure tap-for-mana activation can be undone before spending or
passing. Costs with sacrifice, life payment, restrictions, or other side
effects are not locally reversible.

When the table is waiting for you, the cue above the pass button shows
the priority stop or an available response. A single activated ability shows
its source and cost. With several responses, expand the count to inspect
them by card. Ordinary mana taps and concession do not inflate the count.
Changing the display does not change which priority windows you receive.

**Pass priority** or **Resolve** passes once from your seat. On someone
else’s turn, **Pass until my turn** skips routine responses until your
next turn. Automatic passing pauses if it recognizes a way to save a
permanent from destruction or lethal damage. For example, you can use an
offered ability to move a threatened artifact to your library. When a
response shares the opponent’s target but its effect is unclear, the game
can still pause for you to decide. Pass once to release that hold. Set
**Priority stops** for other events you want to answer, such as an attack
or any spell targeting your creature.
At a stop, pass once to resume, play a response, or select **Cancel**
to regain control. Required choices such as declaring blockers still wait
for your input. The shortcut ends on your next turn or when you refresh.

On your turn, **Combat** advances through an empty beginning of combat
to attacker selection. **No Attacks** submits the empty declaration in one
step when legal. **End turn** skips optional attacks. Required attacks and
other required choices still need your input. A pass releases the counterable
stop for the current stack. New spells can still trigger a selected stop.
When **Auto-pass** is on, the browser declines Rhystic Study and Esper Sentinel
payments if the server confirms you cannot pay them. It also declines your
own triggered mana payment when the server offers only **Decline** and says
the cost is unpayable. If you can pay, you still choose.
For a recurring optional effect such as Pawn of Ulamog’s token creation,
check **Remember for this ability** before choosing **Apply** or **Decline**.
Auto-pass repeats that answer for the same ability this game.
For multiple identical attack triggers from one source hitting the same
defender, Auto-pass submits their order for you. You can still respond to
each trigger. Attacks split across defenders keep the ordering choice.
Use **Concede on my next turn** in the game menu to pass priority until the
first priority window you control on your next turn, when the server concedes
for you. You can cancel the scheduled concession before then. **Cancel pass turn** holds your
next priority. **Resolve stack** passes your priority while the current stack
resolves. A required choice, a new stack item, or a changed response offer
returns control to you.

Open **Priority stops** beside **Pass turn** to hold at specific steps, for a
new stack item, or for graveyard activity. Auto-pass honors these stops,
including in fast mode. A phase or step stop holds your first priority in
that visit. After you act or pass, routine priority can pass in the same
step. A manual pass acknowledges the current stack and graveyard activity. Choose **End step before my turn** to hold during
the end step that precedes your currently scheduled turn. Extra turns and
whole-turn skips are included in that schedule. Choose a phase on the turn
rail to edit its holds. During combat, the rail shows each step and lets you
set its stop directly. To hold only during a selected opponent’s turn,
choose that seat in **Priority stops**, then select its steps. **Clear all
priority stops** clears table-wide stops, seat-specific stops, and stops
for stack or graveyard activity while retaining your auto-pass settings.
Use **After attackers are declared** to hold for a declared attack. Before the first
main phase, choose **Main 1** and **Advance to first main** to pass your
priority until that boundary. Required decisions and any selected earlier
holds can interrupt the advance.

In Meridian, a server with revisioned fast-empty stops applies the phase
and seat stops to the current match. The priority panel shows the revision
and the decision or state after which the match applied the edit. A conflicting
edit offers **Use match stops** or **Apply my stops**. Automatic passing waits
while those settings are unresolved. **Save stops as account defaults** saves
the phase and seat choices for new matches and reports that save separately.
During reconnect, Meridian reloads the match stops before automatic passing
resumes. Classic uses the existing priority settings controls.

Auto-pass uses the offered pass for routine priority, including windows with
only ordinary mana abilities. In Meridian, a main-phase window that the server
reserves for your input stays open. Pass once or choose an explicit turn advance
when you are ready. Fast-empty mode skips eligible empty windows on the server
and keeps meaningful spell and land offers available. After manually passing through a window with only optional
activations, Auto-pass remembers those unchanged offers for the current turn.
Use **Auto-pass through optional activations** for all such offers, or choose
**Skip unchanged this game** for one ability in **Priority stops**. The
individual setting lasts until refresh and holds again if the offer changes.
**Commands** opens a searchable palette of current legal actions, visible cards,
and table panels. Open it with Ctrl+K or Command+K. Choosing an action uses
its normal table controls. Use **Current choice** to return to an open
target, payment, or ordered selection form. Spectators can inspect public
cards and open public panels. On the stack, printed mana badges identify
spell tiles and ability tiles keep their source card details.

**Full control** holds your priority at each window.

Open **Loop shortcut** to record your accepted actions until the same visible
priority window returns. Choose a finite repeat count and whether to hold
your next priority or resume your usual settings. You can also hold
immediately. Each repeated action uses a fresh offer and each other player
retains their ordinary response windows. An observed response, changed offer,
or required choice can interrupt playback.

The table also detects the Walking Ballista, Carrion Feeder, and Mikaeus damage
loop for human and Codex pilots after two matching sequences of actions and
choices. Repeated targeted life triggers can also offer a shortcut after two
matching cycles, including when auto-pass brings the game directly to the
next target choice. The life shortcut stops before a repeat that would
eliminate its target. A recurring public counter placement and token creation can also
offer a shortcut, with a hold before either trigger resolves. A paired creature
that returns, untaps lands, and restores its pair
can also qualify as a mana loop. The shortcut repeats the demonstrated order
of the public return triggers. A supported blink or token loop with a fixed
entry-damage trigger shows its mana or token result alongside damage per repeat.
The prompt lists the public actions in one repeat. Hover or focus a
card name to read its rules, or select it to open the card viewer. The proposing pilot chooses a
finite repeat count. Each opponent can approve all repeats, stop the loop
before it begins, or approve up to a chosen hold. Select **Hold after repeat**
for a boundary between repeats. To stop during a repeat, select an available
**Priority window** and enter the repeat number containing that window.
The shortcut uses the earliest requested stop. When the entire table
explicitly approves the interval, saved priority stops resume at the end
of the shortcut. Changed results and required choices can return control
earlier. If a named window cannot be reached, play resumes before that
partial repeat. Unaffected older stack items stay in place. A Codex pilot names the card or ability it plans to use
at its requested boundary. The rules engine verifies the offer there or
during the next demonstrated repeat if the planned response needs the stack.
A Codex hold without a verified offer counts as a pass. Human players can
choose any available hold boundary.
A demonstrated mill loop can include automatically passed empty priority
windows. If every seat auto-passes into the optional life-drain choice, the
table can still vote on the shortcut and hold before the mill resolves.
A demonstrated draw-and-damage loop can offer at the next target choice.
The repeat limit uses the drawing seat's library size and the target's life.
Players can hold before damage or before the optional draw resolves. Drawn
cards stay private to the drawing seat. The shortcut stops at the current
decision if a draw changes the demonstrated sequence. For a Codex hold after
later draws or mills, the server checks the named action at the real priority
window after the approved prefix. If the action is unavailable, the repeat
continues under the table's approvals.
A counter-funded damage loop can repeat when lifelink causes a trigger to
restore the spent counters. Players can hold before the damage or the
counter placement resolves, including when the demonstration auto-passed an
empty window. The shortcut stops before lethal damage to the chosen target.
The server can group approved repeats when the active effects preserve the
same result. The table displays the life change per repeat.
A sacrifice loop can replace its creature token and restore its mana each
repeat while leaving the targeted abilities on the stack. The demonstration can
include auto-passed empty priority windows. Players can still hold before the
token-creation trigger resolves. The shortcut follows the demonstrated mana
payment, including an automatically spent Treasure.
A spell-copy token loop can repeat a demonstrated copy that creates another
token and triggers the same copy ability. The proposal shows whether the
demonstration copies a fixed creature or the creature that produced the
current trigger. Players can hold before the copying trigger or the copied spell
resolves. Playback shows each token, and the spell's end-step cleanup still
applies.
An extra-turn copy loop can queue turns from repeated paid copies of the
same spell. Its repeat limit uses the demonstrated mana payment. Players
can hold before the copying ability or before the copied spell resolves.
Playback counts the queued turns as it shows each approved repeat.
A return-and-recast loop can repeat two demonstrated casts that return
the same two permanents to hand. Players can hold before either return or
before either spell resolves. The prompt shows net mana per repeat.
A paid ability-copy loop can repeat a demonstrated untap sequence. Players
can hold before the copy payment, before the copy resolves, or before the
original ability resolves, including when the demonstration auto-passed a
pass-only window. The prompt shows the copy cost and net mana gained per
repeat.
A linked-spell loop can cast a fresh copy of its exiled card and restore the
mana sources. Its demonstration can include empty auto-passed windows in
both priority rounds. Players can hold before the copying ability resolves
or after the copy is cast, while it is still on the stack.
A pilot can also choose the order of opponents in a
single end-game proposal. Response boundaries count across the entire
proposal. Approved passes run through the rules engine without issuing the
usual individual prompts. Damage, replacements, and player eliminations are
still resolved by the rules engine. After resolution, the battlefield plays
back the life changes one repeat at a time. Mill playback also updates the
library and graveyard piles for each completed repeat. Choose **Skip to result**
to show the final state immediately.

The same prompt appears for a demonstrated sequence of public activations that
the rules engine verifies returns to the same priority window and only adds
mana. Public mana triggers can contribute to that gain. The prompt shows the
net mana gained per repeat after costs. The server checks each repeat and
returns to ordinary priority if the sequence changes.

A demonstrated sacrifice and recast can use the same prompt when the same
public creature returns from the graveyard and the native sequence only adds
the expected turn-history facts. An opponent can hold with the recast spell
on the stack after the selected number of full repeats.

The table also offers demonstrated sequences that only create public
battlefield tokens. The prompt names the tokens produced each repeat.
The engine checks the resulting tokens and any end-step cleanup tied to them
before accepting each repeat. Playback shows the new tokens on the battlefield
one repeat at a time.

Combat forms use the current legal assignment maps. Damage shows the assigned
and remaining amounts beside each source and its recipients. Use **Assign
remaining attackers** beside a defender to set all remaining eligible
attackers to that defender. The server still validates the complete
declaration. Concession uses a
true-only confirmation on an active player decision. The player stays at the
table as a spectator while play continues. A completed game removes
gameplay controls and preserves the result after restart. **Leave room**
returns you to Home. Find the completed game under **Your profile** → **Recent games**.
Choose **Start a new game** after the match to open the next room. The host
can open it immediately. A remaining player can open it if the host has left.
Players who stayed return to the room with their saved deck selected and
readiness cleared. They can edit or change decks before readying up.

## Bug reports

Open **Report a bug** in the lobby, room or game menu. Choose **Guided** to
add optional reproduction steps, expected results and frequency, or **Freeform**
to send only the title and description. Review **Preview public report** before
queueing. Keep personal details, invite links, private cards and chat out of your text.

GitHub receives a random report reference, screen and subview, display mode,
viewport category, timestamps and build versions. Match reports wait until the
match ends. Their diagnostics include turn, phase, step, revision, seat, command
count and up to 16 public action codes, without raw summaries or event payloads.
Retrying unchanged text keeps the original report and match details. Editing
the report after a failed attempt starts a separate report.

For authorized operator triage, look up the reference in the server database
as `player_bug_reports.id`. Use the private `game_id`, `room_id` and `created_at`
columns to correlate local records and logs. Leave these identifiers out of
public replies.

## Account and match administration

Open **Administration** from the lobby if your account has administrative
permissions. The dashboard shows the sections your account can access. In
**Roles**, edit **Basic** to choose whether players can pause, resume, or propose
rewinds in their own matches. This role applies automatically to existing and new
players, including guests. It cannot grant moderation, be renamed, or be deleted.
Create another role to grant additional permissions. In **Accounts**, search by
name or account ID and verify the selected ID when names match. To grant a role,
choose **System-wide** or **One match**. For one match, enter its ID. Only the
role's match permissions apply in that scope. In **Permissions**, review the
permission catalog and its available scopes. Revoke a grant to remove the
permissions it supplies. Permissions supplied by another applicable grant still
apply.

On the administration dashboard, **First sign-in** records when the server
first issued a usable session. **Unknown** means no timestamp was recorded.
Accounts created before tracking began keep this value even after a new sign-in.

In **Configuration → Idle timeouts**, set separate whole-minute limits for
open lobbies and active games. Each defaults to 60 and accepts 1 to 10,080.
Choose **Save changes**. A shorter interval can affect existing tables
at the next check. Active games pause without a loss and keep their save
and slot. Resume from the game menu. A move or resume starts a new interval.
Opening a tab, watching the match or chatting does not count as a move.

Under **Match controls**, choose **Manage all matches**. Administrators with
system-wide pause and resume permissions can enter **Maximum simultaneous
games** and choose **Save limit**. The default is 20. Each active or paused
game uses one slot, including practice games. Lowering the limit leaves
existing games alone. New lobbies and starts wait until the number of occupied
slots falls below the saved limit. A paused game keeps its slot when it resumes.

Open **Games → Matches**. Dashboard administrators can search active and
paused games by player, lesson topic or ID. Select a game to see when it began
and last changed, its format and visibility, and the host and seats. **Departed**
means the person left that room. **Online** refers to recent site activity.
Tutorial and practice labels distinguish these games from regular matches.
A Local AI entry shows its seat, difficulty and system user label, such as
`local-ai-5` for Navigator. Each automated seat has independent game state
and does not count as a signed-in human.

Selecting an eligible game loads a single **Public board** snapshot beside
the controls. **Refresh snapshot** checks for changes. **Watch live** checks
about every five seconds while the tab is visible. Hide the board, select
another match or leave the page to discard it. This view does not create a
spectator seat, notify the table, change a clock or save screenshots. You
can see public permanents, life totals and zone counts. Hands, library order
and the identities of face-down cards stay private. Delayed or unverified
games may have no preview.

A match moderator with only lifecycle permissions can see status and use
their assigned pause, resume or abandon controls. Abandoned matches stay
in history and do not count as wins, losses or draws.

**Revoke all sessions** signs an account out on all devices. A Discord-linked
user can sign in again with the same identity. A guest with no linked login
loses access to that account. **Delete account** removes private account data
and leaves a minimal anonymous identity in shared match history.

## Inspect, stop, and resume

The card viewer follows hover and focus on the table. Press **Alt** to pin the
current card and select its rules text. Press **Alt** again or choose **Unpin**
to close it. **Open in window** moves inspection to a second window.
Recent activity opens expanded on desktop and includes attack destinations, damage
and loss reasons. Choose **Compact** to leave more room for the stack or
**Enlarge** to restore the taller list. **Full log** opens earlier events.
The list collapses when you open the viewer window. Choose **Show recent
activity** to reopen it. Your library, graveyard, and exile are next to your
hand. Choose **Your deck** beside Library to search the list you submitted
for this match in a separate window. Opponents’ hand counts are public. **Revealed hand** opens the cards the current seat is
allowed to see.

Use **Filter cards by name** to narrow the cards offered in a search. The
filter keeps your selection. Creature-type choices start with types in your
deck. Search or choose **Show all types** to find any other legal type.
Choices use the space beside the hand first. A choice that needs more room
opens full screen. Its controls stay below the scrollable form. Choose
**Return to table** to use the action tray or **Expand choice** to reopen the
full-screen form. Switching views preserves your selections. Choices you
make by selecting objects on the battlefield stay with the table.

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

While it is your decision, open **Game menu** and choose **Bookmark decision**.
Save a private label to find the decision in the match’s replay chapters.

In a completed match, open **Replay clip preview** and select a turn, stack
item, or your own bookmark from **Replay chapter**. This fills the clip’s
command range. **Open chapter link** opens that selection for an authorized
member of the saved table.

Open **Games**, then **Replay playlists** to save ordered chapters with your
own annotations. Paste a chapter link or choose **Add to replay playlist**
on a chapter page. Move chapters up or down and save your edits. Private
drafts can include your own bookmarked decisions.

Create a share link to publish a saved snapshot containing released public
chapters. Signed-in viewers without spectator membership can choose **Open
public replay** to use the normal watch flow. The chapter and its annotation
appear after access is established. Draft edits take effect on a new link
when you replace the share. **Stop sharing** revokes the link.

After a public match, the host can publish **Postgame recap** in **Game menu**.
The recap shows the result and selected public plays. Each seated player can
link a matching public deck, and can remove their link at any time. The host
can unpublish the recap.

Every game member can inspect safe lifecycle metadata. If you hold a seat or
own the table, choose **Resume game** from **Tables** in Meridian or
**Rejoin game** from **Games** in Classic to open your saved view.
By default, the host or a player still in the match can choose **Stop match**
from **Game menu**. A seated player or the host can choose **Resume match**
when a stopped game is resumable.
That restores the saved decision. If you see **Codex seat paused**, choose
**Resume with fresh Codex chats**. The new chats get the current seat view as
their decisions arrive. During reconnect, actions become
available after the browser validates a fresh projection. On Meridian and
Classic, a remote seat still in the game shows **Reconnecting** briefly when
its last connected tab drops. Rejoining clears the badge. Your own connection
status appears in the match toolbar. A retry after uncertain delivery uses the
original command.

The host can enable **Turn clock** in **Game menu**. It starts on the next
turn. Use **Pause clock**, **Resume clock**, or **Extend 30 seconds** to
manage the current turn. At zero, all viewers see **Time elapsed**.

During play, **Emotes** offers short preset reactions. Use **Mute players**
to hide reactions from selected seats for this match. Live watchers can see
reactions and the current public board and activity.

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
them by resolution. Draw triggers show which seat drew a card, so you can
distinguish repeated abilities such as Smothering Tithe. The first and last
labels describe your group. The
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
and [compiler status](../development/ci-pipeline.md#generated-reports).

Use [local operations](../operations/local-app.md) to run the application,
[protocol reference](../reference/protocol.md) for client contracts, and
[visibility](../architecture/visibility.md) for privacy ownership.

## Rewind a match

Open **Rewind** beside Auto-pass and Auto-mana to choose a recorded turn start,
decision, or resolution. The proposal shows the active seat, turn, phase, and
how far back it goes. A proposal pauses the table. All human seats must approve,
and the table needs at least two human players. A decline leaves the original
checkpoint in place. An approved rewind restores the verified action boundary
and resumes play if the vote interrupted an active game. An existing pause,
a server restart, a site hold, a player reconnecting at the time of resume,
or a missing resume permission can leave the table paused. Use **Resume match**
when available. Players who cannot propose a rewind still have a vote.

The game menu has **Match**, **Table settings**, and **About** sections. Open
**Your library** to combine card type, mana value, and color filters. Choose
**List** or **Card grid** and use arrow keys to move between cards from the
selected card row.

### Reporting a bug

Signed-in players can report a bug from the lobby or game menu. Match reports
wait until the game ends before publication. The report sends the text you
enter, the client and server builds, match metadata and a short public action history. Server operators
configure `QUORUNE_BUG_REPORT_GITHUB_TOKEN` with write permission for issues
in `QUORUNE_BUG_REPORT_REPOSITORY`, which defaults to `NullPriority/null-priority`.
