---
title: "Counter placement and removal transactions"
status: "current"
authoritative_source: "quorune/counter_placement.py, quorune/counter_placement_events.py, quorune/counter_removal.py, quorune/counter_names.py, quorune/counter_state.py, quorune/rules/counter_movement.py, quorune/semantic_choices/source_counter_distribution.py, quorune/counter_maximums.py, quorune/counter_placement_sets.py, quorune/counter_placement_targets.py, quorune/damage_results.py, quorune/player_result_events.py, quorune/token_creation.py, quorune/keyword_counters.py, quorune/leveler_bands.py, quorune/attachment_references.py, quorune/entry_counter_model.py, quorune/entry_counters.py, quorune/fixed_keyword_entry_counters.py, quorune/saga_progression.py, quorune/turn_counter_coordination.py, quorune/death_return.py, quorune/unleash.py, quorune/mentor.py, quorune/attack_counter_triggers.py, quorune/renown.py, quorune/modular.py, quorune/amass.py, quorune/zone_object_subtype_grants.py, quorune/relative_power_target.py, quorune/target_predicates.py, quorune/permanent_designations.py, quorune/zone_object_state.py, quorune/compiler/amass_templates.py, quorune/compiler/counter_maximum_templates.py, quorune/compiler/counter_removal_templates.py, quorune/compiler/fixed_counter_trigger_nodes.py, quorune/compiler/fixed_keyword_entry_nodes.py, quorune/compiler/fixed_self_entry_counter_templates.py, quorune/compiler/fixed_target_effect_sequences.py, quorune/compiler/fixed_source_effect_sequences.py, quorune/compiler/self_counter_keyword_actions.py, quorune/rules/optional_counter_capability_shapes.py, semantic_runtime/ability_fragments.py, semantic_runtime/counter_replacements.py, semantic_runtime/counter_removal_handlers.py, semantic_runtime/token_replacements.py, semantic_runtime/zone_replacements.py, semantic_runtime/self_entry_counters.py, semantic_runtime/entry_choices.py, semantic_runtime/block_restrictions.py, semantic_choices/amass.py, semantic_choices/death_return.py, semantic_choices/modular.py, semantic_choices/optional_counter_placement.py, ADR 0011, ADR 0034, ADR 0036, ADR 0037, ADR 0038, ADR 0039, ADR 0048, and ADR 0054"
verified: "2026-10-16"
audience: "rules, semantics, replay, and architecture contributors"
maintenance: "hand-maintained"
---

# Counter placement and removal transactions

Committed battlefield placements publish immutable `counter.put` occurrences
after the complete instruction commits. Facts distinguish actual placed
quantity, counter kind, placing player, recipient controller and owner, and
the recipient's logical incarnation. One-or-more subscriptions consume one
matching occurrence per subject and kind; singular subscriptions consume one
`counter.single_put` occurrence per actual counter. Requested quantities,
removed counters, zero results and state-based counter annihilation do not
manufacture put events.

The committed transition event groups positive placement results by original
battlefield incarnation and counter kind across placing players. Its before
and after counts come from the canonical commit. Entry, token, composition,
damage and prevention owners carry those facts to discovery. The versioned
event is opt-in and preserves the earlier grouped and singular events.

The fixed hour-counter threshold checks the committed transition from below
twelve to at least twelve. The resolving controller shuffles their own hand
and graveyard and draws seven. The final exile checks the original source
incarnation independently of those instructions.
Active singular wording filters that occurrence by the placing player. A
printed once-per-turn restriction applies after the placing player and
recipient have qualified. Runtime admission derives counter-event authority
from the declared event.
Grouped subscriptions for a named kind can read the final amount for their
qualifying recipient through the committed-event scalar owner. Admission
associates that quantity with the named grouped placement event.
A first-main mana trigger reads the original source's named counter count at
resolution. A pending trigger retains the source's count if it leaves the
battlefield, including when that card returns with a new incarnation. The
mana uses the ordinary stack and goes to the trigger controller.

An optional controller-upkeep movement reads the original source's current
+1/+1 counters at resolution. The controller can allocate any number of them
among other battlefield creatures through one public nontarget choice. The
movement owner pins the donor and recipients to their battlefield incarnations.
It prepares every placement replacement before jointly committing the donor's
removals and the successful recipient placements. A fully prevented share stays
on the donor. A quantity replacement changes the placement amount while the
donor gives up the original share.

An unqualified one-or-more-counters subscription consumes only the first kind
in that subject's simultaneous placement, so a multi-kind instruction does not
duplicate its trigger.

A scoped quantity replacement adds one counter of each kind the controller or
their qualifying artifact or creature would receive, regardless of who places
the counters. The affected player orders competing effects for one multi-kind
placement, including proliferate. A choice modifies only the kinds it
applies to. Prohibited placements and kinds reduced to zero stay zero. Player
and artifact-or-creature instruction markers use versions two and three.
The earlier unrestricted controlled-permanent marker retains version one.

An Aura can supply a counter placement prohibition for its currently enchanted
creature alongside a separate absolute untap restraint. The counter permission
snapshot carries the Aura as the rule source and the enchanted creature's
logical incarnation as the recipient. Snapshots with an attached rule use
schema version two. Other rule sets use the version-one encoding. The sealed
recipient also feeds damage-result counter permissions before quantity
replacement discovery. Damage and lifelink retain their ordinary facts.

Public battlefield sets can require a creature to have zero counters or zero
counters of one named kind. The typed predicate reads current counter state
when the effect applies. A creature with only a charge counter survives the
counterless destruction set and remains eligible for a hand-return set that
excludes creatures with a +1/+1 counter. Both forms use existing batch
owners and preserve normal zone ownership and replacements.

Numeric power/toughness counters apply each signed dimension independently
under CR 122.1a and layer 7c. The canonical numeric characteristic query
includes zero-valued dimensions such as `-0/-2`, alongside ordinary `+1/+1`
and `-1/-1` counters. Named counters without numeric dimensions do not modify
power or toughness. Counter placement commits before state-based checks, so a
toughness-reducing counter can put the recipient and its now-unattached Aura
into their owners' graveyards through the existing state-based owner.

Query-scaled ordinary placement lowers to the same `place_counters` instruction
with a typed public amount. The amount is read at its printed instruction
boundary, after preceding closed components such as milling finish. A card
matching several branches of an artifact-or-creature query counts once. Zero
requests produce no placement occurrence or quantity-replacement choice.
Replacement suspension seals the concrete requested amount and recipient
incarnation; resumption neither repeats the prefix nor recounts changed zones.
Source-counter last-known quantities, distributed results and independently
unsupported costs or linked riders remain outside this query family.

A public entry choice can collect counters from a selected subset of current
permanents. The entry transaction reserves each selected pool once and places
twice the committed total as +1/+1 counters through the usual entry
replacement owner. A targeted death trigger can place every kind from the
departure snapshot on its announced recipient. On resolution the trigger
also shuffles the recorded owner's library and moves the source card if its
captured graveyard incarnation is still there.

A beginning-of-combat placement for another controlled creature reads the
original source's effective power at resolution. If the source left the
battlefield, the placement uses its last known power. The trigger selects
and revalidates the target through ordinary targeting, then sends its positive
quantity to the counter transaction. If the printed instruction also grants
haste, the same target gains it until end of turn after the counter transaction.
Zero or prohibited counter placement still permits the haste. An illegal
original target stops both instructions.

A beginning-of-combat intervening condition can count the active source
controller's completed draws this turn. A resolving trigger checks its
controller's draw threshold again, including after a change of controller by
copying the ability. Its mandatory controlled creature target uses ordinary
targeting. The placement samples that controller's completed turn draws
less the first once at resolution and delegates the concrete quantity to the
counter transaction. Earlier draws remain in scope regardless of the source's
entry or departure, and responding with an actual draw can increase the amount.
Only the count feeds the result.

Controlled-creature counter Monstrosity binds the resolving ability
controller's current battlefield counter total once. A positive quantity
uses ordinary placement and the current source gains the monstrous
designation even if the quantity is zero. An existing designation prevents
a second placement through the same Monstrosity action.

Source-self entry counters accept complete closed public value definitions,
including graveyard mana-value totals and explicit hand or library cardinalities.
The prospective entry reads its value before the zone transition commits: a
card entering directly from hand still contributes to a hand count. The counter
request then freezes that value. Compiler-bound self recipients include `it`,
`him` and `her` after the entering subject has been validated as the source.
Nested quantities retain their own producer capability requirements.

Represented Multikicker entry counters read the immutable paid count of the
linked printed instance from the resolving spell. The prospective entry
snapshot seals that count, including copied casting decisions, before the
named counter request enters the same nested replacement transaction. Zero
payments and noncast entries create no counter request. Quantity replacements
therefore modify the complete requested amount once, and pending choice
resumption retains that request. Zone-object reset removes the payment fact;
blink and permanent-copy entry cannot reuse it.

