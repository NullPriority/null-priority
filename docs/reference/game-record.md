---
title: "Game Record v3"
status: "current"
authoritative_source: "quorune/record.py, quorune/replacement/model.py, quorune/replacement/ordering.py, persistence implementation, and Game Record schemas"
verified: "2026-10-28"
audience: "engine, persistence, replay, and analyst contributors"
maintenance: "hand-maintained"
concern: "game-record"
---

# Game Record v3

The checkpoint state and its hash come from one captured state payload.
The hash normalizes top-level log and capability fields and preserves
historical omissions. The stored checkpoint owns an independent copy
of its mutable values.
The durable writer shares each state's canonical JSON member bytes between
the checkpoint and its hash. The wire state retains fields that are omitted
or normalized for hashing, and the complete checkpoint replaces the previous
file atomically.

The live directory writer seals finalized journal rows in memory and reuses
their verified prefix across saves. It hashes and appends newly committed
rows in the existing JSON Lines format. Unchanged journals require no
write. A save records the previous file lengths before appending so crash
recovery can restore the committed prefix. Reopening a match or replacing
a journal can require rebuilding the verified prefix once.

For a large live game, the checkpoint stores the committed opportunity
row count and reconstructs those rows from the journal when loaded.
Checkpoint verification still checks the full canonical state hash.

A physical card can carry imported printing details in the optional
`printing` field. Oracle identity still selects the card's rules program.
Historical cards without printing data continue to omit the field when
serialized.

The current reviewed turn-control effect declares `turn_control_lifetime_version`
with value `1`. Pending control keeps `next_turn_control_lifetime_version` in the
target player's stats until their next actual turn. Active control uses
`turn_control_lifetime_version` through exceptional priority and every repeated
cleanup. The following actual turn clears the marker. Archived programs without
the descriptor retain their original early-cleanup expiration. Declared null,
boolean and unknown marker values are invalid.

Fixed-mana Evoke descriptor version two emits payment-marker version two and
records `evoke_source_identity_version: 2` with the source battlefield incarnation.
Resolution requires that same incarnation under the trigger controller; blink,
control changes, phasing and departure leave the source untouched. Historical
descriptor-one/payment-one records keep their stored source behavior and exact
replay. An absent identity version preserves other builtin source sacrifices;
declared boolean, missing-source or unknown-version identity contexts reject.

An additional beginning phase uses the optional `additional_beginning_phases`
state. It records how many phases remain queued, whether an added phase is
active, and how many actual draws have completed during its draw step.
Each added phase follows the normal untap, upkeep and draw sequence in the
current turn. Checkpoints omit the field when no queued or active phase exists.

The optional `main_phase_extra_combats` queue records a version-one main
phase anchor, current turn, and newest-first phase grants. A combat grant
carries the original landfall stack reference. Beginning that combat passes
the reference to the ordinary delayed trigger, which enters priority before
attackers declare. Returning to the normal turn or ending it clears the
queue. Combat-origin grants retain the existing `extra_combat_phases`
integer and the record omits the main-phase queue when it is unused.

The optional paid Impending choice carries the fixed price and time-counter
count on the stack. A copied spell carries the same choice. When the spell
becomes a permanent, its paid choice follows that entry and supports the
current type and end-step condition. A later zone change clears the stored
choice for the departed permanent.

The `shield_counter_damage_version` marker has value `1` in current checkpoints
and the manifest. It binds damage-side shield counter consumption to the
record. Historical records omit the marker and retain their original damage
execution. Declared null, boolean or unknown versions and disagreements
between the manifest and checkpoint are rejected.

The damage prevention result marker has value 1 in new checkpoints and
manifests. Prevention-produced life and counters enter the original damage
result. A reflected damage event reads the resolved state of its containing
event. Historical records with an absent marker keep their recorded ordering.

The battlefield entry player marker has value 1 in new checkpoints and
manifests. A permanent arrival can record the player who put it onto the
battlefield. This field is separate from the object's owner and post-entry
controller. The movement owner binds the player before the move resolves.
This includes lands that enter from a library selection, return through their
own activated ability, or enter tapped and attacking during an effect.
Historical records with an absent marker keep their earlier event encoding.

The priority concession stabilization marker has value 1 in new checkpoints
and manifests. When a player concedes while holding priority, the game
finishes state-based actions and waiting triggers before issuing the next
priority decision. A checkpoint saved during a resulting choice records the
departed seat so the next active player receives priority when that choice
finishes. Historical records with an absent marker keep their recorded
priority behavior.

New checkpoints and manifests carry `elimination_event_publication_version`
with value 1. In a continuing game, elimination publishes one semantic loss
per losing seat and a battlefield departure for each phased-in permanent
leaving with its owner. Departure uses the pre-removal incarnation and
ability sources. Permanents that remain under the departing player's
control after control effects end use the ordinary simultaneous exile
transaction. Older records omit this field and retain their recorded
elimination behavior.

The continuous dependency order marker has value `1` in new checkpoints and
record manifests. It confines timestamp fallback to the unresolved cycle and
preserves dependencies from effects outside the cycle. Older records omit the
marker and replay using the historical ordering. A declared invalid version or
a mismatch with the initial checkpoint rejects the record.

Current checkpoints and record formats carry
`mana_source_counter_payment_version: 1`. Automatic mana source discovery and
commit then enforce the same exact named source-counter costs as explicit
activation. Historical absence remains absent on serialization and retains its
recorded execution. Declared null, boolean or unknown versions and mismatches
between format and initial checkpoint reject.

`mana_cost_order_version: 1` independently requires automatic activation costs,
including life payments, to commit before mana output. Printed damage remains
an after-output result. Historical absence preserves the earlier life-payment
order, including records that already declare the source-counter payment
version. It stays absent on serialization. Null, boolean, unknown versions and
manifest/checkpoint mismatches reject.

Current `runtime_trust.schema_version` is `2`. It binds command provenance to
actual completed stack objects, including spells created and resolved by one
command. Replay checks completion order and multiplicity, then validates each
registered or implicit source binding. Missing, extra and unobserved entries
reject. The command capture is transient and does not enter public events.
Declared older runtime identities retain their existing rejection; records
without the additive runtime-trust section keep the historical compatibility
path.

The manifest schema admits declared runtime-trust versions `1` and `2`. Replay
checks the exact current version and fingerprints whenever that section is
present. A verified restore retains a detached copy of the checked section
for the resumed writer.

Semantic registry snapshots retain declaration order inside ordered mode maps
in both the CardProgram and semantic-program views. Storage preserves that
runtime order while fingerprint calculation keeps its canonical representation.
Loading an existing snapshot preserves its stored declarations and all ordinary
runtime-provenance and accepted-command verification.

Conditional self-replacement copy results use instruction schema 15 to capture
copy references in their executable branches. Pending source-copy references
read current copiable values while the same source remains, then its immediate
departure snapshot. Earlier conditional instruction schemas retain their
existing reference-capture behavior and accepted-command hashes. Future token
ability metadata remains outside the executable reference scan.

Marked ordinary token cleanup uses `created_token_cleanup` version one, with
explicit action and timing. Replacement-capable intents retain a closed
`created_token_cleanup_plan` containing the resolving source and its optional
captured characteristics. The scheduled instruction pins the actual created
incarnations and original delayed controller. A marked creation with no tokens
still creates its unconditional delayed ability, which resolves without moving
objects. The earlier copy-aftercare encoding remains unchanged.

Attacking-token continuations with printed cleanup use
`token_entry_version: 2` and retain their cleanup source. Version one continues
to reject cleanup fields. Unmarked token-intent identities preserve their
existing shapes; unknown versions, changed source identities and mixed legacy
lifecycle flags reject before mutation.

`battle_cry_resolution_version: 1` selects current other attacking creature
incarnations when Battle Cry resolves, including creatures that entered
attacking. Historical absence retains the earlier declared-set and rejection
boundary and remains absent when serialized. Checkpoint and manifest markers
must agree; unknown and boolean values reject. The ordinary continuous-effect
record still pins only the creatures affected at resolution.

`declare_attack_cast_version: 1` captures the players directly attacked by a
completed declaration in the current combat's `declared_player_attacks` fact.
The fact survives attackers leaving combat and excludes attacks on a player's
planeswalkers or battles, and creatures entering attacking. A new combat starts
without the earlier declaration fact. Printed declare-attackers casting
restrictions consume this occurrence only in that step after declaration.
Historical absence stays absent and creates no new declaration fact. Unknown
or boolean versions and manifest/checkpoint mismatches reject before replay.

`upkeep_completion_version: 1` records the presence of the current turn's
`upkeep_completed` Boolean. It starts false at each turn boundary and becomes
true when the first actual upkeep ends. A skipped upkeep leaves it false.
The after-upkeep cast window reads this fact. Historical absence survives
loading and replay with no field added. Unknown versions, malformed facts
and manifest/checkpoint mismatches reject before replay.

Ordinary fixed attacking-token results use
`choose_fixed_attacking_token_destinations` with `token_entry_version: 1`.
Their continuation retains the printed definition and tapped state, the
replacement-expanded preview, and one public destination per entering token.
Resumption validates the same principal, preview and live recipients before
committing token creation. An ephemeral choice-query fact distinguishes an
attacking controller from creation outside combat; it adds no historical
checkpoint field. Existing Mobilize and Myriad operations retain their earlier
continuation shapes and lifecycle effects.

Represented self-entry X results retain `source_entry_x_information` in their
zone occurrence and queued trigger context. Its closed version-one value pins
the entered incarnation and the resolving spell's X, including copied spells;
uncast entries retain zero. New result descriptors consume this sealed value
after source departure. Records without an entry-X reader preserve their
earlier event shape; malformed or mismatched identities reject.

`permanent_event_state_version` pins sealed public state for represented zone
and damage occurrences. Version 2 uses completed battlefield power and
toughness for zone occurrences, including counters and continuous effects.
Departures use the old permanent's statistics and entries use the new
permanent's statistics. Damage proposals retain their sealed source facts
through replacement and final dispatch. Version 1 replays with its recorded
numeric semantics. A record with the field absent retains its earlier event
shape. The state-provenance check rejects unknown versions, booleans, and
manifest/checkpoint mismatches before replay.

`unblocked_attacker_event_version: 1` independently pins post-blocker-declaration
unblocked occurrences. Historical absence emits no new occurrence and remains
absent on serialization. Unknown, boolean and manifest/checkpoint-mismatched
versions reject through the same strict state-provenance owner.

Current records carry `departed_turn_boundary_version: 1` in the checkpoint and
manifest format. That mode expires goad when the departed player's next turn
would have begun. Its pending extra-turn slots stay in the authoritative turn
queue until the scheduler reaches the expiry boundary. Historical records omit
the marker and replay their earlier turn handling. A malformed marker or a
checkpoint and manifest mismatch rejects before replay.

Current checkpoints and format provenance independently carry
`block_characteristics_version: 1`. Block relationships seal public counterpart
qualities before trigger discovery. Historical absence retains the earlier
event shape and remains absent on serialization. Unknown, boolean and
manifest/checkpoint-mismatched versions reject; existing runtime-trust checks
retain their separate contract.

Current games pin `characteristic_query_boundary_version: 3` in authoritative
checkpoints and format provenance. Bounded public characteristic reads include
their completed requested layer, including color changes used by later conditional
ability grants. Version two also reads the front face of face-up double-faced
cards in the graveyard, exile, and command zone. Version three uses the front
face for private hand-entry eligibility. Prospective cast and entry views keep
their selected face. Version one retains its recorded face view,
and historical absence preserves the former cutoff and remains absent on
serialization. Unknown or boolean state versions and mismatched format
provenance reject. Declared runtime provenance retains its separate strict check.
See [ADR 0160](../adr/0160-versioned-completed-characteristic-queries.md).

Static trigger-participation schema two retains a closed rule and optional
canonical subtype in the existing fragment family. Its new handler identifies
additional instances or a prohibition; the fragment independently requires the
same capability. Modifier and ability-source facts use the normalized event's
current or look-back view. Additional instances retain ordinary pending-batch
target choices, while prohibitions consume no quota. Historical schema-one
fragments and contexts retain their exact shape; no global checkpoint field is
introduced. See [ADR 0159](../adr/0159-typed-trigger-source-and-event-participation.md).

