---
title: "CardProgram runtime components"
status: "current"
authoritative_source: "quorune/semantic_runtime component registries and schemas/card-program-v2.schema.json"
verified: "2026-09-17"
audience: "rules, compiler, runtime, replay, and extension contributors"
maintenance: "hand-maintained"
---

# CardProgram runtime components

Public reads under `characteristic_query_boundary_version` one or later include their
completed final layer. A layer-five query therefore includes color settings
that start in layer five before evaluating later conditional grants. The shared
source selector still checks earlier-layer source eligibility and layer-six
dependency participation. Historical absence retains the prior cutoff. See
[ADR 0160](../adr/0160-versioned-completed-characteristic-queries.md).

The global colorless setting uses the live layer-five source timestamp for
permanents, spells and off-battlefield physical cards. Spell copies keep
their underlying copiable values. As-though any-color spending can come
from a source that applies to all active seats. The existing payment owner
uses actual mana units, preserves spending restrictions and requires actual
colorless mana for a colorless symbol.

`rules/live_modifier_quantities.py` reads the current source controller's
nonnegative life value, current opponents' canonical poison counts, or an
attached recipient's current colors and mana value. Player elimination and
control changes update the relation. Attached values use the reciprocal
incarnation owner and stop after layer five; colorless objects and ordinary
tokens can produce a known zero, while unavailable information rejects.
Copied and Prototype mana values retain their existing characteristic owner.

`semantic_runtime/quantified_anthems.py` emits layer-seven-c effects over an
existing validated creature query. Source eligibility and counted information
have separate boundaries: intrinsic quantity fragments are selected after
layer-six ability applicability, while counted object values remain bounded
to layer five. Removing a creature's own ability removes its modifier without
removing effects supplied by an independent Aura or Equipment. Unconditional
keywords accompanying a global modifier use the existing keyword component,
including when the numeric result is zero. No mutable query cache is added.

Runtime components represent CardProgram behavior that participates outside a
single immediate resolution instruction. Typical families discover immutable
replacement effects, prevention effects, draw policies, or continuous effects
from live source descriptors. Components participate in a subsystem-owned
transaction; they do not commit state.

A creature exile result can give each former controller a private basic-land
search counted from the actual exile arrivals. The search owner seals each
initial library window and collects the finds in APNAP order. The chosen
lands from all searches enter tapped in one zone transaction before the
instructed libraries are shuffled. The targeted and untargeted spell views
retain their own legality and share this search and entry owner.

An attached Equipment planeswalker uses its current reciprocal creature
attachment for two independent decisions. Its live static ability removes it
from the normal attack destination offer and commit validator. An attack that
was already declared retains its defender. A layer-six component supplies the
printed combat-damage trigger to the planeswalker itself. The trigger tests
the source controller's turn, reads the normalized damage amount, and places
loyalty on the same source incarnation. The CardProgram binder requires that
exact granted child before it admits the parent.

Compiler-generated source-self damage predicates pair the source reference with
`$source.logical_object_id`. Damage from an old incarnation cannot trigger a
returned object's ability. A control change preserves identity, and an already
created trigger retains its ordinary controller and resolution behavior after
source departure. Discovery reads the observing source's current identity;
intervening-condition reevaluation uses the existing captured source context.
Receiving-damage and controlled-other-source predicates retain their separate
roles. The compiled conditions keep the current program encoding and strict
declared runtime-provenance validation.

The source-chosen Aura protection component reads the existing immutable
`chosen_color` source designation and current attached-object identity. It
emits ordinary layer-six Protection values with one granting-Aura incarnation
exception. Entry choice, source control, private draw and zone movement retain
their existing owners. A live attached source without a represented color or
incarnation fails closed; an unattached source emits no grant.

Public power/toughness aggregates use the immutable
`PublicCharacteristicAggregateSpec` and the read-only owner in
`quorune/public_characteristic_aggregates.py`. Version-3 scalar amounts and
self-cost metrics carry the complete battlefield query, controller relation,
stat and sum/maximum operation. Effects and mana use current complete layer-7
characteristics; casting offers and accepted commands use the same producer.
Negative members enter a total before an ordinary result is clamped to zero.
A declared scalar is cached once for its resolving ability, including later
instructions that change the candidate stats. Known empty sets yield zero;
unavailable creature stats raise an error. Hidden zones, source exclusions,
attachment-state predicates and static characteristic cycles stay outside this
family. The aggregate capability remains an explicit dependency of each consumer.

Quoted ability grants compile their complete child through the same fixed and
ordinary-source trigger paths as standalone abilities. The ordinary fallback
runs only when the first compiler returned no node and no residual. Entry and
death subscriptions retain source identity, and recipient control determines
their consequences. A quoted source-permanent regeneration instruction uses
the existing incarnation-pinned shield owner; the grant origin never substitutes
for its recipient. Unsupported child clauses still prevent whole-program trust.

An independently source-specific action/damage subscription may lower a whole
`it deals N damage` instruction through the existing fixed damage leaf. Public
event antecedents and newly created object references remain excluded. Trigger
targets still use the shared announcement and resolution revalidation owner.
Fixed source-return entry subscriptions declare `permanent.return.owner_hand`
alongside their return-choice family so registered bounce intents retain strict
capability closure. A fixed activated land self-return uses the same owner-hand
transaction and the source incarnation recorded at activation. Ordinary priority
and typed activation conditions govern admission. The nontargeted instruction
leaves any later incarnation untouched.

Committed scalar amounts accept the source-specific `damage.dealt.self`
subscription identity without normalizing it away. Broad source damage may
target a player or permanent; incoming combat damage retains both the receiver
identity and combat predicate. The scalar result reads the committed event
amount after prevention and replacement. It does not read current power, life,
or the original damage request. Ordinary draw, token and signed life result
owners still provide their own closed schemas and capability dependencies.

Fixed opponent mill carries the closed `controller_opponents` recipient scope.
The mill handler filters the current APNAP roster against the resolving
controller and submits one batch to the existing mill transaction. Empty
opponent rosters produce no intent; short libraries contribute only available
cards. The historical `all_active_players` scope retains its recipient contract.
No pre-mill hidden card identities enter the descriptor or public projection.

A mandatory creature return from Mill uses the same public receipt. The
resolving player chooses exactly one eligible creature when a candidate
exists. Mill amount replacement can supply more candidates than the printed
count. A face-up card that arrives in another public zone remains eligible
through its original incarnation, and both the choice and move recheck that
incarnation. The empty cohort completes without a choice.

Forest and Swamp entry payment uses the immutable putting player in the
normalized land arrival. That player can put one -1/-1 counter on a creature
they control. An unpaid cost resolves the printed source damage against the
same player. The pending choice seals the original arrival, the eligible
creature incarnations, and the damage source needed for replay.
An automatic return from a source-departure effect has no putting player.
A resolving triggered return instruction uses the player who follows it.

A controller's end-step return can target one creature card in their
graveyard. Resolution revalidates that incarnation before comparing its
current graveyard mana value with the resolving controller's experience.
The selected instruction uses the ordinary battlefield return or owner-hand
movement. Experience acquired while the trigger waits counts toward the
battlefield result, including experience added by proliferating.

A sole cast target copy counts distinct announced references and checks that
the one original target is a battlefield artifact or creature controlled by
the caster when the cast occurs. The untargeted trigger retains that
permanent's incarnation if the original spell changes targets. The copy owner
uses its current copiable values or the values saved at departure or phasing
out, then removes legendary from the token's copiable supertypes.

Event-addressed mill requests `zone.mill.event_recipient` through the dedicated
`fixed-event-recipient-mill` mechanic. A damage binding must guarantee a player
recipient before using `$context.target`; source attacks use the sealed
`$context.defending_player`, and spell casts use `$context.player`. These
references create no target announcement. Fixed and committed scalar amounts
retain their own producer schemas. A context reference without this mechanic,
an ambiguous event or an unsupported result tail prevents exact admission.

Fixed event-addressed draw and life results use the same public occurrence
boundary with a separate `resolution.event_player.fixed_result` dependency.
Spell casts, draws and public scry/surveil events supply their player field;
discard occurrences supply `previous_controller`. Damage must guarantee a
player recipient and individual source or public attacks supply their defending
player. Entry events supply the entering `controller`; death events supply
`previous_controller`. Aggregate attack events do not supply a unique defender.
A grouped own-attack modal can sample the count or greatest power of current
attacking creatures, excluding only the source's original incarnation. Mode
announcement uses the ordinary trigger owner. After the selected branch samples
the quantity, the ordinary token owner creates it or asks for its combat
recipient. Entering attacking creates no declaration event.

Each subscribed occurrence must supply the same referenced player field before
program promotion. One or two complete
fixed leaves preserve printed order and require an explicit subject per clause;
`that player` addresses the occurrence's player, while `you` retains the locked
trigger controller, including after a change of control of its source.
Closed independent public-query amounts compose with these result layouts.
The affected-player reference selects only the recipient; the quantity retains
the stack object's controller and reads the current count when the instruction
is applied. Source departure does not remove that count, and zero produces no
life change. Both the event-player and public-query amount owners are required.
This composition accepts positive schema-1 amounts; declared quantities and
committed received-damage amounts retain their separate scopes.

The attacking-player declaration can carry its locked total of declared
creatures across all combat recipients. Independent thresholds can create
two triggers from one declaration. Draw, noncombat damage and life then
resolve through their ordinary effect owners using the trigger controller.

`That creature's controller` is an object-information request under CR 608.2h.
Only a death occurrence supplies that departed incarnation's controller through
`previous_controller`; re-entry creates a new object and does not replace it.
Other events keep this subject residual because the family does not represent
the required current or last-known object-controller reference. Optional
results use their separate wrapper owner; unrepresented variable and linked
quantities remain residual. Fixed affected-player
discard registration separately verifies its closed choice shape and declared
dependencies before promoting a generated program.

The source combat-damage discard cast places its ordinary counter and draws
before asking the trigger controller to discard. The continuation reads the
original source's current or last-known chorus counters after the discard.
It offers only the exact card's current face-up graveyard or exile incarnation
through the ordinary resolution-scoped cast and cost owners.

A controller-discard exile trigger uses the committed discard occurrence and
its exact graveyard incarnation. It has no target selection. When a fixed-mana
Madness choice declines and commits a graveyard arrival, the existing trigger
context owner pins that exact successor on each waiting discard occurrence.
Other redirects and later graveyard incarnations leave the effect with no
object to move. A separate linked-exile reader requires its own producer and
keeps this unlinked instruction outside complete source admission.

Fixed static prevention version 2 uses the existing extended damage source
predicate for printed color restrictions. Source colors come from the frozen
damage proposal; matching damage events each receive the printed prevention
amount independently. Current control, source ability presence and departure
still determine participation. Version-1 descriptors retain their original
schema. This family does not consume a persistent prevention pool or interpret
chosen-color and variable prevention text.

Fixed entry-event counter results carry `$event.entry_object` and request
`counter.producer.fixed_event_object` alongside ordinary counter placement.
The reference resolves only the public battlefield object with the entry
occurrence's sealed identity. Departure, phasing and re-entry make the old
reference unavailable, so the existing resolution boundary skips that leaf.
The observer remains the placement source and never replaces the recipient.
Aggregate, multiple-event, death and partial-result antecedents stay excluded.

Individual attack and qualifying damage-source counter results use
`$event.counter_object`. Discovery seals the attack participant or frozen damage
source identity in a separate event-counter snapshot before collecting observer
LKI. Resolution uses the same public incarnation check as entry references.
Fixed counters and committed scalar counts share ordinary counter placement;
the triggering observer never substitutes for the attacker or damaging source.

Source-specific subscriptions, including mutation occurrences, may bind a complete
fixed `put ... counters on it` instruction through the existing
`$source.zone_object` leaf. The binding must establish the source antecedent
before normalization; event-object pronouns retain their own recipient. This preserves
source specificity and incarnation identity. Damage and state-based actions
finish before trigger resolution; counters do not rescue a creature that already
died, and a re-entered source cannot receive the old trigger's counters. Public
damage-receiver pronouns without a represented recipient remain excluded.

Fixed counter affected sets admit one positive attacking or blocking state
predicate over creatures. Selection uses current combat membership when the
instruction resolves. Tapped state and earlier attack history do not substitute
for that membership, and additional unrepresented state qualifiers remain
excluded. The ordinary counter transaction and state-based counter cancellation
retain ownership of placement consequences.

Fixed activated mana version 3 carries one canonical selected sacrifice or tap cost
alongside its closed fixed output modes. The compiler requests the selected
zone-change capability and the mana owner separately. Offers and accepted
commands use the existing typed activation transaction to validate and pay the
controlled object cost before adding the chosen mana once, without a stack item.
Selected tap costs retain fixed counts and current typed queries. A combined
source `{T}` cost excludes the source from the selected group; summoning sickness
limits the source tap symbol but does not prevent paying a selected-creature tap.
Legacy versions retain their output and result-rider schemas. Multiple selected
costs, discard or exile costs, and selected-cost result riders remain excluded.

Legendary selected taps use a separate version-three cost with an explicit
`tap_schema_version: 3` choice marker. One current untapped controlled legendary
permanent, or one legendary creature, pays the cost through the existing query
and tap transaction. The resolving source can already be tapped when the
printed cost has no source tap symbol. A newly controlled creature can pay this
selected tap cost. A fixed mana result retains its immediate mana owner; an
ordinary untap result retains the stack and original source identity.

