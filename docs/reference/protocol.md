---
title: "Application protocol"
status: "current"
authoritative_source: "GameService, server OpenAPI, protocol implementation, and versioned schemas"
verified: "2026-08-25"
audience: "client, server, and protocol contributors"
maintenance: "hand-maintained"
concern: "network-protocol"
---

# Application protocol

Every browser, CLI, scripted pilot, subprocess, and optional automated client
uses the same projected-state and capability-command boundary. A client can
render richer presentation or strategy, but it cannot select its principal,
read authoritative state, or mutate game fields directly.

The generated [protocol inventory](../development/ci-pipeline.md#generated-reports) lists the current
OpenAPI operations and versioned JSON schemas. Generate it from the application
and schema files rather than copying a route table into hand-maintained prose.

## Transport-neutral boundary

`GameService` exposes observation and command operations:

```python
service.observe(authenticated_principal, full=False)
service.command(CommandEnvelope(...), principal=authenticated_principal)
```

The transport authenticates a guest, binds room membership to one principal,
forwards observations and commands, and owns connection-local projection
cursors. `principal` is trusted transport metadata, never request content. A
room spectator maps to the capability-free `spectator` principal.

A WebSocket browser origin must match the effective HTTP or HTTPS scheme,
host, and port, or appear in the configured additional origins. Raw clients
can omit the Origin header. Game authorization still applies.

HTTP owns request/response lifecycle operations. The game WebSocket carries
the same principal-scoped full and delta packets plus safe lifecycle metadata.
The in-process and network paths share protocol and validation code; neither is
a second rules interface.

A game WebSocket offers at most one `commander.tab.<tab-id>` selector.
The server uses that tab's session cookie. Clients that omit a tab selector
can use the legacy session cookie. Malformed or competing tab selectors end
the stream with `game_access_lost` and close code `4401`.

A client that also offers `commander.display-text.v1` may receive a
`display_texts_v1` array on a projection frame. The capability does not
replace the tab selector or change authorization. The array interns
identical long values of authorized `display_v1.text` overrides and existing
card rules text in `o` within that frame. A compressed value contains only `text_ref`,
a zero-based index into that array. Full state and the values carried by
delta operations may use these references. Clients expand them before
applying the packet or verifying its view hash. Indices cannot be reused
across frames. A new connection still starts with a full baseline. Frames
without the capability, HTTP projections, and replay keep ordinary text
and the same packet format and checks.

`POST /api/v1/guests` issues a 365-day guest session with a valid
`X-Commander-Tab` selector and a seven-day session without one.
A cookie-authenticated `GET /api/v1/me` with a valid tab selector,
`Sec-Fetch-Site: same-origin` and a matching origin if supplied renews an
active unlinked guest to 365 days when at most 364 days remain.
`guest.expires_at` reflects the resulting deadline.

`GET /api/v1/me` reports whether the authenticated player has linked Discord.
Only the configured Discord-linked site owner receives `guest.can_use_keeper`
set to `true`. Role grants alone do not enable the Null Keeper.
The top-level flag `restored_guest: true` appears only on explicit restoration
of an unlinked guest into a new tab. Refreshes and linked sign-ins omit it.
The flag grants no authority and does not indicate renewal.

When a Discord notice opens in a new tab, the same-origin request to
`GET /api/v1/me` can send `X-Commander-Restore` with `invitation:<id>` or
`friend-request:<id>`. The server validates the remembered Discord-linked
session and checks the recipient's pending inbox before issuing a tab cookie.
The ID is a locator. It grants no access and does not accept the item.
Sign-out, session expiry and the current tab's identity take precedence.

`GET /api/v1/me/discord-membership` returns only the authenticated player's
`status`. The value is `unlinked`, `member`, `not_member` or `unknown`. The
server resolves the linked identity and configured guild itself and sends
`Cache-Control: private, no-store`. Only `not_member` confirms absence from
the guild. A client must discard responses when the active account changes.

`GET /api/v1/me/discord-invites` returns this player's `available` and `enabled`
flags. Same-origin `PUT` accepts only a boolean `enabled` and uses the normal
CSRF check. Enabling requires a linked Discord identity and configured bot.
Disabling removes queued notifications. Neither endpoint exposes the Discord ID.
The `#/invitations/<id>` fragment selects an existing private inbox entry.
The optional `target_invite_id` field on `POST /api/v1/me/presence` places that
entry first within the 20-item response when it belongs to the caller and
remains eligible. A foreign or expired ID leaves the normal inbox unchanged.
Only its authenticated recipient may accept with `POST /api/v1/me/invites/{id}/accept`
or decline with `DELETE /api/v1/me/invites/{id}`. Missing, expired, consumed and
other players' IDs return 404. Room admission checks still apply.

`POST /api/v1/auth/logout` revokes the credential presented by the request and
clears its matching browser cookies. Cookie-authenticated callers submit the
normal CSRF header. Logout preserves the player's identity and owned records.

### Local AI seats

`GET /duel` and `GET /duel/` redirect to `/tabletop#/duel`.
`GET /api/v1/local-ai/decks` returns the public featured lists, commander art
references and strategy notes. It requires no guest. Starting a game still
requires the normal authenticated guest, private room, seat submissions and
start operation. A direct import uses `import_visibility: session`.
`GET /api/v1/system` exposes `browser.show_campaign` for home and navigation.
The flag does not change access to `/campaign` or anyone's save.

The host can change `table_map` in an open room using
`PUT /api/v1/rooms/{room_id}/table-map`. A null selection restores the shared
random map. A live game returns either its selected map or `random`, derived
on the client from the public room identifier independently of game randomness.

The authenticated room and game `/artwork/preload` endpoints return private,
noncacheable manifests. They can include originals for the caller's own
submitted deck and the local seats explicitly supplied by that caller while
still hosting. Shared sources require current publication. Original URLs
are sorted and deduplicated without a library order or hand breakdown.
No client obtains other players' private lists through preload.

An authenticated seated browser can send `X-Commander-Preload: sealed-v1`
on the same GET to request opaque `sealed` handles. Fetching that endpoint
with the header and `?bundle=<handle>` returns a private, noncacheable binary
pack. It contains no plaintext manifest or opening keys. It can reveal a
coarse aggregate size. Each key is scoped to one independently encrypted
print in one submission. A changed roster or unavailable pack falls back to
ordinary visible-face delivery.

A live pilot's projection frame can carry `sealed_prints` alongside the
hashed packet. Each visible reference maps to a pack handle, byte offset,
encrypted record length and base64 AES-GCM key. The field replaces the
previous grants for this connection. Omission retains them, an empty map
clears them and a new stream starts empty. Apply only after accepting that
exact projection. A revealed print can be remembered. A grant never names a
concealed draw or discloses a physical copy's library position. Keep keys,
frames containing grants and opened bytes out of logs and saved games.

The authenticated host can `PUT /api/v1/rooms/{room_id}/local-ai-seats/{seat}`
in an open room using a normal deck submission and, when handing over the
host seat, `replace_own_seat: true`. The ordinary fingerprint, source
ownership, legality confirmation and card review checks apply. System
participants retain the existing roster flag `codex` for compatibility.
`local_ai: true` distinguishes this controller. The optional submission
field `difficulty` is an integer from 1 to 5. The default remains Strategist (4).
Choose Navigator (5) for bounded forecasts with locally fitted coefficients. The seat
projects the stored value as `local_ai_difficulty`, including after a
reload. The local controller has no model controls
or pairing requirement. The owner can watch through the spectator view.

### Personal model access

The authenticated browser uses `/api/v1/me/personal-models`. Cookie writes
require the normal CSRF header. `GET` lists the account's devices, current
task and reconnectable personal seats. Only the current sign-in can use
its paired device. `POST` accepts a device name and returns a private
bearer credential once. The server keeps a hash in memory. To finish,
the client calls `connect` and the browser posts the returned six-digit
code to `/{device_id}/confirm` within five minutes. Five failed attempts
invalidate setup. `DELETE /{device_id}` revokes an owned device from
any active sign-in. Signing out or losing the original session, Discord
link or account eligibility ends access. A restart clears all grants.
The configured Discord-linked bootstrap administrator uses local Codex.

The client sends authenticated JSON-RPC 2.0 requests to `POST /api/v1/mcp`
using Streamable HTTP and its private `Authorization: Bearer` credential.
Supported versions are `2025-03-26`, `2025-06-18` and `2025-11-25`.
There is no event stream. Browser cookies, player credentials and task
IDs cannot authenticate MCP calls. The tools are `connect`, `next_task`,
`play` and `return_work`. No tool selects a deck or seat.

The browser posts `room_id`, `seat`, an owned `deck_id` and optional
`replace_own_seat` to `/seats`. A seated player can delegate only their
own occupied seat. Only the host can fill an empty seat. Each player
can assign one personal pilot per room and each device handles one task
at a time. The server verifies each assignment against the saved source
owner, current system participant, frozen deck and room membership.
Host changes never transfer the assignment. A delegated player watches
as a spectator. `POST /reclaim` takes `room_id`, `seat` and `submitted`
(the current table deck ID) and restores the original player before start.
`/reconnect` accepts a room and seat for the assigning player’s pilot.
The room marks these seats with `personal_pilot`, a replacement with
`personal_delegated`, and only the assigning player’s view with
`personal_mine`. The room reads membership, seats and assignments in a
single snapshot. If an assignment cannot be verified, the seat remains
occupied with no deck details or personal controls. Their local speed
controls are absent. The client passes the browser's task ticket to
`next_task`. For a pending decision, `play` accepts its opaque `turn`,
zero-based `action_index` and `choices_json`. The actor validates the
current seat, decision and capability. Local Codex receives no calls for
these seats, including after restore.

`POST /tasks` accepts an owned saved `deck_id`, `kind` (`review`, `primer`
or `artwork`), optional `brief` and, for an illustration, `oracle` and
`face`. The client returns text or a bounded base64 PNG with `return_work`.
`GET /tasks/{ticket}` returns a private result to the browser. Deck tasks
expire after 30 minutes. `DELETE /tasks/{ticket}` clears a task or
disconnects a pilot without deleting the seat. Saving and publishing
still require the ordinary player actions.

### Account and room access

`GET /api/v1/me/permissions` describes the caller's effective permissions.
An optional match ID adds the relevant match-scoped grants to the result.
Administrative role writes and account actions recheck the current credential
and permission. Scoped match operations can return status to a moderator
without granting any seat, spectator membership, or projected data.

`GET /api/v1/admin/dashboard` includes `match_limit`, `slots_used` and
`can_edit_match_limit` in `controls`. Slots include all active and paused
games, including practice games omitted from the activity listing.
`PUT /api/v1/admin/match-limit` accepts and returns `{"match_limit": 20}`
with an integer from 1 through 2,147,483,647. It requires global
`admin.manage_roles`, `account.read`, `match.pause` and `match.resume`.
The limit defaults to 20 and persists across restarts. A change serializes
with lobby creation and game admission. It leaves ongoing games, pauses and
the site-wide start restriction unchanged.
On a managed server with the earlier database schema, admission keeps the
20-game default. Eligible administrators see `match_limit_upgrade_required`
and a limit update returns HTTP 409 until the
[offline upgrade](../operations/local-app.md#one-time-offline-migration-from-a-legacy-installation).

The same four global permissions are required for both
`GET /api/v1/admin/configuration` and `PUT /api/v1/admin/configuration`.
Both return `lobby_idle_minutes`, `game_idle_minutes` and `revision`.
PUT requires all three integer fields and normal write authentication.
Each timer defaults to 60 minutes and accepts 1 through 10,080. Pass the
last observed revision. A successful save increments it atomically.
A stale edit or a managed store awaiting migration returns HTTP 409.
Times apply to existing tables on the next server check.

Dashboard games retain the total `ai_seats` and distinguish a count of
`personal_seats` and a map of `local_ai_seats` from seat to difficulty.
The account directory and Codex token usage omit local bots. Local
participants on detailed match rows include their `local_ai_difficulty`
and a non-login `system_account` label. Private guest identifiers and pilot
settings stay out of the response.

`GET /api/v1/admin/matches` returns up to 60 recent active and paused games.
`GET /api/v1/admin/matches/{game_id}` looks up one game and its effective
moderation controls. Global `admin.manage_roles` and `account.read` together
add timestamps, revision, format, visibility, match kind, lesson topic,
recorded seats, host, departure and recent site presence. Scoped moderators
retain the status-only response for their own matches.

The same global pair permits `GET /api/v1/admin/matches/{game_id}/spectate`.
The response includes `game`, `snapshot_id` and a reduced public spectator
`packet`. With an authorized matching `?since=<snapshot_id>` the response
returns `unchanged: true` in place of the packet. Only public battlefield
and command-zone data, bounded stack labels, turn information, player totals
and zone counts are included. No admission, player actions or spectator
shares are created. The server rechecks authorization and revision after
capture. A delayed or unavailable board returns 409. Concurrent captures
for the same game or more than two per process return 429. Responses
disable storage.

The optional [Windows match operator](../operations/local-app.md#local-match-operator)
uses the separate loopback prefix `/api/v1/operator/matches` for equivalent
list, detail and public board reads without online or linked-account information.
The corresponding `/{game_id}/stop`, `/resume` and `/abandon` operations take
POST with the literal JSON object `{}`. Normal session cookies cannot
authorize these operations. They confer no application login.

Matches that require a different saved rules build return HTTP `409` with
`game_rules_build_required`. The stream sends the same code in a terminal
message, and the browser offers a return to the lobby.

The progress endpoint reports queue and persistence status without submitting
a game command. A pilot can read the interaction ID and monotonic durations
for their own latest command. Browser timing records the matching receipt,
projection, and paint using the browser’s clock. Phase samples can include
several players’ actions, so they are reported separately.

The guest library exposes the authenticated guest's saved decks and games
they can access. A saved deck is resolved and validated again when submitted
to a table. The host of a completed match can prepare a fresh room for seated
players who stayed and have an active guest or Discord sign-in. The host role
can pass to a remaining player after the original host leaves. The fresh
room resets readiness for every seat and keeps each player's selected saved
deck when it is still available. Its lookup is limited to eligible seated
players. Leaving through the game room route removes a spectator's membership.
A departing player keeps access to their original seat and record and is
excluded from automatic entry into the next room. For a guided tutorial only,
an authenticated owner's explicit `DELETE /api/v1/games/{game_id}/room-membership`
closes the active or paused attempt before recording departure. The server
checks the saved lesson recipe and owner seat at admission. Concurrent exits
preserve an existing terminal result. A spectator leaving, reconnecting or
closing a socket does not end the lesson.

A lobby host can use `PUT /api/v1/rooms/{room_id}/rule-zero` with the normal
same-origin and CSRF checks. Acceptable fields are `bracket` from 1 to 5,
`proxy_policy` of `allowed`, `ask_first`, or `disallowed`, `expected_minutes`
from 1 to 720, and trimmed `house_rules` up to 500 characters. An empty
checklist clears the optional `room.rule_zero` property. The property is
visible to the host and seated players while the lobby is open.

A host with a live `match.codex` grant may set `backfill: true` on
`PUT /api/v1/rooms/{room_id}/codex-seats/{seat}` with an owned, saved deck ID.
That marks the prepared pilot as replaceable while the lobby is open. An
admitted player claims the lowest available seat in such a room. The seat
opens with no submitted deck. The prepared Codex roster entry is kept outside
the active roster until the player leaves and the host still holds the grant.
Ordinary manual Codex seats remain reserved for their configured pilot. The
room projects `codex_replaceable` for an active replaceable pilot. Separate
seat requests can review decks independently. Start verifies the current
roster transactionally.

`GET /api/v1/me/profile` preserves the recent seats and their counts. Its
lifetime counts use the authenticated player's seats and recorded completed
outcomes. A win belongs to the recorded winning seat. The other seats receive
a loss, including a seat that conceded. A recorded draw counts for every
participating seat. The database permits only one seat per player per room.
The verified completed total is wins plus losses plus draws. Aborted,
unfinished, pending, and unavailable results are reported separately.
Recent entries associate an outcome with its saved format, occupied seats,
and the requesting seat's submitted deck revision and commanders when
available. Removing a deck from the library preserves its historic entry.

The Games directory includes active and paused matches. Listings and histories
report a blocked open action when the saved manifest requires another engine
or rules build. The check reads the manifest without loading the match.
`GET /api/v1/me/games`, `GET /api/v1/me/profile`, `GET /api/v1/public/games`,
`GET /api/v1/public/games/{game_id}`, and `GET /api/v1/ai-games` accept
`availability=summary` for visible rows before the build check. Profile and
AI summaries use already indexed outcomes. AI summaries set `can_rejoin` and
`can_watch` to `false`. The default response verifies availability. The
browser waits for verification before offering game controls.
Active and paused lifecycle responses can include `reconnecting_seats` for
authorized table members. Its transient seat labels represent human streams
that dropped within the grace window.

`GET /api/v1/games/{game_id}/events/history` returns public events in
descending ID order. An omitted `before` starts at the latest event.
Each page returns an exclusive `next_before` and `has_more` for earlier
pages. The forward `/events` cursor remains available to existing readers.

Public live and history rows can include
[`result_v1`](../../schemas/outcome-v1.schema.json). The event ID is unique
within the game and current rewind timeline. Reset buffers when the game,
principal or timeline changes. Duplicate IDs represent one delivery. Group
only adjacent results from the same instruction and revision. Legacy singleton
receipts stand alone. Use the event summary when no recognized result exists.
Run `npm run generate:types` in `web` after changing the schema.

The projector reads the durable journal after checking the public audience.
Die results are effective values. Only explicitly public natural faces and
modifiers accompany them. Ignored samples and random witnesses stay private.
A win-only flip omits the call and face. Public vote outcomes come from the
rules owner, including ties. Older planar ballots can have empty seat labels.
Secret numbers appear as decimal text only on collective reveal. Older
canonicalized receipts cannot recover leading zeroes. New journal details
use optional `display_choices_v1`, `voters_v1` and multi-die `batch_v1` to
preserve submitted digits, voter order and the first event ID in a roll.
For a grouped die roll, `first_event_id` repeats the public group start on
each authorized member. If the log begins inside a group, the result tray
labels it partial and pages back toward that event without replaying motion.
No group size is inferred from event ID differences.

A public modified die may include `paid_adjustment_v1` in the journal.
The projected `payment.delta` is already included in the net modifier.
`payment.life_paid` is the price. A complete `secret_vote` receipt is
separate from public ballots and number commitments. A null vote is an
abstention. The rules owner supplies the winning references and outcome.

For an active dungeon visit the public player projection pairs
`dungeon_journey` with `dungeon_room_v1`. The latter gives the pinned dungeon
and room names plus outgoing room labels. Those labels describe the map.
Only a current issued decision supplies selectable destinations and their IDs.

Match lifecycle responses can include the host-configured turn clock readout
for the committed turn.

On a configured Windows host, the local print endpoints require a matching
loopback host and port. Writes use the existing authenticated request and
CSRF checks plus a same-origin request. An approved print session accepts
one PDF side at a time and requires test-sheet confirmation before later
sides. Submitted PDF files are temporary and stay on the local computer.

Admitted spectators receive current public projections and event pages.
Additional hidden zones still require consent from the owning seat.

`GET /api/v1/games/{game_id}/recap` reads a host-published recap from a
completed public table. Its deck links require approval from the player
who submitted a matching list. Publications and links are revocable.

Current stack items can carry public trace facts. The projection includes a
source reference only while its original incarnation is visible. Committed
costs come from the associated public cast or activation event and are
limited to mana and aggregate counts. Copied items carry their copy state.

`POST /api/v1/games/{game_id}/decision-bookmarks` accepts the seated actor's
`decision_id`, `expected_view_revision`, and private `label`. The actor
captures the current command and event boundary. `GET /api/v1/me/decision-bookmarks`
returns the owner’s recent bookmarks.

`GET /api/v1/me/response-times` lists recent matches for the authenticated
human seat, including matches with no recorded samples.
`GET /api/v1/admin/game-performance` lists recent games with captured server-work
counts. `GET /api/v1/admin/game-performance/{game_id}` pages through captured work
using an optional exclusive `before` event ID. These private diagnostics require
global `admin.manage_roles` and `match.performance` permissions. They contain timings, turn and
revision numbers, and sampled repository code labels. They carry no player
identities, inputs, credentials, or game state.

`GET /api/v1/me/response-times/{game_id}` returns that account’s accepted
action counts, elapsed totals and longest interval per turn and action.
It reports separate counts for new windows after a pause and after a reopen.
Pass the returned `next_before_turn` as `before_turn` to read earlier turns.
These private responses use `Cache-Control: no-store`.

`GET /api/v1/games/{game_id}/replay-chapters` lists turn openings and
public stack spans from the completed command record. The authenticated
viewer receives their own saved decision bookmarks for that game. Ranges
use the existing bounded replay clip window. The link carries a chapter ID.
Opening it requires the existing table membership.

`GET` and `POST /api/v1/me/replay-playlists` list and create the authenticated
owner’s private playlists. `GET` and `PUT /api/v1/me/replay-playlists/{playlist_id}`
read a draft and replace its title and ordered chapters. Entries contain
`game_id`, `chapter_id`, and a plain-text `note`. Updates require the current
playlist revision.

`POST` and `DELETE /api/v1/me/replay-playlists/{playlist_id}/share` publish
and revoke a saved snapshot using that revision. Publication checks the
current game revision and terminal release for every completed public chapter.
Private bookmarks stay in the draft. A replacement share revokes the earlier
link. A signed-in viewer sends the link’s token in the body of
`POST /api/v1/replay-playlists/open-shared`. An eligible viewer may receive a public
watch control. Chapter links, labels, and notes require existing replay
membership. Watch admission uses the existing public game watch endpoint.

The authenticated `GET /api/v1/ai-games` groups verified outcomes by format
and assigned Codex model. It summarizes public games across hosts along with
private games available to the requesting host or seated player. The recorded
winning seat determines the result. A winning deck links to a matching current
public publication. The host can see their frozen configured winner when no
public link is available.

`GET /api/v1/me/system-accounts` exposes account management to the configured
Discord-linked manager. The matching `PUT` route updates the system flag with
CSRF protection and leaves credentials and room roles intact. The directory
and online invite picker exclude system accounts.

Authenticated spectators use `/api/v1/games/{game_id}/spectator-requests` to
request admission to an invite-only game. The host approves, declines, or
revokes access. Approved watchers receive the ordinary spectator projection.
Separate `spectator-shares` endpoints deliver consented hand or deck data.
A grant is bound to the current watcher, match, seat occupant, and scope.
The server checks consent and identity again after a read. The responses
are private and carry no game commands or object references.

Public deck detail reports the lineage’s like and follower counts and the caller’s
like and follow state. Only the deck owner receives the distinct signed-in viewer
count. `PUT` and `DELETE` on the public deck's `follow` subresource manage the
lineage relationship. `/api/v1/me/deck-follows` lists the caller's followed
decks. A new follow also likes that deck. Existing follows gain a like once
during migration. Retrying a follow preserves an explicit unlike. Unfollowing
keeps the like. The `like` subresource accepts `PUT` and `DELETE` independently.
`GET /api/v1/me/deck-likes` lists the caller’s liked decks. Private revisions
appear as unavailable entries. Discovery supports `most_liked=true` with
newest first for ties. A room submission accepts exactly one source. Either
`followed_deck_id` or `liked_deck_id` pins the current public revision and
rechecks the relationship, visibility and revision in the room write.

The administration dashboard reports nullable `first_login` for each player.
It records the first usable server-issued session since tracking began for
new accounts. Pre-existing accounts have no inferred timestamp.

The administration dashboard links each human player to the account directory
by public profile ID. `GET /api/v1/admin/analytics` requires both
`admin.manage_roles` and `account.read`. It returns 90 UTC days of aggregate
activity, or a single account’s totals with the `player` query parameter.
Deck creation counts first saved revisions separately from edits. Match
activity excludes practice, tutorials and automated seats. Visible analytics
refresh every 30 seconds. Chart settings are local to the administrator
and browser.

Human players still in the match use the game's `rewind` resource to load recorded decision
boundaries, propose a target against a specific current revision, and vote on the
proposal. The live game projection includes the proposal and a timeline ID
after a successful rewind. Every human player still in the match must approve.
An approved rewind preserves the original record and restores an exact verified
command prefix. Seats active at that point are eligible to play again. A vote
that paused active play can resume it automatically through the ordinary actor
handoff. Existing pauses, a site hold, a reconnect in progress, server recovery,
or missing proposer authority require manual resume. The optional lifecycle
flag `can_rewind` controls new proposals. Eligible human voters retain their
right to approve or decline independently of that flag.

Add `workspace=true` to public deck detail for card catalog summaries and, for
a current follower, published revision references. The `/api/v1/me/deck-follows/{lineage_id}/revisions/{revision_id}` resource reads a revision, and its `copy`
subresource creates a private library draft. Both require an active follow,
a current public deck, and a published revision from that deck’s lineage.

`GET /api/v1/public/decks/{deck_id}/export` returns the portable v1 deck
file for the exact active public revision, with `revision.id` and the
recorded UTC `revision.saved_at`. The owner’s optional public listing note
belongs to the public detail metadata.

The public deck directory can filter by creator and numeric Commander bracket.
Its optional facets reflect active public listings. Commander art references use
the public card catalog. A deck owner can set or clear the bracket on a saved draft.

The owner-only `workspace=true` deck response includes the exact saved revision,
its library summary, and its primer. It permits read-only access to archived
revisions while their lineage has an active head. The owner-only previous
revision response can use the same option to include the primer comparison.
A null result for the primer comparison means the revision history lacks a
snapshot. Public discovery, follow, and read-only share permissions continue to
be determined by their own endpoints.

The owner-scoped Codex review accepts the working draft and optional author
brief. The saved bracket is read as context from the authorized prior revision.
The response separates the thesis, engine, findings, and paired mainboard
packages. Accepted cuts identify exact input rows and available copies. The
server resolves additions in the pinned catalog and checks color identity,
copy counts, and the snapshot's Commander status. The detached proposed list
preserves commander designations and includes the starting count and
construction issues. The separate primer operation returns piloting Markdown.
Both operations recheck their permissions and leave the draft and saved
versions intact.

The artwork recipe queue accepts an optional one-based `copy_number` on each
member of `faces` and `source_printings`. Numbered jobs report the same field
in queue previews, status and draft records. A source printing must match the
requested Oracle ID, face and copy. The server uses each candidate’s stored
destination when applying `PUT /selection/ready-drafts` and rejects duplicate
destinations atomically. The Design cards bulk confirmation sends
`override_manual_review: true`. Revision, attempt, ownership and face digest
checks still apply. The private workspace includes `image_sha256` on complete,
unapproved drafts outside the selection. After the owner confirms the listed
images and warnings, send that exact hash as `reviewed_image_sha256` on every
listed candidate alongside its ID and attempt. Strict typography warnings
stay pending without these hashes. A mixed list, stale image or changed
typography profile rejects the confirmed batch. Drafts marked
`typography_outdated` remain available for individual review.

For duplicate cards, an optional one-based `copy_number` on `PUT /selection/face`
assigns a reviewed candidate to one copy. A null candidate removes that override.
The match server resolves the registered copy only after authorizing the visible
reference. Personalized faces skip the shared face preload. The default applies
to remaining copies. No registration ordinal is returned to opponents.

The saved-deck artwork workspace addresses each card by Oracle ID and face
index. A saved token resolves through its explicit Oracle ID or its exact
pinned printing. An ambiguous same-name token has no artwork target. Artwork
choices provide the saved entry indices for the selected identity. The public
workspace also projects the resolved token ID for its original-card and
artwork previews. These projections do not rewrite the saved list.
Requests that create or select artwork carry the digest of the saved
deck definition. An artwork revision contains only explicitly selected,
approved candidate images. It remains available to the owner after candidate
removal. Theme text and candidate and revision media use owner-only,
noncacheable routes. Image responses include the selected face’s display
fields from the pinned card database so the browser can compose the full card.
The ordinary deck definition and match commands keep their original card and
printing data. When a generation adapter is configured, a generation or retry
sends the saved theme and the illustration direction to that adapter.

The owner can preview a recipe with `POST /artwork/recipes/queue` and
`preview_only: true` without starting generation. Optional `faces` restricts
the run to distinct oracle and face pairs in the deck. Submission rechecks
the recipe and source printings to skip existing work. For missing artwork, send
`missing_only: true`, an explicit `selected_recipe` and distinct `faces` in the
preview and the confirmed request. Submit only the waiting destinations the
owner confirmed. Use either one shared face or numbered copies for that face.
The server checks again when reserving each render. Current art, approved
images, finished card drafts, editable failed proofs and pending renders
protect their destinations even if the recipe or printing differs. A discarded
draft alone leaves the destination eligible. The ordinary queue remains
available for intentional restyling. Passing a nonempty
`candidates` list to `POST /artwork/candidates/discard-drafts` limits discard
to those draft IDs. Omitting it retains the deck-wide operation.

Creating a private ingredient with `POST /artwork/recipes/ingredients`
returns the refreshed library and `created_ingredient`, the ID of the
saved ingredient. The editor can apply that exact ingredient to its open recipe.

The owner-only `/artwork/theme/direction` route proposes a guide from the
saved deck’s distinct commander, resource, creature and spell faces.
`PUT /theme/direction/guide` saves the edited fields. The
`/theme/direction/reference` routes read, update and remove the saved private
PNG and notes. The media read uses the owner’s current deck revision.
Generation requests with a saved reference supply its exact hash as
`reference_image_sha256`. The configured provider receives the PNG and notes
for the commander sample. The bulk requests use the saved art direction.

The owner-only `/artwork/batch` status is scoped to the saved deck digest.
`/batch/sample` queues the first commander face using the saved theme.
`/batch/run` requires approval of that exact illustration and the same
theme, direction inputs, catalog faces, and generation provider. It queues
the remaining faces in the background. A saved guide supplies the prompt for
each role. Otherwise the approved commander’s brief guides later prompts.
One batch works at a time. The owner can post to `/batch/cancel` to
persist the cancellation and stop additional dispatch. Ready faces stay in the
same plan. An explicit `/batch/run` resumes unfinished faces after the current
lease settles. Failures stop generation and retain completed images. `/batch/pause` takes effect between images, and an
interrupted attempt can resume after its lease expires. `/batch/apply` selects
one immutable artwork revision from the finished batch and retains existing
approved faces. All write routes require the current saved deck digest and
normal request authorization. Generation sends the theme and original art
direction based on the printed card name, type, and role to the configured
provider. Server generation and editing require a live `deck.codex_artwork`
grant for both Codex and the separately configured OpenAI provider. The
bootstrap administrator can generate only through local Codex. Pairing a
personal model never grants access to either server provider.
Complete-card recipe runs use each card's saved printing, including at New
scene and Interpretive distances. Explicit per-face printings override the
saved printings. At higher distances the reference supplies subject cues and
the recipe controls the composition.

The owner can set `overart_source` to `printing` or `cropped` when importing
the source illustration. Feedback with `layout: yugioh_overart_blank` uses
the exact authorized image hash and the matching source format. Use
`overart_source: blank` when refining a blank. The workspace identifies these
assets with `overart_source` or `overart_blank`. The source and blank remain
draft candidates. The default finished card uses 63 × 88 mm trim. Generated
portraits fit proportionally before text verification, with a 1512 × 2112
pixel target and print-density metadata. Dense PNGs may use a lower pixel
density to fit the upload limit. The browser's print export uses 609.6 ppi.
Existing 5:7 portraits remain valid imports. Set `overart_bleed: true` to
request a 10% larger artwork canvas while refining an existing blank.
Import the trimmed image as a complete card with `lettered_from` set to the matching blank candidate.
Optional `lettering_rows` records the drawn title bounds and the positions of
the subtitle and type for focused OCR of the submitted raster. The text
reader checks the printed fields. An isolated numeric mana cost
that the reader omits still requires exact glyph confirmation before approval.
A completed OCR mismatch on an otherwise valid complete card sets
`text_check_warning: true` on the ready candidate. The owner can approve it
by including `accept_text_check_warning: true` with the existing exact-image,
title, glyph, and legibility confirmations. The warning stays with that
candidate and a replacement image receives its own check. An authorized
automation client can send the acknowledgement during its exact-image review
without prompting. Interactive imports require an explicit checkbox when a
warning is present.

Proxy lettering uses the display title for named references to that same
card. The canonical subtitle, names of other cards and explicit references
such as “a card named …” retain their Magic names. The text check accepts
both the projected text and earlier lettering with canonical self-references.

For existing portraits whose lettering has already been checked against the
pinned card face, the operator can configure an absolute local JSON file with
`QUORUNE_REVIEWED_PORTRAIT_PROOFS`. Each record has `deck`, `deck_revision`,
`oracle`, `face`, `face_digest`, `image_sha256` of the original PNG bytes,
and `display_name` (the reviewed alternate title or null). Generate
`face_digest` using `portrait_face_digest` against the current presentation
face. Keep these records under operator control and add one only after checking
the exact image's visible title, rules, type, mana, and stats. An exact record
can satisfy the lettering check on the normal owner-only complete-card
import. Other images still require OCR. PNG validation, size limits, review
confirmation, saved-deck binding, and publication consent apply to both.

The public artwork list carries the published Oracle ID and face index for
each image. Complete-card images identify their presentation even when they
use the original card name.

The owner can post to `/candidates/adjustment` with a current saved deck digest,
an exact face, a candidate or artwork revision, and the source image hash.
An optional crop supplies whole percentages for horizontal and vertical
position and zoom. The new candidate retains the original PNG and requires
approval of its face. Crops and display titles travel with approved revisions.
The selected approved faces, titles and crops appear by default on the
current public deck. An owner can stop sharing artwork or select the original
printings. Revocation invalidates the image URLs immediately. A read-only
link can also display selected art on an otherwise private deck. Each image
request checks that exact link, active revision and current selection.
Unapplied candidates, prompt text and revision names remain private.

The editor preselects **Carry selected artwork** for content edits, including
saves made before opening a table. Unchecking it saves the new list with
original printings. The API copies references only on an explicit
`carry_artwork` request. It checks the previous deck digest and artwork
revision, current card-face digests and copy counts. A previous sharing
opt-out stays in effect. If an active draft has no artwork revisions, its
owner may see `previous_selection` in the artwork workspace. Posting that ID
and the current `deck_revision` to `/artwork/recover-previous` restores
eligible faces from the immediately preceding draft in the same lineage.
This action reports carried and skipped counts. It cannot replace a newer
selection or revive the old deck.

The owner can put an approved `candidate` on one `oracle` and `face`
with `PUT /selection/face`. Supply the deck digest and current artwork
revision in `source` (or null for an empty selection). A null candidate removes
the custom face. The response identifies the new selected artwork revision.
The owner-only endpoint validates the exact reviewed card face.

In a match, authorized viewers see the submitted deck's selected approved
artwork on public card faces. A liked or followed submission resolves its
exact public source revision, even if the frozen submission has a different
name. An identical definition can supply fallback artwork only when there
is a unique eligible public source. A seated player's explicit choice of
artwork revision or original printings takes precedence.

Match image requests recheck the viewer, card reference, zone and current
face. Hidden hands remain private. Only the owner can see their own private
hand through this route. Stale or unmatched faces supply no image. Artwork
selection does not modify gameplay or replay fields.

If the card programs disagree with one another or with the active card data,
deck submission saves an editable draft. The owner's preflight includes every
mismatch with the card identity, the program sources, and the source excerpts
when available. Other seats see that a deck needs review.

A duel requires two seated players. A four-seat room requires at least three.
Every occupied seat must be ready for a standard start. The server checks that
the roster and deck choices still match before committing the game.
The start request accepts `first_player` as an occupied seat ID or `random`.
The default chooses an occupied starting seat independently of the room's
shuffle seed. The Game Record retains the seed for exact replay. Ordinary
state projections keep the seed private. An optional positive integer
`starting_life` applies to every seat. Leaving it unset uses the format
default. The initial Game Record state stores the resolved order and life
total.

The room owner may set `use_reviewed_card_data` to `true` on the start request.
The server verifies one retained snapshot against the current submitted decks
and uses it for the whole match. The Game Record pins its fingerprint. The
default start path uses the active card data.

The intrinsic Miracle reveal decision exposes the prospective card and fixed
cost only to its drawer. Acceptance publishes that card and queues its linked
trigger. The later cast-or-decline decision belongs to the resolving trigger's
current controller. Its server-issued cost variants carry the ordinary target
and additional-cost fields used by the shared form and command validators.
Cast-only fields are conditional on choosing to cast; declining needs no
target or additional payment and does not submit inactive fields.
Neither decision grants a general hand casting method.

Owner-only practice endpoints return saved setups and recent runs through
`GET /api/v1/me/practice`. Create a setup with
`POST /api/v1/me/practice/setups` using an owned saved deck and the
`first_player` seat. Start a new run with
`POST /api/v1/me/practice/setups/{setup_id}/start`. The launch creates an
ordinary private two-seat match with its own Game Record. On that match, only
the owner’s game response includes the setup ID, display name, and whether the
passing opponent has a blocked choice. The scripted seat uses the same
single-use action capabilities and durable command path as another seat.

The authenticated, CSRF-protected routes `POST /api/v1/me/practice/learn/duel`
and `POST /api/v1/me/practice/learn/table` start a seeded two- or four-seat
teaching game. They return the same game and room IDs as a practice start.
Only the owner receives the additional practice field `lesson` with value
`duel` or `table`. The opening narrows the normal legal offers in the
owner’s projection and at command submission. Other seats make their own
decisions using the existing practice runner. No Codex grant is needed.

### Commander Campaign

`GET /campaign` redirects to `/#/campaign`. `GET /api/v1/campaign/catalog`
returns the public starter gallery, scouting information, authorized
card pool and preset. It does not create a guest. The campaign API has
no parameter for another owner. `GET /api/v1/campaign` returns only
the authenticated guest's current chapter with private no-store headers.

`POST /api/v1/campaign` uses the existing browser session and CSRF guard.
Send `{campaign_id, revision, action}` with the exact values from the last
read. A new guest begins with a null ID and revision zero. The server
returns the same envelope as a read, including the updated revision,
`state`, `game_id`, `status` and any recovery `issue`. On a conflict, read
the current chapter before making another decision. Do not replay a purchase
against a different revision.

| Action op | Fields | Effect |
| --- | --- | --- |
| `new` | `starter`, optional `confirm` | Create an adventure. A confirmed restart archives the prior save outside an encounter. |
| `focus`, `buy` | `focus` or stock `id` | Set the preference for future packs or spend gold on a current offer. |
| `save_loadout` | `name`, `deck`, `flex` | Validate ownership, quantities, commander identity and engine support, then select this configuration. |
| `select_loadout`, `restore_starter` | `name` for selection only | Select a saved deck or restore the active slot. |
| `recruit` | `starter`, optional `loadout` | Recruit one eligible ally with Field (default) or Siege. If the requested adaptation fails review, the choice remains unspent. |
| `lead` | `starter` | Switch between unlocked commanders and their saved decks. |
| `commit` | `choice_id`, optional `assisted` | Lock one announced encounter. Only the final siege accepts assistance. |
| `sync` | None | Reconcile the existing match. No client result is accepted. |
| `resume` | Optional `restart` | Recover the committed encounter or explicitly recheck the installed catalog. |
| `present` | pack `id` | Record that the player has seen the already granted pack. |
| `claim` | offer `id`, `cards` | Select the required number of distinct eligible cards from the pending offer. |

Deck card keys are canonical Oracle IDs. A collection is local to its
campaign. Public scenario links contain neither save credentials nor
future seeds. The actor receives the ordinary engine command envelope.
A campaign game carries `campaign: true` on the owner's lifecycle view.
A true terminal result, an administrative pause and an interrupted
launch have distinct recovery paths. See [the settlement decision](../adr/0183-commander-campaign.md).

## Command envelope

[`schemas/command-envelope.schema.json`](../../schemas/command-envelope.schema.json)
is the network command authority. A command supplies:

- the protocol and game identity;
- a client command idempotency key;
- the current decision and server-issued action IDs;
- one opaque, single-use capability;
- the expected projected-view revision; and
- only the delegated choices declared by that action.

`permanent.composition_order` issues the current ordering pilot an `order`
action with an exact `cards` permutation. Its generic ordered-reference form
can include ordinary cards and physical components entering one destination
together. Other pilots cannot submit that order; no subject moves until every
required ordering choice is complete.

The envelope cannot select a principal, seat, controller, effect operation,
mana side effect, state field, or unadvertised cost. The service validates the
strict field set, game, expected revision, identity, capability, decision,
action, choices, legality, costs, and targets before mutation. A rejected
attempt rolls back and does not consume the decision capability. Reusing a
client command ID with a byte-equivalent request returns the durable receipt;
reusing it for different content is a conflict.

An issued priority pass can carry a current turn sequence and the IDs of
optional, non-mana activations the pilot explicitly ignored for that pass. The
server validates the turn and the offered IDs before recording the command.
Each subsequent pass requires its own current capability. The existing yield
policy uses its own declared choice field. A projected priority decision with
`ctx.manual_main_priority` reserves the active seat's main-phase window.
The field is visible to the pilot with the current pass capability, including a
pilot controlling that turn. This projection leaves the recorded decision and
its authorization intact.

Priority decision context can include `counterable_spells` and
`counterable_abilities`. Each optional list contains current stack references
covered by a payable, typed counter offer for that pilot. The lists describe
available responses and leave costs, target validation, and command authority
on the issued action.

An authenticated pilot may update their own priority holds with
`PUT /api/v1/games/{game_id}/priority-holds`. The body has `steps` for selected
hold points and `preserve_empty` for full control or activity holds. During Pass
Turn, `resume_turn_after` records the turn in which the player started passing.
The server can skip empty windows and preserves priority when that player's
next turn begins. Choices and meaningful actions still use their own capabilities. The request
itself leaves the game revision unchanged. Each accepted game command records
the active hold settings as private replay input. An explicit pass still uses
the current issuer's capability and yields only that seat's priority.
While Pass Turn is active, a confirmed pass over optional activations can
cover those same offers for the remainder of the current turn. This approval
applies only with an empty stack and outside explicitly held windows. Any
new offer, changed target or cost, or required choice receives its own decision.
The server records approved offer digests as part of replay input.
The pilot can set `concede_on_return` with their Pass Turn scope to confirm a
deferred concession. The server applies it at that pilot's first priority
window on their next turn. Required decisions still use the usual capabilities.

Clients can opt in to revision-checked edits by reading
`GET /api/v1/games/{game_id}/priority-holds` and including
`policy: {version, expected_revision, request_id}` in the existing PUT body.
Version 1 uses opaque 32-character hexadecimal revision and request IDs.
The actor serializes edits for the authenticated seat. A retry of the latest
identical request returns its original acknowledgement. A changed revision or a
reused request ID with different content returns HTTP 409. Fetch the current
policy before applying another edit.

The private acknowledgement reports the revision, authenticated seat and
empty-window scope. Its `applies_after` boundary contains the authoritative
state revision and turn sequence at admission and includes a pending decision ID
when the requester has its capability for that seat. The next eligible window
uses the admitted settings. A GET returns the current seat's negotiated holds
or `holds: null` if the seat has no admitted policy on the current timeline.
It also returns the authenticated guest's validated account `defaults` separately
from the current match override. Applying a match override leaves account defaults
intact. A legacy PUT returns
the original response shape and invalidates the previous negotiation revision.
Actor replacement invalidates old revision tokens. Clients fetch the match
policy again after recovery. The server restores durable phase holds for the
same seat occupant and timeline before accepting another command. Temporary
passing or concession consent does not restore from the negotiated policy.
When the persisted occupant or timeline differs, the server preserves empty
priority windows until the policy is applied again. If the settings write
fails, the request returns HTTP 503 and the prior policy stays in effect.

Browser clients can add `X-NP-Decision-Timing` to command requests for
performance capture. The header carries a mode (`a` for automated or `m`
for player input), the whole milliseconds from the browser's first
committed view to submission, and optional milliseconds from receiving
the projection to committing that view. Separate fields with colons.
The admin performance view also reports elapsed time from the server
opening that decision to receiving the command. For a matching authenticated
tab and decision, it also reports server time from opening the window until
starting the stream send. The remaining interval includes serialization,
stream delivery, and request transport. These timing fields have no role in command authority
or replay.
`before_my_turn` holds the end step before that pilot's currently scheduled
turn. The projected turn can include `next_player` during an end step.
The optional `seat_steps` object maps active seats to additional hold points.
For example, `{"B":["end_combat"]}` holds at end of combat during Seat B’s
turn. The server combines that seat’s stops with the global `steps` list.
Use global `steps` for `before_my_turn`. Records without `seat_steps`
retain their original global holds.

## Projected packets

[`schemas/decision-packet.schema.json`](../../schemas/decision-packet.schema.json)
defines the client packet. A full packet establishes a principal-specific view,
its canonical hash, current revision, visible definitions/events, and current
decision. A delta names the exact base hash, resulting view hash, patch, event
tail, and current decision.

A WebSocket projection and its game lifecycle summary describe the same
authoritative revision. A move committed after that observation produces a
separate update.

A resolving cast choice over several exiled cards includes a public `card`
reference in each `cast_options` entry. The submitted `cost_option` selects the
card, face, casting method and price together. Later choices reflect the spells already cast
while the enclosing instruction is still resolving.

A spell or permanent with an active fixed color setting carries a public
`colors` array. An empty array represents colorless. The color field uses the
current layer result and is visible on a face-down object under its existing
anonymous reference.

A client must:

1. apply a delta only when its `base` equals the local view hash;
2. verify the resulting canonical `view` hash;
3. request or await a new full packet after a mismatch or reconnect;
4. replace a stale decision when the packet carries `decision: null`; and
5. submit only the action IDs and choice fields issued by the current decision.

Target-dependent casting offers may include `target_costs` on a cost option and
its target form field. Public clauses identify the current source components
and matching target references. Each payable price row gives the selected mode
set, applicable component set, exact mana requirements and a display label.
A life-priced component and payable row include its current `life` amount.
Multiple matching targets charge one component once. The browser selects a
display row as targets change and flags an absent payable combination. This
metadata grants no command fields; clients submit the ordinary cost option,
targets and modes, and the server determines the actual total cost again.

A casting cost option may include `additional_life` alongside its mana
requirements and display label. This is the exact optional life amount for that
offered price. Clients select its ordinary `cost_option` identifier; they never
submit a life discount, amount or source identity. The server recomputes and
commits the selected price through the normal casting transaction.

An optional source-granted casting price includes `permission_source`, the
public battlefield reference whose allowance the price uses. Its label names
that source. Clients select the ordinary opaque `cost_option` identifier and
submit no permission, quota or source-binding fields. An independently payable
normal price can preserve the allowance for a later cast. The server checks
the current source, timing, origin, spell characteristics and remaining use.

A source-granted land play uses the existing opaque `land_play_permission`
identifier and the same public `permission_source` reference. When independent
and source-backed routes differ, they are separate offered land actions with
source-labelled text. Clients submit the offered action normally; no source
binding or history data is accepted from them. The source allowance and the
ordinary numeric land allowance are separate requirements.

Prepared battlefield objects project `prepared: true`; ordinary objects omit
the field. Their inset spell copies are public exile objects with their own
references and inset characteristics. Casting actions appear only for the
prepared permanent's current controller. The client submits an ordinary cast
action; it never supplies a prepared designation, lifetime binding, or source
controller.

The authorized `combat.attackers` decision context includes
`allows_empty_attack`. A true value means the issued restrictions and free
requirements allow an empty attacker declaration. A false or absent value
leaves the decision for the player. The normal attack response still submits
an empty attacker mapping and the server validates it on receipt.

The `combat.attackers` response may include an optional `enlist` mapping from
declared attacker references to eligible nonattacking creature references.
Multiple Enlist instances use a distinct donor list. The issued choice form
publishes current options, source assignments and distinct-use constraints;
the server revalidates the entire declaration before tapping any donor.

The `combat.blockers` response maps each blocker reference to one attacker
reference or a list of distinct attacker references. Server-issued declaration
capacities and choice-form row limits describe the allowed count. Every
pairing must remain legal at submission; an ordinary creature retains capacity
one. Existing single-reference payloads preserve their representation.

Combat declaration views may include `ctx.unblockable_attackers` for the
current unconditional restrictions on the offered attackers. This list is
display metadata. The server-issued blocker-to-attacker options determine
which pairings the current offer allows.

Every network connection has an independent ephemeral cursor. Reconnect begins
with a full packet, so cursor state is an optimization rather than replay or
correctness authority. The Python `ProjectedClientView` implements the same
rules for in-process clients.

Public battlefield objects with goad include `goad`, the sorted goading seats.
Timed designations and currently applicable Aura or Equipment abilities both
contribute to that list.

Face-up creatures on the battlefield can include `temp_pt` with signed `p`
and `q` differences from applied expiring power and toughness operations.
Each member is optional. A zero or indeterminate difference is omitted.
The comparison follows the existing stat order and retains static modifiers,
counters, and copy or face values in the baseline. An expiring transformation
that changes earlier characteristics can make the comparison indeterminate.
Use ordinary `p` and `q` for the current values.

Public battlefield objects include compact `regen` only while one or more
regeneration shields exist. The omitted value means zero. It is projection of
authoritative logical-object state, not a client-side effect prediction.

### Damage cues

A public live `combat.damage` row may contain a `motion` object with
`v: 1`, `kind: "hits"`, the event's turn sequence, the damage-step ordinal,
the first-strike flag and an ordered array of hits. Each hit carries a positive
dealt `amount` and a `recipient` with `kind: "seat"` or `kind: "card"` and a
projected `ref`. A `source` appears only when the source still has an
authorized battlefield anchor. Card recipients require the current public
battlefield incarnation recorded on the committed hit. Player recipients
must belong to the affected seats in the committed event.

The projection omits private recipients and batches of more than 32 results.
Prevention and declared assignments produce no damage cue. The public history
endpoint, recorded event and state hashes keep their existing contracts.
Clients ignore unknown motion versions and treat a full projection as a new
presentation baseline.

A public live `effect.damage` or `effect.damage.fixed_set` row can carry
`v: 1`, `kind: "effect_damage"` and up to 32 `hits` in the same recipient
and amount format. These amounts are actual noncombat damage after prevention.
A creature that died can still receive a hit if the same public object moved
directly to a verified public destination. The hit omits source information.
Depending on the available evidence, a client can show the amount alone or
follow the public resolution link below.

### Public zone transfers

A live delta may add `motion` with `v: 1`, `kind: "transfer"`, a public
card `ref` and `from` and `to` endpoints shaped as `{seat, zone}`. The
source is a visible graveyard, exile or command card (`gy`, `ex`, `cmd`).
The destination is a different public zone, which may also be the
battlefield (`bf`). Both views must contain the named, face-up card in
the corresponding zone, and the accepted event must match exactly one
incarnation change on the same cursor. The cursor keeps that counter
server-side. New baselines, hidden ends, unobserved revisions and indirect
moves leave the card in its final position.

### Stack arrivals

A live `stack.resolve` or `stack.counter` row with `motion.kind: "stack"`
can include `arrival` with the physical card’s public `ref`, destination `seat`
and public `zone`. It requires a previously delivered face-up physical spell
and a verified direct move. Extra priority passes can share that delivery.
A copy, concealed card or entire stack visit between deliveries has no
arrival. A failed resolution due to illegal targets sets
`did_not_resolve: true` even if no arrival is visible.

A `stack.resolve` row can also link effects to a visible source. Its optional
`motion.source` has `kind` (`spell` or `ability`), `ref`, `seat` and `zone`
(`bf`, `gy`, `ex` or `cmd`) for the currently public face. Even if an entire
stack visit fits in one delta, the client can show that face when both public
receipts and the current object establish its identity. An ability requires
the same face-up battlefield incarnation across both views.

`motion.damage_events` and `motion.departure_events` are optional lists of
public event IDs in that packet. Match each list to its own resolution before
summing hits or grouping removals. Two triggers from one permanent can hit
the same player. A damage death alone supplies no destruction credit. A copy
can link confirmed damage without supplying a visible source card.

These cues are presentation metadata. Full views and public event history
omit resolution links. Internal object IDs and incarnation counters stay on
the server. The cues do not change the projected-state hash, authoritative
state hash, permissions, or Game Record v3 journals.

### Permanent entry cues

A live delta may include `entry_cues` on an existing public
move, token, land or resolution row. Version 1 carries `cards`, a list of
at most 64 currently visible face-up battlefield entries with a public
`ref` and `seat`. The projector compares the current turn’s committed
entry history to the earlier delivery boundary. The row hosts presentation
evidence for the update. Its activity source keeps its original meaning.
Hidden cards, already observed entries and full snapshots omit the cue.
Incarnations, cosmetic style, and geometry remain outside player data.

## Actions and choice forms

Casting actions with an intrinsic next-cleanup timing consequence expose
`timing_permission` through their issued choice form when that choice matters.
The `intrinsic` value uses the card's timing permission and creates its cleanup
consequence; `normal` uses an independent permission. The server supplies legal
values and labels, selects an available independent permission by default, and
revalidates the choice with the ordinary cost, target, origin and casting
prohibition checks. This field does not select or replace a mana-cost option.

Legal actions contain stable action IDs and may contain a versioned JSON choice
form. The same adapter that projects a form defines the accepted choice-field
names. Forms cover scalar, object, ordering, mode, target, grouped, assignment,
payment, private search, and delegated rules choices. Unknown fields and
unknown form versions fail closed.

### Local AI decisions

Visible face-up battlefield tokens carry their current `colors` on the
projected object. An empty array indicates colorless. The shared token
identifier alone cannot determine a token’s color. A visible face-up
permanent with a publicly announced color also carries `chosen_color`
as one of `W`, `U`, `B`, `R` or `G`. This describes the current choice,
independent of the permanent's own colors. The field is absent on
face-down and non-battlefield objects.

For a fixed library selection the chooser's detached form puts the
constrained destination first. Eligibility and the selection budget
apply to that destination. The rest of the references go to the other
group. Navigator recovers these roles by destination even when a JSON
transport sorts the keys.

The pilot uses the same v1 action forms and issued identifiers as the table.
Local deck summaries, estimated continuations, scores and retries do not add
wire fields or delegate new choices. For Navigator only, the trusted runner
may use the authenticated seat’s own unordered starting list to prepare
numeric role counts. This is separate from the projected state and does not
expose deck contents to another player or spectator.
These are the families from the engine's completion dispatch and direct
completion owners. The last column describes recovery within a decision.

| Decision kinds | Legal input and selection | Conservative completion |
| --- | --- | --- |
| `mulligan.declare`, `mulligan.bottom`, `opening.hand` | Opening signals, offered actions, hand references and counts | Keep if offered and return exactly the requested cards |
| `priority`, `cast.assist` | Lands, spells, activations, variants, mana, additional costs, X, modes and target groups | Engine auto-payment, another complete quote or an offered pass. Finish assistance without volunteering opposing mana |
| `combat.attackers`, `combat.blockers`, `combat.block_entry`, `combat.block_payment`, `combat.damage` | Defender and blocker domains, restrictions, maximum requirements, payment and damage rows | Repair declarations or use a permitted empty set. Use projected damage defaults |
| `cleanup.discard`, `choice.apnap`, `untap.optional_source` | Eligible lists, cardinalities, cost selectors and object maps | Least valued legal payment or optional decline |
| `state.legend`, `state.commander_zone`, `state.sector`, `state.battle_protector`, `battle.enter_protector`, `battle.siege_defeated` | Scalar choice, offered player or distinct action ID | An offered reference, command zone or permitted decline |
| `trigger.order`, `trigger.nominate`, `permanent.timestamp_order`, `permanent.composition_order`, `permanent.transform_opponent`, `graveyard.order`, `scheme.bottom` | Ordered references or nominations | Full stable legal order or offered action |
| `replacement.order`, `aura.entry`, `exile.pile_choice` | Event-specific effects, conditional fields, shields, attachment or pile reference | Eligible branch and exact required allocation |
| `search.fetch`, `search.exile_replacement`, `semantic.search` | Actor-only search candidates, color demand, exact count and selectable price | Eligible source or an allowed fail-to-find |
| `semantic.target`, `semantic.storm` | Modal groups, distinctness, target-specific prices, X constraints, allocations and copies | Another feasible assignment or retain issued copy slots |
| `semantic.choice` | Scalar, numeric, vote, name, optional effect, payment, object list, partition, quantity and dependent selectors | Advertised defaults and complete minimums, or an explicit decline |
| `selection.exile_cast`, `selection.cascade_action`, `selection.splice_cast` | Issued cast and alternative actions with the same form controls | Complete offered alternative |
| `draw.replacement`, `draw.reveal`, `draw.miracle_reveal`, `draw.discard`, `draw.library_kind`, `draw.library_bottom`, `draw.team_order` | Issued actions, choices or full order | Stable available option or order |

The table describes dispatch coverage. It does not certify every operation
inside a family. Unrepresented joint constraints can still cause a rejection.
The executor retries only a current grant, then pauses visibly. It never
concedes, fabricates an arbiter resolution, or submits a pass when none was
offered. Eliminated seats stop receiving ordinary decisions. The engine
alone declares a winner or draw.

For `fixed_library_selection`, the chooser's detached form can include
`eligible_refs` or `eligible_slots`, with references restricted to the
offered options. Bounds apply to the selected destination. Every remaining
card still belongs in the ordered remainder. These annotations do not change
the stored request or expose any additional library positions.

For an ordinary hand cast, a form can include `payment_refs` on its
reference selectors. This is one joint allocation from the current
engine price, restricted to the selector's issued references. For an X cost, use the companion
`payment_x` on the X field with that allocation. A minimum
of zero on a selector does not guarantee an affordable spell with no
objects selected. The game owner validates the current cast again on
submission. The recommendation is never an extra writable field.

### Reference and target constraints

An issued `refs` field may include `mana_value_budget`. Its `maximum` is the
combined ceiling and `values` maps eligible references to mana values.
For an optional graveyard return, submit `cards` as a list of distinct
references or an empty list. The server rechecks the selected cards and
their total against the current graveyard.

A cast target form may include `schema.damage_allocation` with `schema_version`
set to `1` and a positive integer `total`. Submit `choices.damage_allocation`
as an object keyed by the chosen target references. Each target must receive a
positive integer share and the shares must sum to the stated total. A legal
empty selection uses an empty allocation. The server validates the allocation
before paying costs. A spell-copy target form keeps the copied shares and
offers changes to the target references in their original slots. Public stack
rows show `damage_shares` in the same order as their `targets` array.

An active Assist transaction projects a public `assist_cast` announcement
in the view state. If the caster chose Splice, the announcement includes
`spliced_cards` in declaration order. Each entry contains the public
`id` and `name` of one revealed card. Only the principal for the current
mana or payment window receives the `cast.assist` decision and its legal
actions.

Dynamic `mana_modes` fields declare `allowed_colors`, an integral `total`, and
`single_color` instead of enumerating allocations. Clients accept only objects
with allowed color keys, nonnegative integral values, that exact total, and at
most one positive color when required. A zero total permits an empty object or
allowed zero entries. The server validates the same allocation contract after
costs; enumerated mana choices retain their existing option-membership check.

Cast and priced activation forms can expose an optional
`mana_pool_payment` control to the payer. Each row identifies a color and
provenance class with its current available quantity. Submit
`choices.mana_pool_payment` as a map from issued row IDs to positive integer
quantities. The selected units must pay the entire current mana price,
including any snow requirement. The server checks each class's spending
restriction and debits the actual selected units. Omit the choice to use the
ordinary payment path.

An Equip activation with an optional first-activation price projects an
`equip_payment` form variant. Choose `printed` for its ordinary Equip cost or
`zero` for the alternate base cost. Each variant carries its own payment
controls. Ordinary modifiers and target and timing checks apply to both. The
server checks a successfully committed activation even when its cost was paid
ordinarily, including before the alternative became available.

For a source-counter quantity with a counter-removal price, the advertised
total uses a read-only preview of the canonical exact payment plan. It commits
no counters or events; resolution still samples the amount after actual payment.
Source-sacrifice quantities retain their established predeparture information.

Object reference fields may declare `allowed_cardinalities` as a sorted set of
permitted selection counts within their minimum and maximum. An optional fixed
cost can therefore expose decline or complete payment without advertising the
intervening counts. Absence retains the historical continuous range. Clients
validate this constraint and distinct references; authoritative completion still
revalidates the full cost and current object identities.

Modal submissions are closed nonrepeating sets. The server validates their
minimum, maximum, and membership, then canonicalizes every legal set into the
printed order before target planning, stack construction, and execution. The
browser mirrors that order from the server-issued schema and retains target
groups that remain legal when the selected set changes.
Priced modal selections also bind the exact server-issued cost option. Entwine
offers one ordinary mode or all modes with its additional cost; a cheap
one-mode option cannot authorize an all-mode submission.

The client may choose presentation and automation policy. For example, an
automatic pass still submits the ordinary server-issued `pass` action, and
automatic mana still selects from authoritative mana modes. The engine
revalidates the result; presentation code never predicts legality.

For an ordered graveyard batch, submit all issued references as `cards`
from bottom to top. Private scheme supplements request `order` from nearest
the top to bottom. A nomination uses the issued action ID with empty choices.
The nominee then receives a separate target decision.

Use the opaque `pile_id` option value for an exile-pile selection. The browser receives
positional options even for older journals with source-derived keys. Counts and positions distinguish piles
without disclosing a source object or membership. The engine resolves the
option against its persisted pile list and performs any required sampling.

A replacement selector can scope other fields through `by_replacement`.
Only the selected branch supplies its card name or object bounds. The first
creature in an ordered copy pair supplies the copy, the second supplies
power. Switching to decline removes those answers. A public face-up permanent
can display its current `chosen_name`. Never recover a hidden or stale
designation from an old log row.

For optional Myriad copies, the browser maps each offered opponent slot
to the issued `create` or `decline` value. The subsequent destination map
uses separate keys. Intersect the issued destination options with the
per-opponent `ctx.destinations` list. Never reconstruct missing slots or
submit a destination in the optional stage.

The `offer_draw` operation can carry a Treasure offer. Inspect the issued
choice values to distinguish `accept` from `draw`. Only project earlier
answers from the current public `previous_choices` list. A restored public
search or shuffle summary uses the acting seat and public count without
reading card names or order from private search details.

The actor’s `ctx.attacker_previews` maps issued slot keys to display-only
token faces. Generated tokens may include an `art_key` for their exact
characteristics. A copy can reference its public, face-up battlefield source
using `copy_of` and `cid`. Use the source only for artwork. Read the
preview’s own power and toughness and omit unavailable details. The
preview’s `tap` flag comes from the planned entry, independently of the
source’s orientation. Hidden and
departed sources have no preview. The command still contains only the
issued `attacking` assignments.

For a replacement order, `options_by_event` limits the effect selector
to the chosen event. A required `prevention_allocation` branch uses
`quantity_map` with an exact total and per-hit maximums. Unpreventable hits
and effects with automatic allocations have no allocation inputs. Emit
integer amounts keyed by the issued event IDs. Discard inactive answers
when the selected shield or event changes.

A `fight_pairs` object map specifies both bounds and `distinct_options`.
This restriction belongs to the fight decision. A separate choice of
permanents to keep can legitimately select the same object at two successive
role decisions. An optional Myriad copy is also a separate map contract.

An adjusted roll’s public die event can include the retained natural face
and signed modifier, plus the amounts paid for that die. Ignored samples
and tie-break indices remain private. A receipt containing only a final
result still uses the effective-only display.

## Primer and friendship visibility

Owners manage a deck primer on its saved lineage. Public deck detail can
include the primer only with an active public revision and access to the
primer's visibility setting. `followers` requires a follow on that deck.
The seated player's submitted-deck view resolves their own latest primer.
The game's opponent primer response is restricted to seated readers and
resolves each eligible submitted source through its current public revision.
The response exposes the seat, deck name, and visible primer text.

Owner-only deck reviews use the exact saved revision ID. The Codex review
request can attach a report only when the submitted deck matches that revision.
Draft and single-card replacement requests return analysis without attaching it.
The Codex review and primer endpoints accept `Prefer: respond-async` and
return a job ID with HTTP 202. The authenticated owner polls the job endpoint
for the result. Review and primer jobs run in separate Codex sessions. Each
saved deck editor has one active slot per job type, scoped by the authenticated
owner, the editor instance, and the exact deck ID. Browser clients send
`X-Deck-Editor-Instance` on submission and job discovery, and pass the saved
deck ID as `deck_id` on discovery. Requests can select a model and thought
level advertised by the Codex deck model endpoint.
A primer generated from the exact active saved list is saved when its existing
primer is empty, using its existing visibility. Superseded or changed revisions,
existing primers, and requests with `keep_primer_as_draft` return a draft.
`primer_draft_key` lets the editor match a recovered result to the input draft.
Token discovery returns the producing cards and catalog face fields for each
resolved token Oracle ID. Printing lookup can be constrained to that identity.
The saved review endpoints page through one revision's reports and record
approve or reject decisions for its suggestions. Reviews accept an optional `review_bracket` and `playstyle`. A whole-deck
review includes the number of open Commander slots and asks for additions
before balanced swaps. A review request requires a selected commander. A
commander-only starting list uses the same route to produce a complete list. The response includes the target bracket for an
accepted full build. The server verifies construction and the Game Changer
limit using the [published Commander bracket guidance](https://magic.wizards.com/en/formats/commander).
Its result reports the original and proposed counts.
The proposal endpoint revalidates approved packages against the active saved
revision. With `apply_all=true`, it revalidates every accepted package. Both
return entries for the editor, including draft-only results.
Saving those entries uses the ordinary deck save contract. Codex Commander
proposals are also detached until loaded and saved by the owner.

Artwork storage endpoints are owner-only. The workspace resolves an older
saved token row through its exact printing and reports unresolved token names
when it cannot bind the row to the current catalog. The correction endpoint
requires an exact candidate or revision image hash. A correction uses the
recipe recorded for that image, with the submitted correction recipe as a
fallback when saved provenance is unavailable. Owner image reads accept
`include_recipe=true` to compare a recipe digest. Candidate deletion with
`draft_only=true` requires a ready, unapproved draft. The archive contains one entry per distinct image in a deck revision's
workspace and a manifest keyed by owner, deck, artwork revision, and candidate.
An applied face pins its image and recipe in durable artwork storage. When
recipe provenance is available, the archive's revision face includes the
saved brief and its SHA-256 digest. Older revisions can recover a brief from
an exact image and presentation match with a unique saved recipe.
Cleanup checks references in the
artwork transaction before removing candidates or media. Public callers
cannot read the storage inventory, archive, or decisions.
`GET /api/v1/artwork/templates/recipe-catalog` returns the versioned JSON catalog
of collections, recipes, and ingredients with an ETag. The server loads
`artwork-recipe-catalog.json` next to its durable SQLite store when present
and uses the bundled `web/src/artwork-recipe-catalog.json` otherwise. Replace a
runtime file atomically with valid catalog JSON to update open artwork screens
without restarting the server. Matching template jobs compile current catalog
directions and saved template settings when queued.

Creator templates are separate from the curated catalog. An authenticated
`POST /api/v1/me/decks/{deck_id}/artwork/templates` requires the deck revision,
name, complete brief, explicit public boolean, Oracle face, image SHA-256
and either a ready candidate or an applied revision with optional copy number.
The server verifies ownership and recipe identity and saves a WebP preview.
The deck and its original assets remain private to their existing audience.

`GET /api/v1/public/artwork/templates` lists published samples.
`GET /api/v1/me/artwork/templates` lists the caller's own templates.
Both accept `q`, `offset` and an optional exact `template` ID, and return
up to 12 rows plus `has_more`. Owner-only `PUT` and `DELETE` on
`/api/v1/me/artwork/templates/{template}` change visibility or delete a
template. Responses are not cacheable.

A new lobby list may carry `import_visibility` with `public`, `private` or
`session`. Library saves return a separate `saved_deck_id`. Session-only
submissions remain room-scoped and have no editable library ID. Existing
saved-deck selectors cannot set import visibility.

The public template gallery reads `GET /api/v1/artwork/templates` for recipe edits and
approved preview hashes. The administration routes require `artwork.manage_templates`.
`POST /api/v1/admin/artwork/templates/queue` queues the collection or retries one
template using its versioned recipe and exact source printing. Codex rendering also
requires `deck.codex_artwork` and uses the shared artwork worker pool. The admin
catalog reports per-template progress. A queue submission with `failed_run`
accepts only failed templates from the matching run. `POST /queue/stop` cancels outstanding
work under the same admin prefix. Generated and uploaded previews stay in private
draft storage. The authenticated admin thumbnail route
`GET /{template}/draft/{digest}/thumbnail` serves a bounded WebP for the current
draft with a private, no-store cache policy. `POST /{template}/discard` requires
the current template version and exact draft hash. The admin source endpoint
returns the canonical fields for the reviewed face. Approval requires the exact current image hash and recipe revision
before the gallery switches its image URL. `PUT /{template}/draft/recipe` stages
edits for the exact draft and advances its version. Collection approval checks
all supplied hashes and recipe revisions in one transaction and saves the staged
edits as the templates' settings. The gallery retains the immediate previous
approval. `POST /discard-all` stops the selected run and removes private drafts
and staged edits under the same admin prefix.

Complete-card generation can use an original printing fetched through the
card-image cache. The candidate pins the first successful source image for its
retries. The generator receives the reference, the visual brief, and the
canonical fields, and returns one complete card image for text verification.

The profile community response lists the caller's friends and pending
requests. Public profile detail includes a relationship only for its viewer.
An invite candidate can carry a `friend` marker for an accepted friendship.
That marker affects ordering only after admission and availability checks.
The optional `include_friends: true` on `POST /api/v1/me/presence` includes
the caller's `friends` list, with `expires_at` on pending requests. The optional
`target_friend_id` prioritizes only an incoming request for this account.
The fragment `#/friend-requests/<id>` selects it without taking action.
A request expires after seven days. A replacement receives a new ID.
`DELETE /api/v1/me/profile/friends/{id}` accepts an optional `expected`
state of `received`, `sent` or `accepted`. A stale state returns 404.

`GET /api/v1/me/discord-social` returns the linked player's `offline_invites`
and `friend_requests` preferences, plus `notifications_enabled` for the global
Discord mute, `available` for the Discord presence integration and `private_notices` for
the private thread configuration. Same-origin, CSRF-checked `PUT` takes
both preferences as strict booleans and optionally `notifications_enabled`.
Omitting the latter preserves the existing mute. Eligible friend and online
game notices default on. The existing `offline_invites` field now means
permission to be invited while away from the app and **online on Discord**.
It defaults to true for new links. Stored false values are preserved.
Muting all notices cancels queued deliveries without changing game access.

An eligible Discord-only friend has `offline: true` (away from this app),
`discord_online: true`, `friend: true` and an opaque picker ID. An app-active
candidate uses just its current presence ID. The server rechecks current
availability while admitting an invitation, including after guild lookups.
Missing, stale or unknown Discord presence fails closed. Friend-only admission,
authorization, expiration and intended-account checks remain in force.
No raw Discord user ID, activities or last-seen history is exposed.

## Lifecycle and public history

Safe game inspection, administrative stop/resume, command submission,
projection reads, public-event pagination, and streaming all cross the same
per-game actor. An accepted mutation is persisted before acknowledgement.
Paused, corrupt, aborted, and complete games expose no reusable player action.
Administrative resume handles resumable pause reasons. Rules, fidelity,
corruption, and terminal boundaries remain blocked. A match moderator can
force-abandon an active or paused game. The actor persists its aborted status
without recording a win, loss, or draw.

The WebSocket event tail is bounded delivery context. The paginated public log
returns spectator-filtered event descriptions and, when available, compact
card references for their publicly visible subjects. Card references use the
same spectator visibility check as the summary. The log excludes raw details,
checkpoints, private events, capabilities, record paths, and analyst artifacts.

### Activity attribution

Public history rows and the live packet's compact public event rows can
include an optional `source` object with `v: 1`, a `kind` of `spell`,
`ability`, `copy`, `permanent`, or `card`, and an optional display
`label`. Its presence identifies the represented spell, ability, damage
dealer, or object undergoing the recorded action. The actor field keeps its
existing seat attribution and can differ from the source's controller. When
a spell forces an opponent to discard, the row shows the spell and the
discarding seat. Readers ignore unknown source versions and use the
ordinary summary and actor when the source is absent.

The projector emits attribution for spectator-safe rows, including when
they are delivered to a player or analyst. A source name requires a
recorded public stack entry, public source snapshot, or exact join to an
authorized visible object. Supported effect rows can use a recorded stack
reference or a recorded reason corroborated by both a public stack entry
and the matching resolution. The outcome uses committed results, such as
life gained or lost after replacement and counters actually placed. Search
outcomes can include the source, named public results, and their committed
destination when the exact public card incarnation is still provable. When a
name is unavailable, an entry can still carry a source kind. The projected
attribution is outside the projected-state hash, authoritative state hash,
and Game Record v3 journal.

## Versioned schema ownership

- [Command envelope](../../schemas/command-envelope.schema.json) — authenticated
  command input
- [Decision packet](../../schemas/decision-packet.schema.json) — projected full
  and delta output
- [Pilot response](../../schemas/pilot-response.schema.json) — optional
  provider response before it is normalized to a command
- [CardProgram](../../schemas/card-program-v2.schema.json) — compiled card
  behavior, not a client mutation format
- [Game Record schemas](game-record.md) — durable replay and audit files, not a
  network API

Browser TypeScript bindings are generated from the command and decision schemas
with `npm run generate:types --prefix web`. OpenAPI owns HTTP models and status
codes. Change a schema and its producers, consumers, compatibility tests,
generated bindings, protocol inventory, and reference in one coherent change.

## Security and extension rules

- Derive identity from the authenticated connection; reject identity in bodies.
- Project before serialization and independently filter public-history output.
- Treat capabilities as narrow decision grants, never login credentials.
- Keep full checkpoints, raw journals, private zones, provider memory, and
  analyst artifacts outside every client route.
- Rate-limit hostile transport traffic without changing engine semantics.
- Add positive and negative projection, idempotency, replay, malformed-input,
  and reconnect tests for new fields or operations.

See [visibility](../architecture/visibility.md),
[server runtime](../architecture/server-runtime.md),
[replay](../architecture/replay.md), and the
[threat model](../THREAT_MODEL.md).
