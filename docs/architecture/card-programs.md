---
title: "CardProgram architecture"
status: "current"
authoritative_source: "quorune/card_programs and schemas/card-program-v2.schema.json"
verified: "2026-10-16"
audience: "compiler, rules, replay, and extension contributors"
maintenance: "hand-maintained"
---

# CardProgram architecture

Completed bounded characteristic queries are a versioned GameState/record
contract, separate from CardProgram closure and unchanged handler codecs.
Current reads include the requested layer through the existing source selector;
historical absence retains the prior boundary. Correcting already-admitted
color-conditioned behavior establishes no card gain. See
[ADR 0160](../adr/0160-versioned-completed-characteristic-queries.md).

Commander-qualified live grants retain physical designation in a typed object
query, separate from copiable characteristics. Their owner/control relation is
bound from the current grant-source controller. The outer grant and every inner
quoted program require independent capability closure, including the scoped
commander designation query. Ordinary copies receive no commander designation.

`CardProgram` is the canonical, deterministic artifact that connects pinned
Oracle input to runtime behavior. One artifact groups the executable abilities
for an Oracle ID and records face identity, source hashes, provenance, typed
nodes, material residuals, capability dependencies, trust basis, and a single
artifact fingerprint. The versioned JSON schema is the serialization authority.

Printed fixed source-characteristic activations on a transforming card can
occupy the same line on two faces. The compiler keeps the first resolving
program's key and qualifies a colliding later program by its source face.
Each face's catalog still exposes the printed activation slot and directs
payment and resolution to its own program.

Trusted-only Commander setup accepts ordinary front-face type eligibility or a
current, source-bound CardProgram declaration for a printed planeswalker
permission. The setup owner checks the declaration's face, canonical program
membership, and capability closure before assigning one physical command-zone
identity. Deck-format legality and two-commander pairing retain their existing
authorities.

The pinned Commander companion-role restriction is a setup declaration. The
deck validator and game setup reject a banned companion. The source compiler
can close the exact outside-game clause for an otherwise legal starting-deck
card under the Commander profiles. The declaration supplies no gameplay action.

## Ownership and flow

`quorune/card_programs/` owns validation, deterministic
serialization, adapters, inspection, and source-identity checks. It does not
own `GameState` and cannot mutate a game. The compiler produces typed nodes and
residuals; the registry combines generated and reviewed inputs; strict
preflight binds the resulting program to capability, handler, and component
fingerprints. Runtime code executes only registered typed operations. It never
parses Oracle prose during a state transition.

During one deck preflight, readiness rows reuse the Oracle IR from registration
when the current card record still matches. Source and rulings hashes,
diagnostics, runtime binding, and per-entry reporting are evaluated for that
preflight. The captured IR belongs to that request and is discarded afterward.

Saved registry decoding shares read-only effect shape results within each
CardProgram while it verifies the descriptor and trust closure. Validators
that group the same decoded containers in the same order share the traversal
result. Each decoded program gets a fresh scope, and ordinary runtime walks
use the current input.

Deck registration retains complete rules-derived abilities through the normal
semantic registry. An intrinsic basic-land mana program therefore participates
in the same preflight binding and saved registry as compiled Oracle abilities,
even when the printed mana reminder supplies no executable Oracle body.
A subsequent compile emits the same rules-derived ability once when the
retained declaration agrees with the current source and rules shape.
Conflicting or stale declarations stop compilation with a card-program error.

A reviewed ability may replace generated output only for the same stable
semantic key. Ambiguous ability identity, conflicting nonempty hashes, stale
source data, unknown dependencies, material residuals, or fingerprint drift
fail closed. Historical semantic-pack records remain compatibility inputs, not
a second current runtime authority.

A generated source-transform activation with a colliding face-local key
receives a face-qualified program identity. The activation catalog matches
the typed printed slot on its face. The existing key remains bound to the
program recorded under that key by earlier sessions.

Current fixed additional-token programs can supersede a source-identical
reviewed view through `additional_token_equivalence.py`. The generated program
must have trusted closure and the same complete handler, schemas, conditions,
and execution role, with matching Oracle and rulings hashes. Only after that
equivalence is established may a source-matched empty normal-permanent cast
view yield to the existing card-form owner. Nonempty, stale, conditional,
multiface, or provisional compatibility views remain intact.