The optional `turn_history.committed_occurrence_history_version` is `1`
when the journal records paid Warp casts and card departures from a
graveyard. The manifest and initial checkpoint agree on this mode.
The facts record the actor or graveyard owner and the original object
incarnation without storing its hidden destination. Rollover clears
the facts and retains the mode. Older records omit the field and retain
their previous event hashes.

The optional `turn_history.damage_life_history_version` is `1` when damage
results record each committed life gain and loss separately. The manifest
pins the mode from the initial checkpoint. Records that omit it retain the
historical net life transitions from damage. The mode persists when the
turn history resets.

The continuous-effect journal can contain a version-five
`temporary_life_gain_prohibition` record. Its duration is
`until_end_of_game` and its relation is `damage_recipients`. It retains the
resolving stack reference and a nonempty, canonically ordered list of the
players who received positive damage. This rule survives turn history resets
and departure of its source. Versions one through four keep their existing
duration, player scope and encoding.

The existing damage-source choice can persist a `redirection` continuation
for a whole-event replacement. The resolving activation retains the target
and original source identity. Completion records the selected damage source
using the existing chosen-source snapshot and the uncapped redirection
journal form. A rule with `chosen_source_scope_version` set to `1` requires
current phased-in permanent roles and discovers protection at the new
destination. Earlier redirection records without this field keep their
original encoding and scope. Prevention continuations retain their shield
payload.

The optional `turn_history.permanent_entry_token_history_version` is `1` in
new games. Each committed `permanent_entered` event then records a Boolean
token fact with the controller, types, and incarnation observed at entry.
The nontoken creature-entry count requires a complete current-turn journal.
Records with an omitted version retain their original entry-event payloads
through replay and through later turn resets.

The optional `turn_history.permanent_death_history_version` is `1` in
current games. Each committed battlefield-to-graveyard permanent departure
records its previous controller, incarnation, card types, creature subtypes
and token status. A merged permanent contributes one fact. Turn rollover
clears the facts and retains the mode. Older checkpoints omit the marker and
continue to record only their existing history facts. The initial checkpoint
and record manifest must agree on the mode.

The optional `turn_history.public_movement_history_version` is `1` in new
games and is mirrored in manifest format provenance. It records committed
permanent arrivals in an owner's hand or graveyard, card arrivals in exile,
and the artifact subtypes of sacrificed permanents. Graveyard arrivals retain
prior battlefield types. Exile facts carry no characteristics. Earlier
checkpoints omit the mode and keep their original turn-history hashes.

Food entry history retains the effective artifact subtype, committed entry
controller and exact entered incarnation using the public movement journal.
The token and permanent entry paths record this fact when a trusted attack
program in the frozen registry reads it. A turn reset discards the fact.
Records with the prior frozen registry retain their original entry events.

The optional `turn_history.crime_history_version` is `1` for complete initial
action crime recording. Historical absence stays absent and does not add facts
during replay. The mode survives journal reset and turn rollover. A
`crime_committed` event binds one player to one completed stack identity; its
target fields identify that action rather than a later incarnation of a target.
Malformed versions and crime facts without the declared mode reject. Copies,
later target changes and ordinary battlefield target announcements retain
their separate contracts. Declared runtime provenance remains exact; absence
compatibility does not authorize rewriting a mismatched manifest.

The optional `target_announcement_timing_version` is `1` for current
games. It requires initial stack placement and detects ordinary target triggers
and Ward at the initial target announcement, before costs are paid. A rejected
action rolls back the provisional occurrences. The manifest pins this timing
to the initial checkpoint. Historical records without the mode retain their
prior event timing.

An optional per-card `permanent_composition` value has its own schema-one
codec. It retains the current object identity, ordered physical snapshots and
merge history while the battlefield has one live object. Nested physical
snapshots use the canonical card codec and cannot recursively contain another
live composition. Carrier identity, ownership, token/commander status, part
uniqueness and step order are validated. Ordinary cards omit the field, retaining
their existing serialized shape. These authoritative physical records are
separate from principal projection and casting authority. The current physical
kernel does not admit Mutate gameplay; see
[ADR 0148](../adr/0148-physical-composition-storage.md) for lifecycle boundaries.

Copied composition abilities can include a schema-one `copiable_program_source`
fragment containing an Oracle source and face identity. Its closed codec retains
repeated instances. These references select existing compiled programs subject
to their ordinary trust checks; they contain no physical topology or mutation
history. Existing cards and fragments retain their prior shapes.

A schema-one `copiable_static_instance` fragment retains one compiled static
key and a nonnegative creation timestamp. Copiable layer application rebuilds
these instances from the current copied static components, retaining duplicate
abilities and rebasing their creation times. Current applicability still uses
the ordinary static-component keys; instance data cannot restore a removed
component. Ordinary absence-shaped copy values and static-component payloads
retain their existing codecs.

Copy evaluation keeps ephemeral instance tracking across multiple copy effects,
including an intervening empty ability catalog. That flag is not constructor,
checkpoint or public snapshot data. Explicit copied program keys retain the
current source after replacement of the earlier Oracle source. Static candidate
queries read a separate layer-one view rather than restoring abilities from a
final layer-six snapshot.

Serialized zone occurrences can add a schema-one `composition` fact identifying
the retained pre-departure parent, physical member count and permanent/component
role. The permanent role contributes one leave/death event; physical roles
contribute destination-card arrivals. Scope validation rejects contradictory
parent incarnations or per-component sacrifice claims. Ordinary occurrences
omit the fact and preserve their existing fingerprints and normalization.

A physical commander restored by a composed graveyard or exile departure keeps
its own designation and new logical incarnation. It uses the existing
`state.commander_zone` selection frame; returning that card does not move the
other components. Declining records only that incarnation, and later command
casting retains the existing cast-count ledger. No new commander choice schema
or record-trust exception is introduced by physical restoration.

A merged damage source can carry `physical_commander_identities`, a closed
schema-one object containing unique physical designation/Oracle pairs. Its
replacement-event and final damage context field is
`source_physical_commander_identities`. These immutable facts survive source
departure and do not assign a designation to the retained noncommander root.
Unknown, duplicate or contradictory data rejects. Ordinary source snapshots
and damage contexts omit the new field, retaining their prior shape and scalar
identity behavior. Legacy identity-version absence continues to select Oracle
ledger keys; declared runtime provenance remains exact.

Composition ordering uses the existing semantic-choice continuation with
the version-one `choice.composition.departure-order.v1` handler. Its private
effect retains the exact root/store request and original resolving effect; the
parent semantic frame retains stack, program and cursor identity. Completion
checks the effect against that current trusted instruction before retrying it.
Unknown response fields and changed delivered choice schemas reject. Physical
ordering options are issued only to the destination's ordering principal, and
unknown face-down library parts keep masked labels.

An APNAP object choice with merged departures uses
`permanent.composition_order` with a schema-one `apnap_composition_order`
continuation. It keeps the parent semantic frame, resolved physical groups,
replacement selections and collected orders. Completion verifies the parent
controller and each issued permutation, then recomputes the batch and commits
all arrivals before resuming the original stack instruction.

State-based physical ordering uses `permanent.composition_order` with a closed
schema-one `composition_state_based_order` continuation. It records every
departing subject and physical incarnation, resolved destination, ordering actor,
live APNAP order, replacement selections, public state-based frame and collected
permutations. Owners order whole destination groups, including ordinary cards.
Pending load retains all choices without moving any subject. Completion checks
the current frame, issued payload, principal, full permutation and recomputed
state-based batch before the existing zone owner commits it. The retained turn
anchor may be departed; only surviving ordering participants receive authority.
This frame contains no fabricated stack program or semantic instruction cursor;
see [ADR 0152](../adr/0152-state-based-physical-departure-order.md).

An upkeep hand condition keeps the original scheduled participant. On departure,
the affected stack items and pending trigger batches retain a typed snapshot of
that seat and its public hand count. Card identities stay outside the snapshot.

Plain ordering requests retain their schema-one fields and serialized shape.
Schema-two requests additionally bind the resolved destination and its ordering
actor when a replacement changes that contract. The original effect actor
remains separately bound to the resolution frame. On retry, the canonical
replacement owner validates saved selections; only the derived
`_replacement_selections` field is excluded from comparison with the compiled
instruction. Represented fixed counter results are projected onto each new
physical incarnation while retaining their source and placing player.

Composed commander hand/library events retain closed `commander_components`
source facts, selected `commander_component_returns` designations and a
nonnegative `commander_destination_epoch`. These fields are absent from ordinary
events. A destination-changing replacement advances the composed epoch, allowing
the rule to be offered again for that changed event. Schema-three physical
ordering requests additionally retain `component_destinations`; only the
remaining destination cards enter the owner's permutation. Completion rebuilds
the full physical commitment order and uses the same replacement selections.
Earlier ordering request shapes remain unchanged.

Token-parent zone events can retain closed `composition_card_components`
identities and a `composition_card_event` result for the physical cards. The
result is a scoped value within the original replacement event, sharing its
applied-effect history and affected controller; it is not a second independently
ordered replacement batch. Ordinary events omit both fields. Whole-permanent
replacements update both scopes, and fixed counter leaves retain their actual
scope. Schema-four physical ordering requests bind the existing departure batch
and previously collected group permutations. Each issued order belongs to the
current destination's principal, and no component moves before all groups are
ordered. Earlier request schemas retain their codecs.

Schema-five physical ordering requests bind a resolving sacrifice batch to
the version-two departure plan and retain completed owner permutations. The
choice belongs to the receiving owner and is collected before that instruction
moves any object. Replay resumes the same resolving instruction.

Cipher records retain a version-one typed `cipher_encoding` link on the
physical exiled card, including both original incarnations. A committed encoded
object departure ends the link for future grants. Existing pending triggers
retain their own encoded-card reference and damage-time controller. Version-two
granted-trigger fragments add `cipher_card_ref`; version-one fragment fields
remain unchanged. Encoding and one-shot copy-cast continuations validate actor,
offered object identity and current casting options. Runtime trigger derivation
does not mutate the semantic registry. See
[ADR 0135](../adr/0135-cipher-linked-grants-and-copy-casting.md).

Game Record v3 is the authoritative persistence, replay, and audit directory for
one game. It separates canonical state and accepted inputs from delivery state
and derived review. The schemas under `schemas/game-record-v3-*.schema.json`
and the serializer implementation define the exact format.

New checkpoints carry `cast_source_placement_version: 1`, mirrored in manifest
format provenance. The marker places the actual casting source on the stack
before payment and completes that same spell with the paid facts. Historical
absence retains the earlier transition order and remains absent on serialization.
Manifest/checkpoint disagreement and unknown or boolean versions are rejected.
See [ADR 0130](../adr/0130-casting-source-placement-before-costs.md).

Current checkpoints carry `cast_event_type_snapshot_version` 1, mirrored in
manifest format provenance. The cast event and turn history take their type
facts from the effective stack spell when casting completes. Historical
checkpoints without the marker retain proposal type facts for exact replay.
Malformed versions and manifest/checkpoint mismatches reject before replay.

New checkpoints carry `printed_mana_cost_version: 3`, mirrored in manifest
format provenance. The cast proposal checks that a submitted X is a nonnegative
integer before payment or stack placement. Version two represents printed snow
obligations and version one distinguishes absent printed prices from printed
zero. Earlier versions and historical absence preserve their original command
behavior for exact replay. A malformed or mismatched version rejects.

New checkpoints also carry `explore_action_version: 1` in matching format
provenance. Empty-library Explore attempts a counter on the retained current
explorer before completion through the ordinary replacement owner. Historical
absence keeps the former empty result and serializes without the marker.
Manifest/checkpoint disagreement and unsupported versions reject before replay.
Existing Explore instructions and Map builtins retain their schemas. See
[ADR 0134](../adr/0134-versioned-explore-action-semantics.md).

## Directory contract

Current checkpoints carry `transform_timestamp_version: 1`, mirrored in manifest
format provenance. A successful double-faced transform advances the canonical
timestamp clock while retaining the logical object. Historical absence retains
the previous timestamp behavior and remains absent on serialization. Unknown,
boolean and mismatched versions reject before replay. See
[ADR 0149](../adr/0149-versioned-transform-timestamps.md).
Physical modal double-faced transformation independently pins
`modal_dfc_transform_version: 1` in the checkpoint and manifest. It admits
a transform when the other face is a permanent. Archived checkpoints without
the marker retain the previous physical modal eligibility and their recorded
hashes. The marker uses the same strict manifest and checkpoint agreement.