Ordinary effects dispatch from the placement owner. Physical and copied-token
entry coordinators dispatch resolved entry-counter trees after all members
enter and entry history is established. Damage and prevention aftermath retain
sealed occurrences in the canonical damage result and add them to its completed
trigger batch. Trigger discovery, current source presence, APNAP ordering,
targets, optional choices and replay retain their existing owners. The
dispatcher uses that same printed-and-granted event-program lookup to skip
per-counter iteration when there is no subscriber. Subscriber discovery and
affected-set selection each use one characteristic read frame. Each frame
ends before the corresponding trigger dispatch or placement commit.

Ordinary canonical lore placements publish each crossed Saga chapter once,
after all placements in the instruction commit. Counter movements use that
same placement boundary. Chapter and ordinary counter occurrences enter one
pending trigger batch before the final-chapter state-based action runs. The
untargeted flying-counter batch snapshots current creatures controlled by its
resolving controller and excludes those that already have flying, including
flying granted by another effect or an existing counter. Saga
entry and intrinsic turn progression retain their separately owned chapter
batches, so these paths do not dispatch a chapter twice.

A chapter that distributes three +1/+1 counters requires one to three distinct
creatures controlled by the trigger controller. The controller divides the
counters as the ability goes on the stack. The public stack projects the
original slot shares. Resolution discards shares for targets that became illegal
and uses a single replacement-aware counter transaction for the surviving slots.

A fixed creature-token instruction followed by a vigilance counter uses two
ordered results. The token creation completes before the resolving controller
chooses one current creature they control, so the new token can receive the
counter. The public object choice pins the selected incarnation and sends
placement through the canonical counter transaction.

A sorcery-speed Saga return activation binds its paid X to the target's exact
mana value. The returned object receives its finality counter in the canonical
entry proposal. A successful entry grants haste to the new incarnation until
end of turn through the existing continuous-effect owner.

The compiler admits source-self and closed public permanent predicates, with
separate placing-player and recipient-controller relations. Threshold, first-
per-turn, off-battlefield removal and one-or-more-on-one-or-more-objects
aggregation remain residual, as do independently unsupported result bodies.

`counter_placement.py` is the focused authoritative owner for represented
fixed optional results from normalized public sacrifice and discard triggers.
The existing controller-owned put-or-decline choice places no counters on
decline and delegates acceptance to the same replacement-aware transaction.
A replaced discard destination retains its typed discard cause. Compound and
linked follow-up bodies, unsupported targets, and independent sibling abilities
remain outside this optional-result contract.

A complete current-turn journal can report that the placing player put a
positive number of counters on a battlefield creature. The authoritative
commit records the placing player and the recipient's type and incarnation
at the placement. It includes entry counters and supported damage results.
An end-step condition can use that history independently of the recipient's
current zone, controller, or remaining counters. Historical journals retain
their original placement modes.

`counter_placement.py` also owns represented
effect-generated, cost-generated, and typed rule-result counters placed on
players, battlefield permanents, and the already modeled card-zone counter
children. It separates the operation into preparation and commit:

1. Resolve each subject and build immutable player- or object-affected
   `counter.place` events.
2. Apply current static placement permissions, then discover active trusted
   quantity-replacement descriptors against the pre-mutation state.
3. Traverse simultaneous events in APNAP order and let the affected player or
   permanent's controller choose among represented applicable replacements.
4. Suspend through the ordinary seat-scoped replacement continuation when a
   real choice exists.
5. Commit only after every selection is complete, every player still exists,
   and every permanent is still the same object in the expected zone.

This order enforces the represented portions of CR 122.6, 614.1, 614.16,
616.1, 616.1f, and 616.1g without giving pure runtime components mutable state.
The choice projection contains labels and stable option IDs only; the event
payload, object identifier, replacement batch, and prior journal remain in the
authoritative continuation. Exact replay reconstructs and validates the path,
chooser, and selected effect.

`counter_permission.py` represents closed static prohibitions as immutable
player or permanent predicates. Self identity, recipient controller, counter
kind, current permanent types and battlefield presence determine permission;
the player placing a counter does not determine its recipient's controller.
The source collector requires ordinary trusted programs and current layer-six
ability presence. Existing battlefield sources use their live characteristics;
an entering object's own self prohibition uses its prospective face and selected
copy form. General prohibitions from an entering source do not affect the same
entry batch. Conditional, attached-object and temporary prohibitions retain
their independent unsupported contracts.

A prohibition resolves a placement to zero before quantity-replacement choices
and produces no placement occurrence or replacement application. It leaves
existing counters in place, including when the source regains its ability after
temporary ability loss. Counter maxima remain a separate state-based rule.
Forbidden placements cannot pay additional or loyalty costs; a permitted cost
modified by a quantity replacement retains the existing payment contract.
Graft offers and commits share the permission query, so an impossible movement
neither removes a source counter nor places a recipient counter. Optional
placement choices omit a wholly impossible option while retaining instructions
with a possible partial result.

Entry, copy, ordinary placement and damage results consume the same permission
model. A forbidden infect or wither counter result leaves damage dealt,
lifelink and other damage observations intact. Off-battlefield card counters
and types outside the prohibition's predicate remain eligible. Sealed permission
facts stay in authoritative continuations; seat projections expose only their
ordinary legal choices.

Named-counter doubling uses one versioned `existing_named_counter_count`
amount descriptor on the existing placement operations. The typed intent
bridge reads each selected permanent's current public count at that printed
instruction, then delegates one complete placement batch to the same owner.
It places the existing number rather than multiplying the request in advance;
quantity replacements modify that additional placement once. Zero counts
produce no event. Sets capture all member counts before replacements, while
earlier instructions may change the count used by a later doubling instruction.
Unknown quantities reject before mutation.
Pending replacement continuations seal the exact named-counter input counts
and member incarnations, including zero-count members; quantity or membership
changes behind a sealed choice reject before resume rather than resampling.
Source incarnations, reciprocal
attachments, target legality, pending choice projection and replay retain their
existing authorities. All-kind, chosen and player counter doubling remains
outside this named-permanent grammar.

Token preparation uses that same nested zone-entry replacement tree for
represented intrinsic and self-entry counter components. Entry preparation
can calculate counter amounts from committed current-turn departure, life-gain
and creature-death facts. Departure and death use the prior controller, while
life gain sums actual gains for the prospective entry controller independently
of later losses. The amount freezes before replacement ordering; an unavailable
or stale journal rejects these new descriptors before entry. Historical
descriptors retain their existing compatibility behavior.
The compiler lowers fixed Tribute counts to a typed staged entry handler and
independently compiles supported unpaid-entry results. The entry controller
selects one captured opponent; that opponent's counter decision finishes before
another replacement application proceeds. Planned counters retain the entering
controller and the distinct placing player, so quantity replacements can query
either identity. Captured counter prohibition makes payment unavailable and
completes the decision as unpaid. The replacement journal retains the outcome
and chooser identities.

Committed Tribute outcomes bind the ability link to the entering logical
incarnation. The normalized entry event exposes that frozen unpaid fact to the
linked trigger, independently of later counter totals. Unknown unpaid result
bodies remain residual and prevent whole-card admission.

Acquired Tribute abilities retain a shared replacement occurrence and bound
opponent-decision identities for the selected copy form. Nested counters follow
the containing zone event's resolved destination. Prospective subject validation
passes through the typed Tribute decision while retaining the containing entry's
physical and logical identity checks. Physical cards and newly created tokens
share the entry-result owner for committing those facts before observers run;
simultaneous tokens expose their separate outcomes after the entire group enters.

Prospective objects
are explicit new outside-zone tokens; they remain absent from live state until
every affected-player selection is complete. The shared layer-6 component
query evaluates their copiable abilities at the prospective battlefield
boundary. Source-only noncopy ability removal and source counters are not
copied. Unknown component availability rejects before commit rather than
silently omitting counters. Resolved counter children retain the parent's
prospective incarnation and commit through the ordinary counter owner after
the complete token group exists, without replacement rediscovery.

`replacement.counter.quantity.v2` is the current bounded component. It applies
fixed positive integral multiplication or fixed nonnegative addition to a
represented placement on a player or battlefield permanent. Its closed
descriptor distinguishes effect-only wording from all-placement wording and
may restrict the placing player, affected player/permanent relation, counter
name, and a small validated set of effective card-type or subtype predicates.
`replacement.counter.quantity.v1` remains registered only for replay and
reviewed-pack compatibility; new compiler output uses v2.

A containing typed replacement tree may exhaust counter replacement ordering
before it reaches this owner. `plan_resolved_counter_placement_commit` accepts
only immutable, childless `counter.place` leaves with unique event identities
and performs no rediscovery. Damage results use that boundary so a quantity
replacement applies exactly once; the final placement still receives the same
logical-object validation and counter-state commit as an ordinary placement.

The generic compiler lowers exact ordinary "an effect would put," "you would
put," and passive "would be put" quantity-replacement sentences. It rejects
fractional, halving, dynamic, optional, team, opponent, "another," and
Class-level-gated variants as material residuals. Effect-only replacements
ignore a placement made directly by a cost or turn action. When a replacement
changes that event into a positive counter placement, subsequent effect-only
replacements can apply under CR 614.16. The event retains its original
provenance for cost validation and records the new provenance for replacement
matching.