`activation.selected_tap.fixed_legendary` is required by the compiler and the
descriptor-derived runtime minimum, including mana without a catalog carrier.
A whole-hand discard and source sacrifice can pay a fixed mana ability
at instant timing. An explicit priority action pays both groups through the
ordinary zone owner, preserving replacement choices and the exact private
hand across a restart. Automatic spell payment uses mana already produced
by the activation.

A source-linked color-set descriptor reads only current exile incarnations
recorded by its paired optional hand exile. The resolving controller sees the
private hand choices. The ordinary zone transition exposes the selected card
when it commits to face-up exile. Manual activation and automatic payment
use the same current linked colors, with no productive mode for an empty or
colorless link.

The linked graveyard color reader shares that current-exile owner. Its
entry trigger links the actual members of the revalidated public exile
batch to the original land incarnation. The activation adds one mana in
a current linked card color. An empty or colorless group still permits the
ordinary tap activation, with zero output and no automatic payment mode.

A priced tap-and-exert mana ability applies exert to the acting player's next
untap before adding its mana. The existing spend rider grants temporary haste
to each creature spell that uses that mana. Those units may also pay other
costs without granting haste.

A fixed four-mana tap ability produces WUBRG immediately and then arms one
same-turn delayed cast trigger. The ordinary priced mana mode can pay during
another spell's announcement. The delayed trigger listens to the committed
cast event, including when that cast paid for the mana activation.

A tap-and-forage mana activation presents the ordinary Forage resource
choice and the two-unit color bundle in the same explicit activation.
Automatic payment can use the resulting mana. The payer chooses the
Forage resource before the mana is produced.

A chosen-color mana lot can carry a restriction to spells whose current
color set contains only the color bound at production. Offers and payment
use the selected spell face's colors. A chosen-color draw price keeps
ordinary cost modifiers and requires the resulting payment in the
source's current chosen color.

Fixed-output, public-quantity, and chosen-color mana descriptors expose their
selected costs through the shared typed activation adapter. Earlier cost
versions keep their serialized shape and reject the new
supertype query. Missing or malformed new-version markers reject before payment.
Other fixed counts, color combinations, type unions and unrelated characteristic
filters are outside this legendary selector.

Fixed energy activation clauses decode before generic mana-symbol stripping.
Each literal `{E}` contributes one counter; the existing counted-word format
retains its typed amount and payload. Multiple exact clauses add their amounts.
Mixed, stray, variable and alternative energy syntax stays unresolved. The
activation owner uses `ActivatedAbility.energy_payment` for both affordability
and its canonical player-counter transaction. Energy belongs to the activating
player and persists through phase boundaries. A source tap symbol retains its
usual control-duration and haste restriction, and countering the activated
ability does not refund either cost.

Ascend has separate typed permanent and spell paths. A current trusted static
component awards the controlling player the city's blessing when that player
controls ten phased-in permanents. The spell instruction checks only when it
resolves. One rules owner stores the persistent public player designation;
it is not a counter and does not transfer or disappear with a source. Zone
facts, complete simultaneous moves, control changes, instruction completion
and state-based stabilization synchronize acquisition before subsequent trigger
checks. Read-only snapshots and projection only observe the marker. The shared
public-state condition supplies its current source controller's designation
to existing characteristic owners; unresolved follow-up bodies remain residual.
The no-parameter city-blessing activation restriction reads the same designation
for the current activator during both offer and acceptance. Its typed condition
and capability retain the existing activation transaction and pending result;
sacrificing an Ascend source cannot revoke an acquired player designation.

Public resolution-condition schema 3 represents a fixed self-replacement with
independently closed default and alternative programs. The resolving controller's
condition selects one program before the original instruction or its external
replacement owners run. Earlier mandatory instructions remain a separate prefix.
The compiler binds a bounded repeated creature-set antecedent to its original
controlled set; optional replacement choices, changed targets and variable
results remain residual. Unversioned prefix conditions and schema 2 kicked-cast
facts retain their existing payloads and execution paths.

Normalized public events compose fixed untargeted permanent-set counter results
through a separate precise producer. Complete public-condition branches must
each contain an independently closed fixed set; a coarse counter mechanic alone
cannot cross the event-result guard. The existing affected-set and replacement
owners use the locked trigger controller. The event's attacker or entry object
does not become the recipient set or replace that controller. Current ability
components gate future discovery, while an already created trigger survives
its source leaving.

Printed Boast carries an optional strict marker in the existing activation
catalog. The compiler expands its intrinsic rules into a current-turn attack
condition for the exact source incarnation and the ordinary once-per-turn
usage limit. Reminder text is not required for those rules. Offers and commands
read the same typed attack journal before paying costs; missing history fails
closed. A tapped attacker may Boast, and source control changes do not erase
its attack or usage history. Countering an accepted ability does not refund
usage. Returning to the battlefield creates an incarnation that has not
attacked. Frequency-changing effects and independently unsupported costs or
results remain residual.

The paid damage form of Boast sacrifices another controlled artifact or
creature and seals that permanent's effective mana value before it moves.
Resolution adds two and deals one damage event to the original legal target.
The ordinary damage owner retains the source's current or last-known
information if the source leaves before resolution.

Fixed random-discard activation costs use an optional typed scalar that is
omitted from older ability payloads. The activating player must hold the full
count. The canonical random selector binds a distinct hand subset to the
server's existing payment identity, source incarnation and ability. It then
uses the exact counted activation discard transaction, including singleton
costs. A suspended replacement choice retains the selected refs privately;
resume recomputes and validates the same subset. The client supplies neither
selected cost cards nor a random seed. Earlier selected discard costs keep
their existing interface, and unsupported grants, mana activations or combined
object costs cannot drop the random cost during compilation.

The compound self-entry handler combines a fixed tapped state and fixed counter
creation in one replacement effect for complete “enters tapped with” wording.
It inherits the ordinary self-entry counter validation and submits both
operations to the existing zone replacement transaction. The printed ability
therefore keeps one ordering identity. Legacy fixed self-entry counters retain
their original untapped-state contract, and variable or linked entry tails
remain outside this compound family.

Current object-count quantities admit a fixed tapped or untapped qualifier on
public battlefield queries. The quantity owner reads the exact current flag
with the existing layer-5 type/color view, while consumers retain their own
closed schemas. Hand and graveyard state queries, historical tap events and
collection reductions with additional unrepresented state remain excluded.

## Lifecycle and participation

1. The compiler or reviewed program emits a versioned component descriptor.
2. CardProgram loading validates the descriptor against its registered family.
3. Strict preflight binds the descriptor and capability dependencies to the
   program, component inventory, and game-record fingerprints.
4. The owning subsystem discovers active descriptors through a bounded
   read-only context.
5. A family handler lowers each descriptor to an immutable participant.
6. The subsystem applies ordering and choices, then its canonical mutation
   owner commits the validated plan.

A source leaving its active zone, phasing out, changing incarnation, or
failing its declared predicate stops participating according to the family
contract. Discovery must be deterministic and may not expose facts outside the
requesting principal's authorized projection.

The layer-6 component-presence scan asks the registered continuous handler
whether a descriptor can affect static components before evaluating its live
condition. Every excluded public-state modifier validates its complete descriptor
and contains only ordinary keywords and power/toughness bonuses. Conditional
fragment variants remain conservative candidates and validate once through their
ordinary lowerer. Handlers without this query,
and subclasses with a different lowering implementation, remain conservative
candidates. Ordinary characteristic collection still evaluates every applicable
condition; each invocation reads current descriptors and state.

Live subtype queries preserve noncreature Kindred recipients when the source
uses a bare creature subtype. An explicit creature noun retains that type
restriction. Keyword grants and fixed modifiers share the query, while a
modifier leaves an undefined noncreature power or toughness undefined.
Records carrying earlier runtime-trust identities remain descriptor-readable;
the existing provenance check determines whether their execution is compatible.

One closed current source grants Undying and +1/+1 to the same live set of
other controlled non-Human creatures. The ability grant supplies the layer-6
fragment and the anthem supplies the layer-7c modifier. The grant links to
the exact Undying program from the same source span. The departure snapshot
retains a qualifying creature’s granted Undying when the source
leaves in the same event. Undying inspects the departing incarnation’s
counters.

Current program assembly replaces a narrower reviewed subtype anthem when a
trusted corrected generic descriptor owns the same source-pinned instruction.
Oracle and ruling hashes, controller scope, event, costs, targets, effects and
modifier must match. Source exclusions and distinct generated abilities remain
separate. Both CardProgram assembly and live registration use the same reviewed
overlay boundary; archived payloads retain their recorded descriptors.

## Descriptor and registry contract

`continuous.characteristics.fixed-public-setting.v1` applies one constant
setting to a reciprocal attached object or a closed public battlefield query.
The compiler preserves type retention, source exclusion, controller scope,
fixed colors, keyword additions, ability removal, base power/toughness and
fixed modifiers. Attached and live-set producers share the fixed keyword
vocabulary. Printed and granted Skulk use the existing blocking owner, which
compares the holder's and blocker's current power when blocks are validated.
Pure fixed P/T and keyword modifiers also apply to attached permanents without
changing their types. A noncreature's P/T modifier is retained for any later
creature state; an independent base-stat animation applies before that bonus.
Creature subtype replacement removes only creature subtypes,
preserving unrelated artifact or enchantment subtypes. Unknown subjects,
chosen values, names, dynamic definitions and quoted grants remain residual.

The setting handler and the existing attached-characteristic handler share
one pure layer emission owner. It produces the represented layer 4, 5, 6, 7b
and 7c operations for the existing evaluator. Ability removal precedes the
same setting's keyword additions; base settings precede modifiers and counters.

Closed Hexproof variants use the same keyword grant and removal operations.
Qualified values retain their source-quality distinction for targeting while
shared keyword predicates recognize their Hexproof type. Removing or
prohibiting Hexproof affects all qualified variants. Independent ordinary
Hexproof and later grants remain separate current values; no additional
duration journal or runtime component registry is introduced. The
[target legality reference](target-legality.md) owns source information timing.
The ordinary timestamp and component-presence owners determine current source
participation. Source departure or phasing ends a static effect, and reciprocal
attachment identities prevent it from following a different incarnation.
Printed and copied values remain separate from these live characteristics.

`continuous.characteristics.conditional-creature-type-removal.v1` removes only
the source incarnation's Creature card type in layer 4 under a represented
public condition. Correlated creature subtypes disappear unless a remaining
Kindred card type still shares them. Its source ability participates through
copy, control and text effects; a later ability-removal effect does not undo
the earlier type change. Other component owners retain their ordinary
participation boundary. Missing condition information and malformed descriptors
fail closed.

The entry-replacement snapshot projects this typed self effect against the
pre-entry battlefield without inserting a live object. The incoming permanent's
mana symbols do not contribute to that devotion read. After entry, the ordinary
characteristic and event owners include the new permanent, so pre-entry
replacement classification and post-entry creature triggers can differ.

`ability.activated.mana.public-quantity.v1` shares the existing activated mana
registry and fixed-family cost boundary. Its versioned output reads a closed
public zone quantity, source counter quantity, source power or toughness, or
public turn history. The activation owner pays costs first, captures source
information immediately before a source sacrifice, and resolves the output
without the stack. Controller-relative quantities use the activating player;
source characteristics use current information or the retained departing
incarnation. Unknown information fails closed, while known zero and negative
result amounts add no mana and still pay legal activation costs.

Fixed-color, any-one-color, and allowed-color combination outputs validate the
complete current amount. Combination choices carry allowed colors and a total
instead of enumerating allocations. Source-sacrifice, counter-removal,
mana-priced, and combination abilities remain explicit activations so automatic
payment cannot skip their cost or choice authority. The same compiler amount
producers lower fixed-color spell instructions through the existing `mana`
effect owner; they read collections when the instruction resolves. Spending
restrictions retain the canonical mana provenance. Targeted or loyalty mana
abilities, linked sacrificed-object counts, unknown conditional tails, variable
allocation spell continuations, and unsupported sibling abilities remain
residual.

The versioned targeted public tap result first taps all current lands
controlled by the original legal player target. It then removes that player's
unspent mana and its provenance. Mana retained across combat steps is still
unspent. An illegal player target prevents both results. Historical public
tap results retain their original payload and resolution.

An own-cast trigger can add a red mana lot that remains through step and
phase boundaries. The trigger uses the stack. Only the mana it produced
persists until cleanup.

A controlled creature that attacked may use a second boast during its
controller's turn while the appropriate static permission applies. The
ordinary first-use mark is retained. A separate second-use mark belongs
to the same ability and source incarnation.

An intrinsic own-turn cast restriction uses the existing shared offer and
command check. A conditional extra turn reads the current turn's sealed
opponent spell colors at resolution. It counts opposing spells cast in
response or later countered. Spell copies that were never cast supply no
cast fact. A copy of the conditional extra-turn spell uses its own resolving
controller. Historical extra-turn and intrinsic cast payloads keep their
earlier formats.

Ordered destruction, fixed draw and an extra turn may compose in one
spell body using independent permanent and player target groups. Each
result keeps its own revalidated target. The resolving controller
receives the extra turn when at least one target remains legal. A
terminal self-exile instruction uses the ordinary resolving spell
destination. When every target is illegal, the ordinary targeting
failure puts the spell into its owner's graveyard.

Two intrinsic cast restrictions use the shared proposal timing check for
the current opponent's upkeep and the rest of that turn after its first
actual upkeep finishes. The turn owner supplies the completed-step fact,
including when an upkeep is skipped. The spell bodies keep the ordinary
attack prohibition and controller-land untap owners.