Current checkpoints also carry `transform_event_characteristics_version`
with value `1`. The manifest mirrors it. The committed transform event
includes the public name, card types and subtypes after the full face-change
batch. A historical checkpoint without the marker retains its original
event and state shapes during replay.

Current ordinary turn-up actions independently pin
`face_status_timestamp_version: 1`. The zone owner assigns a fresh timestamp
before face-up observers run. Absence retains the prior ordinary timestamp even
when transform semantics are explicitly pinned. This marker follows the same
strict codec and manifest/checkpoint agreement contract; see
[ADR 0150](../adr/0150-versioned-face-status-timestamps.md).
Current face-down value reads and source resolution separately pin
`face_down_characteristics_version: 1`. Copies retain only status-defined
characteristics and anonymous public identity. Historical absence preserves
the former copied representation and printed-type resolution boundary, and
remains absent on serialization. Boolean, unknown and mismatched versions
reject under the same manifest/checkpoint agreement contract. This marker
does not change timestamp or unrelated copy semantics; see
[ADR 0151](../adr/0151-versioned-face-down-characteristics.md).
The initial checkpoint and manifest carry `face_down_departure_reveal_version`
for the public reveal when a face-down permanent moves from the battlefield to
its owner's hand. Replay uses the reveal behavior pinned by the record.

Declared runtime-trust identity remains exact; records pinned to a different
identity retain the existing provenance rejection.

`library_selection_knowledge_version: 1` separately pins positional knowledge
after a fixed library selection reorders its bottom remainder. Multi-card random
ordering hides the result from every seat; an owner-chosen order is private to
the owner. Legitimate singleton and unaffected-card knowledge remain. Historical
absence preserves the former bookkeeping and stays absent on serialization.
Unknown, boolean and manifest/checkpoint mismatches reject. This marker does not
alter declared runtime-trust checks; see
[ADR 0156](../adr/0156-versioned-library-order-knowledge.md).

Controller reveal-until instructions retain a closed schema-one stop count,
characteristic predicate and complete result. Their prefix bridge delegates to
existing identity-pinned reveal, selection, entry and remainder continuations.
It adds no state or checkpoint marker and does not change historical fixed
selection choices. See [ADR 0157](../adr/0157-controller-reveal-until-partitions.md).

Trigger-limit schema two adds the explicit `event_incarnation` source scope for
represented departure/death subscriptions. Schema one retains its exact two-field
shape and nondeparture validation. A new pending trigger's closed
`event_source_trigger_usage` fact identifies the event-time source object,
logical incarnation, semantic key, ability and turn sequence. The existing batch
retains the accepted claim without changing captured LKI or a fresh incarnation.
No global state or checkpoint field is added, and earlier trigger contexts omit
the fact. Unknown scopes, malformed claims and missing authority reject; declared
runtime provenance remains exact. See
[ADR 0158](../adr/0158-event-incarnation-trigger-usage.md).

Trigger-limit schema three uses the same pending source identity for an
optional result. The controller's accepted choice records one
`trigger_optional_result_used` fact in the current turn history. Its actor,
source incarnation and ability program remain bound through save/load and
stack copying. A declined or unavailable choice adds no usage fact. Turn
rollover clears the fact with the rest of the current turn history.

The `permanent.timestamp_order` decision retains a schema-one closed transform
request and continuation. Current subjects, expected transform counts, turn/step
context, collected controller permutations and held triggers survive save/load.
Only the current authenticated controller receives the ordering form. Completion
validates delivered metadata and current source state before retrying the existing
transform owner. No bearer token or executable callback is saved in the frame.

Scheduled skip grants record a fixed boundary, recipient, scope, and any
bound turn. Checkpoints omit the grant array when it is empty. Competing skips
use a `replacement.order` continuation pinned to the upcoming boundary, the
affected seat, and the offered effects. Completion re-derives the live choices
before consuming a grant or advancing the scheduler.

| File | Contract |
| --- | --- |
| `manifest.json` | Public identity, lifecycle, profiles, source fingerprints, outcome, replay, and fidelity summary |
| `initial-checkpoint.json.gz` | Private exact replay origin, including physical objects and the pending decision |
| `checkpoint.json` | Current authoritative state without event history or raw capabilities |
| `commands.jsonl` | Accepted external commands with normalized payloads, principals, capability digests, RNG facts, and before/after hashes |
| `events.jsonl` | Normalized trace at the selected trace level. Standard retains public turn, land play, and stack action summaries for activity after a restart. Excluded from the authoritative state hash. |
| `decisions.jsonl` | Accepted and rejected external attempts, legal alternatives, audit metadata, retries, and fallback status |
| `opportunities.jsonl` | Engine priority/opportunity delivery and suppression audit |
| `semantics.json` | Pinned canonical CardPrograms and compatibility semantic-key index |
| `cursors.json` | Delivery cursor state; not authoritative replay input |
| `pilot-profiles.json` | Optional advisory profile fingerprints by principal |
| `pilot-seat-memory/` | Optional bounded memory isolated by seat |
| `plans.json` | Remaining validated ordered actions for safe fixed-seat resume |
| `review.json`, `review.md` | Derived diagnostics and fidelity review; rebuildable and nonauthoritative |
| `hidden-information-audit.json` | Derived projection and reference-leak audit generated with the postgame or paused review |
| `call-benchmark.json` | Derived observed provider/opportunity metrics with provenance |

Raw capability tokens, guest tokens, invite codes, provider credentials, and
network connection cursors are never authoritative durable state. A loaded
checkpoint reissues opaque capabilities from persisted digests and the current
pending decision.

## Canonicalization and hashes

Activated-ability payloads omit `boast` unless it is true. A current Boast
descriptor retains its typed original-source attack condition and existing
once-per-turn limit. Attack facts remain in the current-turn journal; usage
remains on the source incarnation through the existing activation owner.
Pending load preserves both facts. Earlier ability payloads retain their key
sets and constructor order when the optional marker is absent.

`CombatState.attack_requirements` optionally records the physical and logical
identities of tokens required to attack in that combat. The combat state drops
these requirements when the combat ends. Haste granted to those tokens has
its own end-of-turn duration. Checkpoints omit the attack requirement field
when it is empty and retain the existing format.

`CombatState.blocking_requirements` is an optional version-one array of resolved
block-specific-attacker requirements. Each entry retains a unique requirement
identity and both physical/logical combatant incarnations. Pending load keeps
the current combat relation; ordinary combat reset expires it. Empty books are
omitted so historical combat payloads retain their original bytes. Malformed or
duplicate requirement identities reject during decoding.

Authoritative JSON uses deterministic serialization and strict schema
validation. State hashes cover canonical authoritative state, including
versioned rules-relevant fields and continuations. They exclude presentation
text, raw capability tokens, connection cursors, and derived review.

Checkpoint serialization omits event logs and capability credentials before
constructing their payloads, while full `GameState.to_dict()` retains them for
its ordinary callers. The checkpoint remains a deep-isolated copy of every
retained authoritative field, with the same canonical payload and hash.

Every accepted command records:

- sequential record command identity and optional network idempotency identity;
- authenticated principal, decision, action, and normalized delegated choices;
- source/card program and runtime binding provenance when applicable;
- deterministic RNG consumption and results;
- before-state and after-state hashes; and
- the replay-relevant semantic/capability fingerprints used by the transition.

The record-trust owner loads the current capability registry when an action actually
resolves a semantic program and needs its binding-provenance row. Actions with
no such resolution retain their existing command and decision records without
constructing an unused binding registry. A later semantic resolution validates
fresh registry and evidence inputs; no action-level snapshot is retained.
The session retains references to actual pre-command physical spell sources for
that command's execution-provenance lookup. A resolving merge may detach its
source from the live object map before the row is recorded. The lookup accepts
only the captured matching physical object and never recreates live membership.
These references are ephemeral; manifest fields and trust validation stay
unchanged.

An intrinsic `draw.miracle_reveal` continuation retains the exact prospective
library object, turn facts, source program, resolved draw journal and remaining
instruction actions. Its schema is separate from battlefield-source reveals.
Acceptance commits the draw before a linked trigger records the new hand
incarnation. Copies retain that subject and the original reveal-scope identity;
their current controller owns the resolving cast choice. Saved casting choices
revalidate the live trigger, complete source and current cost options before
delegating mutation to the ordinary casting owner.

A mulligan declaration can carry a private hand-redraw offer pinned to the
current source incarnation and its complete semantic program. A successful
submission returns to the same declaration cursor. Exile is public and
replacement draws are private. Records whose frozen semantic registry omits
the permission retain their original declaration payloads.

An `opening.hand` decision records a versioned private continuation containing
turn order, remaining final-hand source incarnations and the current chooser.
Only that chooser's eligible references enter the projected payload. Nested
entry replacement choices use `opening_hand_entry` in the ordinary replacement
continuation; nonspell Aura choices retain the same opening frame. Resumption
revalidates the pre-turn window and original hand objects before entry. Older
records keep their recorded decision shapes and do not insert opening actions
after an already recorded game start.

Battlefield-only opening frames retain version one and its original bytes.
Version two names battlefield and reveal actions separately, pins their
semantic program identities, and records revealed hand incarnations with any
earlier disclosure. The final opening action ends that reveal duration before
starting the first turn. Pending records retain already created delayed
triggers; loading does not reveal again or recreate the scheduled result.

A fixed alternative price can use an inner version-three descriptor for one
life and one blue card from the caster's hand. The existing casting command
records the selected alternative and the ordinary typed payment leaves.
Replay revalidates those payments through the same casting transaction.
Earlier single-payment and announced-X descriptors retain their encodings.

A spell with a paid hand-reveal cost records a version-one
`casting_hand_reveals` context containing selected physical/logical identities,
its stack reference and earlier disclosure. Pending load retains the reveal
until that original spell leaves the stack. Another spell revealing the same
card keeps its own duration; copied stack contexts cannot extend or clear the
original disclosure. Ordinary stack records omit this context and keep their
existing bytes.

Targeted ability frames may contain a version-one
`targeting_source_characteristics` context. Its closed fields identify the
physical object, public reference, logical incarnation, expected zone,
controller, type line and colors. Canonical departure capture updates that
binding before the source changes zones. Resolution uses current information
for the same incarnation or its captured departure information. Stack copies
of abilities retain the source binding while keeping their own controller.
The binding is internal; it does not add projected choice authority. Older
frames without it remain structurally readable under the existing execution
provenance contract.

Count-sensitive casting options use version three of the targeted-cost fact.
It retains the positive generic total, generic reduction total and each applied
source's identity, controller, component identity and signed adjustment. The
amounts are locked from the validated selected targets before payment. Versions
one and two retain their exact historical fields and serialization. Public
price rows for count-sensitive choices include signed generic adjustments so
the projected form can distinguish different counts from the same sources.

Self-cost metric schema five stores one closed `public_state` condition in the
existing term list. Earlier metrics omit it and preserve their payloads. The
prospective stack/controller view used to price it is read-only and ephemeral;
it adds no saved GameState field. Independent paired discounts retain separate
terms. See [ADR 0127](../adr/0127-prospective-public-self-cost-conditions.md).

Fixed additional tap prices record `fixed_additional_tap_payment` in the
selected casting option. Its closed version-one frame contains the compiled
price and each selected physical object, logical incarnation and reference.
The ordinary tap-cost reference list also contains any Convoke or Improvise
payment; the fixed reservation distinguishes those resources when validating
Delve and mana remainders. Save/load revalidates the original reservation rather
than replacing it with a new selection. Existing casting options omit this
frame and retain their serialized form.

A controller's game-duration unbounded cleanup limit is a typed
`resolved_no_maximum_hand_size` continuous-journal entry. It records the resolving
stack reference, fixed recipient, and creation timestamp. Round trips preserve
its precedence alongside static hand-size settings. When a rolled draw
suspends, the ordinary draw continuation carries its already-bound count and
the following cleanup instruction. Earlier checkpoints retain their existing
shape.