Zone-destination replacements use the closed
`CreateAffectedObjectCounter` operation to derive a typed child from the
parent zone event. The operation binds the affected physical object and the
already transformed destination at application time, so one immutable source
effect can serve every event in a simultaneous batch. The containing zone
event normally finishes before its child is considered. Additional entry
counters share the current entry instruction with its quantity replacements,
so the affected controller can order those modifications together. Every
replacement choice is complete before the move; the child counter commits only after the card
reaches its validated destination. A counter on a card outside the battlefield
is represented for ordering but remains outside the permanent-only quantity
component. A suspended continuation validates that prospective child against
its parent zone event and the unchanged origin incarnation; it does not require
the card to occupy the replacement destination before the parent event commits.

Incubate carries a resolved `EffectEntryCounter` into the token owner's
prospective entry transaction. The Incubator front is a noncreature artifact
when entry-counter permissions and replacements inspect it. Zero counters still
create that front, and each repeated incubation has a separate transaction.
These counters exist before entry events; the separately instructed
post-creation counter owner does not implement this keyword action.

Devour adds a typed optional selection of controlled battlefield permanents to
that entry tree. Fixed creature, artifact and Food multipliers, and a multiplier
equal to the selected creature count, produce counters without moving objects
during replacement preparation. Each selection retains physical and logical
identity. Simultaneous entrants share reservations and their controller can
choose which entry to process first; entering permanents cannot be selected.
Multiple Devour instances and other entry counter contributions from the same
placing player combine before quantity replacements inspect the placement.

All replacements finish before the combined entry and sacrifices commit.
A quantity source selected for sacrifice therefore still modifies the entry.
Sacrifices use the canonical simultaneous zone owner, including destination
replacement and before-event death sources. Copied tokens retain the token
owner's prospective identities and allocation; the zone owner's commit and
publication stages coordinate their sacrifices before any partial event is
published. The token owner then seals actual entry characteristics and history.
Existing ability removal participates in prospective Devour applicability.
Unrepresented qualities, formulas and linked devoured-result clauses remain
residual; a prevented sacrifice requires its own represented result contract.

The Oracle compiler lowers the closed “an opponent's card from anywhere would
enter a graveyard; exile it with one named counter instead” family to this same
destination handler and nested counter operation. Different owners, origins,
object kinds, optional wording, counter-free moves, and alternate destinations
remain residual rather than being inferred at runtime.

A beginning-of-combat trigger can place counters on each creature its
controller controls using the original source's power. Resolution calculates
the amount once from current power or the source's last battlefield
information. The affected set and its replacements use that same amount,
including when the source receives counters itself. Zero places no counters.

## Player-selected creature recipients

A source-entry ability can target one opponent and give that player the
mandatory choice of one eligible creature they currently control. The player
target is announced with the trigger. The creature selection occurs during
resolution and uses the ordinary counter placement owner. The continuation
retains the selected creature's original incarnation. If no legal recipient
can take the counter, resolution finishes without issuing an object choice.

A sorcery-speed tap activation can announce two distinct permanent targets.
The activating player controls the donor and chooses one movable counter
kind on resolution. The retained choice pins both original incarnations
and the kind through replacement ordering. Movement removes one counter and
places that kind through the ordinary placement owner. If either target is
illegal or the placement is impossible, movement changes neither object.

An original public permanent or player target can receive another counter
of one existing kind. The ability controller chooses the kind at resolution.
The choice retains the target identity and the offered kinds. Ordinary
placement applies prohibitions and replacements to the selected kind. A
counter-placement trigger observes only the committed result. Multiple
counters of one kind placed on the same permanent in one instruction
produce one occurrence for a grouped subscription.

## Ownership and dependencies

`counter_placement.py` depends on immutable replacement values and narrow host
protocols. It delegates the one atomic write plan to `counter_state.py`, which
owns poison, energy, arbitrary normalized player counters, and permanent
counter maps.

`counter_removal.py` owns three deliberately distinct permanent-counter
transactions over that same state boundary. Rule requirements and costs use
the exact batch plan and fail before mutation unless every requested counter
exists. The fixed effect-result plan instead snapshots one named counter kind,
removes the lesser of the requested and available quantities, and permits a
zero-change result. The all-counter effect-result plan snapshots every positive
counter kind in canonical order and commits them as one exact batch, including
an empty no-op result. These effect plans implement the represented CR
101.3/609.3 result boundary without weakening exact payment semantics. Every
plan pins the permanent's current logical identity and expected zone and
validates again at commit.

Fixed static counter-prevention results also use the partial-effect removal
plan. One source instance removes one +1/+1 counter for a simultaneous damage
occurrence, including when its damage cannot be prevented. Multiple sources
in that occurrence do not multiply the removal, and zero available counters
do not turn the unconditional prevention into a failed cost.

Oracle IR lowers mandatory fixed named-counter removal and mandatory removal of
all counters from one direct battlefield permanent target through spell,
triggered, and activated CardProgram contexts. Both share the closed target
grammar with fixed counter placement, use the existing target offer and
resolution-time revalidation owner, and emit typed `RemoveCountersIntent` or
`RemoveAllCountersIntent` values; no handler interprets Oracle text or knows
card identities at runtime. Removing the last defense counter uses the
existing intrinsic Siege trigger boundary. Optional, variable, distributed,
repeated, named-kind all-counter, unspecified-kind fixed, player-counter,
movement, cost, linked, modal, and compound variants remain residual.
`counter_placement_sets.py` and `counter_placement_targets.py` are read-only
coordinators: they snapshot a represented public battlefield set or the
still-legal members of a submitted bounded target set, canonicalize it by
APNAP controller and logical object identity, and delegate the complete batch
to `counter_placement.py`. Neither module owns authoritative state mutation.
`semantic_runtime/counter_replacements.py` validates source descriptors and
returns immutable effects; architecture policy prohibits it from importing the
engine, `GameState`, transport, persistence, or projection code. Positive
loyalty-symbol costs enter this same transaction through the typed activation
commit owner with `effect_generated=false`. A stable private cost-event ID and
strict priority-action continuation allow competing replacements to suspend
before any cost or stack mutation and resume with exact replay. Client commands
cannot supply those internal continuation fields. Infect, Wither, and Toxic
damage-result leaves also enter the placement owner with their final containing-
tree result and pinned logical identity.

`counter_removal.py` is the distinct exact-removal owner. Represented
Planeswalker loyalty and Battle defense damage results share it with stun and
state-based counter removals; replacement-aware placement and exact removal do
not compete for the final counter-map write boundary.

CR 704.5r maximums enter that owner through a current typed ability view.
`counter_maximums.py` defines the immutable fixed self-maximum descriptor, and
Oracle IR lowers the bounded numeric sentence using full, shortened, or
this-object source references before a game starts. State-based snapshots read
only the effective ability fragments after copy and layer-6 changes, choose the
strictest current maximum for each counter kind, and combine that requirement
with other simultaneous counter removals. Dynamic values, another-object or
player maximums, compound instructions, and unrepresented ability grants remain
material residuals; runtime code never recovers them from display text.

The engine retains compatibility facades and supplies the host protocol. New
positive fixed counter operations must enter the transaction instead of adding
another direct engine write. Effect- or cost-generated removal, effects that
prohibit placement, combined or modified loyalty-symbol costs, counter
movement, and other unrepresented rule actions remain distinct and fail closed
until their ordering semantics are modeled.

Fixed positive Adapt and Monstrosity use the same transaction. Their activation
remains available independently of the current resolution condition. The
strict handler resolves the current source incarnation, checks for existing
+1/+1 counters or the monstrous designation, and then emits the ordinary
counter intent. Monstrosity follows that intent with the typed designation
transition, so replacement can change the counter result—including to zero—
without preventing the permanent from becoming monstrous. The designation is
public and noncopiable, survives control changes and phasing, and is cleared by
the extracted object-local CR 400.7 reset when a zone change creates a new
object. Variable, zero, compound, granted, copied, and value-consuming variants
remain material residuals.

Closed target- and source-threaded sequences may now place one fixed counter
and then apply a represented fixed characteristic result in printed order.
Target sequences pin and revalidate target zero; source sequences resolve the
exact current source zone object and pin its logical identity before any
replacement suspension. Counter placement still owns replacement preparation
and mutation, while the separate continuous-effect owner commits the later
layer-6 or layer-7c result. A stale target/source or failed later commit rolls
back the complete resumed transaction. Optional, variable, compound, chosen,
multi-target, and arbitrary granted-ability text remain residuals.

The fixed counter/controller sequence family separately composes exactly one
source or direct-target fixed counter instruction with exactly one controller
draw, life-change, or Scry instruction in either printed order. A source
placement resolves through `$source.zone_object`, so departure makes only that
instruction inapplicable while an independent controller instruction still
resolves. Counter replacement may suspend after an earlier controller result
without replaying it; the continuation carries only the remaining printed
instructions. This family adds no counter write path and excludes optional,
modal, conditional, variable, linked, repeated, movement, and affected-set
variants.

A controlled nontoken creature entry can also place one mandatory +1/+1
counter on the recorded entrant and then draw one card for the trigger
controller. The counter instruction uses the entrant's recorded incarnation.
If the entrant leaves before resolution, the draw still resolves and a later
incarnation cannot receive the original counter.