The untargeted combat-prevention pair creates the ordinary turn-long Fog
shield and records the current attacking creature incarnations for their
next controller untap. The untap owner consumes the restriction on the
original permanent. A later attacker can still be protected by the shield,
and a creature returning from another zone has a fresh incarnation.

The targeted combat-prevention spell taps one creature, establishes the
ordinary outgoing-combat shield for that incarnation, and keeps it from
untapping in its next two controller untap steps. The untap owner consumes
the countdown across changes of controller. A two-step annotation becomes
the historical one-step flag after its first step. Overlapping restraints
leave the longest remaining duration in effect.

A second exact targeted spell pairs the same outgoing-combat shield with
a toughness increase equal to the original creature's mana value. The
scalar owner reads that value once during resolution and the layer-seven
owner applies it to the original object through cleanup. Zero mana value
leaves the toughness unchanged and the combat shield still applies.

The ordered untapped-target spell shares one announcement and resolution
check. It taps the original creature, then reads its current power and
controller through the ordinary damage and information owners. A Conspire
copy has its own targets and legality check. If it keeps the original
target, its tap can invalidate the original spell when that spell resolves.

The versioned two-controller creature result untaps the resolving
controller's and legal target opponent's current creatures simultaneously.
It then reads both current groups again, since untapping can end a control
effect. The two temporary layer-two assignments commit in one batch, and
the affected objects gain Haste until end of turn through layer six. Either
group can be empty.

The global counter-and-token result removes every kind of counter from
phased-in permanents in one batch. It then exiles the current phased-in
tokens in a separate simultaneous zone batch. Player counters, cards in
other zones, and phased-out objects are outside both scopes. State-based
actions run after the ordered spell result finishes.

A mandatory intrinsic entry replacement captures all counters on current
phased-in permanents. Its selected entry retains the counter inventory and
creates the ordinary entry counter child. Simultaneous candidates share one
inventory and the affected player can choose which event uses it. Each
offered event names its original incarnation so a resumed choice does not
depend on the current revision or journal sequence. The zone or token owner
commits the captured removals before entry and preserves
ordinary entry counter replacements, trigger ordering and replay.

The exact damage-dealer responses observe committed damage to their
controller. The normalized event supplies the original public permanent
incarnation and distinguishes all damage from combat damage. The
untargeted move affects that incarnation if it is still present. The
ordered token result remains independent of the attempted destruction.

The Human-source response reads the saved Human subtype and damaged player.
It accepts combat and noncombat damage from any controller. Destruction uses
the original battlefield dealer’s exact incarnation. A Human spell can
create the trigger with no permanent to destroy.

An optional source counter trigger checks the committed dealer's controller
for a permanent or spell and its owner in other zones. Each qualifying
damage occurrence to the trigger's controller retains its own amount.
Resolution uses the ordinary optional counter choice and the original source
incarnation. A departed original cannot place counters on a returned card.
A separate any-dealer scope uses the same optional counter result for
damage to its controller, including damage from its own sources. Each
scope retains its own exact condition and current source ability.

An optional draw can require an untapped source when an opponent's damage
is dealt and when its trigger resolves. The queued ability retains the
original source identity. If that object leaves, its tap status is captured
before departure. Each qualifying damage occurrence can offer its locked
controller one private draw.

An intrinsic graveyard-from-anywhere shuffle observes the original object's
current graveyard ability after a committed move. It seals the arrival and
owner before trigger ordering. The same owner shuffles even if that
incarnation leaves or a copied token ceases to exist before resolution.
A separate battlefield death ability still uses its own prior controller.

A printed cycling-and-death trigger lowers into two separate source
abilities with the same whole optional result. The cycling branch uses
the cycler and the card's committed post-discard source facts. The death
branch uses the original creature and its last battlefield controller.
Target selection and the optional result run independently of the cycling
ability's draw and preserve their own ordering and replay.

A characteristic-defining ability can set both base statistics to one
signed life total. It reads the current controller on the battlefield or
stack and the owner in other zones. Copies carry the defining ability
and reevaluate the current player's life when the statistics are read.
The rounded half-maximum definition uses opponents of the same player
who remain in the game. It rounds the signed maximum upward after halving.

The targeted upkeep life trigger announces one opponent through ordinary
trigger placement. Its controller gains life from that player's current
hand size at resolution. Target revalidation and the life transaction use
the same owners as other targeted effects and expose only hand size.

The fixed upkeep damage result selects the trigger controller's current
other creatures and submits one damage batch. The original source's
incarnation determines exclusion, so a permanent returned as a new object
can receive damage from the previous source's last known information.

A directed temporary attack requirement locks the current creature
incarnation and the ability controller as the defending player. The
ordinary solver scores that precise option alongside other requirements.
Existing restrictions, attack taxes and turn expiry govern applicability.

The typed block transition captures each printed Bushido instance once
when its source blocks or becomes blocked. The attacking-creature variant
counts the current combat roster on resolution and applies the resulting
bonus to the same original incarnation through the ordinary layer-7c owner.

A selected self-graveyard replacement retains its original incarnation and
owner. The zone owner reveals the physical card after replacement choices,
commits the movement, and shuffles that owner's library. Separate
simultaneous replacement effects retain separate shuffle occurrences.
Revealed cards shuffled in a library receive fresh incarnations, and an
applied shuffle still happens if a commander changes its final destination.
A merged departure applies one replacement to its physical components and
shuffles each associated library once for that effect.

An any-number own-graveyard target result can move its surviving cards
simultaneously into the controller's library and shuffle it. The resolving
target owner preserves the distinction between an empty announcement, which
still shuffles, and an announced set without surviving legal targets, which
cannot resolve. The move and shuffle use their existing replacement-aware
intent owners in sequence.

Tap-for-mana replacement effects multiply the actual qualifying activated
mana bundle after costs are paid. The base mode still determines the
player's color choice. Automatic funding predicts the same product and
drops modifiers whose sources depart during the plan. The committed units
retain the original source, snow status, and spending restrictions.
Separately triggered mana remains its own production event.

The activated source-and-graveyard result resolves its life gain first. It
then moves the controller's current graveyard and the original source, if
that incarnation remains phased in on the battlefield, into their owners'
libraries. The resolving controller shuffles each indicated library once.
An absent source leaves the complete controller graveyard result in place.

`replacement.zone.entry-designation.v1` represents a mandatory intrinsic
one-color or creature-type choice before battlefield entry. The existing
replacement journal retains the destination controller's selection, and the
card-designation intent owner commits it on the new incarnation. Copied
permanents make fresh choices; zone-object reset clears departing choices.
Aura spells select their enchant target before the entry choice and commit
attachment through the existing Aura owner. A designation does not change
ordinary targeting rules; chosen-type Shroud uses the shared offer and command
legality boundary.

`continuous.characteristics.chosen-designation.v1` binds a retained public
designation to a closed fixed-query characteristic descriptor. Its child
owner supplies the controller relation and layer-six or layer-seven-c result.
Unsupported chosen-value uses and incomplete parent cards remain residual.
Entry choices linked to a source-type addition remain with their existing
reviewed owner; the plain designation compiler contributes no second choice.
See [ADR 0106](../adr/0106-typed-public-entry-designations.md).

Every family declares a stable handler ID, schema version, event or layer,
rule references, capability dependencies, a strict descriptor validator, and
a deterministic inventory entry. Unknown registered fields, malformed values,
duplicate ownership, and unknown capabilities fail closed. The aggregate
registry provides discovery and a fingerprint only; family modules own
validation and lowering.

Default component construction validates its read-only capability and evidence
inputs once within an evidence-owner synchronous validation batch. Every family still checks
its registered dependencies against that validated snapshot. Nested batches
reuse the same inputs; completion or failure discards the snapshot, and a later
batch or ordinary load reads and validates current source and evidence again.
The snapshot contains no game state and is not a persistent registry cache.

Descriptors are part of the canonical CardProgram fingerprint. Historical
records may use an explicit compatibility adapter, but the adapter cannot
rewrite the recorded program or silently promote trust. Current records pin
the descriptor and registry directly.

`prohibition.combat.goad.controller-creatures.v1` represents only the exact
static sentence `Creatures you control can't be goaded.` Runtime discovery
requires a current trusted, selected-face-pinned battlefield program and emits
a typed public participant scoped to the source controller. Conditional,
duration-qualified, dynamically granted, and differently scoped prohibitions
remain residual rather than falling back to runtime Oracle inspection.

`casting.payment.affinity-artifacts.v1` represents each exact printed
`Affinity for artifacts` instance as a selected-face `cast.cost` descriptor.
Cost calculation counts only current phased-in artifacts controlled by the
caster through effective characteristics, reduces only generic mana, and
applies multiple printed instances cumulatively. Other Affinity parameters,
equivalent rules text, and dynamically granted or removed Affinity fail closed;
runtime code does not inspect Oracle text or keyword metadata as substitute
authority.

`modification.cast-cost.self-public.v1` and
`modification.cast-cost.fixed-query.v1` represent the bounded self and
battlefield-source cost families. Selected-face or current-component discovery
evaluates only public controller/opponent queries, public thresholds, source
counters, party, color and effective-name counts, total mana value, devotion,
Domain, life, and sealed turn-history facts. The typed query distinguishes
existential `an opponent` thresholds, evaluated per opponent, from aggregate
`your opponents` quantities. The result is a signed generic or colored vector
applied by the same total-cost query used for offers and accepted commands.
Target-relative prices, unrecorded history, dynamic power/toughness, chosen or
hidden facts, caps, floors, and open arithmetic fail closed rather than
becoming a runtime prose query.

The existing targeted spell-cost component also captures fixed negative
generic adjustments from current battlefield sources. Its version-three
descriptor separates the caster relation from the selected-target predicate.
One or more qualifying targets apply the fixed adjustment once per source;
independent sources stack. Announced X and repeated target groups retain their
own target and amount semantics. Offers preserve every affordable legal target
assignment and accepted commands reprice through the same authority. Increases
precede reductions, only generic mana is reduced, and a paid cost does not
change when its source later departs. Source control, phasing and ability
removal affect future offers; old tax and intrinsic target-reduction schemas
retain their implicit scopes and encodings.

An intrinsic maximum artifact reduction queries each active opponent's
current battlefield artifacts independently. It takes the largest count,
shares the ordinary cast lock, and reduces only generic mana. A tie uses the
same count once.

An established source-self event can bind optional pronouns such as
"you may have it deal" to that source before composing the existing optional
result owner. The complete leaf retains its target restrictions and original
source incarnation. Targets are chosen when the original trigger is placed;
apply-or-decline is chosen when it resolves. Granted entry abilities belong to
their receiving permanent and its controller, including as that permanent
enters. A created trigger survives the live grant ending. New-object and
unestablished antecedents remain residual.

Fixed payment cost schema 3 adds positive fixed-count exile of owned public
graveyard cards. The existing object-choice owner offers the represented card
qualities and accepts the complete count or a decline. One canonical ordinary
zone move commits the selected cards to exile with destination replacements.
Stored card controller does not replace graveyard ownership. Cost schema 2
retains its existing encoding for earlier payment kinds. Ordinary conditional
results keep their original target timing; selected graveyard-return identities
survive a paid prefix, so a target exiled as the cost remains exiled. Explicitly
linked new-zone objects retain their separate reference ownership.

The same cost schema also represents fixed counts of controlled untapped
permanents. The compiler reuses the fixed activation tap selector, while
resolution keeps the trigger's locked payer. These worded costs can tap newly
entered creatures. `another` excludes the original source incarnation through
`$source.zone_object`; a returned new object is distinct. The canonical tap-set
intent commits every selected member before discovering tap triggers. Tapping
an attacking creature does not remove it from combat. Variable, linked and
source-self tap costs remain residual.

Cost schema 6 adds an incarnation-bound source exclusion to a single fixed
sacrifice payment. The legal set contains only currently controlled permanents
matching the compiled quality. Ownership does not restrict the payer: a
borrowed permanent can pay and moves through the ordinary replacement-aware
sacrifice owner to its owner's destination. The original source cannot pay;
after it leaves and returns, the returned object is distinct. Declining leaves
the result unapplied. Earlier sacrifice payloads retain schema 2, and ordinary
conditional and reflexive results retain their separate target timing.

Cost schema 4 adds fixed removal of one named counter from the original source
permanent. Its explicit source reference resolves through `$source.zone_object`;
leaving and returning cannot substitute new counters for the old object. The
choice rechecks the full counter amount and retained source identity before
emitting the canonical counter-removal intent. The payer stays the trigger's
controller, while an unqualified source-local removal remains available after
the source changes controller. Cost pronouns are normalized only inside an
established source-self event. Earlier cost encodings remain unchanged.
Paid and optional legacy library searches pass their existing complete
battlefield or hand shape validator before ordinary search execution resumes;
counted-search schema 2 retains its existing model validation.

A qualified search can
choose an instant or a card with actual Flash, using the card's applicable
front-face characteristics inside its permitted library window. Only the
selected card is revealed, and placement in hand precedes the shuffle.
A typed disjunction also admits a basic land or an artifact with a current
activated or triggered mana ability. Search candidates use the same current
ability data as the rules engine, including intrinsic mana. The query
checks whether the card has the ability separately from whether the card
could use it in its current zone or produce mana in the current game state.