Fixed random spell prices use the closed `random_discard` additional-cost
descriptor with schema one and count one. Suspended payments reuse the private
`_random_discard_cost_refs` response field and server payment identity. New
source-placement records bind selection to that payment and the stable source
object, so stack placement and rollback retries cannot reroll it. Historical
records retain their original incarnation-based randomization key. The
continuation accepts one distinct current payment reference, excluding the
casting spell, for a hand-to-graveyard discard event. It still validates the
affected object, event identity and original source cost before resuming. The
client cannot submit this internal field or choose the random card. Ordinary
selected costs and older continuations retain their payloads.

When a semantic choice commits an earlier intent before a later zone intent
needs replacement ordering, its continuation may carry `completed_choice`. This
closed payload stores only the remaining validated intents and their typed
consequences, bound to the original parent, payer, response and suspended
intent. Save/load resumes that unpaid work without checking or charging the
already-committed resource again. Continuations without this field retain
their existing decoding and validation path.
An unrestricted public graveyard return stores its explicit scope and the
announced target incarnation. Owner-only graveyard returns keep the historical
payload with implicit owner scope.

An individual linked-exile copy cast can use a distinct one-shot producer.
The copy's saved receipt keeps the original source and ability pair, the
resolving parent, the copied original's exile incarnation, and the copy's
own incarnation. The cast form checks that receipt for the current parent
before presenting ordinary instant and sorcery options. The parent records
one committed copy creation. Copy creation and cast consent are separate.
An uncast copy ceases during normal state-based
actions. Cascade, Cipher, and the other existing one-shot producers keep
their saved payloads.

The paired hand-imprint activation saves copy consent separately from its
cast choices. The consent binds the exact original exile identities and
resolving parent. Each accepted cast continues with the remaining stamped
copies, using the existing resolving cast continuation and payment owner.
Declining the remaining casts ends the parent and normal state-based actions
remove the uncast copies.

A version-two temporary creature-type choice stores the resolving controller,
the printed type exclusion, and either the selected object's incarnation or
the closed public set. The response is checked against the pinned creature
types. Completion records the selection and commits a layer-four operation
through the fixed characteristic journal. Older designation choices retain
their saved effect and designation codec.

Random own-graveyard return instructions serialize a version-one closed subject
descriptor and fixed or declared-X count. They use the existing seed, stack
reference and instruction-pointer identity with a separate random-return
namespace. The simultaneous replacement continuation keeps the original
public candidate event until choices finish; it adds no mutable RNG stream or
optimization cache. Historical random-discard identities and selected-order
behavior remain unchanged.

Declared-X hand discard reuses the version-three `zone_change` cost descriptor:
`operation` is `discard_one`, `choice_field` is `discard_cards`, and
`count_parameter` is `x`. Its closed predicate selects unrestricted, creature or
land cards in the caster's hand. Graveyard-exile and fixed-count payloads keep
their original keys and meaning. The current proposal, stack X and dependent
private selector share one declaration; pending payments retain the original
selected refs and destination journal without adding a Game Record field.
The same stack X may originate from one represented additional price on a
fixed-mana spell. Copies retain it without paying again. The historical
`target.cardinality.mana_announced_x` capability identifier remains stable;
its existing count descriptor carries the same `x` parameter for these price
sources. No alternate target binder or additional persisted X field is added.

Fixed Waterbend activation descriptors omit `waterbend` unless present. A
`waterbend_payment` records its closed cost and selected physical objects,
public references and logical incarnations in the proposal or casting option.
The server's internal `_waterbend_payment` response field carries that exact
reservation through a rolled-back mana replacement continuation. Pilots cannot
submit the field. Resume rejects a changed selected incarnation, and ordinary
actions preserve their previous descriptor and continuation keys.

Preparation records use optional `prepared_designation` and `prepared_spell_copy`
annotations with the same closed version-one binding. It contains the source's
physical reference, logical incarnation, inset spell characteristics and linked
copy identity. The copiable `_prepare_spell` value stores alternative spell
characteristics separately from the noncopiable designation. Copies cast from
exile retain their link through stack creation so the accepted cast consumes
the original designation once. Ordinary records omit these annotations.

Defined transforming-token records retain a closed `defined_token_faces`
annotation established at creation. `active_face` and `transform_count` describe
physical orientation independently of `copy_overrides`. Copiable face transport
uses `defined_transforming_token`, `defined_token_active_face`, optional typed
`defined_token_copy_exceptions`, and optional resolved
`defined_token_uniform_copy_values`. An entry or ongoing copy effect freezes one
face and drops that transport metadata. Token-copy creation reconstructs physical
identity from the authoritative copiable snapshot, omitting source cleanup,
designation and counter state. Records without defined faces omit these values.

New games pin `token_copy_value_version: 1` in GameState and record format
provenance. New tokens carry the same noncopiable annotation for characteristic
read precedence. Canonical snapshots isolate source cleanup and use current
copiable names. Historical absence omits the marker and preserves the prior
direct-copy payload, label and original-definition precedence. Unknown or
Boolean versions and manifest/checkpoint disagreement reject. The existing
runtime-trust check still rejects a differently pinned runtime before commands;
readable historical data does not bypass it. See
[ADR 0147](../adr/0147-versioned-token-copy-values.md).
The independent `face_down_characteristics_version` remains authoritative for
face-down values and anonymous identity in either general copy-value mode.

Fresh predefined artifact instructions carry the literal derived name beside
their existing ability profile. GameState and record format provenance also
pin `predefined_token_name_version: 1` for definitions assembled during
execution, including the Incubator front face. The historical mode uses the
absent marker and preserves the previous execution-time definition. Explicit
names and copiable snapshots supply their own name values.

The bundled reviewed Food and Treasure choice uses the same literal name
authority. New sessions load the corrected program version. Saved sessions
retain the exact choice program and token definitions in their pinned registry.

New compiler-owned fixed creature definitions carry
`literal_token_name_version: 1` with their fully resolved name. The marker
travels in the fixed definition and any pending replacement payload. Creation
consumes it before committing the token's characteristics, so the name alone
becomes a copiable value. Saved unmarked effects retain their historical name
and catalog-lookup path. Game Record replay reads the saved semantic registry.

Equipment-token instructions retain the original source incarnation and the
creatures that actually entered after creation replacements. The current
Equipment controller chooses among the legal result incarnations before
normal priority and state-based actions. Historical fixed attachment
instructions retain their recorded operation and result path.

An Incubate replacement continuation uses semantic intent kind `incubate` and a
closed version-one identity containing actor, controller, resolved amount,
source reference and reason. The replacement selection queue remains separate.
A second incubation retains the same resolved amount in its following effect;
pending load and replay resume only the uncommitted entry transaction.

Object-selecting replacement journals may carry an optional `objects` array of
distinct selected references. The selected typed operation validates that set
against its captured candidates and shared entry reservations. Object choices
and prevention allocations are separate inputs; historical selections omit
`objects` and retain their encoded form. Prepared entry serialization may also
retain linked sacrifice zone plans in a nonempty `devour_sacrifices` array.
Each plan must match a selected physical/logical incarnation and controller.
Resume validates selected incarnations and current control before rebuilding
the move. Shared Devour resources use the existing simultaneous-event selector;
the payload associates each offered effect with its event and eligible objects.
Empty arrays are omitted so ordinary prepared entries keep their prior keys.

A named entry replacement records its canonical `card_name` alongside the
selected effect and original event. The catalogue supplies the selected card
or face name and its type. This choice is separate from object selections and
prevention allocations. Historical records that capture a reviewed name-only
resolution still use their captured program and ordinary name choice.

Derived mana activations omit `tap_source` for the historical tap-cost form,
which defaults to true. A nontapping self-sacrifice mode explicitly records
`tap_source: false`; its compact mode similarly includes `tap: false`.
Acceptance revalidates the flag against the trusted current ability, so a
supplied flag cannot bypass a tap cost. Ordinary tap modes preserve their
existing serialized shape.

Intrinsic entry-copy records preserve physical card identity separately from
copied program provenance. A copied triggered or activated ability records its
registered program identity; the resolving spell's generic fallback records
the originally announced physical spell. A pending copied-Aura attachment
choice retains the chosen replacement result and resumes without refreshing
the copy from its source.
Acquired entry-copy effects may serialize an optional `occurrence_id`, restricted
to entering-copy zone replacements. Alternative candidate effect IDs share this
identity; the applied-effect journal consumes the occurrence on acceptance or
decline. Historical effects omit the field and retain their serialized shape.
The internal `entry_copy_form` event value selects the immutable captured form
and gates its acquired copy abilities and other entry producers. Pending records
retain these values through save/load without exposing them in pilot packets.

Replacement effects with a mandatory alternative result may serialize an
optional `decline_label` for that second branch. It requires the existing
optional-replacement and alternative-operation fields, changes only the
projected label, and survives pending save/load. Historical effects omit this
field and retain their serialized values and default decline wording.

Resolution-created continuous effects may serialize `denied_keyword_grants`
as closed physical-object, logical-incarnation, and keyword triples. Each
triple must name a locked target and an ability-add operation in that effect.
These exclusions preserve a prohibited grant's absence across source departure
and save/load. Historical effects omit the field and retain their exact form;
current static prohibitions are recomputed from represented layer-6 sources.

The manifest pins engine, card-data, rules, compiler, CardProgram, capability,
semantic-handler, runtime-component, profile, and record-format identity as
applicable. Loading rejects internal disagreement before replay begins.

Private hand-entry schema two retains its haste and delayed sacrifice together
with the choice and selected move. Save and load preserve the selected hand
incarnation through any entry replacement. Unversioned hand-entry effects
retain their existing payloads.

Version-ten optional hybrid prices record their fixed symbol components and
seal the offered equivalent payment identifiers in the resolution choice.
The accepted identifier still requires the complete price to be payable.
Ordinary fixed costs keep their existing continuation shape.

## Land-entry payment validation

Current games record the version of the explicit land-entry payment check. An
unaffordable response is rejected in the original priority window. The player
can then submit a different land-play response while the land and the priority
capability remain available. A saved record without this version retains the
historical priority response and any replacement-order continuation for exact
replay. During live recovery the affected player can decline an unavailable
payment and order the remaining entry effects. The recovery choice leaves the
recorded pending state intact until the player submits it.

## Replay contract

Current records pin resolving discard provenance with
`discard_effect_origin_version: 1`. A resolving discard keeps the public
stack reference, effect kind and controller in its replacement continuation
and committed discard event. The record format and initial checkpoint
version must agree. Earlier checkpoints omit the version and retain the
original discard event shape.

New games also record `discard_event_journal_version: 1` in the initial
checkpoint and manifest format. The zone-move owner journals each committed
discard, including discards in otherwise unlogged simultaneous batches. It
records the affected seat, the actual destination after replacements, and the
resolving source when the public source is available. A concealed identity
stays in the restricted event. An explicit reveal can name the card without
exposing its subsequent hidden location. The same marker enables source
snapshots for hand inspection events and preserves their existing visibility.

Earlier v3 checkpoints omit this marker and retain their original event
sequence and journal fields during replay. Existing logs display the card and
source facts they recorded. A missing source stays unspecified. Unknown
versions, null, booleans, and mismatches between the manifest and checkpoint
reject the record.

Current records pin Ward discard option ordering with
`ward_discard_order_version: 1`. The private choice and its saved identities
share a stable order by current object reference. Earlier records preserve
their recorded ordering behavior. An already-issued choice retains its
sealed references when the game is loaded.


New records pin `ninjutsu_band_retention_version: 1`. The Ninja joins combat
as an individual attacker while the current unrelated attack bands retain
their members. A checkpoint without the marker keeps the recorded Ninjutsu
behavior and omits the marker on serialization. The manifest and checkpoint
must agree.

Current manifests also pin `combat_relationship_version` to `1`. The combat
checkpoint records `detached_blocker_ids` even when the list is empty. These
creatures retain their blocking role when the same physical card starts a new
attack and replaces its previous blocker row. Earlier checkpoints omit the
list and replay their original relationship behavior.

Native records use `command_replay`. Verification loads the exact initial
checkpoint and pinned semantic identity, then resubmits each accepted command
through the ordinary permission and rules boundary. It verifies the before hash,
normalized transition, RNG facts, after hash, and final authoritative state.
The first mismatch fails closed.

Rejected attempts remain in `decisions.jsonl`; they never become replay
commands. An unfinished or paused record verifies its accepted-command prefix.
A passing prefix proves deterministic reproduction of that prefix, not a
terminal game or strategic evidence.