`empty_permanent_equivalence.py` applies the empty-cast boundary independently
when the complete native source is exact and every generated ability is trusted
and bound to the current rules profile. It accepts only normal single-face,
nonland permanent records with current matching Oracle and rulings hashes.
The reviewed view must be an empty, nontargeted, unconditional stack-to-battlefield
cast with no extra cost. Nonempty reviewed abilities remain authoritative under
the existing precedence rules; partial source, stale data, unsupported faces,
and unbound generated dependencies cannot authorize this migration.

`trigger_view_equivalence.py` compares complete source-matched trigger views
with current trusted dependency closure. It retains event, role, result, cost,
limit, and target meaning. Closed scalar event conjunctions may reorder their
leaves; only `creature.dies` aliases its sealed previous controller to its
controller field. A single positional destroy target may use the existing flat
or one-group target codec, and its textual reason remains reporting metadata.
An optional artifact target on a source-attack trigger uses the existing
destruction and target-controller information owners. Its draw compares the
trigger controller to the original target's effective controller during
resolution, including the departure information captured by destruction.
A legal artifact that survives the attempt can still satisfy the condition.
Choosing zero targets produces no draw.
Fixed graveyard-card exile may compare through its complete typed target and
result owner. An optional artifact search into the controller's graveyard may
compare through the counted-search owner while retaining the outer decline
choice, fail-to-find permission, and mandatory shuffle after an accepted search.
Other result/source differences, missing predicates, or ambiguous matches do
not establish equivalence. Existing private-draw defaults keep their current
normalization; historical payloads are not rewritten.

`activation_view_equivalence.py` handles same-key activated views only when the
existing pinned catalog contains the same complete ability and reproduces the
entire canonical price. The current result, targets, conditions, limits, role,
source hashes, and dependency closure must remain equal. An absent explicit
legacy cost schema never removes mana, sacrifice, energy, exile, tap, or other
catalog costs. Token creation comparisons may omit only a leading `Token`
display prefix when the existing type parser proves identical types; the
creation operation still produces a token with all its own characteristics.

Fixed own-library search results may compare through
`battlefield_search_equivalence.py` after that same full price proof. The
existing counted-search and object-query codecs retain the exact selector and
cardinality; only the search owner's controller and false-reveal defaults and
its case-normalized type vocabulary are made explicit. Battlefield destination,
explicit tapped entry, mandatory shuffle, and every other result field remain
compared. Foreign libraries, unknown fields, changed qualities, optional counts,
and changed result flags do not establish equivalence.

Single-creature activation targets may compare through
`activation_target_equivalence.py` only for an explicit battlefield permanent
target with cardinality one. The existing target codec compares legacy
`creature` and `controller` aliases with their typed fields. Top-level and
catalog target domains must agree on each view. A temporary comparison copy
allows the unchanged full catalog-price proof to run; stored programs and
execution descriptors remain unchanged. Two additional closed codecs preserve
one owned graveyard artifact with a fixed mana-value ceiling, and up to one
tapped battlefield creature. The latter compares the literal tapped predicate
with its typed state predicate; the former accepts only the equivalent single
group and flat target domains. Unknown fields and changed relations, bounds or
predicates remain unequal.

`activation_result_equivalence.py` compares complete fixed results through the
existing hand-entry, reanimation, public-zone movement, and target-counter
owners. Optional artifact entry from the locked controller's hand, untapped
return of the owned graveyard target, opponent-owned graveyard exile, and a
fixed counter on the optional tapped target retain their full prices and target
domains. Changed recipients, entry state, counter quantity, public-zone scope,
or additional operations remain unequal. These comparison copies do not alter
stored historical programs or replace their current runtime owners.

The legacy single-Treasure operation may compare with the current complete
predefined Treasure template after the same source, price and strict capability
proof. The existing token compiler owns that complete definition, including
quantity, type, text and mana ability profile. Changed characteristics, creation
state, quantities, recipients or additional operations remain unequal.

Activated mana that mirrors land production reads current effective land
abilities and computes the least fixed point of supported mana types. Counting
an output ignores the counted source’s costs and spend restrictions. The exact
opponent-land wording selects an ordinary color. The exact controlled-land
wording can also select colorless. Its source-counter form replaces one mana
with three of the chosen type when the source has a +1/+1 counter. The same
current quantity drives listed modes and activation validation before external
tap-mana multipliers. An empty set still allows the source to tap for zero.
Mana-type-changing replacement programs require their own runtime support
before strict admission.