Resolution-time payment schema 4 composes one existing fixed action with a
`reflexive_trigger_program`. This immutable body retains unbound targets and
quantities until it resolves in its own stack frame. The existing payment
choice commits the cost and then enqueues a typed reflexive occurrence through
ordinary APNAP trigger placement. The creating ability finishes before targets
are chosen, and players receive the ordinary response window. Declining creates
no occurrence; an unavailable mandatory target does not refund a completed
payment. The trigger retains the creating ability's controller and source
incarnation. Repeated payments, nested optional costs and unrepresented
paid-object antecedents remain residual. Earlier payment schemas keep their
existing decoding and timing.
Source damage in these frames uses the shared current/last-known source owner;
a departed source's controller and keywords remain independent of the
controller of the reflexive ability.

Bound child programs derive payment and consequence requirements during
runtime admission. Version two carries the creating ability's targeting source
into the later frame. An occurrence-power child also carries its original
entrant or dying creature. The departure owner refreshes that snapshot in
either frame. Linked returns and Role creation use their own target owners,
and controller-scoped battlefield quantities are evaluated when the child
result applies.

Fixed delayed object actions retain the original incarnation of their source,
a sealed blocking counterpart or a damaged creature when the creating ability
resolves. The existing delayed-trigger
owner schedules one ordinary stack frame at the next end of combat or end step,
retaining the creating controller and source even after that source leaves.
Resolution checks the retained battlefield identity before delegating destruction,
sacrifice or return to its owner's hand to their canonical owners. A returned
object is distinct, and sacrifice still requires control by the delayed ability's
controller. The recipient is not a target. Unsupported declaration-time
qualities, new-zone objects, variable groups and arbitrary
delayed instruction bodies remain outside this family. Closed block triggers
accept both `When` and `Whenever` without changing their event or multiplicity.
Delayed action schema 2 adds one fixed positive named-counter placement or
removal on the original source incarnation. Its counter name, amount and
creating source remain explicit until the future frame resolves. Primitive
counter and keyword-counter capabilities remain required. The canonical owners
apply counter replacements and remove only the counters still available;
resolution does not turn the removal effect into a cost. A blinked source's
new counters are unaffected. Counter actions on other event recipients remain
unfinished. Schema 1 retains its movement-action encoding.

A self-death return to hand carries the source's committed physical graveyard
arrivals. It uses the first end step that begins after scheduling, including
when the source dies during an end step already in progress. The delayed
trigger keeps its original controller and checks each captured incarnation
before returning it to its owner's hand. The ordinary movement and
replacement owners handle the result.

A targeted death return checks for a creature with at least one counter when
the ability is announced and when it resolves. Its resolution registers a
watch for that battlefield incarnation until the next turn, including deaths
during cleanup. The watch keeps the creating ability's controller and survives
later counter loss, control changes and the creating permanent's departure.
The matching battlefield-to-graveyard event queues a mandatory ability that can
return only the resulting graveyard incarnation to the card owner's hand. If a
merged permanent dies, the ability tracks each of its card components that
arrived in a graveyard in that event.

Dealt-damage creature heads test source and recipient predicates separately
against committed public damage facts. Combat-only heads require combat damage.
Source-self heads require both the reference and logical incarnation, so a
returned creature cannot inherit a trigger from an earlier object's damage.
The damaged permanent's reference and incarnation remain separate from the
damage source, including after either object leaves. Delayed results read that
sealed recipient; they do not query a later object to reconstruct what was
damaged. Runtime admission requires the represented source and creature-recipient
predicates and the independently closed result body even when coverage metadata
is absent or malformed. Zero dealt damage and player recipients cannot supply
this creature role.

Qualified blocking-pair heads use a closed `ObjectQuerySpec` over public
characteristics sealed for every participant before trigger discovery. Color,
type, subtype, keyword and represented power/toughness comparisons describe
the counterpart when the relationship forms. The existing block transition
proves the exact pair and both incarnations. Later characteristic changes do
not cancel an already-created result; departure and reentry remain distinct.
Single `blocks a creature` and `becomes blocked by a creature` heads retain
per-pair multiplicity, while unqualified heads keep their prior encoding and
collection rules. A single blocked-by body that explicitly refers to `that
creature` uses the per-blocker relationship binding before the older source-only
result path. One-or-more aggregation and context-relative qualities remain
unfinished. `block_characteristics_version: 1` pins the additional event facts;
historical absence preserves the earlier event shape.

Unblocked-attacker events are produced when all blocker declarations finish,
including declarations with no blocking pairs. The existing combat owner seals
the current unblocked attacker identities and defending players, then merges
their occurrences with ordinary blocker triggers through the shared APNAP
batch. No event is produced at attack announcement or because a blocked
creature's blockers later leave. Creatures put onto the battlefield attacking
participate when they remain unblocked at this boundary. Source-self compiler
heads retain both reference and incarnation. `unblocked_attacker_event_version:
1` pins the new occurrence; historical absence emits none.

An optional sacrifice of the ability source uses the existing fixed payment
choice and canonical sacrifice intent. Its version-seven cost contains one
bound source reference; preparation and completion check the original logical
identity, battlefield presence, phase and current payer control. Another
controlled permanent and a returned incarnation cannot replace the source.
The zone owner preserves the permanent's owner destination and replacements
before the result resumes. A paid result may address a sealed occurrence
player through the existing private APNAP discard or public sacrifice owner;
validation checks the locked actor and known, distinct players without reading
their objects before payment. Other optional-effect callers retain their
controller-only validation.

Fixed results addressed to the defending player use the sealed attacker
occurrence, independently from the trigger controller. Blocked events occur
once per attacker even with several blockers. The existing life, mill and
APNAP choice owners execute the result; only the affected principal receives
a private discard choice. Runtime shape validation preserves the separately
owned typed Afflict instruction and rejects ambiguous source scope.

The same sealed defender can qualify a represented single permanent target.
The existing `bound_event_player_controller_schema` resolves that relation for
both trigger target offers and stack revalidation. A target that changes
controller before resolution becomes illegal; the trigger's captured defender
remains available after its attacker leaves or returns. Provoke keeps its
separately validated complete keyword shape.

`rules/event_player_targets.py` owns the shared controller binding. Its closed
symbol set also includes a guaranteed damaged player and spell caster. Both
target offers and stack revalidation resolve the same saved occurrence field;
unavailable fields fail closed. The observer's controller never supplies a
missing occurrence player.

`ability.activated.mana.color-set.v1` binds a compiler-pinned relative object
query to the activating seat and reads only matching public battlefield
objects or that seat's graveyard. It derives colors from current effective
characteristics, feeds manual offers and automatic payment through the same
mode set, and treats an empty qualifying set as a legal activation that adds no
mana. Runtime code does not parse Oracle prose. Wider dynamic or conditional
mana wording remains residual.

The paid commander-identity variant binds its color and activation price
through the same mana authority. Each produced unit carries its original
source and controller in the mana pool. A committed cast that spends one
or more of those units on the controller's own commander binds the specific
commander's command-zone cast count to that spell. The canonical battlefield
entry transaction adds the counters, including one contribution per unit.

`permission.action.static` owns immutable controller- or table-scoped action
permissions discovered from current-face, trusted descriptors on phased-in
battlefield sources. Its closed handlers authorize an owned graveyard land,
controlled-creature activation through the existing as-though-haste owner,
current-library-top visibility and fixed land or spell access, or a fixed
number of additional land plays. Library access revalidates the exact current
top identity and cycle-safe effective public characteristics for both offers
and commands. Qualified actions use the source's live attachment, chosen type,
or controller-relative battlefield facts. A fixed spell mana-value threshold
reads the selected spell face and its announced X. The cost owner previews
payable values from the required minimum, preserves independent source grants,
and revalidates the selected X before placing the spell. An alternative
life price binds the live library permission to the selected spell face.
Printed X is zero. The ordinary cast transaction pays the life price and
any additional costs, lets independent permissions keep their own prices,
and reveals the new private top card after payment finishes. Projection
distinguishes a controller-private look from a
public reveal and exposes no deeper library object. Battlefield sources can also
grant actual Flash in layer six to creature cards their current controller
owns in game zones outside the battlefield. Ordinary cast and Suspend timing
consult the live keyword on the proposed spell face, including the alternative
characteristics of a face-down creature spell. Other permissions and
prohibitions still apply. A scoped library query can read intrinsic and granted Flash
without exposing an unsearched library. Additional-land components
contribute to the current total allowance, while a versioned turn ledger counts
successful ordinary land plays independently of source provenance. Removing,
returning, phasing, or changing control of a source recomputes the allowance
without replenishing prior plays. Historical slot records adapt explicitly to
the ledger, and the existing turn owner resets both formats.
Every represented permission uses the shared current layer-6 component query,
so ability removal suppresses it without a family-specific presence check.
Discovery itself is read-only; ordinary timing, cost, control,
zone-transition, cast, land-play, and commit rules remain authoritative in
their existing owners. Unrepresented wording fails closed rather than falling
back to current Oracle text.

Live battlefield activation grants evaluate current public creature catalogs
in layer-six dependency and timestamp order. An opposing-creature grant
binds each acquired ability to its recipient and scopes the any-color
spending assumption to that activation occurrence and payer. Offers,
affordability, filtered-mana plans and payment use the same scoped context.
The ordinary cost owners retain restricted units, actual colors, colorless
and snow costs, timing and nonmana costs. Losing a donor changes future
offers. An activation already announced retains its bound source.

The pinned activation catalog carries optional strict `power_up` pricing data
beside its distinct once-per-incarnation limit. Existing fixed cost options
feed the source-aware price query, and the same payable alternatives drive
offers, selected-cost proposals and commit revalidation. Pricing reads current
mana cost and canonical battlefield entry history; it never reparses ability
text. The ordinary payment and usage owners commit together after validation.
Historical descriptors without this field retain their original shape;
historical record execution still requires compatible runtime trust provenance.

Fixed ordinary-mana Reconfigure uses two independent source-spanned activation
programs in the same catalog. Both require complete-card admission and sorcery
timing; attaching targets another controlled creature, while unattachment
requires a current creature attachment. Each action pays its own cost.
Current typed activation markers identify Reconfigure at the shared attachment
boundary, independently of Equip pricing and timing.
Runtime binding independently requires the Reconfigure capability when that
typed activation marker is present.

Attaching commits a layer-4 creature-type removal with an explicit
`until_unattached` duration. Its optional `attachment_duration` facts lock the
source and receiver incarnations and attachment timestamp. Losing abilities
does not end it. Control changes and phasing retain the relation; departure,
unattachment or a later attachment expires its applicability. Later animation
still uses ordinary state-based detachment. The zone/attachment family's
`unattach` operation delegates reciprocal mutation to the existing owner.
Older duration and activation payloads omit these new facts. Variable and
nonordinary Reconfigure costs and uncompiled attachment providers remain
residual. [ADR 0120](../adr/0120-attachment-bound-reconfigure-effects.md) records
the duration and operation boundary.

Dynamic self-entry counters also accept a fixed threshold of actual mana units
of one ordinary color spent on the original spell. An optional `mana_color`
qualifier belongs only to that amount source; other amount payloads retain
their existing shape. The handler requires complete-card admission and runtime
binding independently requires `casting.payment.mana_unit_counts` and
`counter.producer.paid_color_self_entry`.

The casting owner records a versioned immutable payment fact for every original
cast in current execution, so an entry-copy effect can acquire the ability
after payment. Counts use concrete paid mana types, including mana spent on
generic or additional costs. Noncast entries and spell copies supply no paid
cast; a current cast missing its required fact fails closed. The resulting
amount enters the existing self-entry and counter-replacement pipeline.
Ability-word labels add no behavior. [ADR 0121](../adr/0121-spell-payment-counts-and-entry-conditions.md)
records the payment, copy and historical-execution boundaries.

Resolution-condition schema six adds results selected by actual units of one
concrete mana type paid for the original spell. Schema seven selects a fixed
same-target replacement before either damage result is applied. Both use the
existing condition and child-effect registries and require independent payment,
condition, prefix and branch capabilities. Older condition schemas retain
their shapes. Copies have no paid mana; missing original facts fail closed.

Mandatory prefixes execute first. A represented single controller-life query
reads the resulting current battlefield, and a private selection starts only
after earlier draws finish. An information-derived target controller uses the
existing announced incarnation, current effective control or controller facts
captured at the canonical departure boundary. It adds no player target and
never follows a returned incarnation. Initial target invalidity still prevents
the whole spell from resolving. [ADR 0122](../adr/0122-paid-mana-resolution-and-target-information.md)
records the ordered program and information-reference boundaries.

Attached tap and graveyard occurrences retain their ordinary event owners.
Both `When` and `Whenever` introduce a tap-state trigger. Fixed destruction
and counter results on `it` use the event's sealed public incarnation;
removing or moving the Aura does not redirect that result, and a returned
incarnation is a different recipient. A fixed attached destruction instruction
instead reads the existing current attachment relation, with the attachment
owner's source-departure LKI behavior.

Tap-state life, mill, damage and bounded poison results that name the occurring
permanent's controller use a distinct occurrence-controller information value.
It reads current effective control of that incarnation or
the controller captured at its departure. The existing controller-information
owner captures that LKI for both stacked abilities and immutable pending
trigger batches through the canonical zone transaction. Aura controller,
artifact owner, and affected controller remain separate. Existing target-index
information codecs and genuinely locked occurrence-player results keep their
contracts. Newly compiled object-controller instructions use the typed
information value; historical `$context.controller` values retain their
serialized event-time meaning. A new incarnation never replaces the referenced
object's departure information. The result adds no player target, and source
departure does not change the locked trigger controller.