Historical records retain their recorded compatibility semantics. New optional
fields use explicit versioned shapes, and absence preserves the older hash and
meaning where the schema allows it. A current runtime never silently recompiles
or reinterprets an old record as if it used current Oracle, rules, or
CardPrograms.

Current games pin `stack_resolution_authority_version: 1` in the checkpoint and
manifest. An intrinsic counter prohibition can authorize an empty resolution
only when the compiler proves the entire spell consists of that declaration.
Unresolved bodies in arbitrate-or-pause mode reach the ordinary arbiter
decision. When the arbiter supplies effects for an unregistered spell, the
accepted command and its continuation provide replay authority. The resolving
item has no registered program key. Historical absence retains the recorded
resolution behavior and provenance. Unknown versions, booleans, and manifest
disagreements reject before replay.

A suspected permanent stores `suspected_at` as its layer-six grant timestamp.
Its battlefield incarnation retains the designation through control changes,
phasing, and ability removal. The zone-change owner clears it when the
permanent leaves. Checkpoints omit the field for objects without the designation.

Current games pin `qualified_attack_facts_version: 2`. Declared-attack
occurrences carry versioned public attacker characteristics sealed after
declaration and before discovery. Pending triggers retain those facts across
later characteristic changes, source departure, save/load and replay.
Version two reads signed power and toughness from the full characteristic
evaluation. Version-one execution retains the historical numeric projection.
Both execution versions use the same version-one occurrence field layout.
Unmarked checkpoints replay with the earlier event contexts and hashes.
Unknown versions and Boolean versions are rejected.
The same execution marker enables a sealed `declared_attacker_snapshots`
collection containing public traits, attacker logical identities and declared
recipients. Qualified batch conditions count this collection rather than live
permanents. Their aggregation key records the actual recipient kind and
reference and permanent incarnation when grouping by player or planeswalker, independently from the
defending controller. Legacy unmarked checkpoints omit these additive facts.
Receiver-bound attack characteristic results reuse the sealed
`event_counter_recipient` reference and logical identity. A departed or new
incarnation is skipped at resolution; the observer's identity remains the
effect's source. Public quantity evaluation retains the trigger controller.

A resolution-created turn land mana trigger has a version-one journal record
with its own effect identity, resolving stack source, fixed land subtype,
mana symbol, Snow provenance, and cleanup duration. Save/load and command
replay use that record for both funding and immediate mana production.

Current games pin `spell_mana_counts_version: 1` in the initial checkpoint.
Each original cast stores an optional version-one `mana_spent_counts` stack
fact with its physical/logical incarnation and exact concrete WUBRGC amounts.
It is separate from casting decisions and the distinct-color set; spell copies
omit it. A checkpoint without the execution marker retains historical
no-count casting, so later replay does not add payment fields to its hashes.
The decoder rejects malformed versions, Boolean counts and copy-owned facts.

Current games pin `unearth_leave_replacement_version: 1` in the initial
checkpoint and record manifest. A later battlefield departure includes the
incarnation's Unearth replacement in the ordinary replacement choice. Unmarked
checkpoints use the historical Unearth priority and omit the marker from state
hashes.

The `committed_library_search_version: 1` marker preserves committed search
publication in current coordinated land searches. It appears in the checkpoint
and manifest. Unmarked records retain their historical search publication and
omit the marker from state hashes.

Current games pin `ability_source_information_version: 2`. As in version one,
nonmana activations capture their original source before costs, and triggered
abilities capture their source when created, including abilities without
targets. The targeting-source binding follows current characteristics while
that incarnation occupies its expected public zone. The zone transition owner
captures its immediate departure information.

Version two also records the original tap status on supported intervening-if
triggers. An untapped draw-step trigger checks its original incarnation on
resolution or uses the tap status captured when it left the battlefield.
Version-one records retain their previous resolution behavior on replay.
An absent marker retains historical targeted-only capture.

`cast_face_offers_version: 2` binds a cast Omen's chosen alternative face
in a version-one stack context. The binding is also carried by stack copies.
Successful Omen resolution prepares the owner-library move through the
ordinary destination replacement owner, then shuffles that library once. A
spell copy ceases to exist during stabilization. Countered spells and spells
with all targets illegal use the ordinary counter destination. Rules queries
and projections use the card's normal face outside the stack. Prospective
casting queries use the selected face.

Versions one and two enable Adventure alternative-face offers and their
intrinsic resolution lifecycle. A resolving Adventure moves to exile and
grants its resolving controller a normal-face permission bound to that exile
incarnation. Countered spells and spell copies gain no permission. Version one
replays its original Omen resolution under matching runtime provenance.
Records with an absent marker retain
their earlier face offers and resolution. The decoder rejects Boolean and
unknown versions.

The independent `split_permanent_face_values_version: 1` marker binds the
current battlefield mana value and colors for a shared-type split permanent
with one active face. Initial checkpoint and manifest must agree. Records
without the marker replay with their original split permanent values.
Version two also binds the shared-type split door lifecycle. A current
battlefield object stores its ordered door identities and unlocked designations.
Paid unlock offers bind one door to the current incarnation. A copied form
stores both copiable door definitions separately from these designations.
Version-one records use their single active-face characteristic view.

Current runtime-trust provenance also identifies a core permanent-spell copy's
empty resolution through its pinned spell record. It retains the copy-specific
fallback kind and original Oracle identity, independently of whether the
original spell is still on the stack. Records without runtime-trust metadata
retain their earlier fallback-lookup behavior. This does not admit an
unsupported copy-producing card or alter copied casting decisions.

A spell with divided damage records `announced_damage_allocation` in
its stack context. The version-one value stores the positive `shares` array
in target slot order, or an empty array for a legal cast with no targets.
Version two also stores the nonnegative `total` sealed at cast announcement.
An amount derived from the battlefield uses that sealed value at resolution.
Spell copies preserve the total and array. Resolution skips the share for each illegal
target slot. A pending replacement decision retains the surviving recipients,
their assigned shares, and the damage event identities for resumption.

An event-bound spell-copy trigger stores an optional `event_spell_copy_source`
version-one context containing the original stack item, logical incarnation,
copiable characteristics, target schema and departure flag. Live references
read current spell choices; departure updates both placed and waiting trigger
occurrences before removal. The copy choice continuation retains the same
reference so load and replay cannot substitute a returned card. Execution
progress is excluded from the copied snapshot. Existing targeted-copy records
omit this context and retain their earlier behavior.

Paid-mana result instructions retain a closed threshold and an original-spell
mana-unit reference. The bound count and selected branch use the existing
resolution continuation; private Scry still uses its ordinary principal-scoped
selection frame. An optional `target_controller_information_lki` context book
stores version-one physical identity, zone-change counter and departure
controller only for a represented target-information reference. Loading keeps
that original incarnation; re-entry does not replace it. Earlier records omit
the book, and earlier resolution-condition schemas keep their payloads.

A controller-reading entry trigger retains `card_object_id` with the original
`card_object_identity`. If that permanent leaves before resolution, the
canonical departure owner records `occurrence_controller_information_lki`
for the stacked or queued trigger. A returning permanent has a new identity.
Graveyard-trigger damage reads the previous controller already recorded in
the departure occurrence.

Scalar amount schema eight represents a committed cast spell's mana value.
Its origin and `mana_value` characteristic are closed, and it reads the
original normalized cast context rather than a current zone object or casting
payment. A declared scalar cache also binds that cast's incarnation, stack
reference, caster and value. The reader requires existing complete cast-event
facts and adds no checkpoint or event fields. Scalar schemas one through seven
retain their exact payloads.

The `paid_sacrifice_mana_value` stack context holds the version-one
incarnation and effective mana value recorded for a fixed sacrifice at cast
commit. The original spell verifies the incarnation against its paid-cost
objects. A spell copy carries the sealed context without a second payment.
Earlier scalar and paid-cost encodings keep their existing fields.

Activation-condition schema two contains a closed `fixed_public_state` kind
and its existing typed condition payload. Source names participate only in
compilation; replay uses the pinned predicate rather than reparsing Oracle.
Legacy activation condition fields and fixed-mana payloads keep their original
forms. The new discriminator adds no game-state or event-history fields.

`turn_history.first_life_gain_history_version` enables one first-positive-gain
fact per gaining seat and turn. The journal records committed occurrences,
including gains offset by simultaneous life loss. Turn rollover clears the
facts and retains the mode. The manifest binds the mode to the initial
checkpoint, and historical absence preserves the earlier event history.

The first-gain and damage-life modes are independently pinned.

Public-condition schema eight stores one closed `history_query` and a
nonnegative count or amount threshold. Its version-one query identifies the
typed event, principal relation, card-type filters and reduction. It reads the
existing current-turn history; it adds no presentation-log dependency or new
event fields. Departure and graveyard-arrival queries require their existing
history-mode markers. An absent mode is unavailable rather than a known zero.
Condition schemas one through seven retain their original serialized shapes.

History-query schema two adds a closed origin selector and permits card-type
filters on graveyard arrivals. Complete facts require additive
`turn_history.spell_origin_history_version` and
`turn_history.graveyard_type_history_version` markers, each one when enabled.
New games enable them; rollover and reset preserve them. The record manifest
binds their versions to the initial checkpoint. Historical absence omits cast
origins and retains empty arrival types, so replay adds no previously absent
facts. Missing modes cannot establish a qualified zero-history condition.

New games pin `turn_history.spell_color_history_version: 1` in the
checkpoint and format provenance. Each committed spell cast stores its
effective colors in WUBRG order alongside the caster and spell
incarnation. An empty array records a colorless cast. Turn rollover
clears the facts and retains the mode. A historical checkpoint with the
mode absent keeps the earlier event fields and hashes when replayed.
A missing as-cast fact leaves the blue-spell price unavailable.

The optional `turn_history.creature_spell_counter_history_version` is
`1` in new games and is mirrored in format provenance. An actual
creature spell counter records the caster, cast incarnation and source
controller before the existing zone-change processing. The counter
source controller survives a payment choice by a different player.
Turn rollover clears the facts and retains this mode. Earlier records
omit it and continue to reproduce their original hashes.

For fixed opponent-history prices, the serialized condition schema pins
the opponent relation. Version four reads qualifying actions from before
an opponent left the game under CR 800.4i. Version three retains its
live-opponent evaluation in saved records.

`turn_history.spell_mana_history_version` enables complete current-turn spell
payment facts when set to one. Each `spell_mana_spent` fact stores its player
and positive actual paid amount. Reset clears the facts while preserving the
mode; historical absence omits it and adds no new facts during replay. The
manifest binds this mode to the initial checkpoint. Expend occurrences retain
an immutable player and before/after payment totals; later spending cannot
change a queued crossing.


`turn_history.land_play_history_version` enables the complete current-turn
land-play facts when set to one and is mirrored in format provenance. A
committed play records its acting seat and the land incarnation. Turn reset
clears the facts and preserves the mode. A historical checkpoint without
this mode records no additional land-play facts during replay.

The version-one `qualified_spell_cast_number` event condition stores one
closed spell-history query and a fixed positive equality threshold. It locates
the exact committed cast incarnation in the existing current-turn journal and
uses only the matching prefix through that occurrence. Later casts therefore
preserve the queued event's ordinal during replay and any intervening-if
recheck. It adds no fields to historical cast events or checkpoints. Earlier
unqualified spell-number conditions keep their serialized form.

`turn_history.spell_cast_value_history_version` enables committed as-cast mana
values when set to one. The version is included in format provenance. Each
cast records its announced mana value in the existing amount field and keeps
the casting seat and spell incarnation. A stack copy records no cast entry.
Turn reset preserves the mode. Historical records without this version retain
their original cast entries and cannot supply a mana-value sum.

Fixed event-player damage reuses the existing damage instruction and sealed
context player references. Its distinct capability identifies the closed
source/recipient binding; it adds no checkpoint fields or projected target
choice. Pending frames retain their original event player after source
departure and through save/load.

Upkeep-relative control history is one such additive boundary. New records pin
its version in both the initial checkpoint and manifest; records without the
marker remain in the historical no-history mode so later replay does not add
control-acquisition or upkeep timestamps that were absent from their command
hashes.