Current typed modal activations can supersede catalog-only reviewed views only
through `modal_catalog_equivalence.py`. It requires matching source hashes,
ability identity and runtime role, exact catalog cost fields, one-mode
cardinality, and equivalent target/result bodies in source order. Historical
mode identifiers and serialized reviewed payloads stay intact; only current
assembly precedence changes. Typed modal schemas independently require every
branch owner, and an ordered branch retains its own instruction-list scope.
The comparison copies payloads before normalization and never mutates either
snapshot.

An untargeted Equipment stat mode captures the source attachment when the
activation is announced. Resolution reads the current attached object or the
last attachment of the original Equipment incarnation if it left the
battlefield. The modifier stays with the resolved object through cleanup.
Other modes use their own target requirements and settle through the same
activation and payment path.

Compiler-declared complete-source boundaries can also belong to ordinary
effect programs. Their provenance explicitly requires the generated whole-card
admission certificate. Source validation rejects missing, malformed or partial
certificates before execution. This complements the existing handler-declared
complete-card boundary without changing historical programs that lack the new
provenance declaration.

Scheduled-player results can compose the existing typed half-life value after
binding the scheduled subject. The compiler normalizes the value's pronoun
without rebinding the player. The shape owner validates the fractional value
and independently proves the unchanged trigger shell through its fixed-value
contract. Resolution reads that player's current life with explicit rounding;
source departure does not reassign an already-created trigger.

Public characteristic quantities can use the existing flat battlefield query
union. Each object contributes once when it matches multiple type or subtype
branches, and relative creature descriptions preserve the creature restriction
on every branch. The quantity reader retains its source-controller relation and
rejects unresolved branch references, hidden zones and nested unions. Finite
lists of permanent card types retain the ordinary typed union and tapped-state
query. `compiler/attached_ability_templates.py` owns closed attached ability
lists, including ordinary keywords combined with typed Protection fragments;
the existing attachment and characteristic owners apply those fragments.
For a represented current face, the combined card keyword index retains a
Protection label only when that face has a trusted printed declaration.
Protection granted to an attached creature does not protect the granting Aura.
The same closed public quantities feed self-entry counters through the existing
pre-entry snapshot. Simultaneous entrants do not count one another, and later
changes to the queried battlefield do not change counters already placed.

Runtime dependency inference decodes persisted declaration cost, requirement
and restriction fragments wherever they are nested in handlers or effects.
Their registered combat-declaration capability remains mandatory when a query
grant carries the fragment. Missing capability declarations and malformed
fragment payloads fail binding before execution.

Source-derived spell variants retain separate semantic identities within the
same CardProgram. A fixed Overload alternative binds the normal and derived
body fingerprints to its price. Both executable programs must be present and
current. The cast selects the derived program through its validated cost
option, preserving ordinary spell characteristics and an empty mode list.
Copies retain that selected program through the existing stack-copy owner.
A controlled artifact-source ability copy can supersede its exact reviewed
activation shape when the current source, cost, timing and usage restriction
match. The current activation uses typed current or last-known source
information. Historical records keep the reviewed target encoding.

Fixed Cleave uses the same source-correlated program boundary with its own
bracket-derived body, price and semantic identity. Each form retains its actual
target schema; this includes variants where both forms are targeted or both are
target-free. Neither paid-text choice creates a printed modal choice. Shared
validation retains the existing Overload keys and payload shape.

A current capability-bound counted search supersedes a reviewed search at the
same key only when source hashes, event, costs, targets and result semantics
match. The adapter records the superseded key. Persisted reviewed programs
retain their recorded instructions and compatibility path.

Reviewed optional-Kicker target overrides share one source-pinned equivalence
check with current typed replacement programs. It compares the complete normal
and paid target domains, result instructions, fixed price, event, version and
Oracle/rulings hashes. Only the equivalent current view supersedes the reviewed
key; historical payloads stay unchanged. A missing or different price, target
restriction, result or source hash retains the compatibility boundary.

Fixed counted library searches use a shared immutable schema consumed by the
compiler, capability shapes and private search owner. The compiler admits
unqualified quantities, closed characteristic qualities, one literal card name
as query data, and fixed mana-value comparisons. It preserves each instruction's
reveal policy and shuffle order. A singular top placement can refer to the
found card as `it`, `that card`, or `the card`. A stated hidden-zone quality
allows failure to find. An unqualified quantity requires as many cards as
possible. Multiple hand
results move through the simultaneous zone owner and retain independent
commander replacement choices. A found top-card result remains in the library,
is excluded from the shuffle, and is placed on top without changing its logical
identity. The shuffle and placement expose no intermediate top-card view.

