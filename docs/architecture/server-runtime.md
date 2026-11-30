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

## Optional Discord sign-in

Null Priority uses Discord sign-in when the server has
`QUORUNE_DISCORD_CLIENT_ID`, `QUORUNE_DISCORD_CLIENT_SECRET`, and
`QUORUNE_DISCORD_CALLBACK`. Register
`https://nullpriority.com/api/v1/auth/discord/callback` in the Discord developer
application and use that exact URL for the public callback setting. Keep the
client secret in the server's runtime environment. Loopback development also
accepts a registered HTTP callback. Sign-in
requests only the identify scope through the authorization-code grant, with an
S256 challenge and a browser-bound, single-use state value. The provider access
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

A new table is invite-only unless its host explicitly allows public
spectators. Public browsing requires a guest session and lists only opted-in
games. Watching creates spectator membership and preserves the existing
seat and command boundaries. Public spectator room views omit owned deck
metadata and guest identities. Invite links carry the code in a browser
fragment so loading the link does not send the code with the initial request.
The authenticated profile summarizes the player's recent seats and lifetime
results. It checks a bounded batch of completed Game Record manifests outside
the game actor and indexes outcomes by game and saved state revision. Later
requests use the stored outcomes. Unavailable records are retried after a
short delay. Each game contributes one result for the player's seat.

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

A deck review shares one validated capability snapshot between loading semantic
packs and checking card readiness. Each fresh review creates its own semantic
registry. An authenticated Check of an unchanged saved revision can supply its
review to a later submission of that revision by the same owner. Submission
reloads the owned revision, checks structure and format legality, and reuses
the review only when the full deck, active catalog, profile, capabilities,
evidence, and semantic packs match. Room authorization and persistence still
run for each submission.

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

Guest bearer tokens are random HttpOnly cookie values; SQLite retains hashes.
A per-tab selector binds distinct top-level tabs without putting the bearer in
JavaScript or URLs. Unsafe cookie-authenticated requests also require CSRF
proof. Room membership determines the player or spectator principal.

The browser supplies an action/capability, expected projection revision,
delegated choices, and client command ID. The server rejects client-selected
principal, seat, controller, mana side effects, effect operations, or state
fields. WebSockets carry projections and safe lifecycle metadata, never
checkpoints. See the [protocol reference](../reference/protocol.md) and
generated [operation inventory](../reference/protocol-inventory.md).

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

The managed-data service builds a pending Scryfall SQLite snapshot beside the
active database and activates it only at a safe startup boundary. A game pins
its card metadata hash; lazy recovery opens the matching retained snapshot.
Unreferenced snapshots and superseded downloads are pruned.

The image route resolves a projected Oracle prefix against local metadata,
accepts only the pinned HTTPS Scryfall host, bounds the response, writes the
cache atomically, and serves the local copy thereafter. The client cannot name
an arbitrary upstream URL or enumerate the bulk database.

## Optional Codex seats

The Windows operator can enable Codex seats with the absolute
`QUORUNE_CODEX_PILOT_EXECUTABLE` path and a protected
`QUORUNE_CODEX_PILOT_PAIRING_CODE_FILE`. The local Codex runtime must be
signed in to ChatGPT. The browser uses a paired session to assign an open
seat and start its game. The account holder's Codex allowance covers the
model calls.

The host picks an advertised model and reasoning effort, requests
Ultrafast when offered, and sets a per-seat call limit for the match.
Each seat uses a pasted deck list or a public Moxfield or Archidekt
deck. The same Commander deck validation and checked rules preparation
apply as for a human seat.

The server instantiates a versioned prompt with the current seat's
projected state, enumerated legal offers, and the host's optional
strategy instructions. Each seat uses its own Codex thread. The model
proposes a numbered offer and delegated choices. The actor checks the
current revision and makes the normal durable command commit. The
provider only receives the assigned seat's view and the server retains
capabilities and other game credentials.

AI calls run outside the game mailbox. A failed response or exhausted
budget pauses the game with a visible reason. A host can resume after
a provider interruption within the original game budget. The stored
setup and call count survive process restart.

The host can change the speed of an assigned Codex seat. A request
already sent keeps its original settings. The next call reserves its
budget and reads its current speed together. A single match-level
watcher collects the public activity stream for the next bot decision
while the game waits for a person.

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
Public profiles are opt-in and expose only aggregate figures.

Open public lobbies allow an authenticated player to claim a vacant
seat in a transaction. An online availability setting allows a seated
participant to send a short-lived invite to a specific player. Accepting
an invitation rechecks its recipient, the room, and any available slot.
A watch invitation adds spectator membership for a running table.

## Complete card artwork

With the signed-in Codex artwork provider and local Windows text
verification enabled, the deck editor can queue a portrait for an
existing card face. The generated candidate passes the 5:7 and text
checks before review. Approval confirms the visible mana symbols,
alternate title, and exact candidate digest. The visible design uses
the deck's existing Oracle identity and returns through its ordinary
artwork revision selection.

## Failure and recovery

- A rejected command leaves authoritative state and capability use unchanged.
- A lost response is recovered through durable idempotency.
- An ambiguous persistence failure fails the actor closed until durable reload.
- Reconnect starts a new cursor with a full hash-verified projection.
- Process restart lazily recreates the actor from the checksummed record and
  exact card-data snapshot. The server verifies the saved engine, semantic
  programs, and declared runtime trust before issuing player capabilities.
- Administrative resume clears only `administrative_stop`; rules, fidelity,
  corruption, abort, and completion remain fail-closed.
- Loss of authenticated game access terminates the stream instead of creating
  a reconnect loop.

## Deployment boundary

The topology is one local process and local storage. Production accounts,
password recovery, rate limiting, external actor leases, multi-process
ownership, PostgreSQL, reverse-proxy/TLS operations, secret rotation,
monitoring, backups, abuse controls, and public hosting are not implemented.
See [hosted operations](../operations/hosted.md), [security policy](../../SECURITY.md),
and the [threat model](../THREAT_MODEL.md).