Custody-history version two also binds resolution-created control to the
continuous-effect journal. Initial custody is retained separately from card
ownership. Source-bound grants carry the original source incarnation and a
continuity snapshot; represented pending abilities retain their earlier
snapshot and resolution-start timestamp. `source_continuity` is omitted from
card payloads until needed. Version one and absent-marker states retain their
earlier control path; the new fixed-control capability requires version two.

Tapped-source characteristic changes also use the retained source incarnation
and continuity snapshot. Their locked effects carry `duration_source` and
`duration_history` in the same journal as other characteristic changes.
An ended interval is removed during stabilization. Pending abilities and
committed effects retain their respective continuity across save and load.

The optional `resolution_source_untap_restraint` journal record retains the
original source's tap interval and the subject incarnations selected by its
tap instruction. The untap plan uses those identities and current controllers.
Each pending untap choice retains the plan from before any selected untaps.

The optional `soulbond_pairs` array retains version-one pair identities,
both exact object incarnations, their original controller, and control/phase
continuity snapshots. It is absent until a pair is first committed, preserving
historical hashes. A used relationship book can become an empty array; loading
it preserves that distinction from absence. The decoder rejects duplicate
pair identities, overlapping members, unknown fields and malformed versions.
Principal projections expose only the current public counterpart reference as
`paired_with` on battlefield objects; internal pair and incarnation identities
remain authoritative record data.

Composite quoted children use stable `:quote:<slot>` suffixes within the
ordinary granted ability identity. Each child keeps its own semantic key and
activation cost; the parent stores a closed characteristic modifier and the
existing attachment or public-query target. Single-quote identities retain
their historical form. Version-two basic-type addition payloads add an explicit
schema version for the controller's nontoken-creature scope; version-one
land-only payloads retain their exact fields.

A distinct version-two type-replacement handler stores the existing closed
type/color/ability modifier for a single attachment. It uses standard type
operations and independently bound quoted child identities, with no new
GameState field. Version-one composite handlers keep their prior identity and
schema. Correlated subtype cleanup derives from the pinned type vocabulary;
subtypes and supertypes remain separate characteristics.

Layer-six source participation is derived from the current canonical effect
order. Its candidate-source metadata and read-frame caches are not GameState,
checkpoint or projection fields. Replay recomputes them from the same source,
timestamps, modifiers and semantic programs.

The version-four public-state fact codec also admits `source_renowned`, with a
fixed threshold of one and no parameter. Evaluation reads the existing
noncopiable renowned designation rather than counter count. The condition adds
no new per-card state or replay mutation. Explicit graveyard typed-grant
programs retain their source zone and independently registered handler identity;
their granted child retains its battlefield activity and recipient identity.

Granted activated-ability fragments retain their historical version-one,
version-two and Crew version-three payloads. Version four uses the version-two
field set with a closed canonical fixed-output mana spending restriction;
it admits no Crew threshold or additional spending result. The stored
restriction survives grant removal through the ordinary produced-mana
provenance records. Unknown fields, malformed restriction encodings and
unsupported versions reject during decoding.

Resolution-created declaration rules retain their legacy locked-object payload
when they apply to explicit target or source incarnations. Live creature-group
rules use an additive `schema_version: 2` payload with `live_query` and an empty
`locked_objects` list. The query contains any bound controller identity and
public predicate; save/load preserves empty groups so later entrants can match.
The decoder accepts the legacy shape and the exact version-two shape, rejecting
unknown fields, malformed queries, or mixed live and locked recipients. Both
shapes expire through the same continuous-effect cleanup owner.

The supported Gift spells record a version-one optional recipient in
stack context. Copies carry the original recipient choice. The tapped Fish
variant rebinds its exact target domain from that retained choice. The resolved
player hexproof grant uses version two of the player turn-rule journal entry
with a fixed player identity. All-player grants retain their version-one
encoding. The private card draw uses the existing draw continuation and
visibility rules.

A resolved Defender permission uses declaration-rule schema five and a
typed `permission` field. It carries either one locked battlefield
incarnation or a live public creature query with an empty locked list.
Its duration expires at end of turn. Older rule schemas and temporary
Defender instruction schema three retain their replay encodings.

The first-main-phase paid Mill stores its fixed price and its committed
public card identities in the existing optional payment frame. It passes
the same identities into the following selection frame only after payment.
Public destinations, zone changes, and the decoding of both stages survive
save and load.

Version-five linked reanimation adds the `exile_on_leave` rider. The
`resolution_linked_departure_exile` journal record retains the source and one
battlefield incarnation until that object changes zones. Its ordinary
replacement applies to destinations other than exile. The one-shot delayed
trigger retains its own source and subject independently. Version-four
reanimation decodes its original Haste and scheduled departure fields.

A fixed target color instruction uses schema fourteen. Its existing layer-five
journal entry locks one object across the stack and battlefield. A permanent
spell and the permanent it becomes retain the same locked identity. Cleanup
expires end-of-turn entries, and a new zone incarnation ends that object's
entry. These entries affect current characteristics independently of copiable
values.

A resolved attack-if-able or all-able-blocker requirement uses the additive exact
`schema_version: 3` shape. Its `requirement` field replaces `restriction` and
contains the historical self-scoped typed requirement payload. It locks exactly
one battlefield incarnation and has no `live_query`. Unknown fields, mixed
restriction and requirement payloads, other requirement kinds and malformed
versions reject. It shares the same until-end-of-turn duration, cleanup,
rollback and replay owner as the older forms.
An attack-if-able entry contributes to each declare-attackers step during its
turn, respects attack restrictions and optional costs, and leaves the defender
choice to the attacking controller. Source departure does not end the entry;
a new incarnation of the recipient does not inherit it.

Resolved Detain uses `schema_version: 4` and `forbid_activations: true` on a
locked attack-and-block prohibition. `expires_on_next_turn_of` binds the entry
to the resolving controller. The decoder requires that scope and duration,
and the shared journal restores all three restrictions together.

An optional source untap uses a version-one owned continuation inside the
pending decision. It retains the physical turn and step, immutable participation
plan, public battlefield incarnations, available subjects, and held trigger
snapshots. Reload reissues the controller's capability. An empty selection
declines every optional untap; a stale or malformed continuation fails before
the step commits. Completing the choice preserves held triggers and commits
the selected physical untap set once before advancing to upkeep.

Current checkpoints declare `phasing_lifecycle_version` 2. A phased-out
permanent retains the controller at phase-out, its attachment incarnation or
player when applicable, and whether it follows a phased-out host. Direct
returns also retain whether the ordinary turn rotation crossed a departed
controller's seat. The untap owner commits one simultaneous status batch before
day and night or untap choices. Reloading a timestamp choice during untap
resumes after that batch. Version two excludes phased-out battlefield sources
from new trigger discovery using their status at the occurrence. Announced
triggers still resolve. Version one keeps its historical trigger discovery.
Checkpoints without the version retain their previous untap behavior and
state encoding.

Fixed selection limits use an `untap_selection` version-one continuation in the
same decision kind. It retains the scoped plan, effective public battlefield
snapshot, physical step, and held triggers. Strict canonical comparison rejects
stale identities, control, counters, types, ability presence, or source state
before committing any untap attempt. Reference-array forms expose cumulative
`subset_maxima`, mandatory `maximal_refs`, and distinctness. Historical optional
continuations retain their original shape without an empty limit field.

The closed `state_based_zone_change` replacement continuation retains the
public state-based frame and zone selections, with a separate
`state_based_destruction_selections` array for preceding destruction choices.
Reload resumes both domains before any state-based batch mutation. Wrong
principals, stale frames, missing fields and a batch from the wrong event
domain fail closed. The older `state_based_destruction` payload keeps its
original keys and omits the new array. Runtime trust identity distinguishes
the corrected execution from earlier records.

New state-based frames include the physical `turn_order` and live
`active_seats`. The retained `active_player` may be a departed physical seat;
the replacement batch must still contain exactly the live APNAP rotation.
Resume compares the turn identity, participant context and public frame with
current state. Closed historical frames without the two seat arrays retain
their original live-anchor constraint and cannot authorize an unknown anchor
or a changed participant batch.

Current games carry `legend_rule_choice_version: 1` in checkpoints and format
provenance. A `state.legend` decision uses the closed
`selection.nontarget.legend-batch.v1` continuation to collect every keep choice
in live APNAP order before the simultaneous state-based batch moves any
permanent. A player with several conflicts chooses the order of their own
groups. Later participants see earlier public keeps. The immutable plan binds
physical and logical identities, current names and controllers, the retained
turn anchor and surviving participants to the captured public frame.

Once all keeps are collected, saved destruction, destination-replacement and
physical-ordering continuations retain the completed plan in their public
state-based frame as `legend_choices`. Scoped resume restores that plan; reload and
submission must match the current public frame before the existing zone owner
commits the full batch. Departures invalidate the old choice authority and
recompute surviving conflicts. Historical absence retains the original
single-group choice and replay behavior; an explicit current mode cannot be
paired with historical format provenance.

Control-instruction execution is also bound to the existing runtime-trust
identity. Correcting a same-controller instruction does not rename its readable
descriptor or reset the control-history marker. Records pinned to the prior
execution identity are rejected before commands run; successful decoding is not
evidence that their earlier combat and acquisition results are preserved.

Battlefield-departure look-back history has an additive
`turn_history.departure_history_version` marker. New games set it to one;
the record format binds the same version to the initial checkpoint. Absence
preserves the older journal's event hashes and makes departure predicates
unavailable rather than treating the incomplete history as known empty.
Turn rollover and checkpoint hydration preserve the chosen mode. A historical
record with incompatible runtime trust provenance is explicitly rejected,
not silently recompiled with new predicates.

Attached untap restraints use version-one typed ability fragments with a
closed mode and permanent-type subject. Current giver presence and attachment
determine their applicability. They add no GameState journal or record marker;
ordinary trusted program registration reproduces step and direct-cost checks.
The existing untap-step descriptor does not admit the new internal any-turn
participation relation.

Fresh games set `turn_history.venture_history_version` to one and bind it in
the record manifest. A successful room entry records the first Venture by
that player in the current actual turn. Rollover clears those facts and
preserves the marker. An absent marker preserves older journal bytes.

Player-attached characteristic contexts contain a derived enchanted-player
identity read from the current reciprocal attachment. The fixed descriptor
contains no player ID, and no additional GameState field or journal is stored.
Giver-owned attack requirements use a closed version-one fragment. Attached
activation prohibitions add a version-two fragment carrying the attached
relation; version one retains exactly its prior version and scope fields.
Newly generated battlefield triggers serialize the existing current-component
coverage marker. Previously serialized unmarked programs retain their explicit
coverage and the ordinary runtime-trust admission contract.

Disjoint absent-keyword grants use a distinct version-one runtime descriptor
with the existing object-query and keyword-list shapes. Its capability is
required independently during binding. Earlier keyword-grant descriptors keep
their identity and decoding behavior, and the new admission adds no GameState
field or journal.

Characteristic quantity schema six adds an explicit keyword-layer battlefield
count. Its existing scope, predicate and exclusion fields retain their meaning;
the serialized reduction is the fixed object-count mode. Earlier versions keep
their original fields and earlier evaluation boundary. The version supplies no
new GameState field and cannot encode a hidden-zone keyword count or a
count-controlled same-layer ability grant. See
[ADR 0126](../adr/0126-keyword-layer-characteristic-quantities.md).

Bound static declaration rules use a version-one typed fragment containing a
closed relative receiver selector, public giver condition and intrinsic rule
children. Giver and receiver references are derived from current state during
declaration queries. They add no GameState field or resolution journal. The
older characteristic-grant and conditional schema-six descriptors keep their
serialized forms and ordinary historical admission behavior.

Tap-state events use an additive `tap_state_event_version` marker. New games
pin its version in checkpoint and record format. Absence preserves historical
untap-step event contexts and does not emit the expanded tap-state vocabulary.
Current replay requires the marker and runtime trust provenance to agree;
readable descriptors do not independently establish historical execution.
Records pinned to the prior runtime trust identity are explicitly rejected by
the existing manifest-provenance check rather than silently reinterpreted.

Fresh games record the optional version-one
`effect_destruction_replacement_version` field. The existing replacement
continuation retains event-bound destruction selections separately from their
destination scope when reconstructing the batch. Damage clearing commits only
after the movement preflight succeeds. An absent version preserves the
historical selection and commit order.