Color-qualified permanent searches constrain both color and permanent card
type. Subtype qualifiers use the shared pinned vocabulary; arbitrary adjectives
never become subtype names. The existing selector codec cannot represent type
exclusions. Nonland permanent searches therefore remain material residuals,
and the codec and search owner reject exclusion-bearing descriptors rather than
discarding their constraint.

Dynamic counts and predicates, name alternatives, split destinations, searches
of another player's library, and multiple top or graveyard results remain
outside this contract. Unsupported siblings retain their source spans and
prevent whole-card admission. Runtime code validates the typed schema and never
uses a card name to select rules behavior.

Stack resolution never uses display or Oracle prose to decide whether an
untrusted permanent program may resolve without its arbiter boundary. An
intrinsic Siege transformed-cast choice for a nonpermanent face likewise
requires either a typed target schema or a current trusted target-free spell
program before that choice is offered. Missing typed cast semantics fail closed.

Printed fixed-positive-mana Multikicker uses a source-pinned cost component
and an independent linked entry-counter component. The server prices the
selected repeat count before total-cost modifiers and seals the instance,
cost fingerprint and count; clients supply only the count. Zero payments use
the ordinary cast and carry no new fact. Complete-card admission gates the
paid branch, so an unsupported sibling cannot expose a payable partial card.
The typed fact in `multikicker_model.py` remains distinct from ordinary Kicker's
single-payment Boolean and from Offspring/Squad copy decisions. Spell copies
retain casting decisions; permanent copies and later noncast entries receive
no paid history. Unknown cost variants, instances and linked results remain
residual. This adds no runtime Oracle parser or second component registry.

A distributed two-counter activation reuses the selected-creature payment
owner. The player can select one controlled creature with two +1/+1
counters or two controlled creatures with at least one each. The quote
shows which choices can pay by themselves. The server binds the live
incarnations and removes the full allocation through one counter plan.

Mandatory fixed mana per extra target uses a complete-source cast-cost
component rather than a repeat-payment casting choice. The typed descriptor
records its fixed mana vector and free-target threshold. Cardinality and price
dependencies are derived independently from the persisted target schema,
selected-count amount, and cost handler. Source admission requires both the
complete target result and mandatory price. The ordinary source hashes,
component registry, and final cost commitment retain their authority.

Persisted additional-cost schemas independently require the capability of each
selected zone-change leaf. A binary alternative also requires its choice owner
and every leaf owner, including branches that the player does not select.
The existing typed cost decoders validate these payloads before trust binding;
missing producer annotations cannot remove the price's authority requirement.

Optional life for colored mana reductions uses a registered cost component on
a complete current battlefield source. The offer seals the provider's object,
incarnation, program and fixed price. Equivalent providers use count choices
instead of enumerating source subsets. Ordinary cast acceptance recomputes
the choices, checks total life affordability and retains a locked discount if
another cost later removes its source. The life transaction remains the mutation
owner. Selecting a free base cost can still include the optional life payment.

Version-two counter target sets reuse the registered counter-placement handler
and canonical counter transaction. Their payload independently requires the
quantified-set capability; a named relative amount also requires named doubling.
The target schema retains scalar predicate dependencies and, for unrestricted
sets, cardinality authority. Original integer-only payloads retain their earlier
wire shape. Pending named placements seal the original target incarnations and
quantities, including targets with no named counters, before replacement choices.

All-kind doubling has its own typed operation and producer dependency. It
reuses the counter intent with an explicit all-kinds quantity mode and no
counter name. The existing source hashes and target cardinality still gate the
complete instruction. Pending replacement choices seal every selected object's
full counter map and logical identity; a newly added kind also invalidates the
choice. The existing generic intent and transaction retain atomic counter
mutation and replay ownership.

## Trust and replay

Unconditional static Aura control lowers into a closed attached-source
descriptor in the shared continuous-component registry. Runtime discovery
uses the current reciprocal attachment, source ability at layer two, and attachment
timestamp. The layer-two control owner composes this effect with existing
resolved control and retains initial custody for restoration. Changing the
Aura's controller changes its recipient-control effect. Source loss and a new
recipient incarnation end applicability. A later layer-six ability removal
does not undo the prior layer-two effect. Conditional and
enchanted-player scopes remain residuals.