## Current producer inventory

The shared transaction currently owns the typed `place_counters` operation,
legacy-compatible positive `add_counter_selected`, positive generic `counter`,
`counter_all_subtype`, direct transaction calls, typed nested zone-replacement
counters, ordinary positive-integral Fabricate choices, the conditional +1/+1
counter from one permanent exploring once, and ordinary single-instruction
Proliferate over players and permanents. These paths prepare before mutation
and can safely suspend.

Fixed ordinary-mana Level Up, Outlast, Reinforce, and fixed printed-power
Scavenge also enter through `place_counters`. Their compiler-pinned activation
descriptors own timing and source-zone costs, while this transaction continues
to own counter replacement, APNAP choice, rollback, privacy, and replay. A
battlefield source result is pinned to the activating incarnation; Reinforce
and Scavenge revalidate their creature target. Variable Reinforce and dynamic-
power Scavenge remain outside trust.
The typed Leveler characteristic owner consumes only the resulting committed
level-counter count; it does not introduce another counter mutation or
replacement path.

Ordinary fixed counter activations also reuse that operation when their whole
effect body is already represented and any trailing activation restriction is
exactly captured by typed discovery metadata. The compiler removes only closed
controller-turn, sorcery-speed, once-per-turn, token-history, controlled-type,
or graveyard-type tails after verifying the matching typed descriptor; upkeep,
step, conditional-history, and mixed unrepresented tails remain material.
Source-self Aura, Equipment, Saga, Spacecraft, and Vehicle wording lowers to the
same `$source.zone_object` recipient as card-type or bounded name wording. The
existing resolver requires the activating or triggering battlefield incarnation;
a source that leaves and returns cannot receive the old ability's counters.
An unavailable source makes that instruction do nothing while independent
instructions continue. The separate `$source` provenance field retains its
existing meaning, and historical symbolic-source payloads retain their codec.
These printed descriptors do not become runtime type predicates, so the counter
transaction continues to validate object identity rather than reinterpreting
current characteristics.

Ordinary printed Station uses the same transaction for its charge-counter
result. One typed activation owner advertises and commits exactly one other
untapped controlled creature, pins that creature's physical and logical
identity on the stack, and reads its exact current power only as the ability
resolves. The zone-transition owner captures immediate predeparture power as
rollback-safe last-known information; negative power produces zero counters,
and a departed or returned Station source is not affected. Sorcery timing,
summoning-sick cost creatures, quantity replacement, multiplayer choice
privacy, and exact replay remain ordinary shared-owner behavior. CR 721 Station
symbols, CR 702.184c characteristic substitution, cost-creature phasing, and
type changes that remove creature power before resolution remain explicit
fail-closed boundaries.

Mandatory fixed counter effects on represented trigger families enter through
the same `place_counters` operations. The compiler binds closed upkeep,
end-step, and beginning-combat schedules; controlled-land entries; controller
noncreature or instant-or-sorcery casts; controller life gains; controller card
draws; the controller's exact second draw; and one closed family of public
artifact, creature, enchantment, or permanent entries and creature deaths to
normalized event facts. The zone-change family accepts only typed controller,
opponent, source-exclusion, token, and one exact public one-word subtype
predicate. A source-or-another subtype form matches the source identity directly
and every other permanent through the immutable subtype tuple carried by the
normalized entry occurrence. Departure predicates consume the previous
controller and logical object identity captured before mutation, so a
represented source can observe its own or a simultaneous death without
recovering last-known information from prose. Draw events expose only public
player and ordinal facts. Positive life-gain events are emitted after the
canonical replacement-capable effect or semantic-choice life transaction,
Lifelink result, or prevention aftermath commits. The trigger subsystem performs
ordinary APNAP placement and the effect body retains existing target and
replacement semantics. This adds no counter write path and no runtime Oracle
parser. Multi-subtype, multiword-subtype, characteristic-qualified, one-or-more
aggregated, alternate-zone, and combined zone-change triggers remain residual.
Granted, copied, or removed instances remain outside trust until all static
components share the layer-6 ability-presence query. Cast predicates consume a
sealed committed snapshot: validated cast-selected types, subtypes, and
supertypes plus cycle-safe effective stack colors. Static single or two-way
alternatives over those fields, including colorless and multicolored, are
represented; dynamic counts, history, origin, payment, targeted-spell,
mana-value, conjunction, and same-layer stack-characteristic interactions
remain excluded.

Those same closed event and effect-body families accept an exact leading “you
may” as a separate optional capability. Resolution issues one controller-owned
put-or-decline semantic choice. Declining completes without mutation;
accepting prepends the already validated fixed counter operation and therefore
retains its ordinary target revalidation, quantity-replacement ordering,
rollback, privacy, and replay behavior. The choice handler validates the nested
operation through the shared typed semantic interpreter and never commits a
counter itself. Optional effects outside these represented event triggers,
multiple instructions, variable amounts, linked “if you do” results, and other
conditional forms remain residual.

The same `place_counters` operation also owns one closed multi-subject family:
two or three printed-order source/direct-target permanent subjects receive the
same fixed positive quantity of one counter kind. Each direct target is
revalidated independently. Repeated target instances may select the same
permanent unless the printed wording says “another” or “a third”; those words
compile to explicit distinctness constraints rather than a runtime Oracle-text
check. A source that left before resolution is skipped while remaining legal
targets still resolve. Every surviving subject enters one immutable
replacement-aware `PlaceCountersIntent`, so APNAP choice, rollback, privacy,
and replay reuse the existing counter transaction rather than a second
mutation path.

The group compiler declares both its multi-subject shape owner and the ordinary
`counter.producer.fixed_effect` dependency used by every placement request.
Unavailable producer authority prevents exact whole-card admission before
target selection or counter mutation.

One optional bounded target-set owner accepts the closed “on up to N target”
and “on each of up to N target” forms for represented permanent types,
controller relations, and the typed tapped-creature state predicate. Choosing
zero targets is a complete legal activation or
cast choice, not a skipped instruction: non-target costs still commit, the
stack object still resolves, and the resulting empty placement batch performs
no mutation. Selected targets are revalidated independently before the shared
replacement-aware transaction. Variable quantities, subtype and combat-state
predicates, linked choices, and compound results remain residual.

Intrinsic Planeswalker loyalty and Battle defense now use the same boundary.
The card-form compiler reads the canonical parsed type set and printed integral
characteristic once, emits a type-line-spanned CardProgram declaration, and
requires `counter.producer.intrinsic_entry`. Entry preparation lowers that
declaration to a mandatory self-replacement on the containing zone event; its
typed nested counter event follows any later destination replacement before
the ordinary affected-controller quantity-replacement ordering. A resolving
permanent can suspend through `resolving_entry` and resume without replaying
earlier spell effects. Simultaneous entries prepare in APNAP order without
mutation.

Planeswalker and Battle tokens reserve immutable prospective refs, physical
object IDs, logical identities, and a shared entry timestamp before mutation.
The token owner first exhausts represented additional-token replacements, then
prepares one simultaneous intrinsic-counter batch against those prospective
objects. A later quantity-replacement choice suspends through the same strict
selection journal. Commit allocates the exact reserved identities, creates the
tokens, and applies the prepared counters; the former replacement-free token
counter bypass has been removed.

Saga lore uses deliberately distinct entry and turn-progression paths. The
card-form compiler emits ordinary `counter.producer.saga_lore` from the parsed
Saga subtype and treats the exact CR reminder line as provenance rather than a
runtime parser. Printed Read Ahead instead compiles one source-spanned keyword
handler only when its printed chapter symbols are contiguous and matching
trusted typed chapter programs exist at runtime. Its destination controller
chooses a chapter through the private replacement journal; the chosen amount
becomes a child counter event inside the same zone-change tree. Represented
effect-qualified quantity replacements therefore apply before the permanent
enters. Ordinary Sagas dispatch every crossed trusted chapter, while CR
702.155a permits a Read Ahead entry-turn chapter only when the final lore count
exactly equals that chapter number. At the active player's precombat main boundary,
`saga_progression.py` snapshots the current chapter abilities of each controlled
Saga and prepares one simultaneous `counter.place` batch with
`effect_generated=false`. Unqualified replacements that apply when that
player would put counters participate in the ordinary affected-controller
ordering, while effect-qualified text such as Doubling Season remains
inapplicable. `turn_counter_coordination.py` suspends a competing order before
mutation, pins the phase and event identities, and resumes the same batch
after save/load. All resulting lore changes commit before any crossed chapter
is dispatched, and those triggers join the same waiting-trigger batch as
other beginning-of-phase triggers. The separate `state_based.saga_final_chapter`
capability snapshots the exact Saga incarnation, waits while one of its typed
chapter abilities is pending, and then routes the ordinary final-chapter
sacrifice through the simultaneous state-based zone-change transaction.
Prospective entry checks applicable continuous effects before adding intrinsic
lore counters. A Saga that loses its abilities through those effects enters
without intrinsic lore. When no current chapter abilities remain, it gains no
lore from the turn action and skips the final-chapter sacrifice check. Existing
lore counters stay on the permanent. The Game Record pins the applicable Saga
behavior for replay. Untrusted chapter programs, arbitrary lore-counter
movement and other unrepresented chapter grants remain fail-closed. A controlled Saga
can receive Read Ahead from a current battlefield static component. The prospective
layer-six view determines whether that choice applies, then the same replacement
owner used by printed Read Ahead handles the choice. Later lore placements during
the entry turn check the Saga's current Read Ahead ability.