The `saga_intrinsic_ability_version` binds Saga entry and turn actions to the
initial checkpoint. Version one uses chapter-aware Saga entry. Version two
also evaluates granted Read Ahead and checks its chapter timing throughout
the entry turn. Records without the field retain their historical Saga
behavior.

The version-one rad trigger marker, `rad_trigger_version`, appears in both
the initial checkpoint state and the record format. It enables radiation at
the active player's precombat main phase. Historical records omit the marker
and keep passive rad counters through replay. A present null, boolean,
unknown version, or disagreement between the two locations rejects the record.

The controlled-creature Addendum uses the existing main-phase cast fact and
seals public creature references and their zone incarnations at resolution.
A counter replacement choice retains the later vigilance instruction with
the original cohort. The existing continuous-effect journal tracks the
resulting protection through cleanup.

Fresh games record the version-one `counter_quantity_provenance_version` field.
Counter replacement continuations preserve whether a positive quantity
replacement has changed the placement's origin for effect-only matching.
Records with the field absent retain the historical matching behavior.

The version-one `permanent_counter_receipt_history_version` binds the initial
checkpoint to current-turn counter receipt history. Committed placements and
entry counters record one receipt per receiving battlefield incarnation. A
receipt remains valid after counter removal and the next turn starts a new
journal. Earlier records keep their original placement history.

An Endure counter-payment continuation records `effect_generated=false` in
its intent identity. Resume checks the choosing controller, source
incarnation and amount against the parent stack ability. Ordinary counter
placement intents encode effect provenance by omission.

Resolving exile scans record each public incarnation as it arrives in exile.
The first-nonland scan uses version-two progress with `scan: first_nonland`.
Discover keeps its version-one progress and printed mana-value limit. The
current resolving stack item, candidate identity and offered options bind
the cast and its payment-replacement continuation.
The instant-or-sorcery scan uses version-three progress to retain its supplying
library owner independently from the casting controller. Cleanup retains the
same public exile identities and returns unused cards to that supplier.

Version-four fixed-top progress binds the chosen exile incarnation, its
supplying player and its free or paid casting mode. The enclosing choice
retains the unconsumed public results and the current option fingerprint.
Unused cards remain exiled when the resolving instruction ends.

Regeneration shields use the same additive compatibility rule. A positive
`CardInstance.regeneration_shields` value is authoritative public
logical-object state; zero is omitted so historical Game Record v3 card payloads
retain their byte representation and hashes. Cleanup and any zone change that
creates a new object clear the value.

Turn-bound combat prevention scopes can carry `source_power_max`. Damage
preparation reads the effective power of current battlefield creatures and seals
eligible logical identities in the replacement predicate. A scope omits this
field when it has no power restriction, preserving older record payloads.

A combat prevention scope can store the logical object identity of its exempt
target. The shield compares incoming damage against that saved identity. A
creature that leaves and returns has a new identity and is subject to the
existing shield. The older scope encoding omits this optional field.

Version-three cast-X damage amounts store the fixed bonus alongside the unit
coefficient. They read the original announced stack X. The same-target
self-replacement selects one result before damage is proposed, leaving the
original mana payment and both earlier amount encodings intact.

Proliferate instructions with `proliferate_order_version` value 1 order the
eligible battlefield references lexicographically and append eligible players
in seat order. Both the offered choices and the saved continuation use that
order. Earlier unmarked instructions retain their historical choice ordering.

## Lifecycle and atomicity

Lifecycle values are `created`, `in_progress`, `paused`, `complete`, `aborted`,
and `corrupt`. A pause has a structured reason. An administrative browser stop
does not add a synthetic game command or advance state; resume may clear only
that administrative reason.

An accepted command may carry `priority_window_holds`, the server's snapshot
of the pilots' priority hold settings for that command. Replay restores those
settings when scheduling priority windows. Older commands with no settings
use their recorded game's original advancement behavior.

Commands for a consented loop may carry a versioned `shortcut_priority` scope
for the seats and new stack items covered by that iteration. Replay applies
these passes through native priority and keeps all resolution events. Version
2 binds a demonstrated pass order to the exact public activation or
trigger-target decision, its announced targets, the preceding event, and the
underlying stack. It can also name the next observed mana
activation when the same source remains available after resolution.
Observed activation playback can use one rollback snapshot for the repeat.
A rejected activation or new payment choice restores the repeat before ordinary
execution is tried. The journal records successful native commands and their
usual replay checks. Version 3 binds consented passes to the same public
physical card cast from its owner's graveyard. The native cast, resolution,
and turn-history facts retain their usual command verification. Priority-scope
version 4 can bind the single follow-up graveyard cast offer after the
demonstrated sacrifice. It checks the payment and zone change and grants
a fresh native offer for that card. Priority-scope version 5 can also bind
the exact next mana activation after the spell resolves to the battlefield,
when another full repeat is already approved.
Priority-scope version 6 records a native pass at an already announced public
trigger. It binds the exact stack object, its source, announced targets, and
consented pass order. Replay verifies the live priority boundary before applying
the remaining passes.
Priority-scope version 7 follows a demonstrated mana activation with one exact
public activation offer. The engine checks the committed mana event and the
next activation's current legality before issuing that offer. Each activation
keeps its own command and replay check.
Priority-scope version 8 records the consented passes after a native public
trigger order. Replay checks that the order produces the recorded top trigger
and lower stack. A new target or mode choice retains its ordinary decision.
Priority-scope version 9 records the consented passes after a fixed land-untap
choice. Replay checks the exact resolving choice and the public trigger that
will be on top after it finishes.

A compact damage loop records its approved full repeats as one
`loop_shortcut` command with `consented_loop` execution. The row binds the
source objects, ordered targets, each seat's consent, and the state hashes
around the full repeats. A hold within the next repeat appends ordinary
commands up to the selected priority window. Replay verifies the compact
prefix and those commands in order.

Compact blink version 8 binds the ordered native actions and each seat's
consent. It runs the first and final repeats through the native engine. For
the intervening repeats it projects the verified mana gain, new card
incarnations, pair identity, and public turn facts. Active programs outside the
closed payment, untap, and pairing pattern use ordinary repeat execution.

Compact counter-and-token version 9 runs native repeats before and after the
projected interval. It preserves the created token identities, counter totals,
public turn facts, and the next announced trigger. The compact path requires
the engine to verify that no active observer can change the growing resources.
The summary event reserves the native event-number range so the following
triggers retain their native occurrence identities.

Compact extra-combat version 10 binds the combat step for each witnessed
action. It runs the first and final combats through native rules. The
projected interval preserves public damage, lifelink, combat identities,
temporary keyword grants and turn facts. An active blocker or observer outside
the verified combat rules uses ordinary repeat execution. Holds inside the
next combat are recorded as ordinary commands after the compact prefix.

Compact mill version 11 binds the public trigger permutation and ballots. It
runs the first and final repeats through the native engine. When the command
starts at an optional trigger choice, the engine regenerates that choice from
the new stack object after projection. The intervening
mills preserve the library order, public zone changes, triggered stack objects,
and turn facts. For mixed libraries, the engine rebuilds each trigger's public
characteristics and graveyard arrival facts from the revealed card. Eligibility
is checked after consent. If only a prefix can be compacted, the record stores
its `committed_repeats` alongside the original ballots. The rest runs through
the native engine, which stops at any changed decision and retains cards
already made public.
Later Codex holds are checked after the preceding repeats commit and before the
next mill can reveal a card. If the named action is unavailable, the shortcut
continues. Later compact commands record `prior_repeats` to preserve the same
per-seat repeat bounds across that priority check.

Compact sacrifice-token version 12 binds the two demonstrated token roles,
the target, the ordered passes, and the ballots. The first and final repeats
run natively. The closed interval preserves each consumed token's retirement,
each replacement's identity, and the queued abilities and turn facts. A
changed effect or additional observer returns execution to native rules.
For automatic payment, the witness also binds the Treasure spent by the
previous activation. The next activation must use its demonstrated replacement.

Compact linked-spell version 13 binds the exiled card's original incarnation,
the mana abilities, the ordered passes, and each opponent's ballot. The native
engine runs the first and final repeats. The closed interval preserves copy
identities and updates the cast history. Holds at either stack window use
ordinary commands after the compact record.
An alternating payment uses a two-cast repeat and stores the second mana gain
in `next_gain`. The native allocator verifies the payment of each projected
cast against its public mana pool.

Compact counter-recharge version 14 binds the two priority rounds, the source
that spends counters, and each seat's approved repeat count. The rules engine
runs the first and last repeats. It projects the intervening life totals and
turn facts only when the active rules prove the same nonlethal result. A named
hold starts a native partial repeat after the approved prefix.

Compact life-exchange version 15 binds the alternating life-loss and life-gain
triggers through their witnessed priority passes and target choice. A closed
interval preserves each life and crime fact and the resulting stack identity.
It stops below the lethal boundary. A repeat can begin at the pending target
choice when the demonstration includes automatically passed priority windows.
In that case the record binds the target before the two priority rounds and
reopens the next target choice through the native targeting owner. Named holds
within the next repeat use native priority.

Compact draw-and-damage version 16 binds the witnessed damage and draw
triggers, their choices, the two priority rounds, and the approved count.
The server verifies the rules scope after consent and runs the first and last
repeats through native rules. The interval keeps exact hand order, draw and
damage facts, stack identities, and the next target selection. Its shared trace
contains only the draw count and damage. Card identities remain in the drawing
seat's private trace. A named hold opens the actual priority window in the
next repeat. After a declined intervention, a later compact command records
how many repeats already ran and binds its next interval to the updated
ballots. If the closed rules scope ends within the approved interval, the
compact command records the number of repeats it committed. The remaining
repeats run through native rules with their own command and replay checks.

Compact paid ability-copy version 17 binds the activated mana source, the
observed payment and three priority rounds, and each seat's approved count.
The priority rounds include pass-only decisions witnessed in the opportunity
journal. The first and last repeats run through native rules. The intervening repeats
add the verified mana gain only when the repeated payment and its observers
have a closed rules scope. A named hold enters the next repeat through native
priority.

Compact hand recast version 18 binds two public casts, their selected return
modes and targets, and the four priority rounds. It runs the first and last
repeats through native rules. A closed interval preserves the two physical
cards, their new incarnations and timestamps, the cast-name ledger, turn
facts, and net mana. A named hold reopens the corresponding return or spell
through native priority.

Compact extra-turn copy version 19 binds the original spell, the copy
activation, the retained target, and both priority rounds. It verifies the
ordinary mana allocator for every projected payment. The interval preserves
copy identities and timestamps and queues the new turns in native order.
The original spell stays on the stack, and play remains in the current phase.

Compact spell-copy tokens version 20 binds the original spell, the chosen
copy target, and the two priority rounds. It runs the first and last
repeats through native rules. In a closed interval, intermediate copies
retain the resulting spell and token identities, the next targeted trigger,
and each token's end-step cleanup. The original spell remains on the stack.
Version 21 covers a demonstration that copies the creature that produced the
current trigger. The record binds the first creature at the starting
boundary. Subsequent repeats select the next trigger's actual source and
preserve which previous object each token copied.

Compact extra-turn version 22 binds the observed relative turn steps, their
priority windows, the physical card returned to the top, and the approved
repeat count. Native opening and closing turns verify the same rule results
and clock strides. The record advances the intervening turn, entry, and draw
journals only inside the closed rules scope. Draw identities stay in the
drawing seat's private trace. A deferred intervention resumes at a native
priority window after the approved prefix. Any later compact segment records
`prior_repeats` so the updated vote counts apply to the correct suffix.

Compact blink-and-damage version 23 includes a fixed public creature-entry
damage trigger in the witnessed mana blink loop. The verifier requires the
exact damage source, opponents, and amounts, and checks the native opening and
closing repeats. The middle projects nonlethal life changes and their turn
history along with the mana and returned permanent. Named holds still reopen
the actual trigger priority window. The browser plays back mana and each
opponent's life total together.

Compact token-and-damage version 24 uses the same entry-damage proof with a
token-copy loop. Trigger ordering can bind a generated copy to its original
public source role. Replay resolves that role to the fresh token in each
native repeat, and rejects ambiguous matches. The middle projects the token
identities, cleanup triggers, nonlethal life changes, and their turn history.
The browser plays back token arrivals and life changes together.