A directional control activation uses the ordinary left-or-right choice and
locks the current nonland sets of the active seated players into one control
batch. It excludes the original source incarnation. The shared layer-two
owner applies all acquisitions at one timestamp and retains prior custody
for player departure. An immediate owned-permanent blink uses the linked
exile and return transaction. Its target predicate checks ownership and the
other-object restriction independently of current control.

A represented battlefield trigger may carry a closed optional `trigger_limit`
descriptor. The compiler composes the exact once-each-turn suffix with an
independently closed event and result, and retains the full source span.
Trigger discovery consumes the intrinsic ability's use when it triggers,
before stack placement. Countering it does not renew usage, and additional-
trigger effects cannot exceed the limit. Copying its stack ability retains
ordinary copy semantics. Current ability loss and control changes preserve
usage; a new logical object or global turn sequence renews the allowance.
Historical payloads without this descriptor retain their original shape.

Static trigger participation keeps its original schema-one fragment and handler.
Explicit schema two separates ability-source predicates from causal event
predicates and uses registered additional-instance or prohibition handlers.
The actual fragment independently requires the corresponding capability.
Discovery uses post-entry or canonical look-back source views, applies
prohibitions before quotas, and places additional instances through ordinary
APNAP and independent target selection. Equipment conditions use event-time
attachment characteristics and exclude phased attachments. See
[ADR 0159](../adr/0159-typed-trigger-source-and-event-participation.md).

Schema-one limits retain their nondeparture contract. Explicit schema two uses
`source_scope: event_incarnation` for represented single departure/death
subscriptions. It reads immutable old usage and accepted pending-batch claims
before collecting another trigger. A departed source cannot mark the fresh
incarnation's annotations. Runtime binding independently requires the new scope
capability. See [ADR 0158](../adr/0158-event-incarnation-trigger-usage.md).

Own-turn source casting grants use a registered complete-source descriptor and
the current static-ability applicability query. Each chosen price binds the
source incarnation, ability, current turn and underlying casting method. The
existing permanent-usage owner consumes that ability's allowance after a
successful cast. Ordinary casts and casts under independent permissions leave
it available; countering a granted spell does not refund it. Current ability
loss and control changes preserve the usage data. A new incarnation, a separate
copied permanent or a new turn has its own allowance. Canonical zone reset,
save/load and replay retain their existing ownership.

Flashback, Disturb and other methods supplying their own zone permission are
independent routes and never consume a separate source grant's quota. A
mana-only alternative can still combine with a source's ordinary graveyard
permission. A represented grant follow-up is sealed on the original spell by
the object-state owner and lowered into ordinary zone replacements. It does
not gain Flashback self-replacement priority, get copied to a spell copy, or
remain on a later incarnation. A tapped-entry follow-up participates before
entry rather than tapping the resulting permanent afterward.

Harmonize offers its own graveyard price. The fixed-mana variant has no
announced X. The one-X variant retains its announced amount. An optional tap
quote binds one untapped creature the caster currently controls. The ordinary
cost owner reduces generic mana by the creature's nonnegative power and
preserves the colored requirements. The paid physical original gains a
departure designation that exiles it when it leaves the stack. A spell copy
retains the original choices and has its own ordinary departure.

Version-three source grants can require the current graveyard incarnation to
have arrived from its controller's library this turn or to have been actually
milled this turn. Those are distinct journal facts. A shared land-or-permanent
grant consumes the same source ability allowance for either action; a land play
also consumes the ordinary numeric land allowance. Independent graveyard land
permission preserves the source use. Explicit modern Mill-history recording
stores only committed graveyard results after replacements; absent historical
version fields remain absent and cannot invent prior qualifying cards.
A distinct nonbattlefield-arrival qualifier reads the same exact current-turn
incarnation journal while excluding battlefield-origin moves. It keeps its own
registered handler and capability requirement; a death cannot acquire this
permission from being in the graveyard alone.

Current closed fixed-color land-entry triggers supersede an exact matching
legacy output view and its empty permanent spell view only when Oracle and
rulings hashes, output amount, source identity and timing agree. The canonical
trigger owns its controller predicate and five-color domain. Historical
compatibility payloads remain available; unrelated or changed views remain
independent.

- Parsing success does not imply complete rules support.
- Trust cannot exceed the closure of targets, costs, zones, events,
  replacements, runtime operations, and the selected rules profile.