The stack resolution owner observes successful final chapter completions
after the chapter leaves the stack and before state-based actions. The
occurrence matches the Saga's current battlefield incarnation, highest
chapter, and controller. An observer that enters during the chapter can
see its completion. Earlier chapters, countered abilities, and departed
incarnations do not emit this event. The shared public counter aggregate
also supports counting only lore counters among current controlled Sagas
for static characteristics.

Effect-generated entry counters use the same nested replacement tree through
an immutable `EffectEntryCounter`. The instruction pins the physical card's
expected zone-change counter, prospective battlefield controller, placing
player, source, counter name, amount, and rule identity. Semantic preparation
completes every represented destination and counter-quantity replacement
choice before committing the move. A missing card, stale incarnation,
inactive placing player, non-battlefield destination, or malformed counter
fails or safely makes an explicitly optional return do nothing before state
mutation.

Printed Persist and Undying harvest that generic boundary. The compiler emits
one source-spanned triggered CardProgram per
printed keyword instance. The trigger observes the permanent's battlefield-to-
graveyard departure even if it no longer has the creature type. Trigger
discovery evaluates the relevant counter from the departed permanent's
last-known public snapshot, preserves the
graveyard incarnation and trigger controller, and places simultaneous triggers
in the existing APNAP batch. Resolution returns only that same graveyard
incarnation under its owner, then applies the required -1/-1 or +1/+1 counter
through the effect-entry transaction. The returned permanent's controller
places the counter under CR 122.6a; the trigger controller remains separately
locked for the resolving ability. Control changes, duplicated keyword
instances, destination and quantity replacements, tokens, private projection,
and replay therefore share existing owners rather than keyword-specific state
writes. Granted or copied instances outside trusted typed ability fragments,
Oracle-equivalent prose, and unrepresented replacement families remain
explicit residuals.

Ordinary printed Unleash now adds a separate optional self-entry producer.
Oracle IR emits two independent typed programs from the same exact keyword
span: an all-zone affected-object entry replacement that offers one additional
+1/+1 counter,
and a battlefield block prohibition that reads the permanent's current public
counter snapshot. Each printed instance creates its own apply-or-decline
replacement, the prospective controller chooses before entry mutation, and an
accepted counter enters the same nested quantity-replacement tree described
above. Its compiler declaration includes both the optional-entry producer and
counter quantity-replacement owner, so the whole card passes ordinary strict
runtime binding before a cast is offered. The final counter state feeds the
shared block-legality adapter used by
both projected options and accepted commands. Nonkeyword equivalents and
granted, copied, lost, or face-down Unleash outside typed ability propagation
remain explicit residuals; this slice does not broaden aggregate replacement
or blocking claims.

Ordinary printed Riot uses a separate linked entry-choice capability. Each
printed instance creates one optional affected-object replacement: applying it
creates a nested replacement-aware +1/+1 counter event, while declining it
creates an identity-pinned layer 6 Haste grant for that battlefield
incarnation. Both paths are selected by the prospective controller before the
zone mutation commits. The Haste result persists through cleanup, ends when
the object leaves the battlefield, and is consumed by the existing attack and
tap-or-untap-cost legality owners. Multiple Riot instances remain independent.
Nonkeyword equivalents, alternative results other than Haste, and granted,
copied, lost, or face-down Riot outside typed ability propagation remain
explicit residuals; aggregate entry replacement and continuous-effect claims
remain bounded.

Ordinary printed Mentor uses the same counter transaction without acquiring a
keyword-specific mutation path. The compiler emits one source-spanned typed
ability fragment per printed Mentor instance. A completed attack declaration
captures the source's effective power, creates independently identified
targeted triggers in the shared APNAP batch, and offers only current attacking
creatures with strictly lesser power. Resolution revalidates both creatures and their current effective
powers. If the Mentor source left before resolution, a typed departure snapshot
provides its immediate predeparture power while preserving the original logical
source identity; simultaneous departures capture every referenced source before
any move commits. A source that is currently, or immediately before departure,
a noncreature permanent has no power under CR 208.3; its printed power cannot
make the target legal. The result is one +1/+1 counter placed through the
canonical replacement-aware transaction. CR 702.134c's separate “mentors another
creature” event, granted or copied Mentor outside typed ability propagation,
prose equivalents, attackers put onto the battlefield outside declaration,
source phasing without a typed phase-out snapshot, unsupported characteristic
families, and trigger-doubling policies remain explicit residuals.

Ordinary printed Dethrone and Training now share a second typed
declaration-time counter-trigger owner. The completed attack transition pins
public recipient relationships and exact source identity once. Dethrone adds a
canonical snapshot of every active player's public life total and qualifies
only a direct attack against a player tied for greatest life; attacks against
planeswalkers or Battles do not qualify. Training adds a canonical effective
power snapshot for every declared attacker and requires another creature with
strictly greater power. Later life or power changes do not alter a trigger that
already exists. Each printed instance creates an independently identified
occurrence in the ordinary trigger batch. Resolution affects only the same
logical source incarnation, still on the battlefield and not phased out, but a
control change does not change that identity. The +1/+1 result delegates to the
same replacement-aware counter transaction as other fixed results. CR
702.149c's distinct “trains” event and listeners, granted or copied keyword
propagation, nonkeyword equivalents, attackers put onto the battlefield, and
trigger multipliers remain explicit residuals; neither aggregate mechanic is
trusted by this bounded family.

Ordinary printed positive-integral Renown uses the final normalized damage
result rather than attack declaration. One source-spanned typed fragment is
emitted for every printed instance. A positive combat-damage result whose
final recipient is a player creates the ordinary trigger while the same source
incarnation is phased in and not renowned; this includes damage redirected to
the source's controller. Resolution rechecks that intervening condition. It
then places the fixed +1/+1 counters through the canonical replacement-aware
transaction and applies a separate public, noncopiable renowned designation.
The designation still occurs when replacement commits zero counters, survives
control changes and phasing, and clears when a zone change creates a new
logical object. A copy does not inherit it. Both mutations are one transaction,
so a designation failure rolls back the preceding counter result. Multiple
Renown instances trigger independently, but after the first successful
resolution later instances fail the shared intervening condition. Variable or
zero values, Oracle-equivalent prose, renowned-matters listeners, trigger
multipliers, and granted or copied Renown outside trusted typed ability
propagation remain explicit residuals.

Ordinary printed positive-integral Modular compiles as two source-spanned
typed fragments per keyword instance. Its mandatory self-entry half reuses the
generic prospective zone-change counter handler and canonical counter
replacement transaction. Its battlefield-to-graveyard half snapshots the
departing incarnation's complete public counter map and current controller
before mutation, selects one currently legal artifact creature target through
the ordinary trigger path, and offers the LKI-sized +1/+1 counter placement on
resolution. Target legality is rechecked against current typed characteristics,
and the counter result uses the same replacement-aware owner. Multiple fixed
instances remain independent. Modular—Sunburst, nonpositive or variable
values, Oracle-equivalent prose, trigger multipliers, and granted or copied
Modular outside trusted typed ability propagation remain explicit residuals.

Printed positive-integral Fading, Graft, and numeric Vanishing share the same
mandatory self-entry component. The compiler selects fade, +1/+1, or time
counters from the typed keyword descriptor, emits one independent all-zone
entry program for each printed instance, and routes the prospective placement
through the existing nested zone-change and quantity-replacement transaction.
Their separate lifecycle programs use current trusted typed abilities. Fading
removes an upkeep counter or sacrifices the source; Vanishing removes upkeep
counters and separately sacrifices after its last time counter is removed.
Graft checks its intervening source-counter condition, then offers its trigger
controller a non-targeted counter move onto the other entering creature,
including one controlled by another player. Source and recipient incarnations
are pinned at trigger creation and revalidated at resolution.

Counter movement prepares ordinary recipient placement replacements before
removing any source counter. Once choices finish, the canonical counter state
owner commits source removal and the replaced recipient quantity in one plan.
An absent counter, departed or phased object, identical source and recipient,
or wholly prevented placement changes neither object. Replacement quantity
changes do not increase the number removed from the source. Declining remains
legal, and pending choices retain the original identities across save/load.
Variable and unsupported keyword values, unrepresented sibling abilities,
Oracle-equivalent prose, and unrepresented counter prohibitions remain residual.

A departure counter copy reads each kind and quantity from the controlled creature's
battlefield snapshot. It places that batch on the original observing permanent
through ordinary replacements.

The optional beginning-of-combat transfer requires counters on the original
source at the beginning and at resolution. Its creature target is chosen when
the trigger is placed. It prepares all current counter kinds in one batch. A
kind whose placement fails stays on the source, and successful kinds remove
their original quantities.