Compact graveyard recast version 25 records an approved sacrifice and recast
with no net mana change. Native opening and closing repeats check the same
physical permanent and recurring price. Once the intervening rules scope is
proved, the record advances the card's zone incarnations, cast counts, and
turn-history facts together. A named response reopens the next cast on the
ordinary stack.

Compact mana version 26 covers a fixed tap-mana ability paired with a
demonstrated self-untap on the same permanent. If the untap requires placing a
counter, native placement must resolve to zero without a replacement choice.
The loop checks both native edges, establishes that ambient rules cannot
change the recurring price, and projects the mana pool and current reversible
activation window. A named hold leaves the next untap on the ordinary stack.

Version 4 records an approved token-loop prefix. It stores the demonstrated
native actions, the repeat limit, and the opponents' ballots. Replay verifies
the rules envelope and runs one native witness before reproducing the public
tokens, their bound cleanup, and their turn-history facts. Priority stops
within the next repeat use ordinary commands following the compact row.

Version 5 omits intermediate priority menus within an approved lethal damage
prefix. The native engine still owns each elimination and state-based choice.
When ordinary priority returns, it offers the full legal action catalog.

Version 6 reuses a completed damage-loop witness from the same turn. The
compiler checks its physical sources, activation prices, and public history
fields against the current board. Each span retains the normal replacement,
observer, and state-based proofs. The verifier repeats these checks from the
recorded starting state.

Version 7 certifies the nonlethal prefix and the physical setup for the
terminal hit together. The native damage resolver receives the source and
recipient snapshots from immediately before the terminal hit. The native
engine owns the damage result, departures, and player elimination.

New checkpoints pin `priority_special_actions_version` in their game config.
An otherwise empty priority window stays open when the action catalog offers a
special action such as suspend or turning a face-down permanent face up. Older
checkpoints without that field replay with their original empty-window rule.

The record writer commits the checkpoint and journals before publishing the
manifest. A verified journal can append its new rows inside the server's save
transaction. An active checkpoint can record `opportunity_journal_rows` in place
of inline priority history. Loading restores the rows from `opportunities.jsonl`
and verifies the reconstructed state hash. Completed records and standalone
exports include the priority history inline.
On Windows, the writer briefly retries sharing, lock, and access-denied
errors during recovery-directory renames. A blocked commit keeps the recovery
directory available for rollback.

The recovery directory preserves the original file lengths and any replaced
files until the save finishes. An interrupted save restores that revision before
the game loads, even when a new server process opens the record. The server
acknowledges an accepted move after the save commits. For terminal shortcuts,
the optional review and privacy audit can finish after publication. A pending
marker belongs to the same durable transaction. On restart the current
compatible runtime rebuilds only marked reviews from their committed records. Integrity verification
checks that the manifest, journals, hashes, continuations, and source identity
agree.

## Privacy and derived artifacts

The directory is private operator state, not a pilot, browser, or spectator
API. Checkpoints and journals may contain hidden zones, authoritative object
identity, private choices, or provider audit data. Clients receive only
principal projections. Complete public history is read through the serialized
actor and filtered to a compact spectator-safe event shape.

`review.json`, `review.md`, benchmarks, and hidden-information audits are
derived. They may be reconstructed from the canonical record and must never be
used as replay inputs or edited to change game truth. Provider identity and
usage remain configured, reported, observed, or verified facts; unavailable
values remain unknown rather than estimated as observations.

Derived semantic coverage accepts only current typed preflight and semantic
trust evidence. Activation telemetry joins each recorded ability identity to
the typed activated-ability catalog. Review construction does not infer either
claim from Oracle prose or punctuation, and missing typed evidence remains
unresolved.

## Legacy migration

Legacy snapshot records that lack accepted command payloads cannot be promoted
to honest command replay. Migration uses an explicit `legacy_snapshot` mode,
preserves unavailable decision facts as unavailable, and verifies snapshot
integrity only. It does not convert a historical smoke artifact into rules,
deck, or matchup evidence.

## Commands

```powershell
.\.venv\Scripts\python.exe simctl.py replay run/game `
  --db data/scryfall-current.sqlite3 --verify
.\.venv\Scripts\python.exe simctl.py verify-record run/game `
  --db data/scryfall-current.sqlite3
.\.venv\Scripts\python.exe simctl.py refresh-record run/game `
  --db data/scryfall-current.sqlite3
.\.venv\Scripts\python.exe simctl.py finalize-record run/game `
  --db data/scryfall-current.sqlite3
```

Migration and inspection commands are discoverable through `simctl.py --help`.
Never hand-edit a record to make verification pass. See
[replay architecture](../architecture/replay.md),
[protocol](protocol.md), and [privacy testing](../testing/privacy.md).

Version-three copy exceptions add closed `name`, `card_types` and
`retain_source_stats` fields alongside the existing exception vocabulary.
Preparation resolves retained stats to actual printed/prototype values before
committing copied values. Version-one and version-two payloads omit these
fields and retain their original key sets. The closed grant codec is owned by `granted_activation_model.py`, with its
public import retained through `ability_fragments.py`. Version-three granted
activated fragments add an explicit fixed `crew_threshold`; older grant payloads keep
their prior shape. Copied grants retain their semantic program identity through
pending replacement choices and subsequent copies.

`arrival_history_version: 1` enables current-turn public graveyard-arrival
facts in new games. A `card_arrived_graveyard` event stores the exact arrived
logical incarnation and a closed `origin`; older event kinds omit `origin`.
The history mode persists across reset/rollover and is bound to the initial
checkpoint by manifest state provenance. Older histories omit the mode and
cannot synthesize positive arrival facts. Version-four copy selectors retain
one closed `predicate` beside the existing selection and exception payloads;
older selectors keep their original key sets.

Version-two token-copy recipes add closed `creation_origin: "embalm"` when
produced by that keyword owner. Created tokens retain the internal noncopiable
`embalmed_creation_v1` designation through pending entry choices. Ordinary copy
snapshots omit that designation while retaining resulting copiable values.
Version-five entry-copy selectors add a closed `conditional_exception`; prior
selector and recipe versions retain their original keys. Physical and token
entry results share copied-value validation and commit before observers.

When a copy recipe would create an Aura token, its controller chooses a legal
enchant subject after token creation replacements determine the batch. An
`aura.entry` continuation binds the resolving instruction, pending copy slot,
and advertised subject incarnations. Earlier choices stay with that stack
item until every copied Aura has a legal assignment. The token owner commits
the batch together and then publishes entry occurrences.

An explicit linked-exile return records each earlier Aura attachment selection
in its resolving instruction until the simultaneous return commits. Later
owners choose in APNAP order. Their `aura.entry` packet includes earlier
selections as public Aura and attachment references in `chosen_attachments`.
The suspended instruction stays bound to the original trigger and the current
Aura's exile incarnation.

New games carry an internal `mandatory_linked_loop` witness with schema
version two. The witness retains its comparison digest, trigger cursor,
recurrence progress, and proof family. An empty witness has a null family.
The linked-exile and reciprocal received-damage proofs share the recurrence
owner. Replay rebuilds any witness and terminal draw from the native command
stream. Version-one witnesses retain their linked-exile behavior and field
set. Historical checkpoints can also omit the witness. Projection keeps all
versions in the authoritative record.

An ordered mana activation can retain an `input` object with its
`ability_id`, `cost_option`, and exact colored or colorless `payment`.
It pays the current activation's price before that step produces mana.
The top-level `payment` pays the enclosing spell, ability, or resolution
instruction after the activation steps. Replay uses the same ordered
provenance spends and revalidates each compiled mode.

Version-three fixed-color or fixed-card-type Protection fragments add a required
`exempt_aura_incarnation` for one granting Aura. CardProgram attached definitions
carry the closed source marker; live evaluation binds the current source
incarnation before producing the layer-six value. Schemas one and two retain
their original key sets and omit the new field. Other definition owners,
resolution effects, stale or unrelated incarnation pins, and incomplete
version-three payloads fail closed at their respective validation boundary.
Fixed card-type source exceptions require their additional capability at
runtime; the codec and existing attached handler introduce no further record
field or state. Target selection still precedes sacrifice payment.

Source-chosen Aura components reuse the existing public `chosen_color` entry
designation and emit that same version-three fixed-color value. No additional
designation or private-choice state is introduced. Pending entry reload
reissues the entering Aura controller's capability; return and a later entry
retain ordinary new-incarnation semantics and a fresh choice.

Whole-hand result preparations use the closed `discard_hand_result` replacement
intent kind. It retains affected players and private hand member identities so
resumption rejects a changed incarnation or membership. These identities stay
inside the authoritative continuation. Once the discard commits, any suspended
conditional return retains the bound ordinary draw instructions through the
existing completed-choice codec. The result introduces no state or checkpoint
field; earlier whole-hand instructions retain their original representation.

Zone-change additional-cost schema four retains the existing fixed-cost field
set and adds a closed current-power sacrifice meaning. Schemas one through
three keep their prior codecs. A fixed Casualty declaration and paid fact retain
their instance, threshold and selected creature incarnation. Preparation may
serialize that sealed fact before costs are paid; cast-trigger construction
checks it against the ordinary committed cost context. The existing spell-copy
template retains X and targets independently of later source departure. Existing
cast-source-placement modes govern prospective power reads; no new state mode,
checkpoint field or alternate replacement/copy continuation is introduced.

Zone-cost schema five adds a closed `predicate_union` field for alternative
current permanent type/token predicates. Earlier schemas omit and reject that
field. `declared_cast_costs` is a versioned container of source-local instance,
cost kind and boolean declaration choices. It is carried only by casts that
use this representation; existing Kicker and other cost fields retain their
prior codecs. Version-twelve public-condition instructions reference this
container and validate the linked instance before selecting a result.

Original stack-to-battlefield occurrences may include immutable declaration
facts. Older occurrences omit the field and retain their existing fingerprints.
Normalized entry events expose only the chosen instance identifiers. Spell
copies retain declarations through ordinary copy context and copy templates;
ordinary permanent copies do not copy another object's casting history.
Departure and reentry clear the previous object's facts under the existing
zone-state owner. No checkpoint or game-state mode is added.

Activated descriptors may include the optional true `forecast` marker. Older
descriptors omit it. The marker requires hand-zone, owner-upkeep and
once-per-turn metadata and delegates reveal/payment to existing owners.
`forecast_reveal_v1` is an incarnation-bound source annotation containing the
original subject, owner, turn and prior disclosure. Actual hand departure and
non-upkeep step entry end that scope; learned identity remains. A later hand
incarnation cannot inherit the old reveal or usage.

Selected-tap schema two retains the existing field set and adds a closed color
alternative predicate. Its internal plan seals the ability source zone and
logical identity independently of the selected battlefield objects. Schema-one
costs and earlier battlefield source defaults retain their prior meaning.

Creature-power damage instructions with fixed doubling use explicit
`schema_version: 2` and `power_multiplier: 2`. Both fields are required together
and the extension applies only to one-way damage. Historical instructions omit
both fields and retain their previous meaning and serialized shape. Runtime
binding infers the fixed-multiple capability from these fields; removing a
program annotation cannot remove that requirement. Source and target identity,
current-power timing, replacement continuations and damage attribution retain
the existing record owners.

Version-three occurrence power damage stores `occurrence_power_damage_lki`
with the originating public event's card reference and incarnation. The same
snapshot carries the signed power and damage-source facts. Entry starts with
the current incarnation and pins its final battlefield facts on departure.
A dies trigger starts with the predeparture snapshot. Existing ability-source
and fixed-multiple descriptors retain their record formats.

Payment schema four can carry a version-two reflexive child program. A
targeted child retains version-two `targeting_source_characteristics` for the
creating ability's incarnation, including its mana value for protection
checks. An occurrence-power child also retains its event card
reference, logical identity, and `occurrence_power_damage_lki` snapshot. The
child's own target declaration and any resolution-time count remain deferred
to its stack frame. Version one reads the legacy child schema.

Next-spell reductions add a schema-one journal record with
`effect_kind: resolution_next_spell_cost_reduction`. It retains the effect and
source identities, timestamp, resolving controller, public `spell_query`,
nonnegative resolved `amount` and end-of-turn duration. The amount is not
recomputed at casting. Accepted matching casts consume these records atomically;
previews, failed commands and nonmatching casts preserve them. Source departure
does not expire them, and ordinary cleanup removes unused records. Historical
states without a duration journal retain that omission.