- Unregistered or provisional behavior remains explicit; registration never
  promotes a program by itself.
- Game records pin the program and applicable registry fingerprints. Replay
  validates those values when present and uses the recorded artifact rather
  than silently recompiling it with a newer compiler.
- Program descriptors may participate in later events through runtime
  components, but those components receive bounded immutable contexts and do
  not mutate state.

Fixed-subtype mass transformation uses a closed version-one `transform`
instruction. It selects current effective battlefield subtypes at resolution and
uses the canonical simultaneous transform, timestamp and event owner. A version-two
timestamp continuation suspends and validates its current trusted resolving
instruction before resumption; historical untap and state-action continuation
records keep their version-one fields. The
producer has an independent runtime capability even when coverage hints are
absent. Historical unmarked source instructions retain their original source
incarnation and captured-count contract; spells select current counts only when
the instruction resolves. See [ADR 0168](../adr/0168-fixed-subtype-transform.md).

Paired Daybound/Nightbound programs and legacy previous-turn self-transform
programs carry the shared current-ability fragment marker. Runtime face and
trigger discovery therefore consult the same layer-6 component applicability
query used by other static components; removing an ability suppresses future
participation without erasing a trigger already on the stack. The trigger
captures both source logical identity and transform count, while the public
day/night designation and bounded previous-turn summary remain Game Record
state rather than CardProgram data.

Combat declaration grammar is compiler-only. Exact costs, restrictions, and
if-able requirements lower to registered static-ability fragments. Closed
two-fragment source conjunctions retain both handlers, while exact public-query
and attachment characteristics may grant those same fragments in layer 6.
Declaration queries consume the one current effective layer-6 fragment
snapshot. This keeps copied, removed, and granted abilities on the shared
characteristic boundary and gives raw Oracle or token display text no
declaration authority.

Nonkeyword attack triggers participate only through typed triggered-ability
fragments. Their event is dispatched from the sealed canonical attack
transition, batched through the ordinary trigger subsystem, and resolved by
their trusted semantic program. Token reminder or Oracle text is never used
to discover the trigger.

Quoted activated, fixed-output mana, and triggered abilities use one shared
compiler boundary for fixed attachment and live-query grants. A closed public
condition can gate the same typed fragment, optionally beside fixed keywords
and a power/toughness modifier. Its schema-v2 handler keeps the schema-v1
characteristic descriptor unchanged. Current layer-6 availability controls new
offers and trigger discovery; an ability already on the stack retains its
compiled program after the grant ends. Fixed source modifiers use the existing
logical-object owner, and grant carrier metadata does not bypass the inner
effect's ordinary shape and capability checks.

A nonrepeating modal branch can grant one fixed-output tap mana ability to a
target land until end of turn. The modal program keeps the branch's target group
and the source span of its independently compiled mana child. The recipient's
current controller uses normal mana-activation legality, and the continuous
effect expires during cleanup.

A resolved Saga chapter can schedule a repeatable same-turn noncreature
cast trigger for its original controller. Each qualifying committed cast
produces an ordinary targeted ability and uses the existing keyword owner.
The delayed trigger retains its source binding across the Saga's departure.

Explicit abilities in supported fixed creature-token definitions use the same
boundary. The compiler lowers the token shell and each independently exact
quoted child together, stores only typed copiable fragments on the created
token, and pins activated or triggered child programs to stable semantic
identities. The token remains the runtime source after the creating object
leaves. More than two quoted abilities, unsupported children, reminder-only
profiles, and nonfixed token shells remain residual.

An ordinary Saga chapter can carry a fixed token definition with an
independently supported quoted ability. The chapter keeps its source span
and chapter event. The token carries the quoted ability through the same
copiable fragment and child program used by other token-producing effects.

Commander pairing is also a CardProgram declaration boundary. Exact ordinary
  `Partner`, the four pinned `Partner—[text]` variants, `Partner with`,
  `Choose a Background`, and `Doctor's companion`
  lines compile to distinct trusted `game.setup` capabilities. `Partner with`
  also compiles its separate self-entry targeted named search through the shared
  private library-search and normalized trigger owners. One setup owner checks
  the current canonical declaration plus the printed legendary, Background,
  exact Doctor, or reciprocal named-partner predicate before it creates any
  state. Tagged declarations share one capability and retain their exact closed
  ability variant; only identical tags pair. Mixed tags and other pairing kinds
  do not combine. Broad keyword metadata and Oracle prose have no setup authority.
  Unknown Partner variants, granted or changed setup abilities, and stale or duplicate
  declarations fail closed until their distinct typed owners are implemented.