Fixed ordinary-mana Impending binds the selected alternate price to the
resolving spell and copies of that spell. The paid entrant uses the existing
entry-counter transaction to place its printed number of time counters.
Later entry checks use the layer-four type that follows the current counter
result. A prevented or fully reduced placement leaves the entrant a creature
for those checks. A live paid permanent with time counters has the creature
type removed. Its controller's end-step trigger checks the same paid
incarnation and removes one time counter when the condition still holds.

Generic fixed prose self-entry counters use that same all-zone owner. The
compiler accepts only one complete source sentence in which this object or its
bounded printed name enters with one through ten counters of one canonical
kind on itself. It records the amount and counter kind in the immutable
replacement descriptor and routes the placement through the existing nested
zone-change and quantity-replacement transaction. Variable, zero, larger,
optional, conditional, additional, multikind, linked, and another-object forms
remain material residuals; the grammar does not infer or parse them at runtime.

External additional entry counters use a separate bounded producer. A current,
phased-in source modifies other creatures entering under its current
controller, independently of ownership or origin. Whole source sentences may
require or exclude one creature subtype and add one +1/+1 counter, or use the
source's current power, toughness, or +1/+1 counter count. Prospective copy and
control replacements determine the entering creature's eligibility. The shared
layer-6 component marker suppresses a source whose ability has been removed;
a simultaneously entering source supplies no external bonus.

The rules owner captures the source quantity into an immutable value at entry
preparation. Negative quantities become zero. Contributions from the same
placing player and counter kind share the current placement; quantity
replacement history stays attached to that instruction. The entry ordering
also permits a later Devour contribution to join an already modified shared
instruction without applying a quantity source twice. The historical Devour
path retains its original contribution operation when no external addition
has participated. The adapter is reconstructed from the original typed effects and current child
event, and does not add persistent effect or continuation fields. Earlier
control and copy priority, pending principal authority, atomic commit and
replay still use the canonical replacement owner.

The bounded source-power form may also add the Mutant subtype while preserving
the creature's existing types. That result applies even when the counter
quantity is zero. It commits as a layer-4 replacement-origin effect locked to
the resulting zone object, before entry observers. It is not a copiable value
and expires when that incarnation leaves. Unknown qualifiers, counter kinds,
quantity expressions, subtype companions and counter prohibitions remain
material residuals.

Fixed choices between two distinct ordinary keyword counters use a separate
closed entry component. The prospective controller chooses one counter before
the permanent enters. Each branch delegates a single placement to the same
nested counter transaction, including quantity replacement. The choice carries
both counter labels through the ordinary replacement continuation; it grants
neither the unchosen counter nor an unrelated ability. Gameplay capabilities
for both keywords remain required separately from counter-characteristic
projection. Current prospective
ability removal and face-down entry suppress the component. A copied entrant
makes its own choice without copying the source's counters, and turning a
manifested permanent face up creates no entry choice. Unknown keywords,
variable quantities, and unsupported choice cardinalities remain residual.
Unrepresented fractional quantity replacements and counter prohibitions retain
their own material residuals rather than becoming complete supported interactions.

Dynamic prose self-entry counters reuse that owner with one typed amount
descriptor. The compiler admits cast X, distinct mana colors, closed attack,
spell, death, opponent-life-loss, hand-origin, or mana-payment facts, and one
public object count evaluated through the cycle-safe layer-5 quantity boundary.
The resolving-entry coordinator freezes the resulting nonnegative amount by
component identity before replacement ordering; a private replacement choice,
save/load, or exact replay cannot recompute it. Zero creates no counter child.
A closed self-entry amount can read the greatest power, total toughness,
+1/+1 counter total, or separate red and green creature counts of its
represented current public groups. Battlefield inputs use effective
characteristics and exclude phased-out objects and simultaneous arrivals.
The graveyard maximum also reads the destination controller’s creature cards
already in that public zone. The chosen amount is carried through the same
entry replacement transaction and remains fixed after entry.
A maximum-mana-value entry amount reads every current face-up card in exile.
It includes the entering card if it is still face up in exile and evaluates
to zero when no card supplies a value.

Fixed “escapes with” counters use this same amount owner. The typed predicate
requires an actual spell cast from the graveyard with the Escape alternative
cost; graveyard origin alone does not qualify. The amount is placed through
the normal entry and counter replacement transaction before enter triggers.
Ordinary casts, copied spells, copied permanents, and later blink entries do
not inherit that casting fact. Counter choices, linked “enters this way”
triggers, granted abilities, and “instead” overrides of ordinary entry counters
remain outside this grammar.
Permanent spell copies reuse the canonical copy object's copied X but never
inherit cast-origin, mana-payment, or mana-color facts. Programs carrying the
current-component marker consult the shared layer-6 applicability owner at the
prospective battlefield boundary. An origin-zone-only ability removal on an
object that becomes a new incarnation no longer suppresses the replacement;
an effect that will apply on the battlefield still does. A represented
characteristic change on a permanent spell follows the same stack-to-
battlefield identity described by CR 400.7a. Applicability outside this typed
prospective query remains unsupported instead of authorizing entry with an
assumed printed component or silently omitting its counters.
Choice or multikind counters, repeated kicker, unavailable history such as
permanent departures or life gain, cycle-prone prospective characteristic queries,
and counters placed on other entering permanents remain material residuals.

Ordinary printed Sunburst now has a dedicated cast-payment entry owner. Cast
commit freezes the distinct WUBRG colors actually spent on the spell as a
typed stack fact; stack copies deliberately receive an empty fact because they
were not cast. The compiler selects +1/+1 counters for a printed creature face
and charge counters for every other printed face before runtime characteristic
evaluation, matching CR 702.44a's instruction to ignore type-changing effects
without introducing a characteristic dependency cycle. A resolving card
carries the frozen colors into its immutable prospective zone-change snapshot,
and each printed Sunburst instance creates one replacement-aware counter event.
Colorless casts, entries from outside the stack, and spell copies produce no
Sunburst counters. Modular—Sunburst linkage, nonkeyword equivalents, and
granted, removed, copied, or face-down abilities outside typed propagation
remain explicit residuals.

Oracle IR v76 lowers the closed reusable fixed-placement grammars through the
typed operation in spell, triggered, and activated contexts. It accepts one
positive exact quantity of one named counter on the source, the exact named
source, or one direct battlefield permanent target. Direct targets may use one
permanent card type or one pinned creature subtype, a fixed controller
relation, and source exclusion. The strict runtime handler lowers only to
`PlaceCountersIntent`; it neither parses Oracle text nor mutates state.

The v70 group grammar composes that same single-subject grammar for two or
three source/direct-target subjects when every clause has the same counter kind
and amount. It preserves printed subject order, explicit target reuse or
distinctness, controller relations, an optional final target, and the exact
typed Commander predicate used by “target commander creature.” Different
amounts or counter kinds, variable or distributed values, optional nonfinal
subjects, more than three subjects, ambiguous compound wording, and dynamic or
linked quantities remain precise material residuals.

Oracle IR v64 adds one closed target-threaded sequence grammar for two or three
mandatory sentences that share direct creature target zero. Exactly one
sentence establishes the target; later clauses may refer to it only as “it.”
The represented sequence must contain one fixed counter placement and at least
one fixed power/toughness change or ordinary keyword grant until end of turn.
The compiler preserves printed operation order, emits one source-spanned
CardProgram node, and declares the counter, targeting, continuous-effect, and
individual keyword-mechanic dependencies actually used. Optional, modal,
conditional, variable, repeated, multiple-target, protection-choice, search,
scry, naming, and animation variants remain material residuals.

Ordinary CR 122.1b keyword counters now feed layer 6 through the typed
`keyword_counters.py` vocabulary. A positive represented counter grants its
named ability; removing the final counter removes that contribution. The
counter owner validates exact nonnegative quantities and has no Oracle-text or
card-name path. This characteristic projection does not by itself certify the
runtime behavior of every keyword: CardProgram closure still requires the
specific Flying, Haste, Trample, Hexproof, Indestructible, or other mechanic
capability. Parameterized keyword variants and same-layer dependency cases
outside the current continuous-effect model fail closed.

Finality is a separate CR 122.1h counter rule. `rules/finality_counters.py`
collects one ordinary destination replacement for a permanent with a positive
finality count, independently of its printed abilities. It matches only that
logical incarnation moving from battlefield to graveyard and redirects the
movement to exile through the existing replacement tree and zone owner.
Other applicable ordinary replacements remain an affected-player choice;
existing self-replacement priority applies first. Removing the final counter
ends this effect, and counters do not follow a card into a new zone. Commander
exile retains the existing post-movement owner choice. Actual counter-producing
descriptors require `counter.rule.finality` even when their annotations omit
it; the counter is not treated as an ordinary keyword counter.

The interaction inventory treats the counter-to-keyword boundary as
high-risk wherever it crosses another rules owner. Current focused composition
evidence covers replacement-aware placement before the ability appears,
Flying block legality, Vigilance attacker tapping, Double strike damage-step
participation, Lifelink's final damage result, Deathtouch assignment and result
processing, Trample spill assignment, Menace block declarations, and Hexproof
target offers plus resolution revalidation. Those owners all consume the same
effective characteristic view used by projection; none reinterprets the
counter name. The evidence does not promote Decayed or Exalted triggers,
unrepresented keyword semantics, or same-layer ability-removal dependencies.

