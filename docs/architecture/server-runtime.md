---
title: "Server runtime"
status: "current"
authoritative_source: "server package, GameService, ServerStore, and GameActor"
verified: "2026-08-06"
audience: "server and persistence contributors"
maintenance: "hand-maintained"
---

# Server runtime

An authenticated player's table preferences belong to their existing guest
identity. The settings endpoint uses the current guest session and browser
CSRF protection, merges only submitted fields, and does not expose settings to
other players. A schema migration creates the settings table without changing
existing identities or game records. The table loads those settings before
running priority automation. Older unscoped browser preferences are not
silently assigned to an authenticated player.

The FastAPI application is a transport and local-operations adapter around the
deterministic game service. It owns guest authentication, room membership,
deck intake, HTTP/WebSocket delivery, one serialized actor per loaded game,
SQLite control-plane persistence, managed card snapshots, local images, and
static browser assets. Account, community, and replay clip routes use the same
request authentication and CSRF dependencies. Transport dependencies do not enter
`quorune/`.

Card image requests share an in-flight WebP conversion for the same source and width. On filesystems with hard links, publishing a preview leaves another server process's complete cache file available to its readers.

## Trace an offered action

The browser's `useDecisionInteraction.act` resolves the current offer and
submits the signed-in seat's issued capability with the decision and view
revision. `server.app.submit_command` derives the principal and checks room
access. The Python path enters `GameActor.command`, `GameService.command`,
and `CommanderSession.act` before `CommanderEngine.submit` authorizes and
dispatches the transaction. The resident configuration uses
`server.resident_commands.ResidentCommands` at the transport boundary.
A successful receipt follows durable persistence. The state and stream
routes deliver a separate principal-scoped projection.