A printed Commander copy-limit exception compiles to a source-spanned
`deck.construction` declaration in the deck zone. The deck validator reads
the current exact declaration and applies its finite limit or unrestricted
copy count to the canonical English name. Deck uploads use the same count
check alongside ordinary size, color identity, and snapshot legality checks.
Live ability discovery reads gameplay zones, which keeps this pregame
declaration out of the match.

## Inspection and extension

Use `simctl.py card compile`, `explain`, `audit`, `diff`, `trust-closure`, and
`runtime-components` against a pinned local card database. Inspection output
is derived from the canonical artifact; it is not an additional source of
truth.

Add reusable grammar and typed nodes before considering a card-specific
override. Preserve source spans, add positive and negative compiler fixtures,
declare exact capability dependencies, and regenerate owned reports. New
schema versions or changed architectural ownership require an ADR.

See [ADR 0005](../adr/0005-card-program-v2.md),
[ADR 0008](../adr/0008-runtime-trust-and-governance-hardening.md), the
[Oracle IR reference](../reference/oracle-ir.md), the
[compiler architecture](compiler.md), the
[typed-handler boundary](semantic-handlers.md), the
[runtime-component boundary](runtime-components.md), and the
[trust-closure model](trust-closure.md).

Fixed-subtype transformation currently requires a direct resolution instruction.
Nested optional, conditional, payment and modal carriers fail runtime admission
until their timestamp suspension has a represented continuation.


## Turn-scoped trigger modes

An ordinary controller discard or qualifying controlled creature entry can
offer one unused untargeted mode at trigger placement. Each matching
occurrence keeps its own trigger. The ledger records the chosen mode for
its source incarnation and ability in the current turn before resolution.
An exhausted occurrence supplies no selectable mode. A new turn or source
incarnation supplies a fresh set.

## Paid Kicker and modal choices

The ordinary casting option keeps the one-mode limit. The already priced
Kicker option allows any number of distinct printed modes, including zero.
The selected casting option supplies the effective group schema before target
validation. The resolving spell and any copy retain its chosen modes and
target groups. Independent branches run in printed order.

The greatest-power life branch reads the targeted player's current creature
membership and characteristics during resolution. A creature modified by an
earlier mode contributes its updated power. An empty group or a negative
greatest power produces zero life gain.

## Escalate casting costs

The Escalate casting option binds the chosen modes and their target groups.
A fixed creature tap price reserves one distinct controlled untapped creature
for each mode after the first. The payer can select a creature that entered
this turn. The reservation keeps those creatures out of the mana payment.

A fixed mana price adds its canonical mana vector for each mode after the
first. The ordinary cost owner adds that amount to the selected base before
applying total-cost modifiers, including when the base is free. Both price
forms resolve their selected modes in printed order through the same effect
owners. Temporary keyword grants use the original target incarnation. When
an earlier instruction moves that target to another zone, the grant skips it.

## Pawprint mode selections

A supported Pawprint spell keeps its three printed mode definitions and
builds the cast option from the selected instances. The budget weighs
the definitions at one, two, and three pawprints and allows up to five.
Repeated instances receive distinct mode and target-group IDs. A cast
retains those IDs in printed order so subsequent resolution and copies
use the same occurrences. The ordinary cast price applies even when the
player selects zero modes.

One permanent can fill two target slots. A move uses the announced
incarnation once, and a legal later mode can still draw for the
permanent's last-known controller. A target that became illegal before
resolution supplies neither its move nor its recipient.

The resolving controller can choose one controlled creature for a counter
followed by two temporary keywords. The choice captures its battlefield
incarnation. Counter replacement runs before the keyword grants. An empty
creature set advances to the next selected mode.

The artifact-or-enchantment choice runs during resolution. Each selected
instance offers its own type choice and sends the current matching
permanents to simultaneous destruction.

An any-player attack declaration can coalesce its per-creature occurrences
into one trigger. A separately declared target still uses current combat
legality at placement and resolution. An optional result belongs to the
trigger controller and keeps the announced attacker as its target.

A source combat-damage trigger can bind a single d20 result to an ordinary
token definition. The resolving controller uses the retained, adjusted result
as the token quantity. The saved result belongs to its original stack
instruction, and the ordinary token creation owner applies replacements.