Enchanted-permanent graveyard subscriptions inspect before-event attachment
and type facts. They still trigger if the Aura and permanent leave together;
the locked Aura trigger controller receives its represented result. Unknown
antecedents, aggregate occurrences, unsupported player-counter results and
unowned linked reattachment or return instructions remain residual.

Typed continuous-characteristic descriptors own the represented live-state
families. `continuous.ability.fixed-query-keyword-grant.v1` lowers closed
source-controller, source-opponent, or global battlefield queries into
immutable layer-6 effects. The same canonical query scopes fixed layer-7c
power/toughness modifiers and combined characteristic grants. It evaluates
flat receiver unions as one affected set, so an object matching several
branches receives each modifier once. Shared controller and source exclusions
apply outside the union; a branch-local “other” binds only that branch to the
current source reference. These leaves use battlefield type, subtype, snow,
and color facts from earlier layers. Recursive, hidden, numeric, keyword and
state-qualified union leaves are rejected. Existing query payloads retain
their exact encoding when no union is present. An independently supported live
public-state condition can gate this affected set through the conditional
characteristics owner. That owner validates the same closed union template and
uses the same current-source controller and branch-exclusion binder. Changes
to the public condition or source controller update the whole affected set;
the condition is not encoded as a union leaf. Root owner, controller,
visibility and source-reference fields remain reserved to the binder.
Single-set queries also evaluate
type, subtype, color cardinality, token identity, and named +1/+1 counter state
from the current public characteristic boundary; opponent relations exclude
the source controller without enumerating seats in the descriptor. Each
compiled node also declares the exact combat, damage, destruction, or targeting
capability that consumes the granted keyword. Combat-state, ability-qualified,
dynamically counted, conditional, temporary, and unsupported-keyword predicates
remain residual. `continuous.characteristics.leveler-bands.v1` selects one of
two compiler-pinned contiguous Leveler ranges from the source's current public
level-counter count. A typed static component-scope fragment binds every child
program to the parent level symbol and removes the flattened band inventory
from base values before ordinary layer ordering. The shared component query
suppresses every child when the parent is absent. The Leveler component removes
only inactive child `StaticComponentSpec` identities and adds the active
keywords at the source timestamp in layer 6, followed by the active fixed base
power/toughness in layer 7b. Triggered and continuous discovery consult the
surviving component, while the same generic fragment-removal operation
suppresses its materialized activated ability. Copies carry the descriptor but
use their own counters and timestamp. Level Up remains an independent
always-present activation. Room, Prototype, arbitrary striations, unsupported
children, and dynamic count/type-change edges remain outside this boundary.
Ordinary Class level bars reuse the same component query with a typed minimum
public designation: the activation remains a normal current ability, while
each bar's separate static component exposes only its independently exact
children at level 2 or 3. Level advancement emits one source-self normalized
occurrence after the designation changes, so a newly applicable child trigger
uses ordinary APNAP placement. The reusable no-maximum-hand-size component
consults that same current-component snapshot during both cleanup advertisement
and command validation. The noncopiable designation survives type loss,
ability loss, control changes, and phasing on the same permanent and resets at
the canonical zone-object boundary. Every trusted battlefield
`characteristics.evaluate` program contributes one `StaticComponentSpec` to
the source's effective ability fragments. Continuous-component collection uses
that single layer-6 component-presence query for printed programs, explicit
typed grants, individual removals, and remove-all effects; missing or stale
semantic keys fail closed. The applicability snapshot is evaluated through
layer 6 with component filtering disabled only for that bounded recursive read,
so family-specific ability-presence checks are unnecessary. The
`ability.static.conditional-keyword.v1` and
`ability.static.dynamic-power-toughness.v1` fragment handlers preserve closed
self conditions and count-derived modifiers on the effective ability set, then
evaluate them from public battlefield or owner-graveyard state. Copies retain
the typed fragments and reevaluate against current state; phased-out sources
do not participate. Unsupported wording remains residual, and display Oracle
text never selects these behaviors.

`ability.static.colorless-characteristic-definition.v1` is the separate
all-zone Devoid boundary. The selected face supplies one closed copied fragment;
after layer-1 copy values, the characteristic evaluator removes every color in
layer 5 as a CDA. Later layer-5 additions may add color, and layer-6 ability
removal cannot undo the already applied color result. A keyword string or
matching display prose without the typed fragment is inert. Untyped grants,
text changes, face-down producers, and dynamic characteristic counts remain
outside trust rather than introducing a family-specific layer-6 applicability
path.

`ability.static.all-creature-types-characteristic-definition.v1` is the
parallel all-zone Changeling boundary. It adds the pinned CR 205.3m creature
subtype vocabulary in layer 4 as a CDA after copy values and before later
non-CDA type setting. Existing target, combat, trigger, and count consumers use
the rendered effective type line; the former combat-only Changeling shortcut is
not an authority. Face-down objects and untyped or text-changed producers remain
outside trust, and the definition performs no dynamic characteristic read.

`casting.bestow.fixed-mana.v1` validates one complete-card-bound fixed Bestow
descriptor. The casting owner alone turns it into an alternate cost, Aura type,
target schema, and identity-pinned preparation effect. Cost-option effects use
the same trusted stack continuation whether or not the permanent has a separate
spell-effect program, and cost calculation evaluates each option using its
server-authored spell type. Target revalidation, attachment, and
bestowed/unattached characteristics remain in their existing generic owners;
clients never infer Bestow from Oracle or reminder text.

`casting.morph.fixed-mana.v1` owns the bounded ordinary fixed-mana Morph
descriptor. One trusted source-pinned complete-card certificate exposes a distinct private
face-down cast offer and an identity-pinned `turn_face_up` priority action.
The face-down method applies its 2/2 colorless nameless typeless creature
values in copy layer 1b, survives only stack to battlefield, suppresses static
runtime components and printed trigger discovery while the source is face
down, and reveals through the projection and zone-journal owners. Turn-up
eligibility previews the same object's effective face-up keywords, so a
represented layer-6 Morph removal blocks payment. Arbitrary static ability
addition/removal, copy, dynamic counts, Megamorph, other face-down methods,
variable and nonmana costs, and residual turn-up behavior remain outside
trust; no family-specific Oracle interpretation supplies them.

An unconditional source-self all-colors definition uses a separate closed
all-zone fragment. It emits a characteristic-defining layer-5 operation before
ordinary color effects, including after copying. Later-layer ability removal
does not undo a color effect that has already applied. Face-down values suppress
the printed definition. A live all-colors grant to other battlefield permanents
uses the existing fixed-setting component instead: current controller, nonland
membership and timestamps determine its affected objects. Its land-type sibling
retains the existing type and intrinsic-mana owners. Conditional or selected
definitions and color-identity exceptions remain residual.

`ability.activated.unearth.v1` owns the bounded ordinary fixed-mana Unearth
activation descriptor, and `generic.unearth.v1` lowers its return and delayed-
exile results to one typed intent. Runtime admission requires the compiler's
complete-card certificate, then uses the shared activation proposal and commit
owners. Resolution delegates the card move, zone-object Haste grant, public
noncopiable designation, destination replacement, delayed trigger, and CR 400.7
reset to their canonical owners. In current games the affected permanent's
controller chooses among applicable ordinary replacements for a later
departure. A move already headed to exile bypasses the Unearth replacement.
Unmarked records use the historical Unearth priority. Countered, stale,
partial-card, copied, granted, multiface, and nonordinary-cost variants fail
closed without interpreting Oracle or reminder prose.

`casting.kicker.fixed-mana.v1` owns the ordinary-mana Kicker descriptor. Strict
binding uses the validated price to require the fixed-mana capability directly
for a fixed price, or the positive generic-X capability for a positive-X price.
The positive-X capability depends on the fixed-mana casting owner. The handler
contributes an optional additional total-cost branch only when the compiler's
complete-card admission certificate is exact, and commit
revalidates the descriptor before payment. The selected cost records one typed
paid-Kicker spell fact that zone replacement and normalized entry events capture
before CR 400.7 reset.

`casting.alternative-cost.fixed-public.v1` validates one source-spanned closed
alternative-cost descriptor and requires complete-card admission. The casting
owner alone converts it into a cost option and revalidates its current ability,
public eligibility, fixed mana vector, and at most one typed nonmana payment at
commit. Freerunning, Prowl, Spectacle, and Surge consume canonical turn-history
events; plain forms may consume the active turn or a current controlled
basic-land subtype. The handler creates no casting-legality, payment, history,
zone-transition, or runtime Oracle-text authority of its own.

The nested condition's version two represents a current basic-land pair or a
controlled commander for an intrinsic zero-mana alternative. It is valid only
with the zero replacement mana vector and no bundled nonmana payment. The
existing cast-option owner keeps the normal price and rechecks the condition
on acceptance. Borrowed designated commanders qualify, copies do not acquire
the designation, and phased-out sources do not qualify. An alternative price
does not grant instant timing or bypass a casting prohibition. Taxes and other
supported mandatory costs still enter ordinary total-cost determination.

`replacement.zone.kicked-entry.v1` consumes that immutable fact for one closed
mandatory self-replacement. It creates a nested +1/+1 counter event and an
optional affected-object Flying, First Strike, Haste, or Trample grant, then
delegates commitment to the existing counter and entry-keyword owners. Partial
cards, unsupported costs, kicked triggers, spell riders, dynamic quantities,
and open entry effects fail closed without Oracle interpretation.

`ability.activated.self-zone-move.v1` owns the corrected activation origin and
closed movement descriptor for source-self hand returns and tapped
reanimation. `generic.self-zone-move.v1` lowers it to an intent pinned to the
stack source's physical and logical incarnation. Resolution revalidates the
origin and current Aura form, then delegates destination replacement, owner-
zone routing, tapped entry, attachment cleanup, normalized zone events,
projection, and replay to the canonical zone-transition owner. Battlefield
materialization uses the shared descriptor-driven complete-card admission
query; no handler-family check or runtime Oracle-text comparison participates.

The `effect.life` family accepts the compiler's fixed direct-player and
opponent relations without adding a second life owner. Targeted gain, loss,
and opponent drain revalidate the selected active player before resolution;
each-opponent drain derives the current opposing seats. All requested changes
enter the existing replacement-aware life batch so multiplier choices,
journaling, trigger records, rollback, projection, and replay retain their
canonical behavior.

`participation.untap-step.static.v1` lowers closed source, attached-object,
global, and other-player static wording into immutable CR 502 participation
values. The runtime query evaluates the complete typed `ObjectQuerySpec`
against current effective battlefield characteristics and current controller
and attachment relationships. A pure planner produces prohibited and
additional untap identities; `quorune/untap_step_coordination.py` commits them
through the canonical untap owner and holds triggers until upkeep. Maximum
untap limits have a typed fail-closed descriptor but are not compiler-promoted
as supported selection behavior. Optional, variable, qualified, phasing, and
selection variants remain residual. Runtime code does not inspect Oracle text
to decide untap participation.

`replacement.token.additional.v2` represents the closed mandatory fixed
additional-token family. Its descriptor carries an optional card-type and
subtype filter plus one immutable token definition. Inert `display_text` is
separate from typed keyword and activated-ability descriptors; current runtime
code never interprets that display string as Oracle authority. The replacement operation
updates the existing `token.create` event atomically, so newly added token
characteristics participate in the normal replacement rediscovery loop while
the same source cannot apply twice. The token owner commits every resulting
specification with one creation timestamp only after APNAP ordering completes.
The v1 handler remains registered solely for pinned reviewed semantic-pack
compatibility. Historical Game Record v3 token descriptors receive one
compatibility-only field migration without parsing or trust promotion. Optional
choices, quantity multipliers, state-derived token
definitions, and modified entry instructions remain unsupported.

`continuous.characteristics.fixed-public-state.v1` accepts both its historical
scalar condition payload and the additive typed object-query condition schema.
Source and attached-object queries are evaluated in the runtime domain against
effective layer-5 characteristics; the rules snapshot receives only their
boolean results. Fixed public object counts reuse the characteristic quantity
resolver and skip this layer-6/7c component while resolving that boundary, so a
type-changing effect can change the count without creating a characteristic
evaluation cycle. Direct attacking, blocking, tapped, untapped, enchanted,
equipped, and modified affected sets use the same `ObjectQuerySpec` permanent-
state predicate. Declaration restrictions consume the same snapshot for their
closed public conditions; they do not add a combat-local query registry. No
runtime Oracle parser or parallel applicability registry is involved.

Fixed conditional recipient roles are additive data on the existing
`continuous.characteristics.fixed-public-state.v1` descriptor. Each role is
validated against its exact target query; unique-creature roles also require
the complete exactly-one count condition. Separate descriptors retain one
source condition with distinct component indices for self and other recipients.
Commander presence reads current designation, owner, controller, zone and
phasing facts. Type changes, creature counts, commander control, source ability
loss and departure immediately change the ordinary layer-6/7c contributions.
Historical descriptors omit the recipient field and keep their encoding.

Public zone conditions use only current hand or library lengths and exile
ownership/card status. Each active player's hand or library is evaluated
separately. Face-down exiled cards count for their owner without consulting
identity or visibility, while tokens do not satisfy a card predicate. Public
object references and authorized identity projection remain the existing
visibility owner's responsibility. Draw, discard, mill, zone changes and source
control or ability changes recompute the ordinary conditional modifier. These
facts use the existing schema-four boolean fact envelope and retain older
condition payloads unchanged.

