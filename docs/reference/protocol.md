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

The generated [protocol inventory](protocol-inventory.md) lists the current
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

HTTP owns request/response lifecycle operations. The game WebSocket carries
the same principal-scoped full and delta packets plus safe lifecycle metadata.
The in-process and network paths share protocol and validation code; neither is
a second rules interface.

`GET /api/v1/me` reports whether the authenticated player has linked Discord.
`POST /api/v1/auth/logout` revokes the credential presented by the request and
clears its matching browser cookies. Cookie-authenticated callers submit the
normal CSRF header. Logout preserves the player's identity and owned records.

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
to a table. The host of a completed match can prepare a fresh room for the
previously seated players who have an active guest or Discord sign-in. The
original room membership continues to govern access to that match and its
projections.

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

The saved-deck artwork workspace addresses each card by Oracle ID and face
index. Requests that create or select artwork carry the digest of the saved
deck definition. An artwork revision contains only explicitly selected,
approved candidate images. It remains available to the owner after candidate
removal. Theme text and candidate and revision media use owner-only,
noncacheable routes. Image responses include the selected face’s display
fields from the pinned card database so the browser can compose the full card.
The ordinary deck definition and match commands keep their original card and
printing data. When a generation adapter is configured,
an explicit generation or retry sends only the saved theme and the owner’s
illustration description to that adapter.

A seated player can select an immutable approved artwork revision for a match
whose submitted deck definition matches the revision's deck digest. Match
members can request art for an original face-up battlefield or command-zone
card using its current public reference and face. The request verifies that
face again before returning an image or confirming a previously authorized
image hash. A hidden, stale, or unmatched face returns no artwork. The
selection is a separate presentation preference and adds no game state or
replay fields.

If the card programs disagree with one another or with the active card data,
deck submission saves an editable draft. The owner's preflight includes every
mismatch with the card identity, the program sources, and the source excerpts
when available. Other seats see that a deck needs review.

A duel requires two seated players. A four-seat room requires at least three.
Every occupied seat must be ready for a standard start. The server checks that
the roster and deck choices still match before committing the game.
The start request accepts `first_player` as an occupied seat ID or `random`.
The default selects a seat from the room seed. An optional positive integer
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
policy uses its own declared choice field.

An authenticated pilot may update their own priority holds with
`PUT /api/v1/games/{game_id}/priority-holds`. The body has `steps` for selected
hold points and `preserve_empty` for full control or activity holds. The
server preserves those priority decisions during fast advancement. The request
itself leaves the game revision unchanged. Each accepted game command records
the active hold settings as private replay input. An explicit pass still uses
the current issuer's capability and yields only that seat's priority.
`before_my_turn` holds the end step before that pilot's currently scheduled
turn. The projected turn can include `next_player` during an end step.
The browser can request the union of its general and seat-specific step
holds and apply the active-seat filter locally. The request shape stores
step names per acting principal and has no active-seat condition.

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

## Lifecycle and public history

Safe game inspection, administrative stop/resume, command submission,
projection reads, public-event pagination, and streaming all cross the same
per-game actor. An accepted mutation is persisted before acknowledgement.
Paused, corrupt, aborted, and complete games expose no reusable player action.
Administrative resume can clear only its own stop reason; it cannot override a
rules, fidelity, corruption, or terminal boundary.

The WebSocket event tail is bounded delivery context. The paginated public log
returns spectator-filtered event descriptions and, when available, compact
card references for their publicly visible subjects. Card references use the
same spectator visibility check as the summary. The log excludes raw details,
checkpoints, private events, capabilities, record paths, and analyst artifacts.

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