Oracle IR v65 lowers one mandatory instruction that places two or three
distinct fixed counter kinds on the source permanent or one direct permanent
target. The compiler preserves printed counter order and emits one
`PlaceCounterBatchIntent`; the runtime resolves the shared recipient once and
submits every placement as one simultaneous request sequence to the canonical
counter transaction. Replacement ordering therefore completes for the whole
instruction before any counter changes. Keyword counters additionally require
their typed layer 6 characteristic capability and the independent runtime
capability for the granted keyword. Optional, variable, repeated, duplicate,
  distributed, multi-subject, player, entry, and affected-set variants remain
  material residuals.

The source-threaded sequence grammar is deliberately smaller than the target
grammar. It accepts one positive fixed source counter followed by one fixed
power/toughness or represented keyword result until end of turn, all against
`$source.zone_object`. It is used by independently capability-closed activated
abilities such as the bounded Exhaust harvest; it is not an Exhaust-specific
runtime path. Effects that allow another Exhaust use, add choices or clauses,
or refer to a source that has left and returned remain fail-closed.

The attachment-relative fixed-placement family adds one typed semantic
reference for the object a source enchants, equips, or fortifies. The compiler
requires the exact parsed Aura, Equipment, or Fortification source subtype and
one closed permanent-type recipient; mismatched or dynamic qualities remain
residuals. Activation commit captures the reciprocal source/target identity
before costs, and trigger discovery captures it before enqueueing. Resolution
uses the live relation while the same source incarnation remains or the pinned
last-known relation after it leaves, then rejects a phased, wrong-type, or new
target incarnation before the existing counter intent is created. The
read-only identity resolver adds no state mutation or runtime Oracle parser.

Version-two attachment references opt into separately versioned source
information. The zone-transition owner refreshes pending stack and trigger
snapshots immediately before an actual source departure, so a moved attachment
does not leave an earlier activation-time relation as its last-known value.
Version-one references and stored contexts retain their encoding and behavior.

The affected-set family lowers one mandatory fixed quantity onto every member
of one closed public battlefield set. Its predicates are serialized in an
immutable `AffectedPermanentSetSpec`; represented sets may test one named
counter, current-turn battlefield entry, a closed color qualifier, or a closed
creature-subtype disjunction. Resolution derives entry history from the
authoritative positive turn sequence and snapshots the entire set before the
canonical simultaneous counter transaction begins. The bounded
target-set family separately lowers “each of up to N target” instructions for
direct permanent types, optional controller relations, the represented
noncreature-artifact predicate, and tapped creatures. The selected refs remain
distinct and bounded, zero is legal for “up to,” and resolution follows CR 608.2b: still-legal
targets receive counters, while an originally nonempty selection with no legal
targets does not resolve. Both families use typed semantic intents and exact
replacement continuations rather than runtime Oracle interpretation.

The fixed positive Support N family reuses that target-set path. The compiler
derives source context from the exact parsed card-type set: a permanent source
adds the CR 701.41a “other” source exclusion, while an instant or sorcery
source does not. Unrelated or ambiguous source types remain residual. Support
then resolves as one +1/+1 counter on each surviving creature target through
the existing APNAP-canonical, quantity-replacement-aware transaction; it adds
no runtime Oracle parser, Support-specific mutation, or card identity branch.

A permanent with one printed X in its mana cost can use Support X in
its own entry trigger. The trigger seals the resolving spell’s announced
X and uses the same placement owner. Noncast entries and later returns use zero. The sealed count bounds
the distinct other creature targets offered and accepted when the trigger
is put on the stack. Placement uses the same simultaneous transaction for
the targets that remain legal at resolution.

The fixed positive Amass subtype N family composes three existing owners rather
than introducing an Army-specific state write. If the resolving controller has
no Army, one typed token-creation intent first traverses represented additional-
token replacements. The handler then requeries the public battlefield and
either selects the only Army or issues the controller a stale-safe choice among
multiple current Army incarnations. Its +1/+1 result enters the canonical
counter-placement transaction; only after that replacement-aware result
commits does a separate locked layer-4 effect add the named creature subtype to
the same battlefield object. The effect expires when that Army leaves, while
control changes preserve the affected zone object. Current Oracle plural forms
are validated against the pinned CR 205.3m subtype registry and lower to one
singular typed value. Amass X, zero, conditional, repeated, compound, and linked
“Army you amassed” clauses remain explicit residuals, as do unrepresented token
prohibitions and replacement families.

The same compiler boundary now lowers one mandatory fixed player-counter
instruction in spell, triggered, and activated contexts. Its closed relations
are the controller, one direct active-player target, each active player, and
each active opponent. Energy and ticket symbols lower to their canonical
counter names; ordinary named poison, rad, energy, ticket, and experience
counters use the same typed `PlacePlayerCountersIntent`. Simultaneous subjects
are APNAP-canonical, direct targets are revalidated immediately before commit,
and every write remains owned by `counter_state.py`. The capability now declares
the counter-quantity replacement owner as a dependency rather than relying on
the transaction implementation implicitly. Source-named “CARDNAME or another
artifact” triggers normalize only against the exact compiling card name, so
Gonti's Aether Heart now contributes a source-spanned capability-closed trigger
instead of a reviewed semantic-pack trigger overlay. Variable quantities,
linked subjects, multiple player-counter kinds, and player-counter quantity
replacement or prevention wording remain residual and fail closed.

The legacy `energy` effect operation remains accepted only for replay and saved
registry compatibility. Positive exact amounts now enter the same player-counter
transaction, receive applicable quantity replacements, and emit canonical
counter events; nonpositive, boolean, inactive-seat, and malformed replacement
inputs fail before mutation. The deterministic Mishra/Gonti shortcut remains an
explicit aggregate simulation boundary: it still bypasses per-trigger
replacement ordering and therefore does not supply trust evidence for affected
replacement interactions. Migrating that shortcut requires a resumable
per-iteration frame rather than treating `4 * repeat_count` as one placement.

The bounded Proliferate family compiles an unmodified `Proliferate.` clause in
spell, triggered, and activated contexts to CardProgram V2. The resolving
controller chooses any number of eligible public subjects. The continuation
pins physical and logical permanent identity plus every positive counter kind;
one additional counter of each kind then enters one simultaneous
replacement-aware batch. The transaction permits an empty selection and
rejects a changed subject or counter-kind snapshot before any counter changes.
A controlled noncreature spell cast can trigger one separate chosen-counter
result. The trigger announces an ordinary permanent target, then checks that
original object's current positive counter kinds at resolution. The ability
controller chooses one kind to place through the ordinary counter transaction.
A legal permanent without counters completes the instruction without placement.

A complete activated result or a single source entry-or-attack trigger with
`Proliferate twice.` composes two ordinary instructions in printed order. The
trigger has separate source-bound subscriptions for entry and attack
declaration. Each instruction opens its own selection from the current counters and
finishes any counter replacement choices before the next instruction. The
same resolution continues without priority or state-based actions between
the two instructions. Variable repetition, Proliferate replacement effects,
Two-Headed Giant shared poison totals, and broader granted/copy propagation
remain outside this scope.

A versioned counter-quantity provider can bind one order across the positive\nkinds of a single placement on one permanent. The affected controller chooses\nfrom the applicable replacements. Each selection applies to all eligible kinds,\nand a kind-specific replacement changes only its own kinds. Prospective entry\nuses its containing entry event to scope the same choice. Other permanents retain\ntheir independent APNAP choices. Existing records keep their saved event ordering.\nIn the supported singleton-team profiles, the printed team relation selects\npermanents controlled by the current ability source controller.\n\nNew Proliferate instructions carry a choice-order version. The native offer
lists eligible permanents by reference, followed by eligible players in seat
order. Game Record v3 can also resume the sealed choice order from an
unversioned instruction.

The bounded Explore family compiles source/self and “target creature you
control” instructions to CardProgram V2. It publicly reveals the current
controller's top card, uses a replacement-aware zone move for a revealed land
or chosen nonland, places the counter only on the same current phased-in
logical incarnation, and emits one typed completion event. Its preparation
continuation pins the exact counter or zone intent, so a replacement choice
cannot repeat the prior reveal. Controller last-known information is captured
when the source leaves the battlefield. Simultaneous multi-permanent Explore,
repeated Explore, Explore replacement effects, and broader granted/copy
propagation remain explicit residuals.

Mandatory source-self combat triggers may also place exactly one +1/+1 counter
after the source deals committed combat damage to a player. The compiler shares
the normalized damage occurrence and fixed event-trigger composition owner;
resolution uses the same incarnation-pinned source reference and canonical
replacement-aware `PlaceCountersIntent` transaction as every other fixed
counter effect. Noncombat damage, permanent recipients, fully prevented
damage, optional placement, other counter kinds or counts, and broader damage
wording remain residual.