`continuous.characteristics.public-state-keywords.v1` retains complete typed
keyword fragments behind the same public-state predicate and target relation.
Its keyword labels and fragments use the ordinary query-grant validator;
fixed generic ward and protection keep their established consumers. Conditional
combat and spell-cast keyword triggers use the current recipient's fragments.
The earlier characteristic-only descriptor continues to reject fragment fields.
An already created trigger retains its consequence when the live grant ends.

An unconditional grant of fixed life-payment Ward to the source controller's
other creatures retains the payment as a typed Ward fragment. The recipient's
current ability generates the ordinary Ward trigger when an opponent targets
it. The source's own Ward remains an independent printed ability.

`modification.cast-cost.public-state.v1` wraps the existing public cast-cost
modifier with one typed live public-state predicate. The cast-cost collector
uses the shared condition evaluator before returning the ordinary modifier to
the total-cost owner. Offer and commit use that same collector, preserving
current ability presence, source control, generic floors and colored payments.
Fixed spell subjects also accept disjunctions of represented types and colors.
An unqualified first or second spell uses the caster's complete committed cast
history for the turn; a type-qualified ordinal counts only matching spell
types. A multicolor spell receives one modifier for a matching color union.
Ordinal predicates that require historical colors, subtypes or payment choices
remain unsupported by the card-type history schema.

`permission.cast.self-zone-public-state.v1` evaluates an explicit self-graveyard
permission against the same typed public-state facts. Outside the battlefield,
the condition's controller-relative facts use the card's owner through a shared
immutable source view. The ordinary casting proposal still owns timing, cost,
target and current-zone checks. The earlier controlled-subtype permission
descriptor retains its existing schema and behavior.

Controller-count conditions also accept a closed pair of canonical subtypes
joined by “or” or “and/or”, with one shared tapped or untapped qualifier. One
public query counts each matching permanent once, including a permanent with
both subtypes. Bare creature-subtype nouns include noncreature Kindred
permanents; they do not add a creature-type requirement. Current control and
phasing govern membership. Changing the condition revokes a later graveyard
cast offer. Casting checks the condition before mana abilities; payment retains
the legal cast's locked cost and ordinary resolution when a qualifying mana
source departs.

`permission.cast.self-public-zones.v1` adds only the card owner's explicitly
declared graveyard or face-up exile origins. The descriptor contains typed zone
data and requires complete CardProgram admission and the current selected-face
component. It retains ordinary timing, mana and additional costs, hand casting,
and resolution destinations. It supplies no Flashback exile replacement or
temporary designation. New incarnations use their own printed permission;
face-down cards and unrepresented condition, cost or restriction tails fail
closed. Existing conditional self-graveyard schemas retain their gates.

`permission.cast.self-graveyard-discard.v1` supplies a separate paid graveyard
method. Its sealed fixed count adds selected-hand discards to the ordinary
printed mana cost through the canonical additional-cost owner. Current owner,
source face, whole-program admission and ability-component presence gate that
method. Normal hand casting and an independent ordinary zone permission retain
their own costs. Revalidation binds the selected method to its normalized
discard descriptor before payment; replacements and atomic movement remain
with the existing zone-cost transaction. The permission is repeatable and
retains ordinary resolution destinations and timing.

`permission.cast.self-graveyard-fixed-payment.v1` supplies an intrinsic method
with fixed replacement mana or fixed additional life and selected resources.
Its immutable payment value distinguishes an alternative price from costs added
to the existing mana price. The ordinary zone-permission reader excludes this
method: zone access and its sealed price must be selected together. Current
owner, face, whole-source admission and the shared ability-component key gate
discovery and commit. Replacement prices cannot combine with another
alternative; an additional-resource method can use an independently applicable
global mana alternative while retaining every resource payment.

The canonical casting owners select and commit one fixed life payment together
with a selected discard, sacrifice or graveyard exile. Their shared closed
codec is used by both offer selection and commit validation. Mana abilities
remain available before the resources are paid; tapping a mana creature and
then sacrificing it for the same spell is legal. Normal hand costs, resolution
destinations and the earlier fixed-discard wire remain unchanged. Variable or
conditional prices, multiface or copied sources, other printed cost methods,
and unrepresented entry or surcharge consequences remain outside this family.

The same quantity boundary supports versioned distinct basic land types,
graveyard card types, colors, maximum/total mana value and colored mana-symbol
counts. It reads current copy/type/color data only through layer 5. Exactly two
leaf quantities may be added without conflating them with a union; fixed
positive multipliers and nonnegative offsets remain explicit. Paired all-zone
power/toughness definitions retain independent field offsets. Legacy count and
definition payloads retain their existing codecs. Controller hand-size arithmetic
reads only the unfiltered zone cardinality. Source-counter values support fixed
positive multipliers and nonnegative offsets, including their composition.
All-graveyard definitions also count instant or sorcery cards through the public
query boundary. Hidden characteristic reads, power/toughness aggregates and
arithmetic outside the represented fixed forms remain unsupported.

`controller_opponent_count` is a versioned public-roster quantity for the
represented free-for-all profiles. It counts other players still in the game
without reading objects or hidden zones. Resolution amounts use the locked
controller and current roster at the instruction boundary; a departed player
does not remain in a count captured when the spell was announced. The same
quantity supports fixed arithmetic and independently exact result owners.

Public-state condition schema 6 composes two through four flat typed leaves
with `all` or `any`. The snapshot owner captures each leaf separately from the
same source and public state, preserving distinct query quantities and status
facts. Static consumers retain their layer-timing exclusions for every leaf.
Intervening-if triggers evaluate the whole condition at occurrence and again
at resolution. Legacy condition codecs remain unchanged; missing snapshots,
unknown leaves and unsupported nested or mixed conditions fail closed.

Devotion has a distinct versioned quantity reduction through `devotion.py`.
Under CR 700.5a it reads current mana costs after copy, control and text effects,
before later characteristic changes. One hybrid symbol contributes once to a
two-color union. Typed fixed static increases use the existing current ability
component map and cease after ability removal, phasing or source departure.
Characteristic definitions, resolution amounts, mana production and self cast-
cost reductions and closed devotion comparisons share this owner. Every newly
compiled consumer declares the devotion capability separately from its result
capability.

Compiled token quantity replacements participate only while their source's
current static component is present. The shared token discovery path reads
that component map before materializing a replacement. Legacy descriptors
retain their existing compatibility boundary; a current typed descriptor
requires an integer schema version. Counted token results enter the ordinary
replacement, simultaneous entry and state-based stabilization transaction.

`continuous.attached.fixed-characteristics.v1` keeps one reciprocal live
attachment relation while lowering its closed operations into layers 4, 5, 6,
7b, and 7c. It supports fixed or typed public-query power/toughness, base
power/toughness, type, subtype, color, and separately trusted keyword changes.
An Aura or Equipment line whose outer characteristic grammar is already closed,
or a source-controller, source-opponent, or global live battlefield query, may
also carry exactly one quoted activated, fixed-output mana, or triggered
ability. The compiler lowers that quote to a separately keyed exact CardProgram
and adds only its typed `GrantedActivatedAbilitySpec` or
`GrantedTriggeredAbilitySpec` in layer 6. Granted activations may preserve the
closed mana, tap, untap, source-sacrifice, life-payment, selected-object, and
represented restricted-mana costs already owned by the activation transaction.
Activation and trigger discovery bind the program to each affected recipient,
suppress it when the current grant is absent, and never execute the quote as
runtime text.
Dynamic quantities resolve through the shared cycle-safe layer-5 boundary; an
"other" attached-object quantity excludes the attached subject rather than the
Aura or Equipment source. Ability removal is ordered before additions from the
same effect, and the shared static-component query determines whether the
source still contributes any component. Exact attached restraints may carry a
typed declaration fragment and an all-ability or nonmana activation
prohibition; source-controller relations remain anchored to the granting
source.

An attached bonus can depend on a named Equipment worn by any creature
controlled by the source's controller. Another player can control the
qualifying Equipment. The condition reads current names and types through
layer five and follows reciprocal live attachments. The bonus and granted
keyword still apply to the original source's own recipient.

Relative attachment counts use a versioned `attached_to_recipient` quantity.
The resolver follows the source's reciprocal attachment relation and counts
the recipient's current Equipment or Aura/Equipment union, including the
granting object when it matches. Each physical attachment counts once;
controller changes do not change membership. Reattachment, phasing and source
departure reuse the existing relation and layer-5 quantity boundaries.

Names, text changes, open target-relative state, multiple quotes, source
discard or exile, energy, loyalty, variable, dynamic, alternative-zone or
usage-limited activation costs, external attachment-source references, and
untrusted granted rules remain outside this owner.

`rule.cast.*.v1` components discover only current trusted battlefield sources
whose shared layer-6 static-component fragments still apply. One immutable
descriptor carries the player scope, public spell query, fixed condition,
origin-zone restriction, one-per-turn maximum, or chosen-name relation.
`rules/casting/proposal.py` consumes timing and prohibition results during both
offer and commit, using the canonical cast journal for supported all-spell and
noncreature limits. Attached-player limits use the reciprocal player-
attachment owner. `rule.stack.uncounterable.fixed-query.v1` is consulted by the
canonical stack-counter operation at application time, so source departure,
phasing, control, or ability removal changes the verdict without mutating the
stack object.

`restriction.activation.fixed-public.v1` uses that same current-component
boundary and the existing activation availability path. It compares current
public object predicates, typed mana and loyalty classifications, chosen names,
or reciprocal attachment relations; it never creates a second activation
catalog. The exact attached untap compound contributes an ordinary
`UntapStepParticipation` to the existing untap planner. Dynamic, temporary,
cost-changing, target-relative, granted, copied, and unrepresented compound
forms remain unavailable rather than being inferred from Oracle prose.

Fixed player restrictions pass the authenticated acting seat into the shared
activation verdict. Own-turn-only restrictions cover mana abilities and
abilities outside the battlefield. Source-turn opponent restrictions can
instead select only artifact, creature and enchantment permanents, leaving
ordinary land abilities and Cycling from hand available. Automatic mana-source
discovery and payment commitment use the same current prohibition filter,
including recordless token abilities. Current source ability loss, phasing,
departure and control changes recompute both cast and activation restrictions.
Already committed stack items continue to resolve.

## Ownership boundaries

Components receive immutable source-authorized facts, never
`CommanderEngine`, mutable `GameState`, projection internals, or persistence
objects. They do not select by printed card name or Oracle ID. Each subsystem
owns its event model, ordering, replay continuation, validation, and final
commit:

- [damage](damage.md) and [prevention](prevention.md)
- [drawing](drawing.md)
- [counter placement](counter-placement.md)
- token creation through `quorune/token_creation.py`
- [continuous-effect decisions](../adr/0020-continuous-effect-duration-and-applicability.md)

The token owner collects controller-scoped components for the affected creator
and global quantity components from active battlefield sources. The creator
chooses among applicable replacements before token identities are allocated.
Whole-event multiplication keeps each specification, including copy values,
entry state, and attack-destination associations.

The [extension guide](../extension/runtime-component.md) defines the contributor
workflow. Architectural rationale remains in
[ADR 0007](../adr/0007-cardprogram-runtime-components.md),
[ADR 0010](../adr/0010-replacement-event-tree-and-token-owner.md),
[ADR 0011](../adr/0011-counter-placement-event-and-mutation-owner.md), and
[ADR 0008](../adr/0008-runtime-trust-and-governance-hardening.md).

### Aura affinity and modified cast targets

The ordinary total-cost modifier can count Auras controlled by the
caster, including Auras attached to another player's permanents. Each
source applies to enchantment spell costs. The committed Aura spell's
original battlefield targets use current public attachment and counter
facts. A qualifying target queues one private draw for the source
controller. The queued draw keeps its controller if the Aura later
loses its target.

### Fixed attached otherwise stats

Complete fixed additive P/T alternatives on an enchanted creature use the
existing attached and public-condition owners. The compiler emits the
otherwise modifier as a source-bound base and adds the difference between the
two printed modifiers while the recipient condition holds. Both components
remain ordinary layer-7c modifications with one attachment and source lifetime.

The condition reads the enchanted creature's current color, types or combat
state, independently of the Aura and either controller. Recipient ability
removal does not remove its Aura effects. Source departure removes both stat
components, and resulting toughness follows ordinary state-based actions.
Base-setting, permission, variable and unrepresented otherwise branches stay
outside this fixed additive production.

### Qualified copy-entry choices

Intrinsic copy entry keeps its historical schema-1 selection contract. A
schema-2 descriptor adds closed public Equipment, nonland, fixed current-power
and entered-this-turn predicates through the same replacement owner. The
prospective entry controller supplies any relative controller relation. These
choices do not target, so Hexproof and Shroud do not remove eligible choices.

Eligibility reads current characteristics and the current incarnation's public
entry history. The selected copy then retains separate copiable values,
excluding temporary stat changes, counters, attachment state and unrelated
effects. Typed copied programs and entry replacements keep their existing
ownership. Cascade may put a permanent onto the battlefield in time to become
an eligible copy source, including during another player's turn. Hidden-zone,
unknown-exception and unrepresented recursive copy forms remain outside this
contract.

### Conditional queried declaration grants

`compiler/conditional_declaration_grants.py` composes an independently closed
public condition with a closed battlefield query and one recipient-relative
declaration fragment. Pure grants use the existing schema-6
`continuous.declaration.public-state.v1` descriptor, with no added keyword or
power/toughness modifier. The same module retains the existing mixed
characteristic-and-declaration compiler path, exported through its original
`declaration_nodes` entry point.