For a manually paid cast, follow
[the cast commit owner](../../quorune/rules/casting/commit.py) for current
proposal revalidation and [the payment owner](../../quorune/cost_payments.py)
for the selected pool units, source restrictions, and exact price.
[The manual-cast browser test](../../web/tests/manual-cast.spec.ts) covers
resuming a paid draft with its target intact. The
[priced-mana tests](../../tests/test_priced_mana_sources.py) cover explicit
payment and atomic rejection. For a saved game, follow the
[replay contract](replay.md) and the
[public-history checks](visibility.md#public-history-and-images).

## Optional Discord sign-in

Set `QUORUNE_DISCORD_CLIENT_ID` and `QUORUNE_DISCORD_CALLBACK` to enable
Discord sign-in. Register
`https://nullpriority.com/api/v1/auth/discord/callback` in the Discord developer
application and use that exact URL for the public callback. Loopback development
accepts a registered HTTP callback.

Set `QUORUNE_DISCORD_TOKEN_AUTH=pkce` for a Discord application that permits
public-client PKCE. The server exchanges the authorization code with its PKCE
verifier. For confidential clients, use the default `basic` mode and set
`QUORUNE_DISCORD_CLIENT_SECRET` in the server's private runtime environment.
Both modes request only the identify scope through the authorization-code grant,
with an S256 challenge and a browser-bound, single-use state value. The provider access
token is used once to read the current user. Null Priority stores the account link and
its own session credentials. Existing guests may link their current identity,
which preserves their saved settings, decks, and seats when they sign in again.
Each tab has one sign-in attempt and its own short-lived callback cookie. The
cookie carries a browser proof derived separately from the opaque OAuth state.
Starting again supersedes that tab's prior attempt, including an exchange
still in progress.
Completing a link requires the same active credential that authorized it.
Null Priority replaces that credential during the account-link transaction.
The SQLite upgrade expires pending link attempts that predate this proof.
Signing out revokes only the presented Null Priority credential. The durable
player record keeps its Discord link, decks, preferences, and room memberships.
Other credentials issued for that player remain usable until they expire or
sign out separately.

- [Discord OAuth2 documentation](https://docs.discord.com/developers/topics/oauth2)
- [Discord current-user endpoint](https://docs.discord.com/developers/resources/user#get-current-user)

A new table defaults to public. The Games directory requires a guest session
and shows bounded summaries of public and invite-only tables. Direct directory
joining and ordinary spectator admission require public visibility. Watching
creates spectator membership and preserves the seat and command boundaries.
Invite-only games accept host-reviewed spectator requests. Approval creates
an unseated membership bound to the current request. Revocation removes that
membership and wakes the game stream to close it. A host who handed their
seat to Codex keeps the owner spectator role. Other spectator room views omit
owned deck metadata and guest identities. Individual hand and deck grants
deliver separate read-only displays after revalidating the exact watcher and
occupant. Ordinary projections keep their standard public visibility. A submitted deck's list fingerprint is visible
to the account that submitted it. The host can see the fingerprint for a
Codex seat they configured. Invite links carry the code in a browser
fragment so loading the link does not send the code with the initial request.
The authenticated profile summarizes the player's recent seats and lifetime
results. It checks a bounded batch of completed Game Record manifests outside
the game actor and indexes outcomes by game and saved state revision. Later
requests use the stored outcomes. Unavailable records are retried after a
short delay. Each game contributes one result for the player's seat.
A player's decision bookmark records an immutable command and event boundary
in private account storage. The serialized actor checks the current view
revision and pilot grant before capturing it. The write rechecks the
authenticated seat. A replay chapter uses the owner's bookmark when present.
Codex history uses the same outcome index and the stored seat configuration to
attribute each completed result. The configured saved-deck revision, when
present, is bound to the bot's frozen submitted list during assignment.
If the game index contains a record, server startup prepares the listing
runtime provenance on a background worker. Each verified list request checks
the current authority bytes and the manifests of the visible rows.

Replay playlists store an owner’s ordered annotations separately from the
command record. Publishing creates a snapshot with a revocable link. Shared
reads recheck each match’s public visibility, game revision, spectator release,
and the viewer’s replay access. Eligible viewers enroll through the existing
public watch transaction before receiving chapter details.

## Replay clip previews

Completed games can prepare a clip from a bounded range of recorded command
boundaries. A private replay reader verifies the command prefix against the
recorded catalog and state hashes. The requester sees their own authorized
cards at each selected historical moment. The share preview is generated
separately from the same historical spectator projection.

One preview renders at a time. An eligible request receives HTTP 503 while
that slot is occupied and can retry after the active render completes.

Invite-only games can prepare requester and table previews. A public table
also supports a public spectator preview. Shared previews require approval
from every seated pilot before dry delivery. Pilots can withdraw approval, and
expired drafts cannot be opened. Delivery is a dry run that returns the same
frames as the share preview. Discord sign-in and replay delivery use separate
authorities.

## Lifecycle and ownership

`ServerStore` owns durable guests, token/invite hashes, memberships, seats,
rooms, deck readiness, game index, lifecycle metadata, and idempotency receipts.
It does not become game-state authority. Each loaded game has exactly one
`GameActor`; observations, commands, public-log reads, lifecycle mutations, and
cursor cleanup cross its bounded mailbox.

Only the actor invokes state-changing `GameService` operations. An accepted
command writes the Game Record and durable idempotency receipt before the
server acknowledges it. A stop writes a structured administrative pause before
replying. Retry with the same principal, command ID, and request fingerprint
returns the recorded receipt without applying the transition again.
A request with the same principal and command ID and different content returns
an idempotency conflict. The original receipt remains available and the actor
can process the next command.

The server checks idle tables every 30 seconds. Open rooms use the last
seat or setup change in `rooms.updated_at`, separately from the short
presence lease. Server-side deck checks and game preparation keep a
participating player's room active. Spectator visits and polling do not.
Lobby closure and game admission serialize in the store's write transaction.

The game index advances its activity time on revision or lifecycle changes.
A reload of the same revision and status preserves it. Before an automatic
pause, the actor rechecks the active game, revision, timestamp and policy
version. New activity, a rewind, a release handoff or an administrative
freeze prevents a stale pause. A cold pause runs before restoring pilots.
The normal administrative stop and resume path preserves pending choices.

The actor measures an uninterrupted server-ready window for an authenticated
browser player's accepted action. It enqueues a sample after the durable
command commit. A separate worker writes account-bound timing rows to SQLite
and drains on shutdown. Samples carry fixed action categories and skip
automatic actions and idempotent retries. Pausing closes the window, and
resuming or reopening starts a new one. Game Record v3 and command receipts
carry their ordinary fields.

A deck review shares one validated capability snapshot between loading semantic
packs and checking card readiness. Each fresh review creates its own semantic
registry. Each card report shares its parsed printed activations across
material and activation diagnostics. The server keeps a bounded, in-memory
record of clean Commander construction and legality checks. Its key includes
the owner and the resolved saved or shared revision. A private import uses
an owner-scoped digest until it has a revision. Authored demo lists use their
exact public definitions. Each request still resolves the source and rights.
Concurrent checks of the same revision share the result only when the whole
ordered definition, catalog, engine version, format, validator, capabilities,
evidence and semantic packs agree. Preview acknowledgements, invalid decks
and uncommitted catalog writes cannot grant approval.

Start checks the immutable submitted ID against its room, full definition,
live rules and prepared roster. Only a current positive approval with a
matching trusted card report can skip both checks. A missing entry, process
restart, changed input or eviction falls back to the ordinary checks.
Retained-snapshot starts validate against both catalogs. Each submission
still checks room authorization and persists the submitted deck.

Deck checks retain a bounded set of compiled Oracle groups in memory, keyed
by the saved deck versions. A background worker combines them for the exact
occupied roster, either during lobby polling or when Start is requested.
Preparation reuses a detached copy when the pinned card data, review profile,
and rules inputs match. A restored or changed roster can still use ordinary
compilation.
Session construction and rule assembly run outside the HTTP event loop and
the SQLite write transaction. The transaction checks the roster again and saves
the initial Game Record before returning the game to the browser.

## Identity and command boundary

A browser guest starts with a 365-day session. On same-origin browser startup,
the server renews an active unlinked guest with at most 364 days left. This
includes guests still within an earlier seven-day term. The store rechecks
the primary credential inside the write transaction and extends its expiry
without rotating the token. The response synchronizes the current tab and
matching remembered and legacy cookies. Other tabs keep their own credentials.
Linked sessions and guests created without a tab start with seven days.

The web build flag `VITE_GUEST_RETURN=1` enables a notice after a guest restore.
It is off by default. Renewal works independently of the notice.

Guest bearer tokens are random HttpOnly cookie values; SQLite retains hashes.
A per-tab selector binds distinct top-level tabs without putting the bearer in
JavaScript or URLs. Unsafe cookie-authenticated requests also require CSRF
proof. Room membership determines the player or spectator principal.

The browser supplies an action/capability, expected projection revision,
delegated choices, and client command ID. The server rejects client-selected
principal, seat, controller, mana side effects, effect operations, or state
fields. WebSockets carry projections and safe lifecycle metadata, never
checkpoints. See the [protocol reference](../reference/protocol.md) and
generated [operation inventory](../development/ci-pipeline.md#generated-reports).

A state response captures the projected packet and lifecycle in the same
mailbox read. The server checks the member's role and seat again before
returning that response.

Card definitions are resolved in one registry scan after collecting references
from the authorized view and current choice previews. Public log pagination
seeks to the requested event cursor and collects only enough visible entries
for the page.

A repeat read can reuse that principal's cursor snapshot within the same actor
read epoch. Mutating mailbox operations advance the epoch. The server still
reads the live decision metadata and issues the packet for the current
authenticated principal.

## Persistence boundary

Consecutive queued observations share a scoped rules read while the actor
processes them synchronously. Each observation still builds its own
principal-specific packet and cursor. The actor releases the rules read before
processing a different message or waiting for more work.

SQLite is the application control plane. Game Record v3 is authoritative game
truth: initial state, checkpoints, accepted commands, events, decisions,
opportunities, semantic identity, manifest, and replay hashes. Projection
cursors are connection-local and nondurable. Capabilities are reissued after
load rather than persisted as raw secrets.

A verified record load supplies the writer with the runtime trust snapshot
that the load checked. For a legacy manifest without that snapshot, the writer
derives the provenance from the installed rules during the next save.

Routine saves reuse the persisted card-program snapshot when its current
program data and the saved file both match the previous write. A changed
program, missing snapshot, or restored older file triggers a fresh write.
The manifest reuses the provenance derived from those verified snapshot bytes.
Checkpoint hashing and writing read the opportunity journal while the actor
has exclusive ownership. Exported checkpoints retain detached snapshots.

Derived review files are not replay inputs. Routine live saves update the
authoritative record. Pause, abort, completion, explicit refresh, or
finalization builds the derived review and full-journal privacy audit.
See [Game Record](../reference/game-record.md) and
[replay architecture](replay.md).

## Card-data and image services

Ordinary creature-token art uses a browser-only key derived from the token's
creation characteristics. The browser observation carries it outside the
hashed game packet and sends it only for visible, face-up battlefield tokens.
The image route tries the matching pinned variant first, then the existing
name fallback. Equal variants share the same image request and cache entry.

When players submit their lists, the server warms 976-pixel originals for
every ready seat, including linked tokens, emblems and available variants.
Standard public demo lists can start warming during review. Clients queue
only authorized URLs at their renderer's width. Browser artwork and map
preparation do not grant permission to see a card. In-flight jobs transfer
from a lobby only to its matching guest and game. Visible cards take priority
over speculative downloads. The cache stores compressed previews and bounds
the recently decoded originals separately.

For a seated tabletop client, the lobby can also warm other seats' original
prints as encrypted binary packs. The browser requests these in the
background. Each submission shares the server's existing 976-pixel preview
work, including linked tokens and emblems. The server reads the render files
once, encrypts each independently with AES-GCM and shuffles the records using
system randomness. It rounds each record to 16 KiB and the whole transfer to
8 MiB for small lists, 24 MiB for typical lists and further 8 MiB steps for
larger lists. This obscures exact sizes, though the total still reveals a
coarse size range. No slot count limits deck admission.

The room keeps a bounded set of temporary packs. The frozen game roster,
source seat and exact deck contents restrict which pack can open. Only a
currently visible face in the recipient's live projection can supply an
opening. A visible copy of a card from another seat grants no access to the
corresponding private submission. A client can retain information it has
already seen. Hiding a card again provides no signal about that card's next
draw. The browser retains compressed bytes as a Blob and decrypts just the
visible record, with ordinary authorized artwork as fallback. Neither Start
nor the rules wait for a pack. Live sealed delivery is optional. Delayed
spectators, saved replays, nonparticipating clients and unsupported runtimes
continue to use ordinary artwork.

The managed-data service builds a pending Scryfall SQLite snapshot beside the
active database and activates it only at a safe startup boundary. A game pins
its card metadata hash; lazy recovery opens the matching retained snapshot.
Unreferenced snapshots and superseded downloads are pruned.

The image route resolves a projected Oracle prefix against local metadata,
accepts only the pinned HTTPS Scryfall host, bounds the response, writes the
cache atomically, and checks the raster signature before serving cached art.
A missing or unrecognized signature triggers a refetch of the same image.
The client cannot name an arbitrary upstream URL or enumerate the bulk
database.

## Account and match authorization

The control-plane store owns role definitions and their grants. Each grant
is system-wide or applies to one match. A match-scoped grant contributes only
permissions marked for match scope. The implicit Basic role applies to all
non-revoked human accounts. Its independent player permissions govern pause,
resume and rewind proposals within a match. A separate singleton stores
these defaults so a legacy role named Basic keeps only its explicit grants.
The configured bootstrap identity must
be active, linked to Discord, and classified as a player. Ordinary users
retain the actions allowed by account ownership, lobby membership, and seat
capabilities. Administrative grants govern additional actions.

Match moderation checks the caller's current credential and scope when the
serialized actor handles the request. It can return lifecycle status without
adding the user to the room or to a private state projection. Abandoning an
active or paused game commits its aborted status and retains the record.
Verified win, loss, and draw totals count completed games. Tutorial exits
use the same serialized abandonment path after a live owner and recipe
check. A normal disconnect or practice-room exit keeps its usual behavior.

The admin directory reads seats from durable room assignments. The separate
dashboard board view captures only the spectator projection. Loaded matches
use the actor mailbox. Cold matches require a compatible verified checkpoint
under the load and record locks and use a detached session. Neither path
joins the game or enables player actions. Snapshot identifiers allow an
unchanged reply before projection. The optional local operator uses the same
read and lifecycle owners with separate credential checks and bounded audit
records. The operator has no guest credential or human role grants.

Session revocation invalidates all active credentials and pending account-link
attempts. Account deletion removes account-owned settings, social data, private
deck data, and publication access. A minimal anonymous account row preserves
historical references. Shared Game Records and the data required for their
replay follow their own retention boundary.

See [local configuration](../operations/local-app.md#configure-administration-and-codex)
and [browser administration](../product/browser.md#account-and-match-administration).

## Commander Campaign ownership

[CampaignService](../../server/campaign_service.py) loads chapter content
once per runtime and uses one local lock per guest with an in-flight command.
The authenticated save and revision are checked again in the immediate
SQLite transaction after validation. Two browsers cannot both buy an item
against the same version. Exiting a browser leaves a committed encounter
intact. Settlement requires its authoritative completed match and applies
each reward, flag, change in gold and progression update atomically.

[The startup boundary](../../server/campaign_match.py) uses the same
`RoomRulesWarmup`, `ServerRuntime.start_game` and `GameActor` as a
multiplayer match. Preparation work runs outside the event loop. The
private review key includes the campaign and the ordered deck definition,
including the name. The normal database pin, metadata, capability evidence,
roster and program fingerprints still limit reuse. A miss performs a fresh
review. The exact locked deck is never rebuilt from a newer shop inventory.
A private solo-room association prevents public discovery and rematch.
The local system seat is excluded from practice scripts and provider seats.

Terminal index writes record the result key with the durable game ID and
revision. Reconciliation consumes that key once. If an interrupted launch
has no game, a new room can carry the same frozen specification. A
recoverable game reloads its Game Record. A technical restart requires
confirmation and retains the two decks, seed and contract. An acknowledged
result cannot take that path. Live progression and earlier archived saves
remain owned by the guest identity after linking.

See [the HTTP contract](../reference/protocol.md#commander-campaign)
and [the chapter decision](../adr/0183-commander-campaign.md).

## Local AI seats

The [controller decision](../adr/0182-local-commander-pilot.md) keeps the
policy outside the game actor. A local seat uses the existing system
participant and room roster. Each seat gets a distinct non-login identity.
The stable administration label groups seats by difficulty. It confers no
access to other seats. `_read_codex_seats` excludes local and personal
seats. Creation and reload attach one `server.local_ai` coroutine to the
game. Each principal has a separate projection cursor, cancellation signal,
pilot and private memory. A worker thread gets a detached projected packet
with the capability removed. It returns one offered action and choice map.
The actor rechecks the authenticated principal, current grant, revision,
room generation and request identity before consuming the command.

`SeatHistory` joins incremental definitions, public activity and current
objects in a versioned `Position`. Replace the history independently of
`Scorer.score(position, candidate)`. Replace the bounded form solvers
independently of execution by preserving the offered field names, completion
checks and budget contract. The server owns validation and cancellation.
The default utility scorer needs no model files, subprocess, external
endpoint or deck preparation plan.

The shared policy reads attached mana production from typed trigger and
ability descriptors. It favors the controller who will benefit and separates
harmful restrictions. A friendly spell already targeting a friendly permanent
is not evidence of a threat. The policy considers opposing targets and
combat before spending a short-lived protective trick.

The local difficulty is stored with the local seat and restored on reload.
`LocalPilot(difficulty=1)` starts with basic development. Standard (2)
adds card and resource values. Tactical (3) considers relationships such as
target allegiance, damage thresholds, protection and two-spell finishes.
Strategist (4) estimates consequences down the visible stack, compares
small combat declarations and uses `TurnPlanner` to compare up to three
independent casts from the best
twelve completed cast candidates. The width is configurable. The estimate
checks shared sources, costs, duplicate removal targets and projected mana.
It treats a mana source as a single unit, so flexible, restricted and
multi-mana sources can mislead it. Only the first choice is submitted.
The next decision always starts from the new projection. Defender estimates
assume a single block per creature and do not predict concealed tricks.

Navigator (5) uses `NextPilot`. The trusted runner reads only the
authenticated pilot’s own submitted list through the existing starting-list
reader, once per game and seat. `profiled_enricher` summarizes mana curve,
role counts and relationships between typed effects and triggers. Only
detached numeric aggregates reach the policy. The profile is ignored when
the decision actor differs from the principal. There is no read from a
live library or an opponent’s roster. Publicly visible cards and the
pilot’s own disclosed cards have extra certified effect parameters such as
X scaling, costs, keywords and trigger conditions.

The duel policy evaluates the change a play can make over passing.
It checks the beneficiary of a mana Aura, the recipients of an opposing
effect, pending protection and combat trades. Protection can save even a
land under threat, while an attack against a player alone gives a shield
no defensive value. The scorer preserves independent reasons to play a
multi-effect card, such as a useful combat boost. The same typed assessment
is available to every skill level. The pilot has no access to hidden
opponent choices.

The pilot reserves an offered pass and constructs an initial completion
for each offer it examines. Navigator can then narrow the offered domain
and run the original form solver again for other modes, targets, divisions
of damage and additional payments. It compares only complete answers.
`TurnGoals` weighs the deck and the available partners. A selected
nonland destined for hand can earn a temporary bonus for up to two table
rotations. A missing card, expired plan, control change or competing
emergency can make the intention irrelevant. A public color designation
can reconstruct a source after reconnect. The controller remembers it only
for the current incarnation. An issued pass before blockers is a single
pass if the activation menu could matter after blocks.

`SequenceSearch` considers compatible casts and equipment activations.
During an empty-stack main phase it can compare up to eight paid lines.
`Resources` matches colored costs and excludes consumed and tapped sources.
`Horizon` estimates attack exposure, a payable reply and a future partner
using at most one known land drop. The score can reward a trigger only
after its source enters. A short-lived intention records an enabler and
a partner through the next rotation. In duels a bounded damage estimate checks
visible blockers, cast triggers, haste and the mana sources that must
tap to pay. It can also hold a response to a visible commander with haste.
The next grant replaces the prior action. The estimate can be wrong about automatic payments, especially
multi-mana, conditional and restricted sources.

When generic payment would put a later colored payment at risk, a
candidate can use one granted reversible mana ability on a basic land
with a fixed output and no side effect. The server still handles actual
payment. A separate event estimate matches controlled creatures, sacrifice
costs, fixed-price graveyard returns and visible triggers. The estimate
looks at up to four returns and never submits an automatic sequence.

Combat estimates track dead blockers, poison and commander damage.
They weigh an independent return attack more heavily than the risk of
two opponents attacking in succession. The latter uses the relative order
of the projected players and assumes a normal rotation. Extra turns,
control changes and unexpected responses can invalidate the estimate.

With two live seats, fixed coefficients fitted to public self-play
snapshots adjust estimated board values. Larger tables use hand-written
weights for pressure and threat assignment. Both estimates rank offers.
Neither authorizes a move or establishes calibrated odds against humans.
Unknown interactions use the generic choice handlers.

Cost, modal, targeting and declaration constraints are explored lazily. Defaults are 150 ms and 4,096 expansion checks per
decision. The limits are cooperative. Sorting a large menu, projection,
rules execution, storage and network transport are separate costs. A rejected elective play is remembered only for that turn and its
particular price, payment, source and mana availability. The
server uses a five-second worker watchdog shared across scoring and at
most one fresh retry. Worker scheduling and enrichment have a separate
30-second deadline per attempt. Time waiting for the actor to project
the current grant or commit an action does not consume the decision
budget. A timeout still pauses the seat and discards its old controller.
Stop, handoff or a changed decision invalidates the outstanding response. Local AI declines its own optional loop shortcuts
and passes the intervention ballot for another certified shortcut.
The normal public action stream reports play. Diagnostic reason strings
contain no private card names.

## Optional Codex seats

The Windows operator can enable Codex seats with the absolute
`QUORUNE_CODEX_PILOT_EXECUTABLE` path and a protected
`QUORUNE_CODEX_PILOT_PAIRING_CODE_FILE`. The local Codex runtime must be
signed in to ChatGPT. The server reads its private pairing file at startup.
A host needs the live `match.codex` permission to configure and run those
seats. The host can explicitly hand their occupied seat
to Codex and watch as the room owner. The host's own room activity renews the
lobby lease, and their ownership authorizes start, stop and resume while the
game view remains a spectator projection. The account holder's Codex
allowance covers the model calls.

The host picks an advertised model and reasoning effort, requests
Ultrafast when offered.
Each seat uses a pasted deck list or a public deck from Moxfield, Archidekt,
TappedOut, MTGGoldfish, MTGTop8, or MTG.WTF. The same Commander deck validation and checked rules preparation
apply as for a human seat.

The server instantiates a versioned prompt with the current seat's
projected state, enumerated legal offers, and the host's optional
strategy instructions. Each seat uses its own Codex thread. New threads
start in the **Null Priority Pilots** project. The project directory stays beside the
absolute pairing-code file across releases. Legacy relative configuration
uses a directory of the same name in the operator's home. Provider processes run in separate temporary directories. A bounded pool
reuses a worker for the same verified game, seat, thread generation, model,
effort and speed. An idle worker reads from its pipe and sends no prompts.
A reused worker rechecks the managed account and disabled-tool configuration
when its next decision arrives. Timeouts or protocol failures discard the worker. The model
proposes a numbered offer and delegated choices. The runner checks the
same revision, decision and live capability through the actor mailbox
without recalculating the seat projection. The host's permission is checked
before dispatch and before accepting a result. The actor checks the command
again and makes the normal durable commit. The
provider only receives the assigned seat's view and the server retains
capabilities and other game credentials.

AI calls run outside the game mailbox. Each seat can make model calls
throughout the match, subject to the account's provider allowance.
Each retry uses the latest seat projection. Unusable replies receive fixed
feedback about selecting an offered action and providing valid choices. A
confirmed thread error or repeated unusable reply can spend one of the
remaining attempts in a fresh chat. The mailbox rechecks the decision when
recording a Codex pause. A seated player or the owner can resume the saved
decision. The resumed pilots get fresh chats with the current seat view and
recent public activity. The seat setup and call count survive process restart.

The host can change the speed of an assigned Codex seat. A request
already sent keeps its original settings. The next call records usage
and reads its current speed together. A single match-level
watcher collects the public activity stream for the next bot decision
while the game waits for a person.

## Loop shortcut consent

An offer identifies a witnessed sequence at the current game revision. Offering
it grants the proposer’s consent. Each other active seat can approve the full
sequence, stop before it begins, stop between repeats, or name an available
priority window inside a repeat. The wire counts completed repeats. A named
window after two complete repeats is a window in repeat three. Passing the
entire offer gives ordinary play back at its end.

The first agreed stop wins. A boundary stop precedes every window in the next
repeat. Seats requesting a window within the same repeat are visited in native
priority order. The server cannot give a seat priority earlier by moving its
decision or resolving a stack object in the wrong order. An unavailable
window returns to the last verified boundary.

When everyone explicitly approves the interval, the sequence governs passing
until the stop. Stored priority stops remain available for ordinary play.
An older ballot keeps the ordinary hold contract for the table. Every repeat
still has to satisfy real costs, choices, trigger order and rules authority.
A changed or private decision can end the shortcut at an earlier real
boundary. Consent applies to the witnessed actions, with selections and
publicly specified effects carried by its exact replay proof.

A proposal that was canceled, unanswered, or refused before any action ran
can appear again after the recognizer has enough fresh decisions to recognize
the same sequence. The next offer has its own identity and requires fresh
ballots. Earlier demonstrations cannot
reopen the offer after a single repeat, and executing an approved shortcut
does not itself renew the offer.

The fast executor accepts a proved prefix of complete repeats. An intra-repeat
stop is a separate native tail and cannot disqualify the complete prefix by
itself. The prefix can use the existing typed compact owners. Unsupported
sequences replay through the normal rules engine. During an explicitly
approved replay, a witnessed empty pass round can skip the passed menus if
its phase, priority grant, participants, and stack match. Consecutive
announcements can quote just the next witnessed activation if the first
announcement leaves the expected public stack object on top. An additional
object or changed grant follows the ordinary menu path. These replay scopes
are bound to individual authoritative submissions. The initial state, valid
ballots, exact legal actions, stack order, and physical object identities
continue to govern replay.

The nightly loop assurance report groups scenarios by their repeated
authoritative result and its first different decision. It separates offer
certification, full-repeat execution, native overrides, and cases with fresh
knowledge. See the scenario inventory in the nightly runner for exact test
identities.


### Recognized categories

Choose the row by what closes the repeating game-state boundary. A sequence
may produce multiple resources. Its category follows the authoritative
shape of the witness.

| Category | Repeated boundary and deliberate stop |
| --- | --- |
| Resolved damage | The damage resolves each time. A lethal result or a different target begins a new proof. |
| Queued damage and sacrifice | Return the source while keeping the queued stack entries in place. The return itself can be held. |
| Mana production | Restore the same usable sources and retain a positive mana difference. |
| Paid copy of an untap ability | Pay the fixed copy cost and return to the same inventory after the copy and original resolve. |
| Token production | Create a fixed batch while restoring the resources and sources that created it. |
| Sacrifice with replacement tokens | Replace an exact cost object and its funding. Preserve any effects left on the stack. |
| Counters with token production | Recreate the ordered counter and token occurrence while binding the new objects. |
| Counter recharge | Replenish the paid counter and repeat the fixed triggered resource or life result. |
| Public graveyard recast | Sacrifice and cast the same physical card with its represented permissions and costs. |
| Bounce and recast | Return and recast known cards, restoring their roles and funding at the boundary. |
| Blink and return | Renew the source incarnation and replay the witnessed entry outcomes, such as mana or damage. |
| Life transfer | Apply fixed loss and gain through the demonstrated sequence. Stop at a changed replacement or life threshold. |
| Linked spell recast | Cast a fresh copy of a known linked spell and bind the new object in the approved order. |
| Token and spell copy | Rebind the copied spell to a current legal specimen and preserve custody and cleanup. |
| Draw and damage | Retain each completed private draw. Stop for changed legal choices without using future knowledge to propose a shortcut. |
| Public mill | Repeat a known public occurrence, including its declared loss and gain, until the observed result changes. |
| Known-top turn advance | Repeat a turn using public top placement and the observed turn order. Ordinary play can resume at a specific permitted grant. |
| Extra-turn copy | Queue additional turns using the proved payment and target, with a hold before the next copy resolves. |
| Extra combat | Repeat an exact combat sequence and stop when attack, block, or damage assumptions change. |

Open-ended searches, randomness with new outcomes, undisclosed decisions,
unproved replacement chains, and compulsory repetition without a player
choice are outside the finite consent contract. The recorded sequence grants
no authority for those steps. The nightly report includes a changed-result
counterexample as well as a recognized witness for each candidate family.

### Coverage of unusual interactions

The [Comprehensive Rules for taking shortcuts](https://magic.wizards.com/en/rules)
allow a predictable sequence to contain multiple or nested loops. They also
distinguish fragmented loops, where different players independently restore
the same state, from mandatory loops that can end in a draw. A legal tabletop
shortcut can exist before the app has a recognizer for it.

| Interaction | Coverage |
| --- | --- |
| A player declines, cancels, or cannot answer | The offer stops. A fresh demonstration can reopen an offer that ended before any action ran, with a new ID and fresh ballots. |
| Some opponents use the older ballot | A mixed ballot keeps ordinary hold behavior. The explicit interval applies once every opponent opts in. |
| Two players choose an interruption after the same repeat | A boundary stop wins over a named window in the next repeat. Two named holds at the same window follow native priority order, regardless of ballot arrival order. |
| The shortcut crosses an opponent’s elimination | The ordered damage plan reopens the proof for the next target. Remaining players, control of borrowed permanents, and the next priority stop matter at that boundary. |
| A later iteration has different objects or choices | Graveyard-recast witnesses track the physical card, and returning objects and copies can receive new incarnation identities under the relevant proof. A changed target, cost, or trigger order can invalidate the demonstrated sequence. |
| A creature’s return also triggers an opponent’s ability | Blink can include one witnessed mandatory opposing life-gain trigger alongside its mana gain and optional fixed entry damage. The offer identifies the trigger and lets a player stop before it resolves. The rules proof accounts for the gained life even when damage cancels it out. |
| An opponent flashes in a creature at a hold | The native priority window accepts the response. Its new triggers are placed and ordered using ordinary rules while the earlier stack entries remain in place. |
| A fresh draw or a new effect changes the available choices | Covered cases keep the already completed result or restore the last safe boundary. Open-ended private choices and random outcomes need ordinary play. |
| An opponent must choose whether an extra trigger applies | A Suture Priest witness keeps the opponent’s choice in ordinary play. An earlier choice supplies no authority to make that choice on later repeats. |
| Another player controls a turn | A finite shortcut may be legal. The app withholds these offers until it has a rule for whose decisions and approval the shortcut can use. |
| A mandatory damage cycle can repeat permanently | The separate received-damage rules owner has draw, prevention, and legal interruption tests. There is no finite approval ballot for the mandatory case. |
| Several loops are composed or nested | Ordered damage segments and the individually recognized cross-turn and combat patterns have witnesses. General nesting and arbitrary compositions need separate recognition and evidence. |
| An optional sequence restores the same position without gaining a resource | Recognized recast sequences can restore their mana and physical spell. Other valid sequences with no net gain need a recognizer that binds their choices and proves the return to the same position. |
| Independent player choices keep returning to the same state | General fragmented-loop adjudication is outside the set of finite recognizers above. It needs its own tests for choosing who breaks the loop and when. |

The queued damage owner can append multiple fixed activations above existing
unresolved abilities when it proves that only the return trigger resolves.
For a closed sequence of fixed counter payments, a sacrifice and one pass
round, it reuses the accepted action transcript and the verified recognition
witness. The projection rebinds stack entries, cost snapshots and turn facts
to each new incarnation. It grants full native priority once at the end,
where the usual state checks still run. Broader fixed queues retain native
witnesses on both sides of the projected span. Unproved effects fall back to
ordinary play.

For eligible public loops, the game actor can prepare a detached compact
prefix during voting. It installs a result only when the authoritative
boundary, rules inputs, and actual unanimous interval ballots match.
Preparation has a separate performance phase so approval latency can be
measured with and without the result already available.

## Game performance

The game actor measures mailbox wait and scoped server work for commands,
projections, scheduled work, and loop shortcuts. A shared sampler inspects
only synchronous profiled work. It retains repository code labels and counts
and keeps no frame locals or game inputs. Idle workers do not poll. Fast
background projections and polls are omitted to limit capture volume.
Measured phases and their named child calls store elapsed time and thread CPU.
The difference includes time waiting or spent on other threads. It does not
identify the cause of a wait. Phases include work inside native calls.
The Python sampler can attribute stacks where the interpreter makes them available.

The diagnostics writer batches bounded samples into a separate SQLite
database in the durable store. The actor publishes a sample without waiting
for the writer. An unavailable diagnostics store leaves gameplay and replay
independent. The browser reads the retained samples through a dedicated
global permission.

## Profiles and rooms

A protected site-specific Discord application can accept the browser
callback at `/api/v1/auth/discord/callback`. Linking uses the current
player's session. A fresh session for that linked profile requires a
verified Discord authorization. A name chosen for guest play identifies
the guest session created by the server.

After a completed match is committed, a background worker analyzes the
saved Game Record and stores each seat's participation, recorded
combat, casting, and board activity by record revision. Profile reads
aggregate these durable results. Lifetime XP rewards completed turns
and capped participation, and levels use increasing XP thresholds.
Missing historical evidence stays distinct from a recorded zero.
Profiles are discoverable by default and expose only aggregate figures. An
explicit opt-out persists across account restarts and directory backfills.
A system account flag excludes an account from discovery and the online
invite picker. It is set for Codex seat identities and managed otherwise
by the configured linked account operator. It grants no game authority.
Friendship records keep a pending request or an accepted relationship between
two accounts. Only participants see the relationship. Available friends sort
first in the invite picker. Existing game presence suffices for ordinary
invites. Confirmed, linked friends may receive invitations while away from
the app only when a recent Discord status says Online and the recipient has
not opted out. Only eligible verified recipient IDs enter the temporary
presence cache. A dropped connection invalidates the cache. No activity
history is kept. The room owner checks the same friendship and credential
after the guild membership lookup and reads presence again when creating
the invitation. A later status change does not end a valid invitation.
A friend removal or availability opt-out still revokes Discord-only invites.
The private Discord notification
queue uses the bot cooldown and a durable single thread creation reservation.
Every notification route checks the linked recipient, private parent access
and the relevant in-game record. A global mute cancels queued sends. The
worker stores the bot-created thread identity and deadline independently
of queue membership. It archives the original thread on resolution, invalidation
or expiry, without modifying the application record. No route posts a notice
to the parent or a DM. See [delivery and cleanup](../operations/discord-invites.md).

Open public lobbies allow an authenticated player to claim a vacant
seat in a transaction. A signed-in visible tab checks its private invitation
inbox and renews its availability lease. Automatic listing follows profile
visibility. An explicit invitation opt-in lets a private profile appear by
display name in the room picker. A seated participant can send a short-lived,
recipient-bound invitation. Accepting rechecks the recipient, room, and seat
using the normal admission and ban rules. A watch invitation adds spectator
membership.

The public deck directory reads active revisions with a public listing.
Listing changes belong to the owner and follow the current saved revision.
Public detail includes the deck's visible cards and printing choices. Copying
checks current listing access in the same write as the new private draft.
Following tracks the same-owner revision chain. Its public head is checked
again in the room write before freezing a read-only submission. Signed-in
detail views are deduplicated per lineage and attributed only to its aggregate.
The original revision, submitted room decks, and direct share links retain
their own authority.

An unstarted lobby holds a short lease renewed by authenticated seated human
room polls. Expiry closes the lobby without deleting membership or records.
The Commander bracket and house rules belong to the lobby record. A host
write checks the current lease and room phase. Room responses expose the
settings to the host and seated players in an open lobby.
Seat admissions and the host's removal and request decisions share the SQLite
write boundary. The host's removal token identifies the current seat occupant
so a stale action cannot remove a replacement. Bans and one-use admission
permissions belong to one guest and room. Running games keep their signed seat
and record authority.

## Complete card artwork

With the signed-in Codex artwork provider and local Windows text
verification enabled, the deck editor can queue a portrait for an
existing card face. The candidate must pass the portrait shape check.
An OCR mismatch sets a warning that the owner can acknowledge after manually
checking the printed text. Approval confirms the visible mana symbols,
alternate title, and exact candidate digest. The visible design uses
the deck's existing Oracle identity and returns through its ordinary
artwork revision selection.

## Failure and recovery

- A rejected command leaves authoritative state and capability use unchanged.
- A lost response is recovered through durable idempotency.
- An ambiguous persistence failure fails the actor closed until durable reload.
- The turn clock tracks the actor's committed turn boundary after a successful
  save. The host controls its runtime settings. Clock expiry is a display
  status. Restart clears the runtime clock.
- Reconnect starts a new cursor with a full hash-verified projection. For a
  human seat, an unexpected loss of its last stream starts a fifteen-second
  reconnect notice. The server tracks streams by authenticated seat and tab.
  The same seat's return clears the notice. A deliberate leave removes that
  tab from transport tracking.
- Process restart lazily recreates the actor from the checksummed record and
  exact card-data snapshot. The server verifies the saved engine, semantic
  programs, and declared runtime trust before issuing player capabilities.
- Delayed spectators receive aged public snapshots, including event summaries
  rendered at observation time. Actor hydration runs separately from the public
  warm-up response. The host and seated players use the current actor. A
  verified terminal release is recorded against the exact finished revision.
- By default, the host or an active player can stop play. Any recorded seat
  or the host can resume a browser-resumable pause. Resume rotates saved
  Codex chat bindings before scheduling the pending decision. Rules, fidelity,
  corruption, abort, and completion boundaries remain fail-closed.
- Loss of authenticated game access terminates the stream instead of creating
  a reconnect loop.

## Deployment boundary

The topology is one local process and local storage. Production accounts,
password recovery, rate limiting, external actor leases, multi-process
ownership, PostgreSQL, reverse-proxy/TLS operations, secret rotation,
monitoring, backups, abuse controls, and public hosting are not implemented.
See [hosted operations](../operations/hosted.md), [security policy](../../SECURITY.md),
and the [threat model](../THREAT_MODEL.md).