The optional damage-recipient counter family reads each committed positive
damage occurrence to the observing permanent's controller, regardless of
who controlled the damage dealer. The compiler recognizes the creature
self-reference with +1/+1 counters and the artifact self-reference with charge
counters. The trigger's controller may place the committed amount on the
original battlefield incarnation through the existing optional placement choice.

One printed fixed positive ordinary-mana or fixed positive life
cumulative-upkeep instance uses a two-stage semantic continuation. The first
stage places its age counter through the same replacement-aware transaction and
can suspend for affected-object ordering. Only after that commit does the
second stage read the permanent's actual age-counter count, calculate the
payment, and issue the controller's payment-or-sacrifice choice. Mana payments
use the canonical mana owner; life payments use the canonical nonreplaceable
life-cost owner. This prevents quantity replacement from changing the counter
result without changing the cost. Resolution rechecks the pinned source
incarnation for the keyword's intervening battlefield condition. A departed or
returned new object makes the ability do nothing; a control change leaves the
original trigger controller responsible for the payment and permits sacrifice
only while that player still controls the permanent. Alternative, snow,
hybrid, Phyrexian, zero, variable, compound, other nonmana, copied, granted,
and multiple-instance forms remain precise residuals.

The compiler also owns one bounded mandatory casting-cost family: “As an
additional cost to cast this spell, put [fixed number] [counter kind]
counter(s) on a creature you control,” followed by exactly one represented
instant or sorcery result clause. The entire two-clause spell lowers to one
source-spanned CardProgram node with an immutable cost descriptor. Cast offers
query current effective creature characteristics and expose only the caster's
public, phased-in candidates. Commit revalidates that same predicate, marks the
placement as a cost rather than an effect, and routes it through the canonical
counter replacement transaction before stack placement. A replacement-order
choice suspends and resumes the complete cast atomically; mana, counters, and
stack state remain unchanged while the choice is pending. Unsupported cost
grammar blocks the whole spell so a following result clause cannot be compiled
as a cost-free action.

The following producers and wordings remain deliberately outside this slice:

- Saga progression with copied, granted, removed, or layer-modified Read Ahead
  or chapter abilities, noncontiguous chapter declarations, and arbitrary lore
  movement;
- negative loyalty counter-removal costs and player-counter removal;
- optional, variable, alternate, compound, multiple, noncreature, and
  non-counter casting costs outside the bounded fixed creature-counter family;
- activated-ability counter-removal costs outside one fixed positive named
  counter removed from the current battlefield source;
- cumulative-upkeep forms outside the fixed positive ordinary-mana and fixed
  positive life families;
- Explicit Support zero, Support X outside source-self entry triggers,
  and conditional, optional, repeated, copied, granted, modal, or compound
  Support instructions, plus variable, distributed, dynamic,
  subtype-qualified, combat-qualified, modal, conditional, compound, and
  multiple-counter target-set clauses, plus fixed player-counter variants
  outside the closed relations;
- Amass X or zero and conditional, optional, repeated, copied, granted, modal,
  compound, linked-result, or non-subtype forms, plus unrepresented token
  prohibition and replacement families;
- conditional targets and non-creature subtype predicates;
- attachment-relative players, cards outside the battlefield, dynamic or
  compound attached-object predicates, and attachment creation or movement;
- Fabricate counter choices now suspend and resume through the typed semantic-completion continuation, while zero, variable, copied, and granted Fabricate variants remain explicit compiler residuals;
- optional, variable, state-derived, copied, face-down, or dynamically
  characteristic-modified Planeswalker and Battle token entry remains outside
  the represented prospective-token boundary;
- unsupported Battle subtype protector procedures and unrepresented
  copy-layer, face-down, or dynamic entry-characteristic interactions;
- counter-removal costs outside the fixed source activation family, counter
  movement, player-counter removal,
  unrepresented rule-generated removals, and effect variants outside the
  mandatory fixed named and direct all-counter permanent families, including
  card-specific continuation paths such as Demonic Junker.

Several of those operations occur inside a larger semantic continuation after
earlier instructions have already mutated state. Routing them through a choice
that can suspend would replay prior side effects unless the enclosing
instruction first gains a typed resumable frame. They are recorded blockers,
not silently approximated migrations.

The component also excludes fractional or halving replacements, dynamic
quantities, counter movement, prevention, other enters-with-counter wordings,
and universal placing-player derivation. Broad CR 122/614/616 stays blocked
until those families and producers are integrated.

Primary assurance is in `test_counter_placement_replacements.py`,
`test_proliferate_rules.py`, `test_proliferate_compiler.py`, and
`test_fixed_counter_placement_effects.py`, with normalized fixed counter-event
trigger compiler, APNAP, replacement, privacy, rollback, and replay evidence
in `test_fixed_counter_event_triggers.py`, and affected- and target-set
coverage in `test_fixed_counter_placement_sets.py` and
`test_fixed_counter_placement_target_sets.py`, plus intrinsic entry coverage
in `test_intrinsic_entry_counters.py`, Support coverage in
`test_support_counter_placement.py`, Amass compiler, staged replacement,
choice, subtype-duration, privacy, rollback, and replay coverage in
`test_amass_rules.py`, attachment-relative result coverage in
`test_attached_counter_placement.py`, shared event-order coverage in
`test_replacement_event_tree.py`, and focused mutation evidence in
`test_capability_implementation_mutations.py`. Fixed named and direct
all-counter removal compiler, target, partial-result, strict result-shape,
rollback, Siege, multiplayer replay, and mutation evidence is isolated in
`test_fixed_counter_removal_effects.py`.
Ordinary Station compiler, cost, timing, resolution-characteristic, departure
LKI, source-incarnation, replacement, rollback, multiplayer privacy, replay,
and mutation evidence is isolated in `test_station_rules.py`.
Damage-result placement,
removal, no-rediscovery, rollback, and focused owner-mutation evidence is in
`test_damage_result_events.py`; the standalone exact-removal transaction is in
`test_rule_generated_counter_removals.py`. Mentor compiler, targeting,
last-known-information, replacement, rollback, multiplayer, and exact-replay
evidence is isolated in `test_mentor_rules.py`. Dethrone and Training snapshot,
qualification, source-identity, replacement, ordering, privacy, mutation, and
exact-replay evidence is isolated in `test_attack_counter_triggers.py`.
Renown compiler, normalized damage, redirection, intervening-condition,
designation, rollback, multiplayer privacy, and exact-replay evidence is
isolated in `test_renown_rules.py`.
Modular compiler, entry replacement, departure LKI, target revalidation,
controller scoping, multiplayer privacy, and exact-replay evidence is isolated
in `test_modular_rules.py`.
Fixed self maximum model, compiler, current-characteristic, simultaneous
removal, four-player replay, rollback, and mutation evidence is isolated in
`test_maximum_counter_state_action.py`.
Target-threaded counter and
characteristic sequences, strict residuals, replacement suspension, rollback,
four-player privacy, exact replay, keyword-counter projection, and focused
mutation evidence are isolated in `test_fixed_target_effect_sequences.py`.

Current aggregate corpus counts and remaining blockers are generated in
[`docs/COMPILER_COVERAGE_STATUS.md`](../development/ci-pipeline.md#generated-reports). They
measure represented behavior against the pinned corpus, not matchup results or
complete Oracle correctness.

Mandatory source-counter removal has a separate compiler shape from direct
target removal. A represented battlefield trigger may lower a positive fixed
count and one named counter kind to the same source incarnation without a
target schema. Source pronouns require a source-specific event; ambiguous
event-object references remain residual. The existing typed removal handler
validates the resolved instruction before omitting an unavailable incarnation,
so departure and reentry cannot redirect the effect to the returned object.
This shape requires its own capability closure before complete CardProgram
admission; parser and handler evidence alone do not grant gameplay support.

All-of-one-kind source removal uses the version-two `remove_all_counters`
descriptor from [ADR 0140](../adr/0140-named-kind-counter-removal.md). It carries
one canonical counter name and no amount. The existing all-counter transaction
validates the full counter map, snapshots and revalidates the selected kind,
and commits only that kind. No matching counters is a no-op. The original
all-kinds descriptor omits the selector and retains its interpretation.

A controller life-gain trigger can place the actual committed gain as named
counters on its original source. The follow-up reads that incarnation's
live count after placement and replacements. Meeting its threshold removes
all counters of the specified kind and attempts an ordinary untap. Other
counter kinds remain, and stun can replace the untap independently.

Evolve checks the entrant's live power and toughness while the original
incarnation remains on the battlefield. The zone transition owner seals its
public characteristics immediately before departure and attaches them to the
original pending or stacked trigger. A returned object has a new incarnation.
Game Records written before the Evolve entrant observation version replay with
their original condition behavior.

An attacking source can offer a private optional discard before awarding
experience. The later instruction reads distinct players in the committed
current-turn discard journal and includes an accepted discard. The activated
source modifier reads the ability controller's current experience at resolution
and grants Menace even when that count is zero.

A replacement can qualify the player who receives counters independently of
the player who placed them. The controller-only plus-one replacement adds
one to each kind in a positive placement on that player. Permanent and
player replacements retain their separate recipient predicates.