The static source's current controller supplies both the condition actor and
recipient query. Current matching entrants receive the grant; source departure,
ability loss, control changes, and query membership changes recompute it. The
existing layer-6 and combat declaration owners govern both blocker domains and
accepted commands. Source-relative opposing-controller rules and incomplete
conditions or sibling clauses remain residual.

### Temporary blocking capacity

Plain instructions allowing one referenced creature to block additional or
unlimited creatures this turn create `ResolvedBlockCapacityRule` values in the
existing duration journal. They retain the affected incarnation, accumulate
separate additional permissions and survive later ability removal. A departed
or returned incarnation cannot inherit a pending or resolved permission.
Direct creature targets use ordinary resolution revalidation; an optional fixed
power/toughness modifier remains a separate characteristic component. Cleanup
expires both components through the existing journal owner. Blocking capacity
does not waive evasion, tapped-state or other declaration restrictions.

### Combat-bound blocking requirements

Printed Provoke lowers through the existing keyword event production, creature
target authority and optional-effect choice. The attack event binds the exact
defending player. Tapped creatures remain eligible targets; ordinary target
revalidation checks their current controller and incarnation at resolution.

Choosing apply commits an immutable attacker/blocker relation in the current
`CombatState` and delegates untapping to the canonical tap-state owner. Stun
can replace the untap. The existing declaration solver maximizes current
requirements while retaining evasion, capacity, tapped-state and optional-cost
rules. Re-tapping may make the required block impossible. Later ability loss
does not remove the resolved rule; departure or a new incarnation cannot
substitute a combatant. Resetting combat expires all such relations.

Closed runtime shapes independently require the Provoke, optional-choice,
requirement, untap and target-revalidation capabilities. Unsupported keyword
parameters, riders and unrepresented grants remain residual.
[ADR 0123](../adr/0123-combat-bound-blocking-requirements.md) records the operation
and persistence decision.

### Conditional chosen characteristics

`continuous.characteristics.conditional-chosen-designation.v1` gates an existing
schema-1 chosen-characteristic descriptor with a typed current public condition.
It delegates both the retained designation and recipient query to
`ChosenCharacteristicsHandler`. The compiler may resolve a plural continuation
to one explicit, independently closed chosen query in the same complete static
paragraph. Its unconditional component remains separate from the conditional
component.

The ordinary public-state snapshot owner supplies the source's current
controller facts. Query recipients and retained per-incarnation choices remain
live through control changes; departure clears the choice, and re-entry asks
again. The shared static-condition validator rejects numeric characteristic
conditions that would need a separate layer-timing owner. Existing chosen-query
schema-1 descriptors retain their shape and behavior.

### Source chosen-color mana

`ability.activated.mana.source-chosen-color.v1` combines the shared closed mana
activation-cost descriptor with `ChosenColorManaOutput`. The output occupies the
existing tagged `dynamic_mana_output` field; fixed, color-set, and public-quantity
encodings retain their shapes. Literal amounts, an optional fixed alternative,
and existing spend restrictions form a closed output contract.

The mana runtime reads the source's retained public WUBRG designation. Explicit
activation, automatic payment, and land-produced-color discovery use the same
current modes. The activation owner captures the original source color before
all costs, so source or selected-source sacrifice cannot erase it. Public
quantity mana retains its post-object-cost, pre-source-departure snapshot. The
existing payment/usage transaction is delegated to
`rules/activation/payment_commit.py` without changing cost order or mutation
owners. Mana still resolves immediately for the current activator. Departure
clears the designation and re-entry obtains a fresh choice.

### Endure from an original creature entry

The trigger retains the original nontoken entrant and the original counter
source. The amount counts every counter on the source at resolution or at
its last known battlefield state after departure. Endure applies to the
entrant's original incarnation using its current or last-known controller.
A positive amount uses the existing counter or Spirit choice. At zero the
instruction has no result.

### Entry color exclusions and tapped paragraphs

`replacement.zone.entry-color-exclusion.v2` validates one excluded canonical
WUBRG color. It delegates to the existing intrinsic entry replacement producer,
which offers only the remaining values to the battlefield destination controller.
The plain schema-1 color and creature-type descriptors keep their encodings.
Both variants participate in duplicate same-kind choice scoping.

`compiler/entry_color_composition.py` recognizes complete unconditional
enters-tapped plus bound as-it-enters color paragraphs. It emits separate,
independently owned tap-state and designation descriptors with the full original
source span. The canonical immutable replacement journal orders and applies
them; the zone owner stores one choice and tapped state on the entering
incarnation. Unknown exclusions, ambiguous subjects, conditional prefixes and
unrepresented sibling clauses remain residual. Chosen-color mana and spending
restrictions continue through their existing shared output and payment owners.

### Own-turn spell reduction by creature power

The fixed casting modifier can use a public count of controlled
battlefield creatures whose current effective power meets a fixed
minimum. The count includes the provider if it qualifies. Offer and
submission both use the ordinary total-cost calculation for the current
controller's turn. The result reduces generic mana after increases and
before the final price locks. Colored mana, explicit colorless mana and
additional nonmana costs retain their own payment rules.

### Fixed Spree mode costs

`SpreeModeCosts` binds one canonical literal mana vector to every printed mode of
an existing complete nonrepeating modal spell. The compiler retains the original
whole source span and independently closes each branch before emitting the
version-1 `spree` casting-cost schema. Ordinary modal encodings remain unchanged.

The casting cost owner expands finite distinct mode sets into correlated cost
options before total-cost modifiers. Each option carries the exact selected
mode target schema and adds those prices to its existing base, including a free
base. The shared affordability, target validation and payment owners enforce
that binding; resolution retains printed mode order and ordinary copy behavior.
Variable prices and incomplete mode bodies remain residual.

### Fixed Tiered mode costs

The version-two Tiered price map closes one required printed mode and its
additional mana vector. The shared priced-mode owner attaches that vector to
each ordinary or alternative base before modifiers and payment. It offers
only the selected mode's targets. A free base still pays the selected
addition, and resolution and spell copies consume the original mode.

A conditional additional-combat branch untaps the resolving controller's
creatures in any phase. It queues another combat only during that controller's
current combat. The queued phase follows directly without adding a main phase.

A delayed combat-to-opponent branch binds its target to the resolving spell
and the current turn. The committed damage owner discovers one trigger per
controlled creature that actually deals combat damage to that opponent.
Each trigger creates one tapped Treasure. This event-time creature test is
independent of a separate resolution-locked characteristic modifier.

### Fixed Entwine mode costs

`EntwineModeCost` binds one fixed additional mana vector to every mode of a
complete choose-one spell. The version-1 `entwine` cost schema admits one
ordinary mode or all printed modes. Intermediate subsets, repeated modes,
variable or complex prices, and unresolved sibling modes remain residual.

The existing cost-option and target owners bind each selection before total
cost reductions and payment. Choosing all modes adds the Entwine price once,
including when a typed permission waives the base mana cost. Resolution uses
printed order, so later modes observe the results of earlier ones. The same
public mode and cost-option fields serve offers and accepted commands.

### Creature-subtype Offering

A printed Offering declaration adds a casting branch tied to one currently
controlled permanent of the declared subtype. The caster chooses its
incarnation before paying. The mana cost of that permanent reduces the total
through the existing casting price owner. The Offering branch grants ordinary
instant timing and pays a typed sacrifice as part of the cast. The ordinary
printed price remains available in an ordinary casting window.

### Fixed mana Emerge alternatives

`FixedManaEmergeSpec` declares one ordinary mana alternative for a normal
creature card. The cost owner binds each option to a selected controlled
creature's current incarnation and mana value. The existing sacrifice-cost
owner retains selection, payment, owner-zone routing and committed events.

Emerge reduces generic mana in the total after cost increases; excess reduction
cannot pay colored or colorless obligations. A selected creature may tap for
mana before being sacrificed. Validation after mana payment requires that same
incarnation to remain available. Offers and submissions share the selected
option and existing sacrifice-card fields, including their ordinary aliases.
Copied characteristics supply current mana value. An ordinary cast retains its
printed cost, mana value and cast triggers without an Emerge sacrifice.
Complex prices, qualified sacrifices, other card forms and unresolved
Emerge-paid result bodies remain outside this family.

### Fixed mana Replicate and repeated additional payments

`FixedRepeatedManaCostSpec` and the common optional-cost expansion represent
source-pinned positive ordinary-mana costs and immutable paid counts. The
Multikicker and Replicate owners retain distinct descriptors, cost options and
count fields while sharing that arithmetic. Additional payments enter the
total before increases and reductions and remain optional with a free base.

`FixedManaReplicateSpec` binds one complete printed instance on a normal
instant or sorcery. A paid cast creates one trigger with the correlated count
and a locked spell template; an unpaid cast creates none. The existing spell
copy targeting owner validates the separate typed trigger, offers independent
new targets or retained targets, and creates copies through the ordinary copy
owner. Countering the original leaves its trigger intact. Copies revalidate
targets and do not count as casts or trigger Replicate again. Existing Storm
descriptors, copy choices and historical continuations retain their format.

Variable, nonmana, zero-priced, repeated or granted instances, permanent spells
and unrepresented sibling bodies remain residual.

### Fixed Cleave text variants

`FixedManaCleaveSpec` binds one fixed alternative price to independently closed
normal and bracket-removed bodies. Bracket derivation is compiler-only and
rejects malformed, nested or empty brackets. All body paragraphs participate;
an unknown sibling prevents the pair from closing.

Overload and Cleave share immutable body fingerprints, paired-program assembly,
leaf closure and price/program correlation through the closed
`SpellTextVariantKind` values. Their source productions and serialized spell
choices remain distinct. Cleave keeps each body's actual target schema, so
both can be targeted or both can have no targets. The selected program has an
empty mode list and its complete-source certificate remains mandatory.

The normal price retains bracketed restrictions. Paying Cleave selects the
derived program before target validation and rechecks it at commit. Copies
retain that program and its remaining restrictions. Existing target
revalidation, live quantity queries, private draws, total-cost modifiers and
zone owners execute the typed effects. A free normal base cannot select the
broader Cleave body. Unclosed bodies, complex or variable costs, repeated
instances and unsupported source forms remain residual.

### Fixed Overload text variants

`FixedManaOverloadSpec` binds one fixed alternative price to fingerprints of
the normal and overloaded spell bodies. The compiler derives the target-to-each
body and requires both forms to close through existing effect owners. It emits
a separate `spell_variant` program with no target schema. Both programs retain
the original Oracle identity, source spans and complete-source certificate.
Missing derived lowering keeps the whole card residual.

The existing `cost_option` selects Overload. The casting owner correlates the
price and complete generated program before validating targets, then checks
the same choice at commit. The overloaded program has no modes or targets;
live object sets are sampled by ordinary query/effect owners at resolution.
Hexproof does not stop the effect, while applicable damage protection remains
effective. Printed mana value is independent of the alternative price.

The canonical copy owner retains the selected semantic program without new
target or mode choices. Ordinary casting remains targeted. A separate free
normal base cannot waive the chosen Overload price. Base-zone alternatives
retain their existing order through `rules/casting/base_cost_options.py`;
additional costs and total-cost modifiers keep their existing owners.
Variable or complex prices, variable printed bases, unclosed bodies, repeated
instances and other source forms remain residual.

### Activated abilities from linked exile

A linked Food grant reads the source’s current battlefield ability and gives
its controller’s Food artifacts a layer-six reference to the original ability
pair. The public graveyard trigger records only a committed exile incarnation.

A targeted graveyard exile can also authorize a copied creature token as a
committed follow-up. The exact resolving activation retains the public
graveyard incarnation's copiable snapshot. The canonical token copy owner
uses that snapshot to apply the fixed colors, creature subtype, and base
power and toughness. Copied abilities and applicable physical faces still
follow ordinary token creation and entry.
The activation query reads Layer 6 characteristics from current face-up linked
creature cards. It binds trusted, represented battlefield activations and
intrinsic mana abilities without recursively reading the donor's activation
offers. Each offer retains the linked source and donor incarnations and
original ability identity. Commands and payment use the Food as the source.
An activation already on the stack retains that source and its effect when
the donor leaves exile or the grant ends.

### Differently named battlefield activation grants

A live static component grants the represented battlefield activations of
current creatures controlled by the recipient's controller whose current names
are disjoint from the recipient's. The ability query reads the existing Layer 6
snapshot, including direct grants and ability loss. It applies the remaining
cross-object grants in dependency order, reevaluating each step and using
continuous-effect timestamps to break dependency loops. Each donor incarnation
and ability instance binds separately. Activation costs, timing, targets and
self-reference use the recipient. Once placed, the ordinary stack ability
retains its result when the donor leaves or the grant disappears.

### Fixed instant and sorcery stack copies

`FixedStackSpellCopySpec` represents one copy of a current instant or sorcery
spell, with an optional current-controller restriction and explicit permission
to choose new targets. The compiler retains the original source span and
routes the same closed shape through spell, triggered, activated and granted
ability lowering. Existing target validation and the staged stack-copy choice
owner create the independent copy through `CopyStackItemIntent`.

The copy retains modes, X, casting choices and original target incarnations.
Unchanged targets can be retained after becoming illegal; newly selected
targets must be legal. A departed and returned object is a new target only
when explicitly selected as one. The copy producer still needs its own target
spell to remain legal at resolution. Copies are not casts and pay no new costs.

These programs declare a complete-source boundary. Current-source validation
checks the compiler's exact whole-card certificate, preventing an independently
recognized copy clause from executing beside an unclosed printed sibling.
The existing handler-based admission contract remains unchanged. Multiple
copies, extra qualifications, and type or color exceptions remain residual.

### Ordinary Conspire tap payments and copy triggers

`FixedConspireSpec` binds one printed Conspire instance to an optional pair of
creature tap costs. The current object query supplies untapped controlled
creatures; each must share a color with the current spell. The two creatures
may match different colors of a multicolored spell, and their summoning
sickness does not prevent this nonsymbol tap cost.

Each represented pair has an ordinary cost option bound to its current logical
incarnations. Existing affordability and mana-payment owners exclude those
creatures as mana sources. The casting owner revalidates the pair after mana
payment, then commits it through the existing tap-cost owner. A departed and
returned creature invalidates the prior option. A free base retains the
optional tap payment.

The paid fact creates one separately validated Conspire trigger using the
existing spell-copy template and target-choice owner. Countering the original
does not remove the trigger. Copies can retain or change targets and are not
casts; their effects use the ordinary runtime owners, including token copying.
Existing Storm prompts, logs and saved continuation shapes retain their format.
Multiple or granted instances, permanent spells, variable printed bases, mixed
consuming payment mechanics and unresolved sibling bodies remain residual.

### Source conversion and upkeep handoffs

More Than Meets the Eye binds a fixed alternative price to the original
card's back face. A legal cast from a permitted zone pays that price with the
normal tax, additional costs and cost modifiers. The back face supplies the
stack and entry characteristics, and the front face supplies mana value.
Living Metal adds Artifact and Creature to its source in layer 4 during the
current controller's turn.

The opponent-upkeep source handoff uses the original trigger controller and
the opponent captured by the upkeep occurrence. Accepting leases the surviving
battlefield incarnation through cleanup, untaps it, and goads it for the
chooser. The same turn's sacrifice prohibition follows that incarnation.
Cleanup ends the control lease and the sacrifice prohibition. The goad
expires on the chooser's next turn. Declining converts the original object
using the conversion count captured when the upkeep ability entered the stack.

Actual source combat damage to a player can schedule a conversion at the next
end-of-combat step. The delayed ability holds the source incarnation and its
conversion count at creation. Changes to either identity prevent a stale
conversion. The normal stack and step owners retain both trigger frames
through save and replay.

### Fixed mana Disturb and source-local graveyard exile

`FixedManaDisturbSpec` binds one front-face declaration to its transforming
back face and fixed alternative price. Existing face and cost-option fields
carry the cast. Graveyard authorization, back-face selection, target offers
and submission validation share that authority. Total-cost modifiers observe
the back face's spell type. A generic free-cast permission cannot waive the
intrinsic Disturb price; independently authorized transformed-cast effects
retain their existing authority.

The resolving spell passes its chosen face to the ordinary permanent-entry
owner. Original mana value still derives from the front cost. Copiable
snapshots retain source Oracle and face provenance so ordinary physical and
token copies execute the copied face's programs while retaining their own
identity and mana value.

The separately printed graveyard-to-exile clause uses a source-local zone
replacement component, with the same current ability and face checks for
stack and battlefield subjects. It applies to copied and token subjects
without requiring a Disturb payment marker. Ability removal can suppress it;
bounce and other zone resets remove copied/current back-face state normally.
It participates in the ordinary replacement class, preserving affected-player
choice among competing replacements. Complex prices, repeated declarations,
other card forms and unrepresented sibling bodies remain residual.

### Temporary grants and tapped owner returns

An instant can resolve fixed controller life loss followed by a temporary
self-death trigger on its sole creature target. The ordinary target gate checks
that target before either instruction resolves. The granted trigger reads the
holder's recorded battlefield departure and exact physical graveyard arrivals.
It follows the holder after type changes and returns surviving permanent cards
together, tapped under their owners' control, through ordinary entry replacement.

### Creature exchanges with an energy payment

A whole entry trigger can submit the original source and its revalidated
opposing creature to the atomic control exchange. A committed swap schedules
the ordinary player-counter placement before one energy payment at the
exchanged object's current mana value. A declined or unaffordable price uses
the canonical sacrifice action if the original trigger controller controls
that object. The two current controllers determine the exchange. The trigger
controller retains the energy decision even when two other seats trade.

### Committed creature activations

A creature-activation trigger reads the authenticated activator and the original
battlefield source even if a cost moved it. Native stack and mana activations
use this occurrence. Ordinary trigger placement waits for priority, including
when the mana was activated during payment. A turn-limited observer claims its
use at discovery inside the same transaction. Mana undo is available only when
no trigger observed the activation and the ordinary undo requirements pass.

### Current stack targets in Choose one spells

A resolving Choose one spell can use the current target of another spell as a
target predicate in one branch. Runtime admission validates the entire modal
shape, then requires that the stack-subject branch contain its own ordinary
counter and exact target declaration. The caster chooses the mode and target
during casting. Resolution revalidates the chosen branch against the original
stack spell's current targets.

### Typed token children in modal branches

`compiler/modal_token_branches.py` adapts the existing typed token-node compiler
for complete ordinary, Spree, and Entwine modal branches. Each branch retains its token
fragments and independently closed generated child nodes. Identical branch
bodies may share one immutable child definition; different source rows and
abilities retain distinct keys. Unknown children or sibling branches keep the
whole modal face residual.

`compiler/modal_spell_faces.py` assembles the parent spell and those child nodes
with the original spans and existing capability gates. Generated registration,
recording and loading preserve the child definitions. Token creation and later
abilities use the existing runtime owners, current token controller, normal
activation costs and timing. The creator spell can leave without removing a
token's ability. No runtime Oracle parsing or new token engine is introduced.

### Token counts from a selected player

A scoped public count retains its selected player reference through modal
target grouping. The token instruction queries the legal target player's
current creatures. It creates the fixed token for the spell's controller.
A departed player produces zero tokens for that branch. Later selected
instructions read the battlefield after the earlier instruction commits.

### Half quantities in player results

`HalfQuantitySpec` is a closed version-1 quantity with divisor two and explicit
up/down rounding. It clamps negative effect results to zero under CR 107.1b.
The compiler pairs it with existing represented player and selector shells.
The existing `lose_life` instruction reads a typed half amount at its current-life boundary and delegates
the complete batch to the canonical life-change owner.

Two committed opponent events can feed one optional graveyard return. The
sacrifice branch uses the nontoken permanent's prior controller. The discard
branch needs a known permanent card. The zone owner can retain the authenticated
pre-move reveal when a replacement redirects a discard to a hidden zone.
Deferred casting costs carry that fact with the original paid discard.
An authenticated reveal qualifies the discard without making its new hidden
incarnation available for return. Both branches retain only actual graveyard
incarnations that can be returned. The resolving controller gets the optional
choice only while one remains eligible. A redirected event can still trigger
without producing an entry. Aura placement uses its ordinary non-target
attachment choice.

A battlefield tap result can bind one targeted payer to a single round of the
same object-payment coordinator. The target can sacrifice a legal nonland
permanent, discard a card privately, or decline and lose the fixed life amount.
The other seats do not receive a payment choice.

Fractional `choose_cards_apnap` counts retain the existing instruction and zone
owners. Before collection starts, `selection/fractional_counts.py` seals each
player's candidate domain and required rounded count. Every issued and accepted
choice revalidates those values; zero domains skip automatically. The shared
APNAP contract validator is extracted without changing ordinary fixed counts.
The controller-upkeep sacrifice choice seals one eligible creature and its
incarnation. The movement intent reads that creature's effective toughness
immediately before its committed sacrifice, including when the destination
changes or physical components need ordering. The resulting life gain goes
to the trigger controller. An empty selection yields no life result. The
new continuation uses version two and the affected-player power result keeps
its version-one encoding.
A source-entry choice can exclude the original entering incarnation while
allowing the mandatory and optional forms of the same sacrifice. Its
version-three result reads the committed creature's power once, gains life
for the trigger controller, then draws the same number of cards privately.
Declining or lacking an eligible creature supplies no result.
The attack form uses the same movement and choice authority. Its version-four
result reads both signed statistics before departure, draws privately from
power, then loses life from toughness. Each result has its own zero floor.
A separate current-ability modifier reads gross life loss from the source
controller's current turn history. Life gains leave that total unchanged.
No client count override or runtime Oracle parsing supplies the quantity.

### Half amounts on represented event-player results

`event_player_result_values.py` validates positive literal draw/life values and
independently typed half-life amounts. The compiler normalizes their/your only
after an existing compatible event subject has bound. Its subject/event matrix
and generated-program reference checks remain authoritative.

`rules/half_event_player_shapes.py` combines the half owner with the existing
event/trigger dependency proof. The emitted amount remains typed and resolves
through the existing life owner at instruction time. The damaged player's
identity remains sealed while that player's current life can change before
resolution. No object-controller reference is replaced with a damaged player,
and unsupported antecedents or amount fields remain residual.

Fixed public life gain uses the existing life DomainEffect and canonical
replacement-aware batch. `public_life_gain_version: 1` seals either all current
active players or the resolving controller's opponents. All affected-player
replacement choices finish before any life total changes. The runtime derives
its capability minimum from the executable scope even without coverage metadata.
The existing single-player payload and its historical replay format are unchanged;
unknown versions and conflicting recipient fields reject before mutation.

The versioned permanent-subtype hand query reuses the existing private
`put_card_from_hand` choice and canonical hand-entry move. It reads the original
controller's current hand, permits decline, and seals every offered card
incarnation. The new query requires that seal when completing a saved choice;
historical unversioned query continuations keep their prior compatibility.
Executable query metadata independently requires
`zone.move.private_hand_permanent_subtype`, including without coverage.

## Linked chosen-player graveyard definition

An exact any-player entry can supply both an all-zone power and toughness
definition and a battlefield cast trigger. The definition counts actual
cards in the chosen player's graveyard and becomes zero when the choice
is unavailable. Each actual spell cast by that player queues one ordinary
mill for the sealed caster. A waiting mill skips a caster who has left the
game.

## Graveyard creature transition damage

A fixed battlefield trigger can subscribe to another creature dying, a
creature card arriving in a graveyard from outside the battlefield, and a
creature card leaving its controller's graveyard. Each matching occurrence
queues one damage instruction for all current opponents. The arrival
inspects the arriving card. The departure uses a version-one lookback
subscription and the canonical pre-move source snapshot. Existing
graveyard-departure subscriptions retain their recorded timing.

## Landfall return with a Plains alternative

The trigger targets an own nonland permanent card at announcement. Resolution
revalidates that graveyard incarnation before offering any destination. The
entered land's public identity persists with the trigger. The type check uses
its current characteristics while it remains present and its last known
battlefield characteristics after departure. Hand return and the Plains-only
battlefield alternative use the existing destination and Aura-entry owners.

## Graveyard Unearth grants

A current battlefield ability can add a fixed-cost Unearth activation to matching cards
in its controller's graveyard. The graveyard read applies the grant in layer 6 over the
current type and subtype values. Each grant binds the source incarnation to the offer,
so printed Unearth and concurrent grants retain separate activation choices. The
compiled child fixes the price and the existing Unearth result. Once paid, the stack
ability retains the graveyard card's identity if the granting source leaves.

A cast-triggered coin flip uses the resolving stack reference and the original
controller as its deterministic seed inputs. The recorded outcome survives
choices and replacement resumptions. Losing deals damage through the
current-or-last-known source owner. Winning offers the resolving player one
choice over the original battlefield incarnation, followed by its linked
owner-controlled transformed return. Entry loyalty adds the entering
controller's current-turn instant-or-sorcery cast count to the intrinsic
loyalty through the ordinary entry counter replacement tree.


## Announced copies of one controlled ability

The positive announced X activation binds its exact double-X tap price to
the existing quote and payment owner. Its selected stack ability remains a
normal target. The existing copy owner creates each copy from the same
original ability, preserving its source and announced facts. Each optional
retarget decision completes independently before priority returns. This
activation itself remains targetable by a copy effect, and the copy owner
suppresses creation when the producer is the selected occurrence.


## Persistent graveyard copies with a retained activation

An ordinary sorcery-speed X activation quotes one own graveyard creature card
of exactly the announced mana value. Resolution uses the original source and
the revalidated model. The persistent copy keeps the model's printed values
and adds Flying and the original activation as copiable values. The retained
activation keeps its timing through later copies. Copying preserves the current
object's counters and continuous effects, while a newly copied limited ability
receives a fresh use.

## Turn-retained mana from a source attack

The complete self-attack clause resolves as a fixed red and green bundle for
the ability's controller. The original declared attacker anchors the stack
trigger, including after departure. Each mana lot follows the existing
end-of-turn retention. Ordinary mana still empties at step and phase
boundaries, and the remainder of this bundle empties at cleanup. A live
source, a subsequent control change, and the chosen spending order do not
extend that duration.

The controlled Aura count reads both ends of each live attachment. An Aura
controlled by the requesting player contributes when its recipient is currently
a creature. The read uses the types available before power and toughness
modifiers. An attached static modifier and a draw instruction use the same
quantity through their existing owners.

## Treasure mana in committed casts

Mana retains its Treasure origin through the ordinary pool and exact
payment allocation, including when the producing permanent paid a sacrifice
cost. The payer can distinguish those units from otherwise identical mana.
Undoing a reversible ordinary activation preserves the Treasure units.
The cast event records the Treasure share of its completed payment and the
announced spell mana value. A level-three Class observer can use both facts to
apply untargeted damage to current opponents. Markerless Game Record v3
checkpoints retain the earlier mana lot and cast-event representations.
