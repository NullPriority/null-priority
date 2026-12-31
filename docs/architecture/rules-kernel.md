---
title: "Rules kernel"
status: "current"
authoritative_source: "quorune engine and rules modules, including quorune/control_history.py, quorune/day_night.py, quorune/permanent_transform.py, quorune/turn_history.py, quorune/echo.py, quorune/saga_progression.py, quorune/mentor.py, quorune/relative_power_target.py, and quorune/target_predicates.py"
verified: "2026-10-17"
audience: "rules and engine contributors"
maintenance: "hand-maintained"
---

# Rules kernel

## Find a rules owner

Start with [responsibility](#responsibility) and [state and mutations](#state-and-mutations)
for the engine's transaction boundary. Follow
[casting, activation, and action offers](#casting-activation-and-action-offers)
for legal offers, current proposal checks, and cost commitment. For a compiled
ability, start at the [typed handler route](semantic-handlers.md#find-a-handler)
and follow its intent into the existing rule transaction. Use
[extension and event participation](#extension-and-event-participation) to
locate trigger, replacement, and stabilization boundaries.

The APNAP trigger owner places equivalent untargeted occurrences in discovery
order when they share one exact source incarnation and resolution context.
Each occurrence remains a separate stack object. Earlier replay checkpoints
retain their recorded trigger-order choices.

A controller-upkeep Treasure choice stays untargeted through its own
resolution. Committed Treasure creation gives a separate reflexive ability that
chooses an opponent through the ordinary trigger target owner. The child
creates the tapped Treasure and follows normal target revalidation and crime
tracking. A source attack can also bind one defending player from its sealed
player, planeswalker or battle relationship. Its artifact-count damage reads
that player's current public battlefield before applying ordinary damage.

The grouped defending-player attack trigger seals the original declaration and
checks its two-creature threshold again on resolution. Each surviving attacker
supplies its live combat relationship. For an attacker that left the battlefield,
the zone-transition owner captures its recipient before any member of that move
batch leaves. Removal from combat clears the live relationship, so a subsequent
battlefield departure records no recipient. Only the relevant pending trigger
occurrences carry this versioned state.

A directly attacked opponent can also anchor an intervening life comparison.
That trigger groups declared attackers once per player and evaluates the
strict comparison at declaration and again on resolution. The declaring
attacker draws privately. The resolving controller then chooses a current
creature they control for the counters through the untargeted choice owner.
The draw and the comparison remain tied to the original attack occurrence.

The simultaneous zone-transition owner accepts a validated empty change set
without constructing a replacement snapshot or publishing zone movements.
Independent destruction damage clears still apply. Per-object replacement
inputs without affected objects reject; nonempty snapshots retain their unique
subject requirement.

An absolute battlefield-entry admission checks the original card's source-zone
characteristics and the required face-down form before as-entry replacements
and costs. A simultaneous group uses the source set from before the event and
commits only admitted members. Land offers and land commands use the same
admission without spending a refused play. When Manifest Dread cannot manifest
its chosen card, the original unmanifested set moves to the graveyard together.

`declared_cost_reductions.py` defines a closed, immutable generic discount
qualified by an announced source-local optional cost. Its cast component uses
the existing registry and complete-card admission. The shared total-cost
planner evaluates the server-generated option's declaration before payment,
reduces only generic mana with the ordinary zero floor, and retains colored
requirements and printed mana value. Sacrifice candidates, commitment,
destination replacements and rollback remain with their current owners.
Missing or mismatched declaration instances reject instead of inferring a
discount from later zone state. See
[ADR 0137](../adr/0137-linked-optional-casting-declarations.md).

`permanent_composition.py` defines immutable physical topology around a retained
object incarnation. Its ordered component identities preserve common ownership,
the top component's token status, physical commander designations and explicit
mutation history. Reordering or adding a part retains the original object;
departure queries require that same incarnation. Copiable characteristics and
the live controller have separate owners. The closed value codec isolates its
inputs and preserves the distinction between one permanent and its physical
parts.

`composition_snapshot.py` freezes the canonical physical card payload alongside
its separate copiable-value plane. Detached reconstruction creates fresh card
data through the existing card codec. `rules/composition_capture.py` validates
the current incarnation and expected zone, with an exact stack reference for
spell reads; stack resolution can retain a logical ID across the zone change.
It reads the spell's current controller from the stack owner while preserving
the physical holder and owner independently. Face-down copy values use the
existing copy-layer view. These authoritative snapshots remain separate from
principal projections and do not change live membership or record payloads.

`composition_storage.py` couples the topology to every physical snapshot and
ordered merge timestamp. The optional `CardInstance.permanent_composition`
field stores that closed value; absence stays absent in serialized cards.
`rules/composition_merge.py` prepares exact current inputs and
`ZoneTransitionOwner.commit_composition_merge` owns transactional physical
incorporation. The retained battlefield object keeps its controller and state;
the incorporated stack object becomes archived data instead of an extra live
permanent. Membership validation rejects duplicate live or stored parts.
`game_object_store.py` owns in-place registration and detachment in the existing
current-object map. Copy, token and emblem construction share that port while
retaining their own ref allocation, visibility, zones and event owners.

Mutate casting uses `rules/casting/mutate_costs.py` to add ordinary or hybrid
alternatives only from current, complete, face-bound intrinsic metadata. The
existing target owner revalidates the same-spell-owner non-Human target. A lost
target takes the ordinary creature resolution path. For a legal target,
`semantic_choices/mutate.py` retains the spell controller's top-or-bottom
selection with both object incarnations. Its typed intent delegates to
`rules/mutate_resolution.py` and the physical merge owner, without an entry
event. Mutation occurrence dispatch follows the committed merge; source-specific
compiled subscriptions use the existing inherited-trigger discovery owner.
Copied mutating spells retain their alternative and targeting decisions while
their existing noncard objects supply the copy owner's identity. An illegal
copied target produces an ordinary token entry; a legal copied merge can become
the top token component. The physical card owner, spell controller and retained
permanent controller stay distinct. Mutation events use the retained permanent's
controller and preserve independent inherited ability occurrences.

A private opponent-library top batch commits every eligible top face down
before zone facts are published. Only the resolving controller can look at
the resulting cards. Each grant stays with its exact exile incarnation and
uses ordinary timing, land allowances, and mana colors.

`composition_departure.py` distinguishes the retained permanent's departure from
physical component arrivals. Parent facts publish leave/death/sacrifice once;
component facts supply their own destination-card events and history.

Ordinary occurrences omit the new fact and retain their existing wire shape.
`ZoneTransitionOwner.depart_composition` coordinates a split through
`composition_departure_commit.py` after its trusted caller supplies an exact
physical order and ordering principal. All cards pass through canonical reset
and destination placement before the group publishes events. Graveyard and
library order is bottom-to-top; library order stays out of the public journal.
The kernel rejects unavailable replacement results, linked-return and
token-parent commander cases before membership changes.

A source combat-damage trigger can select up to two cards from the
damaged player's graveyard. The event's player sets the owner scope during
target selection and resolution. The normal homogeneous exile result moves
only the legal original selections together.

A source combat-damage trigger can use its committed amount to reveal the
top cards of its controller's library. The fixed partition owner offers one
optional creature slot and one optional land slot. It uses the current entry
admission rules before offering choices. Selected distinct cards enter together,
and the rest go to the bottom in a randomized order.

A modal death trigger announces the target only for a selected targeted
mode. Reanimation can exclude Dragon subtypes using the card's current
graveyard characteristics, including Changeling. A legal selected mode uses
the original trigger controller for battlefield control and the following
life loss.

For one composed departure in a trusted resolving instruction,
`composition_ordering.py` scopes the effect actor and suspends through the
existing semantic-choice registry. `CompositionOrderHandler` issues the private
permutation to the physical owner for graveyard/library movement. The retained
root and store stay in place during the choice. Completion validates the root,
issued schema and original trusted instruction, retries that instruction under
the selected order, then uses the existing resolution cursor. Owner, retained
controller and spell controller remain independent. Multi-object resolving
instructions and cost continuations retain their separate guards.

A source graveyard-arrival ability binds its owner's seat to the committed
new incarnation. The whole-graveyard result reads that owner's current
graveyard at resolution and uses simultaneous movement and the canonical
library shuffle. The retained owner fact survives a commander move or
other departure of the original source.

An announced-X payment instruction can collect one choice from each opponent
per repetition. The legal sets are one controlled nonland permanent, one
private hand card, and life loss. Later choosers see the earlier modes and
public sacrifices. The current round prepares its zone and life changes before
publishing either result. Fresh choices follow the commit, and state-based
actions wait until the entire spell finishes.

A fixed loyalty result can use the same round owner for discard-or-life
choices. The compiled repeat count supplies the total number of rounds.
An opponent with an empty hand takes the life-loss branch automatically.
Each round collects the remaining private choices in APNAP order and
commits the discards and life changes together. A greatest-power sacrifice
result can also resolve from a fixed loyalty removal.

A qualifying creature death replacement can retain one untargeted token
trigger in the immutable event. The committed replacement journal identifies
the applied source, captures its controller before the movement, and puts
the resulting trigger through normal APNAP placement. Competing effects that
were offered without being applied contribute no triggers. A source leaving
in the same event uses its captured incarnation.

Each opponent instructed to Blight chooses an eligible controlled creature in
APNAP order. A player without an eligible creature is skipped. The simultaneous
counter batch retains each placing opponent and the selected creature's
incarnation through counter replacements and replay.

Collected APNAP object choices prepare all replacement events together before
ordering any physical arrivals. The resolving controller supplies the effect
actor. The destination determines which player orders each group. Ordinary
cards can be interleaved with the parts of a merged permanent in that group.
All choices complete before the shared departure transaction moves the cards
and records the parent and physical events.

An opposing end-step retention trigger uses the recorded end-step player.
That player can keep zero, one, or two currently controlled creatures.
The choice pins the offered incarnations, then sacrifices the unchosen
creatures in one transaction. A short set still permits choosing zero.

State-based departures use `composition_state_based_order.py` to retain the
complete destruction/destination result and battlefield frame without requiring
a resolving spell. Surviving owners choose physical graveyard order in APNAP
order. A destination group includes ordinary companion cards, so its owner can
interleave them with components of every departing composition. No movement
occurs until all required orders are collected. The existing zone owner commits
the complete physical batch before publishing any zone event; all histories
are recorded before look-back triggers use the shared pre-departure sources.

An entry trigger for another controlled nontoken creature binds both the
counter and the temporary haste grant to the original entrant. The counter
uses ordinary replacement and prevention. The grant proceeds independently
while that same incarnation remains on the battlefield.

The unpaid creature-entry trigger reads the complete committed arrival
group. Each relevant arrival keeps its original cast and concrete mana
payment facts. The source itself and other nontoken creatures its
controller receives form one group and can cause one draw. Mana paid
toward an additional cost counts toward the cast's actual spend.

A source or another controlled permanent of a specified subtype can produce
one damage trigger per committed entry. The entering incarnation supplies
the dealer, including its last battlefield information after departure.
The trigger's resolving controller supplies the live subtype count and the
ordinary damage pipeline checks the announced recipient.

A granted return after death or exile uses the departed creature's previous
controller and the immediate public arrival of the physical card. For a
merged permanent, the return considers each still-valid original component
and moves those cards to the owner's hand together. The ordinary zone owner
applies any destination replacements.

A battlefield source can also observe another legendary permanent moving to a
graveyard. This trigger uses the last battlefield characteristics and the
source's previous controller, including when both permanents leave together.
It returns each still-available physical card from that departure to its
owner's hand.

A grouped creature departure can exclude deaths using each member's actual
destination after replacements. The trigger uses the previous creature and
control facts, excludes its own source, and draws once for the movement if
at least one other controlled creature reached a qualifying zone.

An optional paid self-return from a graveyard can observe a different
creature arriving there from the battlefield. The departure snapshot
must already include the returning card in that graveyard. Payment and
entry use the original return source's incarnation.

A source counter placed by an attack trigger can create a separate
defender-relative exile trigger. The defending player comes from the
attack occurrence, and the target must have lower power than the same
source at announcement and resolution. The ordinary conditional-exile
owner returns the card when that source leaves.

A targeted entry trigger can return one spell or permanent to its owner's
hand through the normal zone owner. Both object kinds use the original
target choice and the same resolution revalidation. A permanent target
can include a land or the original source.
Lethal destruction and zero-toughness movement retain their distinct existing
state-based preparation, including indestructible and replacement choices.

`composition_replacements.py` validates a represented whole-object destination
result before the split. The existing replacement owner chooses that result
once. Fixed counter leaves follow each physical card's new destination and
incarnation, preserving the replacement source's placing player. Counter
values commit through the existing counter owner before zone facts are published;
counter and zone triggers enter the shared trigger batch.
For exile, the replacement source's controller orders the physical arrivals;
the original resolving actor remains distinct. Nested counter modifiers,
counter permissions and unrepresented replacement operations reject before
movement.

For a token-topped composition, card-only destination replacements affect its
captured physical card group while token components retain the permanent's
destination. Both scopes share one affected-controller replacement choice;
whole-permanent replacements update both results. Fixed counters remain scoped
to their recipients. The existing physical batch groups arrivals by destination
and ordering principal. Schema-four resolving requests collect those groups in
APNAP order and retain every component on the battlefield until all required
orders finish. Unknown scopes, changed actors and incomplete permutations
reject before movement. See
[ADR 0155](../adr/0155-token-parent-card-replacement-scope.md).

Fixed draw/putback compositions append a separate closed current-hand choice
after ordinary drawing. Exact selection clamps to the available hand and remains
private. A chosen group shares one edge; a nonempty selected shuffle is queued
after movement, while an impossible empty-hand singular selection does not
shuffle. An explicit hand-order tag and completed-choice codec preserve old
top-order/redraw data. Failed-draw state actions remain deferred until the parent
has completed its required putback. See
[ADR 0176](../adr/0176-fixed-draw-hand-putback.md).

Hand-library redraw uses a closed version-one source instruction and a typed
private hand-return snapshot. Canonical committed library arrivals determine
each draw packet; intended hand size does not count redirected commanders.
All affected hands move and their libraries shuffle before APNAP draws.
The public top-card reveal and hand movement retain that card's library mana
value for the life result. The opponent-loss result requests the same original
amount once from each opponent. A matching controller gain joins that same
life-change batch and uses the ordinary replacement and prevention owners.

Private bottom order uses an explicit hand-origin library-order tag. Existing
movement, shuffle, draw and preparation-replacement owners remain authoritative;
old discard/recycling/order wire layouts keep their prior meaning. The library
capability facade delegates existing validators and coverage identities. See
[ADR 0175](../adr/0175-hand-library-redraw.md).

Attachment-selected destruction uses an explicitly tagged version-one
AttachmentDestructionSetSpec within the existing affected-set and destroy_all
owners. Current reciprocal object or player attachments and effective types
select one immutable set before destruction. Targeted anchors retain ordinary
target legality; affected attachments remain untargeted. Historical set codecs,
intent fields and operation identities remain unchanged. See
[ADR 0174](../adr/0174-attached-permanent-destruction.md).

An Aura-granted attack can retain the attacking incarnation and the individual
granting Aura's incarnation. Its counter instruction follows committed token
entry and counts the attacker's current Aura and Equipment attachments, with
that Aura excluded. If the attacker departed or phased out, the attachment
information owner supplies its last known set. The normal counter owner
applies the result to the actual token incarnations.

Qualified graveyard exile uses a separate explicit handler identity and closed
`GraveyardExileSpec`. Its pre-move subject distinguishes physical cards,
battlefield permanents, tokens, effective types, owner and current controller.
The canonical matcher derives version-one qualifications from existing immutable
zone facts. Those qualifications add no serialized event fields and reject
spoofed or inconsistent identities. Source discovery retains current admitted
ability, face, phasing and simultaneous-departure authority.

Card-only exile still uses the physical component adapter. A whole card-or-token
replacement affects both scopes together. The explicit nontoken-creature
battlefield clause stays outside that card-only adapter when a token carries
physical cards. A distinct off-battlefield creature-card clause retains its own
current characteristics. The historical counter-bearing opponent-card handler
and its event fields retain their meanings. See
[ADR 0173](../adr/0173-qualified-graveyard-exile.md).

Composed graveyard and exile departures restore each physical card's own
commander designation. The existing commander state-action owner then offers
that card's owner its ordinary command-or-remain choice for the new incarnation.
Returning a commander does not redirect the other physical cards. Decline
history and command-zone cast counts remain attached to their existing owners.
Top-component characteristics and another player's control do not transfer the
physical designation. Commander hand/library movement uses the existing
replacement chooser before commitment. A closed component snapshot lets the
owner redirect only the designated cards to command. The other parts retain
their ordinary destination. Library ordering excludes redirected commanders
and finishes before the atomic split; hand movement needs no artificial order
decision. Destination epochs let the commander rule become applicable again
after a later represented destination replacement, without changing ordinary
uncomposed event fields. See
[ADR 0154](../adr/0154-physical-commander-destination-replacement.md).

Merged damage sources capture the physical commander identity set from their
validated store, separately from the retained root's identity and copiable
characteristics. The damage transaction credits each applicable commander
ledger from the final combat damage while committing life damage once. Snapshot
data retains those identities after source departure; public ledger labels can
resolve a commander archived below another card. Ordinary sources retain their
single-identity representation. See
[ADR 0153](../adr/0153-merged-commander-damage-identities.md).

This physical kernel supplies no casting permission. Mutate casting, flipped
physical status, complete replacement, cost and player-departure
continuations retain unfinished boundaries. Unrepresented composed movement
rejects before commitment. See
[ADR 0148](../adr/0148-physical-composition-storage.md).

`composition_characteristics.py` supplies top-component copiable values and
constituent keyword, typed-fragment and activation catalogs. The existing layer
owner applies the merge effect in layer 1a at its recorded timestamp, before
face-down handling and later layers. Existing continuous effects remain on the
retained object. Activations retain their compiled semantic key and receive
distinct catalog identities. `CopiableProgramSourceSpec` retains copied program
source and face data in the ordinary ability-fragment plane; trigger discovery
uses the existing registry and trust checks for every instance. Repeated physical
merges preserve the retained carrier and distinct buried trigger instances.
The inherited day/night-bound query reads current trusted compiled source
programs through that same ability plane. It retains all distinct bound modes
and observes layer-six ability loss. Day/night coordination uses inherited
presence to establish a designation and a separate physical-face query for
automatic transforms. Merged permanents have no front/back eligibility. The
transform owner checks inherited bound restrictions before ordinary transform
instructions. Complete physical face commitment remains a separate readiness
boundary.
Copied static instances retain their existing applicability key and a separate
`CopiableStaticInstanceSpec` for each occurrence. Layer-1a application rebases
creation time to the creating effect; the collector lowers each surviving
instance with a distinct effect identity and the later of its creation time and
the retained object's timestamp. Copied and granted occurrences share the
existing ordering owner, preserving ordinary grant order. Ability loss removes
current participation without changing copiable values. Copied static candidates
come from an immutable layer-one source view computed without static collection.
The existing source-layer queries decide early participation; final layer-six
keys govern later effects. Candidate and final lowering retain the same copied
instance identities and creation times. Temporary copies keep instance tracking
through catalog replacement; explicit current program keys take precedence over
superseded Oracle provenance. This tracking is ephemeral and absent from public
characteristic snapshots. Physical face and departure operations continue through
their existing composition owners. Mutate casting requires a complete original;
unrepresented sibling abilities remain material residuals.
Copy-value reads share `AbilityFragmentHostMixin` with compiled base and ability
catalog reads. The engine inherits that read facade; mutation remains with its
existing owners.

The characteristic read frame shares the board-wide compiled effect collection
across objects with the same layer limit and static-component applicability.
It also shares the read-only layer-six component key map across battlefield
reads. The compiled effect collection takes a detached fragment map only when
it collects a new result. The frame reuses the immutable battlefield effect
tuple directly. Object-specific modifiers remain in the individual
evaluation, and a later read frame collects afresh after mutations. A read
that creates its own frame returns its result directly after computing it.
Nested reads still store detached results for reuse within that frame.
Copy-layer evaluation can also reuse a bounded set of immutable effects keyed
by the object and its scalar and list-valued copy data. The current copy
timestamp and composition still apply on each read.
Spell-cast trigger discovery keeps its current read frame while scanning
sources with no current programs, ability fragments or shared casting
markers. It ends the frame before processing a potential observer.
Zone replacement subjects and event-source captures share the frame while
reading their inputs. When a replacement supplies entry characteristics, the
snapshot uses those values directly. The colored hand-exile price consumes only
the completed color layer of its candidate cards. The quantity preview pass
runs only when printed, copied, face-down or granted fragments could supply a
typed characteristic quantity. The final pass still applies ordinary layer
effects and checks their dependencies.
Casting derives public modifiers once for a price. A read frame may also
reuse mana discovery for repeated quotes of the same prospective spell,
payer and spending context. Each option still checks its exclusions and cost
against those inputs.
State-based action preparation can share current characteristics with the World
timestamp query after designation and transformation synchronization. If a World
timestamp needs to change or a public-state trigger subscription exists, the
timestamp commit and trigger observation run before a fresh state-based read.
Fixed zone-cost candidates and controller basic-land types each share
characteristic reads within their own query. Cost discovery uses the
current or prospective state view selected for that query.

`rules/composition_faces.py` prepares physical face changes from the stored
components' pinned card or token definitions. Its immutable result retains the
original carrier and topology, with fresh detached snapshots for eligible
opposite faces. It validates the source transform-count scope and rejects
unrelated component-state changes. Physical token faces come from their creation
definition. Face-up preparation restores every face-down component through
detached calls to the existing object-state owner and derives its copiable
values. Double-faced components use their front faces. Any physical instant or
sorcery card component produces an unchanged refusal plan, including when copy
effects obscure its printed type. Already face-up components retain their
physical and copiable snapshots, including ordinary tokens. Ordinary face-down
tokens restore their existing creation/copy values through the detached
object-state owner without a double-faced definition. Transforming tokens use
their immutable creation front. Captured copied spells with unrepresented
physical creation faces still reject.
Captured spell copies with explicit physical token faces use a detached token
read view to select and derive each face. Their stored spell-copy kind and
stack context stay intact. This does not supply missing creation metadata or
introduce a spell-copy creation path.
The planner performs no live mutation.
`composition_face_changes.py` commits a prepared transform through
`ZoneTransitionOwner`. It recomputes exact carrier/storage/count inputs inside
the transaction, updates every eligible component together and increments the
retained transform count once. The parent keeps its timestamp because a merged
permanent is not double-faced. The shared transform batch publishes one
occurrence with the parent's current before/after names. Stale or forged plans
reject before writes; a later invariant failure rolls back the full update.
Face-down components stay unchanged while eligible face-up components transform;
an ineligible hidden part needs no physical-face lookup or value derivation.
Inherited bound-ability restrictions and automatic day/night exclusion remain
with the shared legality path.
For represented inherited Morph, Megamorph and Disguise prices,
`rules/composition_face_up.py` evaluates a detached face-up carrier and physical
snapshots through `CharacteristicReadHost`. The same read facade serves
prospective casting costs. It overrides the carrier for global characteristic
reads without changing live membership, clocks or projections. The shared pure
face-status planner projects the parent's post-action timestamp in modern mode
without allocating the actual clock; absent mode keeps the old timestamp.
Current copiable
provenance selects trusted complete source programs; a keyword alone supplies
no price. Layer-6 ability loss suppresses unavailable prices.
Each payable source-bound price has its own offer. The first retained method
keeps its existing action identity, and additional choices have distinct source
selectors and the same expiry/fingerprint checks. Acceptance computes its
current offer and typed price together before payment. The zone owner then
recomputes physical preparation and commits all component status/reveal fields
and the parent atomically. The existing action publishes one face-up occurrence,
places the chosen Megamorph counter before triggers, and retains ordinary
nonmana payment and trigger owners. Failed post-write invariants roll back the
group. This supplies no Mutate casting permission.
For a merged manifested card, the shared price collector also reads the
physical top creature card's printed mana cost, using its front face when
represented. Animation, a copied Oracle identity or copied mana cost cannot
supply that physical-card authority. Tokens and cards without represented
creature-card costs receive no Manifest price. The ordinary current inherited
Morph methods remain separate alternatives; only a selected Megamorph price
adds its counter. Accepted Manifest uses the same all-part status/reveal and
parent timestamp/event owner and creates no new entry occurrence.
Targeted face-up effects use a closed versioned instruction and the existing
target schema, including face-down status and controller relation. Compiler
promotion requires the canonical whole-source admission certificate. Resolution
revalidates the target, then delegates to the same zone owner without paying a
turn-up special-action cost. A successful attempt publishes one parent occurrence
after the atomic status/timestamp change; inherited triggers belong to their
current source controller.

Live face-down creature counts and toughness grants share a typed public
battlefield query. It uses effective creature types and current face status,
with phased-out objects excluded. A controller-relative grant affects that
controller's matching creatures. Turning a permanent face up immediately
updates both effects before state-based actions, so losing a toughness
bonus can make marked damage lethal. The query reads no face-down identity.

A physical instant or sorcery card prevents a manifested or merged permanent
from turning up. The zone owner briefly reveals the affected physical cards,
retains knowledge, and preserves face status, copiable values, timestamps and
the clock. It publishes no turned-face-up occurrence. Refused merged attempts
revalidate the complete preparation inside the existing transaction, including
viewers and incarnation; publication failures roll back knowledge and storage.
This creates no otherwise illegal special-action offer. Remaining physical
creation/flip and remaining commander, replacement, cost and player-departure lifecycles retain separate readiness
boundaries before full Mutate admission.

A fixed creature-token definition can specify all five colors using one
canonical white, blue, black, red and green list. The scheduled intervening
condition uses the existing current control and land-subtype count at the
beginning of combat and again at resolution. The token uses the ordinary
replacement-aware creation transaction with the locked trigger controller.

`defined_token_faces.py` describes immutable copiable front/back definitions.
Schema one retains fixed predefined-token faces and their typed ability profile.
Schema two retains complete compiled copiable values, activation catalogs and
source provenance for token copies of represented Oracle double-faced cards.
Physical orientation identifiers remain distinct even when copy effects give
both sides the same name or characteristics. Characteristic readers select the active face;
standard token activation delegates payment, stack resolution and transformation
to their existing owners. Transformation preserves the object and uses the
ordinary activation count snapshot. Token creation alone establishes physical
front/back identity, stored separately from layer-one copied characteristics.
A paid artifact-entry copy retains the original entrant and its current or
last battlefield copiable values. The token publishes its actual entry first.
The same resolving ability then adds the Robot Villain form and base stats
to any resulting noncreature tokens for their current battlefield incarnation.

Created token copies retain both current copiable faces and the current physical
orientation, without copying counters or source cleanup/designation state.
Typed copy exceptions apply to each face. An entry-copy replacement or ongoing
copy effect copies the face currently up; it neither creates nor removes
physical faces. A single-faced copy may pay for the copied transform ability,
which resolves without transforming. An existing double-faced token can
transform under a uniform copy effect while retaining those copied values;
cleanup restores its own characteristics in its current physical orientation.
The read-only `token_copy_faces.py` planner captures both physical Oracle faces
through detached characteristic views when a current token-copy instruction
creates the token. It reads the original physical card definition separately
from any current copied Oracle identity. Copy exceptions become creation values
on both faces. A merged permanent supplies one copied characteristic set and no
physical double faces. Tokens created with an instant or sorcery face cannot
transform, including under a later creature copy effect.

A named-counter threshold can offer to flip its original battlefield source
at the beginning of any end step. The trigger checks that counter at
announcement and resolution. Flipping selects the alternative characteristics
while retaining the original mana cost, color, timestamp, and counters.
The normal characteristics apply when the card changes zones.

Face-down copy values and identity use the independent face-down execution
mode described below. The shared readers and copy planners honor that mode
even when general `token_copy_value_version` provenance is absent.

An ordinary activated temporary self-copy reads the validated target's current
copiable values. The source reference is pinned to the activation's battlefield
incarnation. A departed or phased-out source receives no copy effect. When
multiple copies apply in one turn, cleanup restores the values saved before
the first temporary copy. The graveyard variant counts four distinct card
types among the activating player's graveyard cards at declaration. It
copies a permanent card from that graveyard if the same target remains
legal at resolution. The copied card stays in its graveyard.

The chosen-type variant uses the retained source choice to validate one
controlled creature. Its artifact addition is part of the copiable values,
so copying the resulting object also copies the artifact type.

An intrinsic copy entry can place a shield counter when the entering
object's destination controller controls the chosen creature. Selection uses
the existing public copy replacement, and the counter is a child of that
entry event. Counter replacement and prevention apply to this placement.

An X-cost copy entry takes its additional +1/+1 counters from the entering
spell's announced X. A permanent spell copy keeps that amount. A move from
a different zone has zero announced counters. The selected copy carries
the counter placement on the same replacement event.

A controlled creature or planeswalker copy can carry a nonlegendary
exception and counters keyed to its prospective entering types. The
extra loyalty counter travels through the same placement event tree as
its intrinsic starting loyalty.

Version-ten copy entry adds legendary and snow to the selected permanent's
copiable supertypes. A creature copy receives the existing changeling definition
and two additional counters through the canonical placement events. The copied
values carry these characteristic exceptions through subsequent copies.

A conditional Vanishing copy reads the chosen creature's current keyword
presence. The added entry counter and both compiled triggers travel with the
copiable values. Available copies that already have Vanishing retain their
own entry count and separate trigger occurrences.

An entry or face-up copy chooses another public creature through a sealed
replacement before status and entry observers run. The copied values carry
the optional upkeep refacing ability. The retained incarnation keeps its
counters and other status. Face-down and cleanup expiration each remove only
their own copy layer. Copying the current characteristics carries the granted
ability while its duration remains on the original object.

An ordered all-player Mill can precede one mandatory public choice from
each graveyard with an eligible creature or planeswalker card. Both newly
milled and earlier cards are available. The resolving controller chooses
one card per eligible owner, then the zone owner puts the selected
incarnations onto the battlefield together under that controller. Eligibility
uses public card identities and does not read graveyard order. The ordinary
Mill boundary for graveyard-order-sensitive interactions still applies.

The following subtype result reads the controlled creatures after entry
and locks their current battlefield incarnations. Those creatures gain the
fixed subtype in addition to their other types. The addition is inactive
while an original object is no longer a creature and resumes if it becomes a
creature again in the same incarnation. Later entrants and reentries do not
join the locked set.

An ordered graveyard entry copy reserves two public creature-card
incarnations. Both prepared exiles apply before the entry. The first supplies
copiable characteristics and the other supplies power from the detached
post-exile view. The additional counters follow the selected copy form and
combine with counters contributed by copied entry abilities.

An optional color-retaining copy keeps the recipient's copiable colors and
adds a separate upkeep ability. Each inherited instance selects its own
creature target before its controller can choose to apply the new copy. A
face-down model supplies anonymous characteristics. A flip model supplies
both sets of copiable values, with the recipient's flip status selecting
the current set.

A paid graveyard exile copy first moves the announced public creature card.
The original battlefield incarnation then copies its values and retains
the activation.
A card in public exile supplies its current copiable values. The sealed
graveyard snapshot supplies the last known values if the destination hides
the card. The exile resolves even when the source has left.

A fixed two-mana and tap activation can copy any one revalidated land
permanently. The recipient keeps its battlefield incarnation and copies
layer-one values, excluding counters, tap state and later animation. The
resolving activation becomes a copiable ability on the new form. The copy
does not perform an entry transition. A source or target that leaves before
resolution prevents the copy.

A two-target persistent copy pins separate recipient and model roles to
distinct artifacts or creatures. Both original targets must pass
resolution revalidation. The recipient keeps its physical identity,
counters and applied effects. State-based actions check the resulting
attachment legality. The current model supplies its copiable values,
including any existing copy form and represented face status.

Separately printed entry and departure triggers share an exile link
keyed to the original source incarnation and ability pair. Batch entry
exile records each actual card arrival. The later return uses current
linked exile members and the printed owner and tapped policies. An Aura
choice suspends the batch until entry targets are prepared. A departure
that resolves before entry observes an empty link.

A mandatory Behold exile cost selects one matching permanent the caster
controls or one matching card from their hand. The casting transaction
records the exact card incarnation that reaches exile. When the original
spell enters the battlefield, the zone owner binds any surviving exiled
incarnation to the new permanent. Its departure trigger returns that linked
card to its owner's hand. A copied spell carries no paid exile fact, and
countering the original leaves the paid card exiled.

An entry replacement can exile up to the resolving spell's announced X
public creature cards from the entrant's controller's graveyard. The zone
owner binds the cards that actually reach exile to the new battlefield
incarnation. It places three counters per actual exile through the shared
quantity replacement owner. The paired activation uses those public exile
incarnations through the ordinary target and payment owners. The resulting
copy has base stats zero, keeps the specific activation, and lasts for the
current battlefield incarnation. A new copy gives the model's limited
abilities fresh use while the object's counters and unrelated grants remain.

An ordinary X activation can copy an owned graveyard creature card whose
mana value equals the announced payment. The offer projects one payable
X for each eligible target and uses the same canonical price and target
owners as submission. The announced target filter stays bound to the
resolving stack item. The copy preserves the printed name and activation,
adds legendary, and keeps independent counters and effects on the source.

Permanent spell-copy capture uses the same detached face reader. Both compiled
faces and the current orientation travel with the existing current-or-departure
spell source, so a countered original cannot be replaced by its new incarnation.
The existing copy-object owner establishes physical creation identity on the
noncard stack object. A copy of that copy reads its explicit creation data;
missing identity or malformed nested faces reject. On resolution the same
object becomes a token through the existing stack and zone owners. The
stack-to-battlefield exception retains its physical face data and copy-value
mode without producing a token-creation occurrence. Historical absence retains
the former single-face spell-copy execution and replay.
Anonymous noncard spell copies have no physical-card record. Their existing
builtin resolution provenance is unchanged; no program identity is inferred
from a hidden Oracle ID or a serialized semantic key. Current-mode empty
face-down spell resolution instead validates its exact builtin method,
current complete source admission, descriptor fingerprint and status values.
Its current creature characteristics govern resolution even when the physical
card is a land. Invalid method frames fail closed. Historical absence retains
the previous copy values and printed-type resolution boundary.

`token_creation_identity.py` owns prospective identity, copiable snapshots and
entry-preview values through a read-only port. The token creation owner retains
ref allocation, entry mutation, counter commitment and event dispatch.
Individual `token.created` occurrences describe actual creation, separately
from battlefield entry. One `tokens.created` fact describes a nonempty committed
creation instruction, its creator, final creature count and prior creation
history. It joins the same APNAP trigger batch after all new objects exist.
Per-token, one-or-more and first-event clauses therefore keep distinct
cardinality. Resolving a copied permanent spell remains outside creation.
The batch fact adds no state field or individual-event context field.
Grouped token-entry counters capture distinct matching token incarnations from the canonical entry event. Each resulting trigger retains that count before it is placed on the stack. A permanent spell copy contributes when it enters as a token. The ordinary counter owner places counters on the retained source incarnation.

An end-step token effect can check actual life gain, create its first token,
and read the controller's city blessing after that creation commits. The
copy instruction snapshots controlled tokens whose current incarnations
entered on the current turn. It creates copies of those models in one batch
using their copiable values. A control change retains the original entry
turn.

Preview and commitment use the same canonical copiable snapshot planner.
The native copy-reference owner reads the original occurrence object's live
copiable values while it is present. As that object phases out, the owner
seals its copiable values immediately before phasing and uses that snapshot
while the object is treated as absent. Targeted copy effects still require
legal targets at resolution.
The rules owner `token_copy_references.py` qualifies and seals the recipient of
an optional attached-creature copy. It checks the current attachment or the source's
departure attachment as the trigger resolves. The ability's original controller
may pay only for a qualifying creature they control. The payment seals that
creature's incarnation before mana abilities can move it. Copy creation uses
that creature's current or departure copiable values. If the paid instruction
creates zero tokens, the fallback resolves as a separate token instruction with
its own replacement choices.
Current token-copy value mode is version one. Historical absence retains the
former direct-copy payload and characteristic-read precedence; the mode is
pinned by checkpoint and record provenance. See
[ADR 0147](../adr/0147-versioned-token-copy-values.md).

A creature-token quantity replacement applies to each current creature member
of a simultaneous creation event. The extra specifications retain the pending
definition, entry status, and destination association of their original members.

A tapped transformed return uses the physical card's eligible back face and the
original owner-bound graveyard incarnation. It carries both into the ordinary
entry and replacement transaction. The activation that transforms the land back
uses distinct current-turn declared attackers and the ordinary sorcery window.

Effect-generated entry counters travel with the creation instruction into the
existing entry replacement tree. Multiplication and additional-token replacement
retain that instruction, while each resulting token keeps its own definition.
A predefined artifact set replacement substitutes one ordinary Clue, Food, and
Treasure for each matching current creation member, scaled by that member's
quantity. The token owner captures original definition types, including copied
types, before battlefield continuous effects. Replaced members retain applicable
creation status. Other members stay in the same batch. Competing replacement
instances see the modified batch in the creator's chosen order. The ordinary
noncreature artifacts omit attacking status. Prospective animation of incoming
artifacts stays outside this supported entry scope.
Counter replacements finish before entry events. Incubate lowers fixed counts
or existing typed numeric producers to one source-bound `IncubateIntent` per
incubation. The existing replacement continuation retains its resolved amount,
and `semantic_runtime/creation_execution.py` delegates creation-family intents
to their owning transaction without adding mutation paths to the generic executor.
The controller and source remain bound. A printed second incubation follows as a separate
instruction with that same amount; it has its own entry transaction and never
repeats an already committed creation. Zero still creates the noncreature front.
Unrepresented quantities, source bindings and sibling material remain residual.

`cost_payments.py` shares affordability and accepted manual/automatic mana
payments. It delegates mana activation and provenance mutation to their existing
owners. Live spending permissions come from the trusted action-permission
collector and affect only cost matching: actual mana types, colors, snow and
spending restrictions remain unchanged. The finite allocator in
`mana_spending_model.py` assigns each actual unit once, distinguishes any color
from any type, and preserves declared reserves. Creature-spell permissions use
the existing typed spending-purpose context. Sources are rechecked after mana
activations before the final spend; ordinary later sacrifice prices do not
retroactively invalidate an already paid mana cost. A bounded X affordability
quote discovers mana sources once in its fixed prospective casting view. Each
X still checks its own proposed requirements, source exclusions and snow
obligation through the shared payment planner.
The native batch path applies only to plain costs that pass payment checks
without reserving mana sources. Other quotes use the per-value payment path.

Printed mana cost authority version two carries each printed snow symbol as a
separate obligation on the chosen cast option. The offer and committed payment
use the same snow provenance query. Generic adjustments affect the ordinary
mana vector, while the snow obligation consumes an eligible source unit.
Historical version-one records keep their original printed-cost behavior.

A tap-only artifact reveal mana ability seals the controller's selected hand
incarnations before payment. It reveals those cards and adds two colorless
mana per card in the immediate mana path. A cast offer checks feasibility
against the hand after spell announcement. Payment uses the pilot's explicit
selection, and revealing cards ends the reversible mana window.
Assist invitations estimate another player's possible contribution from
public hand size. The helper chooses privately, and payment publishes the
selected cards when the assisted cast commits.

`rules/casting/spell_mana_payments.py` reads actual committed spell payments
into the bounded turn-history owner and captures Expend occurrences before
later casting costs remove their sources. The cast coordinator retains those
occurrences in its existing APNAP batch; rollback covers payment facts and
collected triggers together. Activation payments and uncast spell copies do
not enter this journal. See [ADR 0128](../adr/0128-payment-time-expend-occurrences.md).

Static library-top actions collect the current source ability separately from
private top-card visibility. The shared permission scan opens full records
for programs that match the copiable Oracle identity. It checks the pinned row
for other catalog sources. The typed turn-history qualifiers use the source
incarnation's declared attack or its controller's committed cast. A Class
ability also requires its current level membership. Its level-three creature
return uses the paid level change and ordinary target revalidation. The life
gain reads the committed creature's battlefield toughness in the same
resolution. Offers and submissions use the same land-play and cast permission,
with ordinary timing and costs.

A level-change trigger can animate its original controlled land and grant a
static base-stat ability. The retained land gets its type addition in layer
four and its abilities in layer six. A timestamped recipient-only component
sets base power and toughness in layer seven using the land's current
controller and type-layer count. Ability loss removes the stat setting
while the type addition follows the original battlefield incarnation.

A resolved one-use creature cast permission retains the original activation
and controller for the current turn. The casting owner offers each resolved
permission alongside independently available options. Regular timing and
payment apply, and only the selected allowance is consumed by a committed
cast. The allowance remains available if its original source leaves.

A nontoken entry trigger can compare the entrant's committed caster, origin
and origin owner. The resulting haste applies to that exact incarnation
until the trigger controller's next turn. A separately cast spell arriving
under a new controller retains the original caster in the entry receipt.

Indefinite source animation uses the same layered resolution owner as fixed
characteristic changes. The current source incarnation receives the creature
type, base statistics and any fixed abilities at one timestamp. The
intervening enchantment condition uses live types at trigger and resolution.
A source that leaves and returns has a new incarnation.
Cast triggers with a direct source return likewise resolve against the original
battlefield incarnation.
A loyalty activation can announce one controlled noncreature land or zero
targets. Ordinary revalidation fixes the legal target for the whole result.
The ability places counters and untaps before adding the retaining Elemental
type, keywords, and base characteristics to that same land incarnation.
Those layers persist through cleanup and the creator's departure.

The indefinite Elk result uses one revalidated artifact or creature and
locks its battlefield incarnation. Type and color replacement, ability
loss and base statistics occupy their ordinary layers with one timestamp.
Earlier and later modifiers and counters still contribute after the base
setting. An exchange with a power-bounded recipient rechecks both targets
before the shared control transaction and retains the resulting attachment
relationships.

An indefinite Enchantment setting adds a layer-four effect to that same
incarnation. Later type effects take precedence in timestamp order. Cast
predicates that require flying read the effective keywords of the committed
spell, including the public characteristics of a face-down cast.

Fuse is a hand-only casting method selected through the ordinary cast offer and
proposal. It creates one spell with both halves' names, types, colors, and
combined printed mana cost and mana value. Casting a single half retains that
half's stack characteristics. Fuse is compatible with an independently supplied
alternative mana cost or permission to cast without paying the mana cost; the
shared cost owner applies increases and reductions once to the combined spell.
It grants no permission to cast from another zone.

A represented battlefield ability can supply a zero-mana base once per turn.
The alternative-price owner checks the current source, the selected spell face,
and the existing zone permission. Its options carry one source incarnation and
turn. The same owner revalidates and reserves that allowance before payment.
A failed cast restores the allowance with the rest of the cast transaction.
Mandatory additional costs remain due, and an X in the printed mana cost is
zero for this price.


`rules/casting/characteristic_methods.py` shares prospective characteristics and
committed stack context for the represented characteristic-selecting methods.
`rules/fuse.py` requires a current complete declaration and its correlated
executable fused program, together with both current half programs. Standalone
half casts share this complete-source requirement. The existing resolution owner executes the left half
before the right in one resolution, including choices that suspend that
resolution, with no priority or state-based actions between halves. Ordinary
target revalidation and incarnation checks remain authoritative. Spell copies
retain the combined characteristics and target roles through the existing copy
owner. The canonical zone reset removes the original spell's Fuse annotation
when it leaves the stack.

`BoundedHandCastSpec` expresses one optional hand spell cast during resolution.
The fixed ceiling uses `ManaValueLimitSpec` over the proposed spell's current
characteristics: a chosen split half or face is evaluated separately, while a
fused spell uses combined mana value. The existing casting offer and payment
owners retain restrictions, legal targets, mandatory and optional additional
costs, cost increases and the forced zero value of X. Prototype and face-down
alternative costs are not offered alongside the free alternative price.

The current resolving controller privately sees the current hand's legal
options after preceding results. Offered IDs bind logical incarnations and
canonical price choices; completion rechecks the original stack/controller,
permission and option fingerprint. `ResolveBoundedHandCastIntent` delegates to
`commit_resolving_cast` with hand origin, retaining replacement suspension,
rollback and replay. The parent stays on the stack during the cast and finishes
before the child resolves. Existing trigger and state-based-action boundaries
remain authoritative. Declining or having no legal spell grants no future
permission. See [ADR 0172](../adr/0172-fixed-bounded-hand-casting.md).

A spell may use its announced X as the hand-cast ceiling. The declared-amount
owner materializes that ceiling before the choice, and the hand-cast owner
rechecks it against the resolving spell at offer and commit. A preceding
damage instruction can be reduced or prevented while the announced ceiling
still applies. The free child spell uses its own casting characteristics and
costs.

A single source's combat damage to a player can bind that actual recipient
through three ordered public comparisons. A strict hand-count maximum
allows one private draw for the resolving controller. The original
recipient's independent land and life maxima can grant a Treasure and
three life. Each comparison uses current facts at its instruction boundary.
If the recipient has left the game, the pending trigger retains only their
last public counts. The comparisons still use the other current players.

An equipped creature's combat damage to a player can supply the ceiling for
a hand cast after a draw. The trigger retains the original attachment and
actual dealt amount. Its controller draws before the private choice, so a
newly drawn spell follows the ordinary target and casting-face checks.

The own-turn beginning-of-combat hand cast counts the resolving controller's
current legendary Wizard permanents and doubles that count for its mana-value
ceiling. Only a proposed instant or sorcery from that controller's hand can use
the permission. Zero is a valid ceiling. The same private choice and casting
owners handle the free alternative price, legal targets and additional costs.

A source combat-damage result may inspect the actual damage recipient's current
hand. The resolving trigger controller privately sees the full inspected hand
and its legal free spell options. The look completes even when the hand offers
no cast. The optional cast binds the selected hand incarnation and keeps the
inspected card's owner. The spell uses the trigger controller for its targets,
additional costs, and entry control.

The mulligan declaration offers a hand-scoped exile and redraw when the
current chooser holds a complete trusted permission. The mulligan owner
revalidates the source, exiles the current hand face up, draws the exiled
count privately, and resumes the same declaration. Previously taken
mulligans and London bottoming remain part of the ordinary round procedure.

`opening_hand.py` owns optional battlefield-entry actions after all multiplayer
mulligans and bottoming finish. It snapshots eligible final hand incarnations
and lets the starting player act in any order before proceeding through the
remaining seats. Each private choice selects one card or finishes that seat;
unselected hands stay hidden. The canonical zone owner performs each entry
without casting, paying mana or placing a spell on the stack. Entry replacement
and Aura choices suspend the same typed frame. Pending trigger batches remain
held until ordinary first-turn priority. An entry prevented in its original
hand does not consume that source's later opening action. The existing turn
owner starts the first turn exactly once after the opening actions finish.

Opening reveals share that ordered phase and require complete-card admission.
Each eligible final-hand incarnation may be revealed once without casting or
moving it. The canonical hand-visibility owner retains the reveal until the
first turn starts; learned identity remains known afterward. A separate
battlefield action on the same card is still available. Its versioned frame
retains both action identities and restores pending visibility after load.
`opening_reveal.py` creates one ordinary delayed trigger for the revealing
controller. First-global-upkeep, first-own-upkeep and first-own-main conditions
remain distinct, copies resolve separately, and source departure does not
cancel an already created delay. All results, including mana, use the ordinary
stack and their existing mutation owners.

Conditional self-timing evaluates current public facts for the would-be caster
and selected face before locking costs. Losing the qualifying permanent while
paying mana or other costs does not undo that legal cast. Actual conditional
Flash contributes through layer six on the battlefield and stack; “as though”
permission contributes no keyword. Cost modifiers inspect a detached proposed
spell under its caster, while completed cast events use its current after-cost
characteristics. Face-down methods suppress intrinsic timing and keywords.

Printed self-cast restrictions use the same selected-face proposal as advertised
actions and accepted commands. A prior spell belongs to the actual caster and
need not resolve; an opponent's spell does not satisfy that condition. A current
Snow-land condition uses control and current characteristics rather than
ownership. These conditions are checked before payment. Losing a qualifying
permanent while paying mana does not revoke the legal cast, and resolution does
not recheck a casting restriction. Face-down alternative characteristics suppress
the printed restriction. This boundary retains the existing mana-plan grammar:
choice-bearing costs outside the represented automatic forms require explicit
activation and do not gain a new payment route from a casting condition.

An untargeted instant or sorcery in the fixed Gift a card protection family
offers the ordinary mana price with or without a chosen opponent. The cast
records that public choice on the spell and passes it to spell copies. On
successful resolution, the drawing owner gives the chosen player their card
before the player and permanent protection results. The bonus depends on the
promise and the permanent set locks when protection is applied. The support
boundary covers this protection result and the fixed tapped Fish return
composition. In the Fish composition, the unpromised option targets an
opposing creature and the promised option targets an opposing nonland
permanent. The chosen recipient is independent of the permanent's controller.
If the sole target is illegal at resolution, neither effect applies.
Otherwise the Fish enters tapped for the chosen player before the target
returns to its owner. The admitted spell Gift forms publish one occurrence
after target revalidation and before the spell's later effects. Battlefield
triggers for giving a Gift use the resolving spell's controller, including
for copies. The recipient can be unable to receive the effect. The ordinary
trigger queue waits until the spell finishes. Unsupported permanent Gift
producers, other target changes, and Splice remain outside this scope.

The delayed counter-return Gift form keeps one mandatory nontoken creature
target in either cast quote. After the ordinary target check, its promised
branch creates the tapped Fish before the linked exile. Its unpromised branch
schedules an untargeted return of the committed exile incarnation at the
next end step with one +1/+1 entry counter.

An untargeted instant or sorcery in the fixed Gift a card protection family
offers the ordinary mana price with or without a chosen opponent. The cast
records that public choice on the spell and passes it to spell copies. On
successful resolution, the drawing owner gives the chosen player their card
before the player and permanent protection results. The bonus depends on the
promise and the permanent set locks when protection is applied. The support
boundary covers this protection result and the fixed tapped Fish return
composition. In the Fish composition, the unpromised option targets an
opposing creature and the promised option targets an opposing nonland
permanent. The chosen recipient is independent of the permanent's controller.
If the sole target is illegal at resolution, neither effect applies.
Otherwise the Fish enters tapped for the chosen player before the target
returns to its owner. Other Gift types, permanent gifts, other target
changes, Splice and Gift trigger observers remain outside this scope.

A source-cast trigger conditioned on kicker consumes the committed cast
event's paid fact. It retains the original cast identity for the intervening
condition recheck. Each announced target follows ordinary trigger ordering and
target validation, and the ability can resolve after the original spell leaves
the stack.

Fixed nonmana Kicker uses the existing optional additional-cost branch and
canonical life, selected zone-change and tap payment owners. The complete
source descriptor and its fingerprint are revalidated before mutation; its
typed payment leaves remain separate from mandatory prices and the base mana
cost. Distinct hand and battlefield prices may compose without reusing a cost
object. Subtype tap prices use a version-two creature predicate while version
one retains its wire shape. A selected tap without a tap symbol permits a
newly controlled creature and still reserves it against mana or other tap
payments. The committed kicked fact follows the existing stack and entry
history. Countering, losing targets or replacing a cost object's destination
does not refund the payment; unrelated reentry clears the old fact.

A self-entry maintenance trigger can offer tapping one untapped controlled
permanent during resolution. The fixed payment query uses the trigger
controller and current battlefield incarnations across permanent types.
The decline result attempts sacrifice only when that player still
controls the original entering incarnation. The dedicated payment
descriptor uses the existing tap and source maintenance owners.

Kicker-dependent target groups use the same bound source schema in the offer,
cost option and accepted proposal. The unpaid group has no selected target;
the paid group retains its required count and separate target domain. Commit
rechecks that schema against the current sealed Kicker choice. The version-ten
cast-fact instruction selects its symbolic child program before ordinary value
binding, so inactive roles are never read. Existing target snapshots and
mutation owners handle partial target loss, new incarnations and printed
effect order. A copied spell retains its original role counts and restrictions
while allowing the usual new-target choice without another Kicker payment.

Fixed Kicker target replacement uses the same binding owner with two complete
branch schemas. The original target domain or count applies to an unpaid
spell; the kicked branch replaces it before target validation and pricing.
Version eleven selects one symbolic result program before ordinary value
binding, preserving the original target snapshots and existing set-result
owners. A paid copy retains its selected target predicate and exact count.

A Kicker branch can phase out the current creatures of its announced player
target. The ordinary branch retains its creature target. Both use the normal
phasing owner, which preserves incarnations, counters, and indirect
attachments until the appropriate untap step.

Self-cost reductions use the selected spell face and current caster's public
facts or committed cast history. The total cost locks before mana activation,
so sacrificing a qualifying permanent while paying does not revoke its
discount. Generic and colored components reduce only their corresponding cost
requirements, with a zero floor. A face-down casting method suppresses printed
self-reduction abilities while retaining independently applicable external
modifiers through the existing cost owner.

Battlefield Affinity grants to the controller's instant and sorcery spells use
the public spell-cost modifier owner. The selected spell face determines
eligibility, and each live provider independently counts the caster's current
creatures. Each applicable grant reduces the total generic price through the
ordinary offer and payment calculation.

A linked entry choice can offer the printed list of artifact, creature,
enchantment, instant, and sorcery. The choice applies as the source enters
and stays bound to that battlefield incarnation. Its linked modifier reduces
the generic price of matching spells cast by the source's current controller.
A spell with multiple card types qualifies when one of them matches the choice.
Returning the source to the battlefield creates a fresh choice.

Shared public self-cost conditions use a read-only prospective spell view:
the casting card leaves its former zone before the condition is counted and
its casting controller supplies `you`, while ownership remains unchanged.
The shared public-condition evaluator rejects unavailable facts. Accepted
total cost retains the same pre-payment lock; see
[ADR 0127](../adr/0127-prospective-public-self-cost-conditions.md).

Counted self-price turn facts use an explicit versioned counted form for
creature deaths, opponents' spell casts and the caster's actual draws. Death
and cast counts consume the authoritative current-turn journal; draws consume
the existing draw transaction's counter. Reveals, Scry, bounce and the current
cast are not substitute events. A countered spell remains cast, and source
Flashback uses the same reduction before its complete cost locks. Generic
reductions floor at zero and preserve colored costs and result amounts.
Legacy truth-valued turn facts and draw thresholds keep their encoded meaning;
historical records with disabled journals retain that compatibility mode.

A fixed generic discount can require the controller's announced creature spell
to meet a minimum power. The cost owner reads the selected face or casting
method in the prospective stack view. That view applies characteristic-defining
abilities after the card leaves its original zone. Entry counters and
battlefield-only power bonuses apply later. Offers and accepted casts use the
same power check before the total cost locks.

A represented self-price scalar counts all current counters on in-game players
and unphased battlefield permanents through their canonical counter snapshots.
Each individual counter contributes, including the compatibility poison and
energy fields and other named player counters. Ownership and control do not
restrict the total. Counters on cards outside the battlefield do not contribute.
The generic discount floors at zero and retains colored requirements. A
counter-bearing mana source sacrificed during payment does not change the
already locked price.

Intrinsic creature-count discounts also accept a closed fixed power or
toughness threshold over creatures the caster currently controls. The shared
public query reads effective characteristics, so setting effects, modifiers and
counters can change qualification. Opposing creatures and phased-out permanents
do not contribute. The generic discount changes the payment after X is chosen;
the spell's chosen X and any resulting target-controller payment stay intact,
including when the generic casting payment reaches zero.

Undaunted uses the same total-cost stage with the casting player's current
in-game opponents. Eliminated players do not contribute, repeated instances
accumulate, and a later elimination does not change an already locked cost.
The generic reduction leaves colored and nonmana payment obligations intact.

Fixed untap participation reads current full characteristics and counter state
before the simultaneous untap action. A subtype-only subject also matches a
current noncreature permanent with that subtype. An additional self untap uses
the current controller and occurs on each other player's untap step; duplicate
permissions cause one untap attempt. An own-step-only prohibition does not
block that additional untap. General prohibitions and stun replacement still
apply, and resulting triggers wait for upkeep and ordinary APNAP placement.
After the simultaneous untap commits, the trigger collector shares current
battlefield reads across its individual untap occurrences. Trigger admission
and newly collected delayed triggers invalidate those reads before the next
occurrence.

A conditional untap prohibition evaluates the current source ability and
public facts before the simultaneous step. A count for an opponent is tested
for each opponent separately. An attached monarchy exception reads the
attached object's controller. A source controller's count can exclude the
source itself and uses current effective characteristics. The prohibition
applies only to the affected object's controller's untap step. An ordinary
effect may still untap it, subject to the existing absolute prohibitions and
replacement rules.

Fixed untargeted land untap instructions use a controller-issued public choice
at resolution. The new continuation pins current physical and logical land
identities, orders eligible references canonically across replay loads,
accepts zero through its fixed maximum without duplicates, and
revalidates current type, phasing and the printed controller scope. Unqualified
wording includes other players' lands and bypasses targeting restrictions.
`SetPermanentsTappedIntent` commits the chosen set through the existing batch
owner before normalized occurrences are dispatched. Stun replacement and untap
permissions remain ordinary tap-state rules. No eligible lands requires no
choice. See [ADR 0132](../adr/0132-untargeted-land-untap-choices.md).

Attached untap restraints remain abilities of their current giver. The step
planner and direct untap owner read the same typed current attachment rule.
A controller-step restraint permits ordinary untap effects outside that step;
an absolute restraint also prevents additional untap attempts and paying an
untap-symbol cost. Both cost availability and proposal validation use the
shared permission query. A prohibited attempt leaves stun counters untouched.
Suppressing or removing the giver ends its rule, while removing the recipient's
abilities does not. Reverting a mana operation preserves the existing undo
contract without creating an untap event.

Ordinary Morph, Megamorph and Disguise turn-up offers keep their canonical
unsuffixed action identity when acceptance reads the printed method from the
offer payload. Manifested permanents expose distinct suffixed method choices.
Both paths retain the same expiry and proposal-fingerprint validation before
payment, including special actions taken while Split Second is on the stack.
Successful turn-up delegates to `ZoneTransitionOwner.turn_face_up`, which
coordinates the existing object-state owner and canonical timestamp clock before
counter or trigger observers run. Current checkpoints explicitly pin face-status
timestamp semantics; historical absence retains the previous timestamp under
[ADR 0150](../adr/0150-versioned-face-status-timestamps.md).
Composed permanents additionally expose their current inherited printed prices
through the detached view and source selectors described above; the retained
original method does not choose a different component's price or Megamorph
effect.

An ordinary face-down permanent returned from the battlefield to its owner's
hand reveals its printed card as part of the committed move. The final hand
destination puts the moving card in the public reveal event and gives all
players knowledge of its identity in hand. Replay selects the reveal behavior
from the initial checkpoint's version.

Printed fixed nonmana Morph prices share that same action and whole-source
admission. Typed costs query current hand colors or controlled subtypes and
pay through the life, selected-hand-reveal, or simultaneous zone-cost owners.
Resource offers use the shared reference-array choice descriptors with exact
cardinality and principal-scoped candidates, including their ordinary UI forms.
Revealing publishes only the selected eligible card. Discards and returns use
their canonical response fields and retain replacement continuations across
save/load. Returning the source itself ends the action without inventing a
turn-face-up event for a departed incarnation. Compound, sacrifice, variable,
copied, and granted nonmana Morph costs remain outside this family.

Intrinsic entry applicability uses an isolated view of the selected face before
the zone change commits. The ordinary layer engine still removes abilities
when a type-setting effect applies. Current registries require their indexed
entry component; the narrow historical v3 entry adapter retains its earlier
unindexed execution contract during replay.

Normalized event discovery orders both live and explicitly captured source
lists by zone timestamp and stable object identity. Checkpoint hydration cannot
change pending trigger identities through dictionary insertion order. APNAP
placement still groups by controller, and each controller chooses the order of
their simultaneous triggers through the ordinary trigger-order capability.

Fixed Ward sacrifice offers the targeting player one controlled creature
or one controlled permanent with positive mana value. The choice pins
the offered incarnations and rechecks the selected permanent before
committing the sacrifice. Declining attempts to counter the original
targeting spell or ability. Ward descriptor version three encodes the
fixed battlefield price and its exact scope.

A source-directed target change offers the legal single-slot assignments
to its original source incarnation. The targeted stack item's controller
and targeting source govern legality. Unchanged targets retain their
announced identities, and the new target uses the ordinary announcement
owner. An optional entry trigger and a paid activation share this
choice and the same replay continuation. The single-target instant or sorcery
entry trigger counts announced target occurrences and uses the targeted spell's
current face and type at announcement and resolution. A departed original
target still counts. The trigger can redirect to a legal source or preserve
the original assignment.

Fixed mana-producing spells and ordinary entry or loyalty abilities resolve
through the existing stack and mana-pool owner. Mana production does not make
a spell, an entry trigger or a loyalty ability a mana ability. Additional
sacrifice and loyalty costs commit before resolution; a countered spell adds
no mana. Typed spending restrictions enter the canonical provenance lots and
use the same public spell-type predicates for advertised and accepted payment.

A source tap that produces mana can also create an ordinary targeted trigger.
The captured source incarnation and tapping controller determine the trigger.
During payment the trigger waits until the paid action finishes, then joins
normal APNAP placement and target announcement. Its fixed token result
resolves for the chosen opponent through ordinary token creation.

Automatic mana payment plans named source-counter costs through the same exact
counter-removal owner as explicit activation. Discovery excludes an unpaid
counter mode, and commit rechecks and removes the counters before producing
mana. A separate free mode remains available. Unspecified counter-kind choices
remain explicit activations. These costs are not reversible mana taps.
The checkpoint and record format pin this behavior with
`mana_source_counter_payment_version: 1`; historical absence retains its recorded
payment behavior. See [ADR 0166](../adr/0166-exact-source-counter-mana-payments.md).

Automatic activation life costs also commit before mana output. Printed damage
remains a resolution result after output. The independent
`mana_cost_order_version: 1` state and record-format marker pins this phase
boundary; historical absence retains the earlier life-payment ordering even
when source-counter payment already uses its newer version.

Granted fixed-output mana abilities use the receiving object's current
controller, ability presence and activation costs. Their typed spending
restriction enters the same provenance lots as printed mana abilities.
Removing the giver or its ability ends future grants without changing units
already produced. The ordinary activation, automatic payment and spending
owners enforce the same restriction; the grant adds no separate mana path.
`mana_restriction_model.py` owns immutable canonical restriction encoding and
validation. `mana_restrictions.py` retains spending-context construction and
evaluation, re-exporting the established codec functions for existing callers.

Explicit graveyard typed grants use the source card's owner for both current
public conditions and recipient scope. Their separately compiled child
abilities belong to current battlefield recipients. Source movement ends future
grants through the same continuous collector without reversing mana already
produced. The source-renowned condition reads the canonical designation;
counter removal does not clear it, ability removal suppresses the consuming
ability, and a new battlefield incarnation resets the designation.

The permanent designation owner publishes one normalized public occurrence only
when a retained permanent actually becomes monstrous or renowned. Its immutable
facts contain physical and logical identity, controller, current effective types
and subtypes, and the monstrous value when applicable. Ordinary observer
discovery can therefore see another qualifying creature become renowned.
Already-designated, phased or stale requests produce no occurrence. The marker
and its value remain noncopiable; token copies do not inherit them or counters.
Historical source-only designation events retain their original payload and
discovery scope alongside the separate normalized stream, so retained programs
keep their saved subscription meaning and replay behavior.

`dungeon_catalog.py` pins the four traditional dungeon graphs to their printed
Oracle source hashes. Room labels are display data and numbered edges define
the legal destinations. `dungeon_progress.py` prepares immutable Venture
offers for one owner and one current journey. The offer codec reconstructs the
legal destinations from the graph and checks the retained choices against it.

Last-room completion uses the outstanding room abilities of the current
incarnation. A venture from the last room completes that dungeon before the
next entry choice. Entry allocates a new incarnation even when the player
chooses the same dungeon again. Completion increments both the total and the
count for that dungeon. A count gap between the total and the named history
identifies older aggregate entries whose dungeon identities are unavailable.

Venture choices use the existing resolving controller's semantic choice.
`dungeon_runtime.py` commits the visit and creates or reuses its nontraditional
command-zone source. The room's source-bound program enters the regular APNAP
trigger batch. Applicable static abilities add separate occurrences for a room
of a dungeon their controller owns. Each occurrence announces its own targets
and counts toward keeping the last room outstanding. Target announcement uses
the actual dungeon source and keeps its captured characteristics available
after departure. The state-based
execution owner retires completed visits with the other prepared state changes
and publishes the resulting completion events after the moves. The player
projection includes the public journey after the first venture.

Completion triggers observe the completing player through their current
battlefield controller or graveyard owner. Targeted returns choose a creature
card during trigger placement, and self-returns keep the source's original
graveyard incarnation. A once-per-turn Venture trigger on a group of creature
cards reaching its controller's graveyard uses the first eligible committed
arrival and consumes its use before going on the stack.

Venture permission reads current effective opponent restrictions and the
player's first successful Venture in the actual turn. Both entry modes use
that fact. A prohibited Venture leaves the journey and any outstanding room
intact, then resolution continues.

`initiative_runtime.py` owns the public designation and materializes its
three inherent triggered abilities. Taking the initiative again still queues
a Venture trigger. Combat-damage occurrences group by the damaging creatures'
controller for each simultaneous batch. A transfer trigger keeps the
previous holder as its controller and the attacker as its affected player.
The existing APNAP queue handles those triggers and upkeep occurrences.

Declared attacks publish one occurrence per directly attacked player. The
occurrence records the declaring player, the number of creatures declared at
that player, and whether that player holds the initiative at declaration.

Public-state conditions read the current controller's completed dungeon
history or initiative designation. A named completion condition uses the
recorded dungeon identity. When only an aggregate completion count is
available, an unknown named result stays unavailable.

The ordered effect compiler composes a closed Venture or initiative action
with independently validated instructions. The ordinary target revalidation
owner determines whether the spell resolves before any of its instructions run.

A fixed activated mana ability can supply five mana in any combination of
colors. Its descriptor enumerates the finite colored bundles. The ordinary
payment owner pays the generic price and tap before adding the selected
bundle. Direct activation and automatic funding use the same modes and keep
the separate fixed colorless tap available. A fixed two- or three-mana output
can also specify two or three distinct colors. Its finite bundles include
repeating a listed color and mixing listed colors up to the required total.

A source tap can produce one mana of a chosen color, or two of that same
color when a current controlled creature meets the fixed effective-power
bound. The public battlefield query determines the amount for the offer,
direct activation, and automatic payment. The ordinary tap cost retains
continuous-control and haste requirements.

A tap-only devotion mana ability explicitly chooses one of the five colors.
The selected color's current devotion determines the output after the tap.
Zero is a legal explicit output. Automatic payment can select a positive
single-color mode and rechecks its amount before committing mana production.
The earlier paid devotion descriptor retains its own activation cost and
choice contract.

Fixed activated mana abilities may add their selected output and then apply one
typed source result. Damage is dealt to the activation controller through the
canonical damage transaction, so prevention changes damage while retaining
mana. A next-player untap result locks the activation controller and original
permanent, even after a control change. Both explicit activation and automatic
spell payment apply the result once after mana production. Result-bearing
activations are irreversible for mana undo and retain ordinary transactional
rollback, replacement continuations and replay.

Static prevention with a counter result uses the source's current controller
to identify other creatures at damage time. The prevention transaction reads
the positive amount each application actually prevented for each original
recipient. It passes those amounts to the ordinary counter-placement owner as
part of the damage result. Zero prevention and unpreventable damage produce
no counter request.

Counter-depletion results use fixed-result schema two to pin one named counter
to the same ability's source-counter cost. After that cost and mana production,
the canonical sacrifice effect moves the original controlled battlefield
incarnation to its owner's graveyard only if that named counter is absent.
Other counter kinds do not keep the source, and unrelated counter removal does
not run this result. Historical schema-one damage and untap results retain
their original representations. The conditional result has its own capability
boundary and cannot be substituted for a sacrifice cost or state-based action.

When every eligible source has a single mode that adds one fixed mana,
without snow requirements or special spending permissions, the planner uses
colored deficits and remaining generic slots to select the first minimum-size
subset in its normal source order. It preserves reserves, payment, and
tie-breaks from the general search.
The general search skips an already explored state when the remaining
sources, mana pools, and departed providers match and the prior path has
an equal or better activation and life cost. Equal scores keep the first path.

Automatic mana payment also accepts a represented fixed-output ability whose
only nonmana cost is sacrificing its source without tapping it. Discovery and
commit share current source eligibility and ability-condition checks. Such a
source may be tapped or newly controlled; tap-symbol abilities retain their
ordinary restrictions. The source can contribute once and its sacrifice uses
the canonical zone-cost owner. Additional costs and choices outside this
bounded form require explicit activation.
Fixed hybrid tap filters contribute a priced mode to the same planner. The
planner searches an ordered sequence of distinct sources and applies each
input and output to an isolated copy of the canonical mana provenance.
Restrictions and spending permissions are evaluated in each activation's
context. Snow mana spent as an input leaves the available snow pool.
Commit checks the current ability and cost option, spends the exact declared
input, then taps the source and produces mana. A manual plan provides the
same ordered steps. Other separately priced forms use explicit activation.
See [ADR 0163](../adr/0163-ordered-hybrid-mana-payments.md).

A chosen-type mana ability binds the source's creature subtype when it
produces the mana. The resulting lot carries its own spell or creature-source
ability restriction. Spending checks both the relevant card type and the
bound subtype. A separate legendary creature option checks the spell's type
and supertype. A counter-protection rider applies to the eligible spell that
actually spends its lot. An unrestricted lot can also pay ordinary costs.
The production, funding, and commit paths share these typed rules.

A paid haste rider checks the spell type and any printed subtype when its
mana is spent. The continuous-effect journal binds haste to that spell's
incarnation and carries it to the permanent the spell becomes. Cleanup
expires grants with a current-turn duration. A persistent grant lasts for
that incarnation. Spell copies use the copiable characteristics of the
original. An entry designation with a printed list offers that list through
the same replacement choice owner. Its mana can check the bound subtype
independently of card type when the printed restriction uses that scope.

Fixed triggered mana observes a completed activation that paid its own tap
symbol and produced mana. Current layer-six abilities select attached lands,
qualifying permanents tapped by their controller, or lands of a specified type.
Each qualifying ability adds its fixed bundle before priority. The funding and
commit paths keep the bonus separate from the original output's spending
restriction and snow provenance. Both paths account for providers removed by
mana costs. The production owner recognizes one tap occurrence from the base
activation, then records its separate bonus outputs.
Mana-provider discovery reads the effective ability fragments for each
permanent and requests the full characteristics only for matching providers.

A resolving spell can create a repeatable delayed mana trigger until cleanup.
The planner and commit owner count every active contribution for the player
whose qualifying land actually produced mana. The land subtype is checked
at the activation, so later entrants qualify. Multiplied base production and
Snow provenance remain independent from the resolved spell's contribution.

A land can also use the ordinary source-tap occurrence for a separate
targeted trigger. Its mana completes before the trigger's controller chooses
an opponent through normal trigger placement. The selected opponent creates
and owns the fixed token on resolution. The source occurrence binds the
actual paid source and its controller, and an ordinary tap has no mana-tap
occurrence.

Triggered mana choices bind the land's base output and each bonus together.
Copied types come from the base production. Color choices support one mana or
two in any combination. Direct activation, automatic funding, and Assist carry
the same typed option through commitment. Funding groups equivalent outcomes by
mana provenance and by the providers that can leave during payment.

A declaration that attacks a player or any planeswalker they control has one
defending-seat occurrence. The attacking opponent's current library top moves
through the committed public exile batch. Ordinary play and any-color spending
stay with that exact exile incarnation after the ability's source departs.

An Equipment can make its equipped creature's ability trigger one additional
time. Discovery uses the actual attachment at the event, including the
departure snapshot for lookback events. Each resulting stack item belongs to
the original creature and survives later attachment changes.

A creature-source participation rule can read an upper power bound at the
trigger occurrence. It uses the effective power of that ability's source,
including the captured battlefield power for a departure event. Each bonus
occurrence makes its own mode and target choices in the ordinary trigger
batch. Later power changes do not change the number already created.

Enlist adds an optional tap cost to an accepted attack declaration. Each
instance may tap one distinct eligible controlled nonattacking creature that
has haste or has been controlled since the turn began. All choices validate
before the canonical tap owner commits them. The linked reflexive trigger uses
the donor's power on resolution, with immediate last-known power after
departure. The original attacker incarnation receives the until-end-of-turn
power modifier; a blinked attacker does not. Negative additive results use
zero under CR 107.1b. Attack choices sort before history capture so saved
mapping order cannot change replay.

A live all-creature-types source adds the pinned creature subtypes in layer
four to its controller's creatures and spells and to their owned creature
cards outside the battlefield. Prospective entry uses the same controlled
battlefield scope, including copy forms before entry counters are applied.
Changing control updates the source's scopes. The added types disappear
when the source leaves, and private cards retain their visibility rules.

Mandatory entry counters can use one maximum across players. The creature
count reads each active player's current battlefield separately. The draw
count considers only the entering controller's opponents and completed
draws in the current turn. Both amounts are fixed before counter
replacement effects are ordered.

An intrinsic entry replacement can offer a private land discard before a
permanent enters. The prepared discard uses its ordinary zone replacement
rules and commits before entry. Declining redirects the entry attempt to
the owner's graveyard without creating a battlefield incarnation.

An intrinsic reveal-or-tapped entry replacement privately selects a matching
card in the prospective controller's hand or declines. Selection is validated
against the original hand-card incarnation before mutation. The existing hand
inspection mutation owner records only that selected card as public knowledge
and publishes its reveal; unchosen candidates remain private. The replacement
journal preserves the decision through save/load and replay. Decline sets tapped
entry, while acceptance leaves other tap-state replacements in force.

Amplify uses the replacement decision to select any number of distinct cards
from the entering controller's hand. The offered and accepted set uses the
entrant's prospective creature types and excludes the simultaneous entrants.
Only chosen hand incarnations are revealed. Each Amplify instance has a separate
choice, and its contribution joins the same prospective entry counter placement
before counter replacement and entry observers.

Fixed external entry-tapped replacements use the same immutable zone-entry
snapshot and commit owner. A current battlefield source selects a fixed union
of permanent card types and a global, controller, or opponent scope. The
prospective entrant's types and destination controller determine applicability;
the source's current effective ability determines whether the rule exists.
General sources affect later entries, including tokens, and do not affect their
own entry or other permanents entering alongside them. Competing tapped and
untapped replacements use the affected controller's private ordering choice.
The qualified descriptor carries type-only public query leaves, supertype or
subtype exclusions, and an optional current-source tapped-state condition.
Disjoint scopes prevent duplicate ordering options for overlapping subjects;
one shared occurrence prevents the ability from applying again to a modified
entry. The existing occurrence codec also admits mandatory battlefield-entry
tap-state operations, while other ordinary operations remain rejected. The
source snapshot is immutable and rebuilt for each transaction. Cast-specific,
turn-number, color-qualified, and copy-entry tap instructions remain separate
contracts. Historical unconditional descriptors retain their exact shape.

Exert adds a separately selected optional attack cost. Current typed abilities
and trusted linked result identities govern both the offer and accepted
declaration. The canonical tap-state owner records the exerting player and
publishes the linked occurrence while attack costs are paid; the resulting
trigger waits for the existing APNAP placement boundary. Its controller and
source incarnation remain locked after a control change or departure. Exert
does not require a tapped permanent. Repeated exertions expire together during
the exerting player's next physical untap step, regardless of the permanent's
current controller. That step does not consume a stun counter on the prohibited
permanent. Departure removes the old duration through the canonical zone reset.
Unsupported conditional permissions, standalone activated Exert costs, and
unrepresented phasing or skipped-step compositions remain outside this family.

Fixed untap selection limits compose as cumulative bounds on current scoped
sets. The active controller chooses one inclusion-maximal mandatory set before
simultaneous untapping; overlapping scopes can permit maximal sets of different
sizes. Optional sources may be omitted. Unaffected mandatory permanents untap
automatically. Static prohibitions, next-step prohibitions, and exert exclude
subjects before selection, while selected stun replacements consume a slot
and remove one counter. The existing tap-state owner commits each attempt.
No priority is granted during the choice, and held triggers wait for upkeep.
Server and browser forms share subset bounds and mandatory completion metadata.

Self-transform activations pin the original source incarnation and its
transform count when placed on the stack. The existing transform owner keeps
the same permanent, counters, damage, attachments and acquisition history.
In current games, a physical modal double-faced permanent can transform to its
other permanent face. The eligibility mode is independent of transform
timestamps and the existing nonmodal daybound and nightbound procedures.
A successful double-faced transform receives a fresh
timestamp from the canonical zone clock under CR 613.7g. The explicit
`transform_timestamp_version` checkpoint marker preserves historical absent-mode
timestamps and replay. Failed or stale transform instructions consume no new
timestamp. See [ADR 0149](../adr/0149-versioned-transform-timestamps.md).
Simultaneous transform groups receive timestamps in live APNAP order. A controller
with several transforming permanents chooses a complete private permutation
through the existing decision capability and ordering form. Faces, counts and
timestamps stay unchanged until every required order is collected. The closed
continuation retains source state, turn/step context and held triggers; completion
resumes the interrupted untap step or state-action synchronization once. Earlier
public orders are available to later controllers. Participant departure rebuilds
the pending batch through the same owners. Completed decision routing lives in
`decision_completion.py`; the engine retains its existing facade.
An incoming face can require its current controller to name an opponent.
The transform proposal collects these choices in APNAP order before any
face changes. Ordinary timestamp choices follow. The committed designation
belongs to that source incarnation, face and transform count. Entering with
that face up uses the battlefield-entry path. For a merged permanent, a
physical transformation can expose the designation on its top component.
The retained permanent keeps its identity and existing continuous effects.
A linked loss trigger observes the committed loss of that designated player
and places the win ability on the current controller's stack through ordinary
trigger placement while the game is still in progress.
A controller change preserves the original activation controller and source
binding; a blink creates a new object and invalidates that activation. Current
fixed keywords on a double-faced spell or permanent come from trusted printed
programs for its selected face. The parent record's keyword union cannot keep
front-face Defender on a transformed Flying creature.

An original transforming back face retains the mana value calculated from its
front face while retaining its own current mana cost and colors. Copiable
snapshots derive the copy's mana value from the copied face's own mana cost;
they do not copy the original's derived front-face value. A copy of a
transforming back face therefore has mana value zero. Modal faces and split
card stack and prospective views retain their separate selected-face rules.
For a split permanent with a shared printed type line and a single active
face, the battlefield view derives mana value and colors from that face
under CR 202.2, 202.3, and 709.5. The ordinary target-legality query reads
the same values.

The current shared-type split permanent mode stores ordered door designations
on the battlefield incarnation. Cast entry unlocks the selected half. Other
entry paths establish both halves locked. Current names, mana cost, colors,
and printed abilities derive from the unlocked halves while the shared type
line remains. Copiable values carry both door definitions independently from
the object's unlocked designations.

Paid unlock uses the ordinary priority capability, mana affordability and
payment owners. The action changes the permanent in place. The separate
door and full-unlock occurrences enter the ordinary trigger batch. An unlock
as part of cast entry shares that batch with the enchantment entry occurrence.

Room door-count conditions sum unlocked designations on the controller's
current Rooms. One Room can contribute both unlocked doors. The public
characteristic read stops at layer five, so subtype loss, phasing, and
control changes update the modifier as soon as they take effect.

Current face-down copy reads use the existing layer-1b values and an anonymous
copiable source. Listed Ward remains part of those values; the hidden printed
name, type, cost, activation catalog and mana-production index do not. Copy
identity planning preserves an explicitly empty name and uses a synthetic
public Oracle identity. The copy is face up, while the original keeps its
physical identity and its permitted turn-up action. Token-copy recipes share
that status read and snapshot planner.

Empty face-down spell resolution validates the current complete method,
exact builtin, fingerprint, status and destination before resolving the
creature on the stack. A printed land type cannot override that contract.
Anonymous noncard spell copies have no physical-card record and retain the
existing builtin execution provenance. The independent checkpoint/record
marker preserves historical absence; see
[ADR 0151](../adr/0151-versioned-face-down-characteristics.md).

Prototype selection changes base mana cost, color, power and toughness while
casting, on the stack and on the battlefield. It preserves the card's types
and independently compiled abilities. Both normal and Prototype choices use
the shared legality and payment owners, including available alternative costs.
Copy snapshots retain the selected characteristics. Leaving the stack for a
zone other than the battlefield, or leaving the battlefield, removes the
selection; a blinked card returns with its ordinary printed characteristics.

Multiple blocking consumes current typed additive or unlimited capacity at
declaration. Ordinary single-attacker responses remain valid; extra pairings
use a distinct attacker list for the blocker. The existing declaration solver
checks per-pair evasion, defending player, costs and maximum requirements.
Accepted pairs commit through the canonical combat relationship owner. Later
loss of the permission does not undo those blocks. The graph owns all pairs;
the legacy `blocking` field remains one representative blocking identity.
Trigger occurrences, relative combat targets and damage snapshots consume the
complete graph, and a blocker assigns its power once across its recipients.
Validated pairs sort by attacker and blocker identity before commit. Client
mapping order therefore cannot change the authoritative blocker list or saved
command replay.

Commander Review's temporary unlimited-blocking spell form can be cast
during the beginning-of-combat and declare-attackers priority windows.
Its one creature target selects a defending player by current control.
The target must retain that controller and its incarnation through resolution.
The resulting journal entry expires at cleanup. At every blocker declaration
before expiry, the solver scores each normally eligible attacker separately
for the selected creature. The ordinary maximum-requirements calculation
still accounts for incompatible restrictions and optional blocking payments.

Printed removal selects a legal attacking or blocking creature through the
ordinary target owner, or retains the original attacker from a becoming-blocked
occurrence. Both routes commit through the combat relationship owner. Removing
the last blocker leaves its attacker blocked. When the instruction also untaps,
the normal untap owner applies the printed order and any stun replacement.
Attacking creatures remain available to this effect until they leave combat,
including during end of combat after damage.

When the same physical card starts another attack during that combat, the
relationship owner retires its former blocker row before committing the new
attack. Creatures from the former row keep their blocking roles, and only
current pairs can contribute combat damage recipients or effects that read
the creatures blocking or blocked by the new attacker.

An Equipment can give its current equipped creature first strike while that
creature blocks or is blocked by either of two specified creature subtypes.
The continuous effect checks the current reciprocal combat pair and the
counterpart's current subtype before the ability layer. Ordinary first-strike
damage uses the keyword result at the start of the combat damage step.
The initial APNAP assignment actor check uses one immutable damage snapshot.
Announcements and resumptions still build their current proposals in separate
read frames.

An Equipment's mandatory untap trigger at the beginning of each combat uses
the turn-step event, regardless of the active player. Resolution uses the
current equipment relation or its last-known relation when the original
Equipment leaves. The ordinary untap owner applies any stun replacement.

An intrinsic end-of-combat counterpart trigger subscribes to the beginning of
that step. At resolution its original source incarnation identifies current
block pairs. The compiled result sends the public group to the simultaneous
destruction or counter-placement owner and uses its ordinary replacement
choices.

An attacker declaration offer shares current characteristic reads across
eligible attackers, defenders, Banding, Enlist, and Exert. The offer looks for
Enlist supporters only when an eligible attacker has Enlist. The read scope
ends before the offer is issued, and declaration submission checks the current
game state.

Ordinary Banding declares optional disjoint groups of current attacking
incarnations through `rules/banding.py`. Every group attacks the same player,
planeswalker, or battle and contains at least one creature with Banding and at
most one without it. The attack form maps each member to a Banding member that
leads its group. The canonical combat relationship owner stores these groups
and removes departed combatants; losing Banding later preserves membership.
Blocker anchors obey the ordinary declaration restrictions, requirements,
capacity, and costs. After a legal declaration, that blocker blocks every
current member of the anchor's band, including members it could not separately
be declared to block. Public snapshots and blocker offers include these groups.
Creatures retain their own abilities. Quality-based “bands with other” and
unrepresented effects that add blockers or make creatures blocked remain
residual. The [damage owner](damage.md) explains Banding's assignment control.
General blocking triggers occur once per blocking creature. Conditions tied
to the individual blocked creature retain a separate occurrence per matching
relationship; trigger multipliers still multiply each applicable occurrence.
A borrowed-permanent modifier compares both controller and owner on the
ability source at the event. Each additional occurrence receives ordinary
independent trigger placement, choices, and targets.

A fixed Phyrexian activation can combine two distinct other controlled
artifact or creature sacrifices with its listed mana and life payment.
An object with both types is one eligible payment object. The shared
selected-object cost owner commits the two sacrifices together.

Fixed selected-object tap costs may accompany a source tap symbol. The source
and selected objects are distinct: the source cannot pay both costs. The source
tap obeys creature acquisition timing; selected-object taps without a tap
symbol may use newly controlled creatures. The canonical tap-cost owner pays
the complete group before discovering tap events. Offers and commands share
the same source-excluding predicate and reject incomplete, duplicate, stale,
or ineligible selections atomically. Untap-symbol and mixed zone-change cost
combinations retain their existing unsupported boundaries.

## Responsibility

The kernel validates and applies deterministic game transitions: priority,
turn structure, zones, costs, choices, stack resolution, combat, state-based
actions, represented continuous/replacement effects, and semantic programs.
It is authoritative for legality and never delegates rules decisions to a UI or
pilot.

## State and mutations

Constructed name-sticker setup validates registered, reviewed sheet identities
and publicly reveals the three available inserts before the opening draw.
The resolving trigger controller chooses a free slot. The current permanent
controller chooses its word position. The marker retains physical identity,
word position and timestamp across public zones. Moving it to a hidden zone
returns that slot. The layer-3 name effect preserves printed copiable values.
The optional self-entry result adds red through the normal mana owner after
placement.


`GameState` owns players, cards, zones, stack, turn/combat state, pending
decisions, events, yields, and fidelity telemetry. During migration,
`CommanderEngine` remains the declared general mutation owner. Casting and
activation use read-only immutable proposal builders followed by declared
typed commit owners; `mana_activation.py`, `tap_state.py`, and
`token_creation.py`, `regeneration.py`, `destruction.py`, `permanent_exile.py`, and
`return_to_hand.py` own focused transactions behind typed host protocols.
An activated-cost catalogue is discovery metadata. In `trusted_only` games,
the shared proposal contract requires a represented result before advertising
or accepting a nonmana activation. A missing result rejects before payment or stack creation. Typed
mana, registered built-in results, Crew, Station and fetch metadata retain
their existing execution owners. The explicit `arbitrate_or_pause` policy keeps
its unresolved-proposal and scoped manual resolution workflow.
`stack_counter.py` owns represented counterability checks, stack removal,
replacement-aware countered-spell movement, telemetry, and public journaling.
Its successful effect-counter occurrence identifies the resolving source and its
controller for ordinary battlefield triggers, including when the countered spell
is a copy. Failed attempts and rule-driven removals emit no such occurrence.
Destruction delegates shield removal to the counter owner and permanent
movement to the zone owner. An owned-permanent destruction instruction
uses the resolving ability controller's ownership relation for its single
target at announcement and resolution. A change of the target's controller
can leave it legal. A zone change ends that target incarnation. The ordinary
destruction owner applies Indestructible and any eligible replacements.
Regeneration shields are public logical-object
state: the regeneration owner creates them, cleanup and zone-object reset clear
them, and destruction consumes one while coordinating canonical tap, damage,
and combat state. State-based execution commits a replacement-only result even
when no permanent changes zones. Regeneration, represented damage clearing and
Umbra protection participate in the changed-state decision and the same typed
destruction commit; an Indestructible no-op leaves the stabilization loop
unchanged. Source or recipient zone movement is not a prerequisite for those
replacement mutations. Direct exile and return snapshot owner, controller,
and object identity through one closed single-object transition substrate before
delegating their distinct requested destinations to that same replacement-aware
zone owner.
`public_zone_moves.py` extends that substrate with an immutable public-origin
set selected by typed owner/controller relation and APNAP order. It commits the
complete set through `ZoneTransitionOwner.move_cards_simultaneously`; it does
not add another zone engine or mutate one object before every applicable
replacement has been prepared. Empty affected sets are ordinary no-ops.
`commander_zones.py` supplies CR 903.9's physical-designation boundary: owners
may replace hand or library movement with the command zone, and each new public
graveyard or exile incarnation receives one state-based command-zone choice.
A decline is remembered only for that logical incarnation. Melded/merged CR
903.9c cases and mixed-owner/controller replacement ordering outside the typed
boundary remain explicit limitations.
Represented single-target, fixed-set, lethal-damage, and Deathtouch destruction
all snapshot the current canonical effective-keyword view before committing
through `destruction.py`. The fine-grained
`permanent.indestructible.ordinary` capability covers ordinary intrinsic,
temporary, continuous-grant, and keyword-counter instances already represented
by that view. It prohibits only destruction: zero toughness, sacrifice, exile,
and other nondestruction movement remain owned by their normal rules paths.
Ordinary Trample still assigns lethal damage without treating Indestructible as
damage already assigned. Exact self, named-source, direct-target, and
attached-creature regeneration instructions create the same public shield for
represented effect or damage state-based destruction. An exact direct-target
or fixed-set cannot-be-regenerated rider suppresses only that regeneration
disposition; Indestructible and effect-destruction shield counters retain their
ordinary outcomes. Static, variable, qualified, damage-linked, and ordinary
competing shield-counter choice grammar remains fail closed. Qualified or
conditional player-facing Indestructible and unrepresented copy, face-down,
merged-object, or ability-changing producers
also remain blockers; both aggregate mechanics remain partial.

The affected-artifact result keeps the original set before resolving
destruction. A surviving permanent supplies its current controller and
mana value. A permanent that leaves supplies its last known values,
including when replacement changes its destination. One life change
per controller is committed in the normal simultaneous life batch.

An effect destruction that expands through Umbra armor resolves its destruction
choices before its resulting destination choices. The continuation retains the
exact events for the destruction choices. For direct callers, the planner
consumes unbound choices against the current destruction options before passing
the remaining choices to the destination stage. The zone owner finishes
preflight before committing damage clearing and movement for the batch.

Capability lifecycle and replay hydration have narrowly declared compatibility
ownership. All other rules helpers return values or operate through an
approved mutation boundary. Typed semantic handlers receive
an immutable rules query and emit intents; they cannot import the engine or
state model. The intent executor calls existing canonical engine methods or
the focused tap-state port.
`saga_progression.py` owns the immutable ordinary Saga precombat snapshot and
chapter-dispatch sequence while `counter_state.py` owns the simultaneous lore
write. Entry lore remains inside the zone-replacement transaction; the later
turn-based action deliberately bypasses effect-qualified counter replacement.

A printed Saga chapter can schedule a same-turn trigger for its controller’s
next creature spell. The committed cast supplies its spell and object
incarnation to the separate delayed ability. After that result resolves, normal
entry replacement applies its additional counter to the same resolving spell.
The entering permanent’s controller places the counter. The cast’s own
lifecycle and the waiting trigger’s expiration remain independent.

An owner-controlled transformed return uses the exact physical back face during
entry. A paired Saga chapter uses ordinary lore and target revalidation. The
ordered final-chapter land tap and linked front return first affects current
opponent lands, then returns the original source under the resolving
controller if it is still present. Explicit face selection precedes the entry
counter calculation. The new incarnation begins with its own chapter state.

Typed direct-target destruction, permanent-exile, battlefield
return-to-owner-hand, own-graveyard card return, and stack-counter handlers
likewise commit only through their focused transactions. Battlefield and
graveyard return share one origin-pinned, replacement-aware single-object
transition substrate while retaining distinct compiler shapes, handlers,
capabilities, and journals. Their expanded compiler predicates reuse the
shared direct-permanent target schema or the existing owner-scoped graveyard
card schema; optional, sequence, and homogeneous forms compose those leaves
without another runtime owner. The aggregate mechanics remain untrusted where
dynamic regeneration, replacement ordering, mass selection, linked exile,
opponent-graveyard recursion, reanimation, conditional payment, alternate
counter destinations, or other
unsupported grammar and interactions are materially reachable.
The fixed public-zone-move handlers are a separate broad grammar over the same
owners: one handler revalidates a public graveyard-card target, while the set
handler emits one typed simultaneous intent.

Intrinsic copy entry shares the canonical replacement and zone owners. An
enters-copy replacement captures layer-one values and activates the selected
source's typed intrinsic entry producers. Commit retains the physical card's
Oracle identity and carries separate copied program provenance into effective
characteristics, static owners, activation catalogs and event discovery.
An acquired intrinsic copy ability applies before entry. The snapshot captures
the reachable copiable forms without mutating the entering object. Each form
enables its own entry producers; unchosen forms contribute no results. Candidate
alternatives share one replacement occurrence, so acceptance or decline consumes
that ability's opportunity across later forms under CR 614.5. Distinct acquired
abilities remain available, and only the final form enters and emits entry events.
Fixed additive copy exceptions retain other types while adding represented
card types or creature subtypes. These exceptions are copiable values and
survive later ability removal; unknown words and unrepresented grants reject.
Version-three copy selectors also choose public creature cards in graveyards.
Version-three exception values can retain the entering card's full name or
printed/prototype stats and replace its card types with artifact while retaining
only applicable artifact subtypes. These values are resolved before entry and
remain copiable. Fixed P/T replacement removes the copied P/T CDA; additive type
exceptions retain applicable CDAs. Actual zone return clears the old copy.
Creature-copy entry exceptions can also add a quoted activated or triggered
ability or a represented keyword when its independently compiled child closes
over trusted capabilities. Fixed mana and Crew grants retain their typed costs;
Dethrone and Myriad retain executable fragments/programs, not just keywords.
The shared promotion owner recognizes the exact source-return shape through its
existing capability matcher. Added fragments remain copiable, and repeated
grants retain their multiplicity. Static, recursive, and unbound-value grants
remain outside this entry-copy grammar.

The closed copy that retains the source's other abilities selects another
creature controlled by the entering permanent's controller. Its copiable
values add Partner and the controller-scoped legend-rule exemption. The
physical card keeps its original identity and commander designation. A later
copy of that permanent inherits the added abilities and applies the
exemption to its own controller's permanents.

Equipment can grant an independent Myriad trigger to its attached creature.
The ordinary Myriad coordinator selects opponents using the attacked
permanent's defending player. Removing the Equipment ends the grant while
pending triggers retain the attacking creature and its copiable values.
The copies receive copiable abilities and characteristics and are tracked
individually for end-of-combat exile.

An entry trigger that copies another attacking creature binds the original
hand departure and the entering creature's attacking state. When this trigger
is available in a current game, Ninjutsu commits combat participation
before entry triggers are discovered. Resolution checks that the original
source is still attacking and uses the surviving target's copiable values.
The token uses the ordinary tapped attacking destination choice.
An optional temporary copy of a controlled Dragon's entry occurrence uses
that exact entrant's current copiable values or its pinned departure values.
The named legendary exception adds the fixed name and legendary supertype
before the existing temporary copy owner records the effect through cleanup.

A named legendary entry copy adds its fixed name, legendary supertype, and
quoted paid return as copiable values. The ordinary delayed-object owner
captures the activation's original battlefield incarnation for the next end
step and returns that incarnation to its owner's hand when present.

A temporary intrinsic creature copy grants haste as a copiable exception.
The prepared entry records an end-of-turn copy form. Copied entry abilities
use that form immediately. Cleanup restores the underlying form on the same
incarnation. A separate copy inherits the characteristics and haste, with
its own duration.
Departure LKI retains that provenance for already-triggered abilities; the
new zone incarnation discards the old copy. Copied Aura attachment uses the
existing affected-controller choice before entry. Its retained replacement
result preserves the chosen values while the later attachment choice resumes.
Spell resolution and record trust use the ordinary record owner until copied
program provenance changes the physical card's effective identity; only that
changed identity requires lookup of the originally announced physical card.

An Aura returning from its graveyard attached to an entering creature seals
both original incarnations when it triggers. The mana-value threshold reads
the entry event. Resolution checks the current enchant legality of that one
untargeted attachment and uses the ordinary battlefield entry transaction.
An obsolete or illegal attachment leaves the Aura in its graveyard.

A fixed optional payment can return the original physical cards from a
nontoken creature's arrival in the trigger controller's graveyard. The
payment remains available after those cards leave. If any of those cards
returns, the ability can attach the original Equipment to a legal returned
creature. The Equipment's current controller chooses among multiple legal
returns. An absent Equipment or an illegal attachment leaves the returned
cards on the battlefield.

A trigger that may attach entering Equipment retains the exact entrant and
selects one controlled creature through ordinary trigger targeting.
Simultaneous entries produce one ability per matching Equipment, including
the observing source when its text includes itself. Resolution checks the
original entrant, current attachment legality and the announced creature
target.

Schema-v2 public set descriptors
also carry the exact prospective battlefield controller and tapped policy for
closed graveyard-entry groups; the canonical zone owner evaluates entry
replacement facts before committing one timestamped batch. Fixed owner-
destination clauses reuse those existing effect operations for target,
source-incarnation, current-or-last-known attachment, controller-selection,
and APNAP each-player selection forms. One adjacent actor-private hand-choice
handler revalidates a stable ordered set before submitting the ordinary single-
object move, while the fixed public tap-state handler delegates its locked set
to the existing tap/untap and stun-counter owners. The canonical zone owner
derives the hand, graveyard, or library container from physical ownership and
applies Commander and other destination replacements before committing a new
logical incarnation. No handler receives mutable state, parses Oracle prose,
or bypasses target, attachment, commander, replacement, trigger, projection,
or replay coordination.

The owned-artifact return reuses one public graveyard batch. The Aura entry
owner determines legal attachments from the existing battlefield. One
layer-six continuous effect then grants haste through cleanup to the
committed battlefield incarnations, including noncreature artifacts. Entries
prevented by a replacement or attachment rule leave no member in that
effect.

Soulbond relationships use `soulbond_model.py` and the narrow
`soulbond_state.py` mutation owner. Optional entry choices validate both
unpaired, controlled creature incarnations without targeting them. Control,
phasing and zone boundaries end the relationship immediately; characteristic
observers expire pairs that cease being creatures. Returning to the earlier
state does not restore an expired pair. Losing Soulbond alone leaves an
established pair intact; paired effects still follow current source-ability
presence. Typed granted abilities belong to their recipients, and pending
triggers retain their locked controller and last-known source information.
Fixed event keywords granted without quotes use that same typed grant and
ordinary event-program path. Attachment, query, and public-condition owners
determine current availability; each independently granted instance produces
its own trigger. Existing life, sacrifice, target, mana, and token owners
continue to resolve the keyword's complete result.

Granted static spell taxes use current layer-six `StaticComponentSpec` version
two references to trusted hidden cost children. Each receiving incarnation and
each retained fragment occurrence supplies an independent tax source, including
identical providers with one Oracle ID. Repeating a target applies that
instance once; overlapping receiver types do not duplicate the outer grant.
The receiver's controller determines opponents inside the granted ability.

A controlled-planeswalker composite grant supplies versioned loyalty prices
to the ordinary activation owner. The receiver's current controller and
planeswalker type determine grant availability. Its printed and granted
loyalty abilities all use the receiver's battlefield incarnation and the
same turn usage. An activation already on the stack keeps its printed
result after its provider leaves.

The paid loyalty owner reads usage for the exact battlefield incarnation
and turn. The existing marker represents one committed activation. A
versioned count records repeated activations. Zone changes start fresh
usage, and a control change keeps it. The live Oath permission caps the
controller's planeswalkers at two uses per turn, including with multiple
providers. The ordinary timing permission still applies independently.

A directional loyalty restriction uses the live seating order at each
attack declaration. Its effects intersect with the other applicable attack
restrictions and expire at the resolving controller's next turn. Repeated
choices for the same source incarnation update its earlier live effects
while keeping each effect's own expiration. The shared declaration owner
uses the same allowed player and planeswalker destinations for offers and
submitted attacks.

A declared goaded attacker can supply the damage source and its own
controller to a fixed attack trigger. The trigger records the actual
declared incarnation and uses its live or last-known characteristics when
the damage resolves, including its controller.

A fixed token trigger for a loyalty activation observes the completed
payment and stack placement. The activation owner publishes the acting
player and stack identity, then the ordinary trigger batch places the
new token ability above the activation. A copied activation uses the
copy owner and leaves the activation occurrence unchanged.

The turn history retains committed planeswalker loyalty payments with the
activating seat and battlefield incarnation. A successful additional-use
resolution grants its controller a separate use for each eligible planeswalker.
The activation quote applies ordinary timing, live loyalty ceilings, and
current control. Payment uses the ordinary ceiling when available and records
which additional permission was consumed after the costs commit. The end-step
condition checks the paying player at discovery and again on resolution.
Versioned history survives source departure and is cleared at turn rollover.

Source loss, current flying membership and ability removal follow the ordinary
continuous dependency owner. Unknown, untrusted or mismatched executable
references reject before payment. Printed cost discovery excludes hidden
children. Historical version-one markers and role-static identities are
unchanged.

`ring_model.py` defines immutable CR 701.54 emblem progress and identity-bound
bearer-choice values. The actual temptation count continues beyond the fourth
emblem ability. A choice is required when a creature is available; an impossible
choice preserves an existing designation without recording a creature choice.
Bearer snapshots use the existing control epoch while ignoring phasing and
untap epochs. Its codecs reject missing, unknown and unsupported-version fields.
`ring_state.py` owns the closed state payload on its public emblem, revalidates
current layer-four creature choices without targeting, and initializes continuity
only for the selected creature. Its immutable read view suppresses a designation
after control discontinuity or a zone-incarnation change. Phasing and ceasing to
be a creature preserve the designation. This introduces no default root-state
fields. The mandatory controller keyword action has a closed source-spanned
compiler template and normal CardProgram admission. Its root capability depends
on bearer identity, external static effects and all three inherent triggers;
recognizing the instruction alone cannot establish capability closure.

`ring_effects.py` supplies the first emblem ability through a live source/bearer
relationship. Candidate and final characteristic views apply the emblem's
layer-four legendary effect using its original timestamp. Blocking composes
the separate greater-power restriction with ordinary evasion; the bearer gains
no Skulk ability. Losing the bearer's own abilities therefore leaves these
external effects intact. Copies and new zone incarnations do not inherit the
designation.

`ring_triggers.py` defines sealed attack, blocked-by-creature and actual
combat-damage occurrences. Its stack items retain the typeless emblem as source
and leave controller-relative effects bound until resolution, including copies.
Each blocker has its own captured incarnation. `ring_delays.py` delegates waiting
triggers to the canonical trigger owner, preserves source LKI, and sacrifices
only the same blocking incarnation through the canonical zone transition. The
blocker's controller is read when sacrifice resolves. A skipped end-of-combat
step does not expire this waiting trigger; it has no stated turn duration.
The existing delayed-trigger and conditional-sacrifice operations carry the
captured source binding and blocker identity. Delayed scheduling preserves an
explicit source incarnation even when the live source has left and returned.
Canonical attack and declared-block transitions discover the emblem's inherent
triggers independently of battlefield CardPrograms. Damage commits seal its
triggers before applying damage or prevention aftermath, then collect them in
the ordinary APNAP batch. Trigger multipliers inspect the emblem as ability
source. The post-entry put-blocking adapter uses the same relationship and
trigger owners, including each new blocking creature without a `creature.blocks`
event. The public action binder distinguishes a completed temptation from an
actual bearer choice, including rechoosing the same creature. Both observers
bind the event player to the observing source's controller at occurrence;
choice observers additionally require the sealed choice fact. Other Ring
conditional and observer grammar remains residual.

The Ring choice adapter uses the existing immutable choice query and typed
intent executor. Progress precedes the public, non-target creature choice;
controller scope is independent of physical ownership. A completed occurrence
records whether a creature was actually chosen, including a repeat selection
of the current bearer. The chosen-creature and retained-bearer roles remain
separate when a choice is impossible. Pending plans retain exact progress and incarnation
facts. The default choice registry owns this instruction and its closed
continuation schema. Native records retain the public choice while draw and
discard projection remains scoped to the resolving player.

`champion_model.py` defines closed Champion subject predicates and excludes the
original source incarnation from its untargeted choice. A subtype subject does
not imply a creature type; qualifying Kindred permanents remain eligible.
`linked_ability_exile_model.py` and its narrow state owner retain actual exile
incarnations by original source and ability pair. A source's absence does not
return those cards automatically. Explicit returning abilities delegate to the
existing owner-controlled exile-return coordinator. The Champion compiler emits
two distinct source-spanned triggers with one linked ability pair. The default
choice adapter offers an optional controlled permanent, seals its incarnation,
and sends typed intents through `champion_state.py` to the canonical movement
owners. Declining sacrifices only the original source while its trigger
controller still controls it. Returning cards enter under their owners'
control. A leaving trigger that resolves before a later exile returns nothing;
it does not create a future return instruction. Separate Oracle abilities that
refer to championed objects remain residual unless their event and result body
are independently represented. Entry and sacrifice replacement choices retain
the typed source, pair and selected incarnation through the existing semantic
replacement continuation. The returning permanent's prospective controller
chooses its entry replacement order; a pause resumes that movement once.

A separate departure ability can give each owner of a still-linked exiled
card one Illusion token. Each token's base power and toughness use the sum
of the surviving linked cards' mana values. The distributed token owner
creates the tokens together. If departure resolves before any matching
exile, it creates no token and the separate entry ability can still exile
its target. A card that leaves exile loses that linked incarnation.
[Zendikar Rising release notes](https://magic.wizards.com/en/news/feature/zendikar-rising-release-notes-2020-09-10)

A fixed fade-counter activation captures the paying enchantment's incarnation
before removing the counter. Its departure trigger returns only the cards
still in exile with that incarnation and printed ability pair. Creature and
land targets return under their owners' control. The sorcery-speed hand
variant asks only the revalidated opponent to choose from their hand and
returns the linked cards to their owners' hands. An activation queued before
the departure may resolve after the return. A returning source acquires a
new incarnation and a separate set of links.

A printed color condition on a counter or destruction result checks the
effective color of the selected target when the spell resolves. The announced
mode sets the target domain. A legal target of a different color leaves that
result unapplied. Target revalidation handles a missing incarnation, and
copies retain their selected mode and evaluate their own targets.

A spell that draws for opposing casts reads their recorded as-cast colors
from the current turn, including casts by players who have left. Its fixed
turn-long protection starts after the draw and any replacement choice. A
spell-counter prohibition follows the affected player's spells on the stack.
The color hexproof grant applies to that player and to the permanent
incarnations they control as the grant resolves. The existing cleanup owners
expire the player and permanent effects.

A turn-scoped restriction against spells of fixed colors uses the current
resolving spell's color when it would counter a protected spell. Targeting
checks the source's current kind and colors for creatures the beneficiary
currently controls. Both restrictions expire at cleanup and retain the
ordinary mode, cost and counter-effect owners.

A paired attack and Clue sacrifice uses the same public exile link with
a different result. The attack exiles the announced graveyard card, then
investigates if the target is legal. The controller may later choose one current
face-up creature card from that source's linked exile when they sacrifice a Clue.
The source keeps its physical identity and takes on the chosen copiable values
until normal cleanup. Both the source and the exiled model retain their original
incarnation boundaries. A copy acquires a new linked pair. When that copy ends,
the underlying ability keeps its own original links.

A controller's Clue sacrifice can make the original source and up to one other
target creature unblockable through cleanup. Choosing zero targets allows the
effect to apply to the original source. If the only announced target is
illegal on resolution, the ability has no result. The source and the target
use their own retained incarnations.

A beginning-combat trigger can place a source counter and then trigger a
separate optional-target result. The counter owner resolves replacements first.
A positive committed count schedules one reflexive ability through the ordinary
trigger placement owner. The child keeps the original source incarnation and
announces its own targets when it enters the stack.

A controller-upkeep instruction can read the original source's named counter
count after counter placement and its replacements finish. If the current or
last known count of that incarnation meets the threshold, ordinary counter
removal and fixed token creation resolve in order.

A source attack can place counters on the original attacker and an optional
other attacking target in one simultaneous group. The selected creature gains
the block restriction through the ordinary declaration owner. If that sole
target becomes illegal, the trigger stops before placing counters. Choosing zero
targets leaves the source counter instruction, and preventing counters on a
legal target allows the separate restriction to apply.

A source death trigger can count its completed resolutions before creating a
separate reflexive fight. The count uses the original source incarnation and
ability program in current turn history. The fixed counter attempt completes
first, including any replacement choice. On the third resolution the normal
trigger owner places the optional fight. Fight damage uses the two live
creatures and their current power.

A self-death trigger can place one named counter kind across the original
trigger controller's current legendary creatures. It reads the dying
incarnation's captured counters and uses the ordinary affected-set and
counter replacement owners for the live recipients.

The controlled artifact-entry trigger uses the same resolution journal. Every
resolution gains one life. Only the first resolution that turn attempts a
counter on the original source. A source that leaves and returns continues
with a new incarnation, while already queued abilities retain their old
incarnation and still gain life.

Replacing card types prunes subtypes that no remaining type supports, using
the pinned correlated subtype sets. Creature and Kindred share their set;
supertypes and counters are separate. The existing type operation retains the
instant/sorcery exception. A battlefield noncreature has no exact power or
toughness, even when its card has printed stats; supported numeric references
use zero. Type-replacing Aura modifiers bind one attachment across the shared
layer plan, and state-based actions detach Equipment or illegal Auras. A
granted ability already activated survives the recipient and giver leaving.

`static_component_participation.py` owns the pure source-prefix query and
source-removal dependency binding. Printed static programs that begin in layer six read source participation
before their first effect in the canonical dependency and timestamp order.
Same-layer removal that changes a printed effect's existence establishes a
dependency before timestamps are considered. Removal predicates see completed
earlier-layer types, including Creature lands. One shared dependency graph
preserves timestamp fallback for loops. Later independent removal cannot erase
an effect that already started. Earlier
removal prevents that source from starting; the same filtered candidates feed
the final component snapshot. Programs beginning in earlier layers retain
their earlier-layer participation rule, and later-only effects use the current
ability snapshot. Candidate plans and completed participation reads share one
pure read frame and end before mutation. Ability-removal boards collect the
additional layer-six effects needed for ordering; the conservative presence
filter remains available elsewhere. See
[ADR 0139](../adr/0139-static-source-removal-dependencies.md).

Removing a represented power/toughness definition restores the printed star
field's undefined numeric value before later modifiers. Fixed numeric offsets
remain, while early layer-five query views keep their existing undefined
boundary. Counters still apply after the characteristic-defining layer.

Continuous characteristics are a shared rules responsibility rather than a
client reconstruction. `continuous_effect_state.py` owns the authoritative
resolution-effect journal and expiration; `characteristic_evaluation.py`
combines that journal with live CardProgram static effects for both engine
legality and principal-scoped projection. Raw journal entries and physical
object identities never enter the projection. Resolution-created combat
declaration rules share the duration journal but are not characteristics and
do not enter the layer evaluator. The declaration owner combines them with
restrictions from current effective static abilities through one read-only
query, so ability removal affects static restrictions without erasing an
independent rule that already resolved.

Detain uses one locked declaration-rule entry for attack, block, and activation
prohibitions. The combat solver, activation proposal, and automatic mana source
discovery read the same public incarnation and controller-relative deadline.
The turn scheduler expires the entry at the resolving controller's next turn,
including the eligible slot for a controller who leaves the game.

All-able-blocker requirements use the same maximum-satisfaction solver as other
combat requirements. An attached static requirement stays on its Aura or
Equipment and follows the current attachment. Removing the recipient's
abilities does not remove the giver's rule. Closed attached-characteristic and
controller-graveyard conditions read the giver's current public snapshot.
Resolved turn-duration requirements use the declaration-rule journal, lock one
battlefield incarnation, survive ability removal and source departure, and
expire at cleanup. Restrictions and optional blocking payments still govern
which requirements can be satisfied. See
[ADR 0124](../adr/0124-resolved-declaration-requirements.md).

One fixed blocking spell can grant Indestructible to its same announced
creature after the mandatory blocking rule settles. The condition reads
current effective power among the resolving controller's creatures. Either
result uses the existing turn-duration owners and the original target.

`rules/block_prohibitions.py` owns the shared read-only block-prohibition
verdict. It evaluates ordinary typed restrictions in their existing order, then
source-specific blocker pairs. Those pair records lock both incarnations in
the same duration journal, remain independent of abilities and controllers,
and expire at cleanup. They do not remove a block that was already declared.

Resolution-created casting prohibitions also share that duration journal
without entering characteristic evaluation. Their typed entries retain the
resolving controller and optional targeted seat independently of source
movement. `rules/temporary_cast_restrictions.py` supplies the active player
rules to the shared proposed-spell legality query, which evaluates the actual
proposed spell characteristics before offers or payment. The canonical journal
owner expires them at cleanup and restores them through the ordinary save/load
codec; no runtime Oracle text or source-presence check supplies their meaning.

The live opponents-only casting restriction checks priority, the caster's
main phase, and an empty stack through the normal casting legality owner.
It also governs casts offered during another effect's resolution. The
sorcery-only flash permission uses the duration journal, follows the
resolving controller independently of the source, and ends as that
player's next turn begins.

The one-of creature or planeswalker choice uses a single public slot per
eligible player in APNAP order. The unchosen members are sacrificed
simultaneously. The following casting rule checks the proposed creature or
planeswalker spell for every player, regardless of the sacrifice outcome.
Its journal entry records the resolving controller's next cleanup ordinal.
If that controller has already left before the next turn, the ordinary
absent-turn scheduler removes the rule when their turn would have begun.

The closed controller-protection spell preserves the resolving player's life
total until their next turn. Prevention can still be overridden, so
unpreventable damage records the damage event while life stays fixed.
The rest of the spell phases out the controller's permanents in one shared
batch, preserves indirect attachments, and exiles the resolving spell.
Phased-out permanents are excluded from both target offers and resolution-
time revalidation. Their existing phasing records govern the return at untap.

A self-protection component uses the color chosen by its linked entry
ability. The stored binding identifies the current incarnation, face, and
copy form and matches the consuming component. A copy entering the
battlefield gets its own choice. An object already in play cannot import
a previous unrelated choice when it becomes a copy. The effect supplies
the ordinary typed color protection used by targeting, damage, and combat.

Equipment that grants protection by commander color identity reads the
Equipment controller's designated commander cards through the public deck
catalog. It excludes the union of their colors from the grant. The attached
creature receives the ordinary typed protection and the separate power and
toughness modifier. Changing control of the Equipment updates the grant while
the attachment remains in place.

A chosen-color power and toughness definition requires its same-face entry
choice. It reads the bound color of the current source and counts opposing
battlefield permanents at the color layer, excluding phased-out objects.
Before choosing a color, the definition sets both statistics to zero.
Early color reads skip the later statistic evaluation, so opposing copies
can each evaluate their own choice without recursing.

Distinct land-name quantities read the controller's current layered lands and
their public rules names. Nameless and phased-out objects contribute nothing.
Each counted object contributes once, and no two counted objects share a name.
An intervening land-entry threshold checks the same quantity both when the
trigger is placed and when it resolves. Each member of a simultaneous entry
batch observes the complete batch.

Target-set characteristic instructions retain strict compiled validation.
After an independently owned quantity is evaluated, the resolved P/T delta may
be zero. The resolution owner still validates the complete instruction and
selected incarnations, then records a typed layer-7c zero modifier when no
keyword component exists. Zero values preserve ordinary target legality,
duration, privacy and replay; they do not invalidate an otherwise legal spell.

Fixed opponent-creature keyword prohibitions use the same layer-6 owner but
remain distinct from ordinary keyword removal. A prohibition suppresses that
keyword regardless of grant timestamp, including keyword counters, while
leaving other characteristics intact. Static and counter grants resume when
the prohibition ends. A resolving grant records immutable target-incarnation
exclusions for keywords it cannot add; ending the prohibition later does not
create the denied grant. Same-effect type changes and source ability removal
are evaluated in a detached proposal before those exclusions are committed.

## Inputs and outputs

- Inputs: a pinned `GameState`, semantic registry, server-issued action ID,
  capability-scoped choices, and deterministic randomness already represented
  in state/commands.
- Outputs: an accepted transition and events, or a typed rejection with the
  original state preserved.

## Dependencies and invariants

The rules domain may depend on model and rules helpers. It must not depend on
HTTP, WebSockets, server persistence, AI providers, or browser code. A rejected
command is transactional. Legal alternatives are currently payable, hidden
information is projected separately, and state stabilization precedes the next
priority decision.

`turn_step_owner.py` retains the physical active-player identity when that
player leaves during their multiplayer turn, as required by CR 800.4j. Later
steps still occur and priority moves to an active seat, but the departed player
does not perform turn-based actions: in particular, draw-step entry records an
explicit skipped draw instead of submitting an inactive affected player to the
strict draw and replacement owners.

Compiled command emblems can participate in an opponent's actual untap
and draw steps. The untap planner includes eligible permanents from each
live command provider in the existing simultaneous action. The ordinary
draw step uses its existing draw path when there is no additional
participant. A participating emblem adds one typed queued draw after
the active draw, in APNAP order. Replacement and prohibition resolve
through the existing draw coordinator before triggers or priority.

The grouped loyalty result retains each chosen artifact, creature and
land role through ordinary target revalidation. It deduplicates the
surviving objects within each tap or untap instruction and determines
the destination group by current control. The final life gain remains
part of the same resolution.

An own-main landfall grant adds a combat after the current main phase and
schedules an ordinary delayed untap trigger at the beginning of that exact
combat. The turn-step owner takes the most recently granted phases first,
resumes natural combat after precombat-main grants, and proceeds to ending
after postcombat-main grants. The existing combat-origin queue runs after
the combat that created it before the scheduler resumes main-phase grants.

The controlled declared-attacker spell untaps the current controlled
creatures whose exact incarnations declared an attack this turn. The
same simultaneous tap-state owner applies existing stun replacements.
Only the resolving controller's own main phase adds the ordered combat
and main pair. The paid Freerunning route uses committed combat damage
and shares the ordinary spell's result.

A first-attack extra-combat trigger qualifies a source's actual declaration
through its current-turn history and logical incarnation. Resolution untaps the
trigger controller's current creatures and queues one combat immediately after
the current combat. The ability continues to resolve if the source leaves.

A first-attack trigger can also require the original creature to be attacking
a player with the highest life total. It checks direct player attack at
declaration and current attack membership and all active life totals as it
starts to resolve. The current attacking set untaps through its ordinary
replacements before the phase owner queues the additional combat.
Dethrone keeps its declaration-time qualification.


A loyalty activation can draw privately and schedule one untargeted land
untap at the next actual end step. The delayed trigger retains the original
source and follows ordinary priority and stack placement. Its resolving
controller chooses up to two current lands through the fixed land-untap
choice, including lands controlled by an opponent. The same choice owns
untap revalidation and the simultaneous result.

A live attack-count anthem reads each recipient's committed declarations by
logical incarnation. Current creature type and controller determine who gets
the power bonus. A creature put onto the battlefield attacking has no
declaration to count.

A two-zone subtype anthem evaluates its battlefield and graveyard terms
against the source's current controller. The battlefield query includes
qualifying noncreature permanents. The graveyard query includes physical
cards. Its receiver union applies the resulting layer-7c modifier once per
recipient, including an artifact creature that has the other subtype.

Fixed characteristic results and ordinary declaration prohibitions can expire
at the resolving controller's next eligible turn. The continuous-effect
journal records that controller when the result resolves. The turn owner
uses extra-turn order, physical seat rotation, and whole-turn skips to locate
the first eligible boundary for both journaled effects and goad. After
departure, the expiry slots stay internal to the scheduler and the public
queue shows turns surviving players can take. The departure marker in Game
Record v3 pins goad expiry at the turn the departed goader would have taken.
Earlier records retain their original schedule and journal representation.

`CommanderEngine.apnap_order` rotates the physical seat order from the retained
turn anchor before omitting departed players. During a departed player's
continuing turn, the next surviving seat is first in APNAP order; that successor
does not become the turn's active-player identity. The priority model owns this
shared ordering contract for both live decisions and continuation validation.
State-based replacement frames retain physical seats and live participants
separately from the turn anchor. Their decoder requires the batch's participant
order to match that context, and resume compares the context and public frame
with current state before committing any replacement. The closed legacy frame
form retains its live-anchor requirement and current-state validation.

`turn_priority_owner.py` clears the successive-pass round when the priority
holder confirms a concession. The existing player-departure owner transfers
priority to the next remaining player. That player receives a fresh usable
window over the changed game, including when turn order wraps to a player who
passed before the concession. Unconfirmed and unauthorized concessions remain
transactional rejections.

When state-based choices interrupt the priority grant after resolution,
the turn owner retains the pending grant through those choices. On resume,
the rules engine grants priority from the completed resolution without
entering the step a second time. The optional v3 provenance marker preserves
the legacy behavior of earlier records.
After ordinary resolution, the turn owner can grant priority using the
completed state-based scan. If that scan still has deathtouch markers to
consume, triggers to place, or trigger targets to process, the follow-up
check runs before priority is granted.

The priority pump credits passes from a completed round against its default
transition limit when resolving the top item reduces the stack depth. Empty
rounds and rounds that replenish the stack spend the default allowance.
Each seat still receives its normal priority window, and decisions and holds
still interrupt automatic play. An explicit transition limit counts every
pump iteration.

Controller-relative win and loss restrictions read trusted abilities from the
current battlefield after layer-six grants and removals. An attached grant
follows the equipped creature's controller. The state-based loss check and
explicit loss effects consult the same restrictions. A protected empty-library
draw is handled at its state-based check, so a later loss needs a fresh attempt.
Concession and the victory of the last remaining player follow CR 104.3a and
104.2a. A supported upkeep win checks the trigger controller's life total,
hand size, creature count, battlefield artifact count, or ten controlled
Treasure permanents when triggering and at resolution. The Treasure condition
reads the current artifact subtype and counts token and nontoken permanents.
The hand predicate reads only the count. Exact life and hand thresholds check
both bounds, and current win restrictions still apply.
A source-counter upkeep win reads the original permanent at both checks. A
committed departure preserves its final count for the original ability and any
copy. The resolving stack controller receives the outcome.
An unconditional self-attack outcome can compare the original attacker's total
counters and the resolving controller's hand size at resolution. Its trigger
retains the final counter total if that attacker departs. A fixed maximum hand
size of twenty uses the existing timestamp ordering at cleanup.

Turn-limited outcome protection is recorded against the resolving controller
and ends at cleanup. Its damage replacement caps the life-loss result while
the controller starts at one or more life. Damage history, commander damage,
and lifelink use the amount actually dealt. Other life loss and concession
follow their ordinary rules. The resolved opponent restriction lasts through
cleanup even if the original controller leaves the game.

The priority owner also restores priority after casting, activation, mana
activation, land entry, and other special actions have stabilized. Paying a
player's full remaining life is legal; if that payment eliminates the actor,
priority goes to the next surviving player in turn order with an empty pass
round (CR 118.3b and 800.4a). A surviving actor retains the current priority
epoch so reversible mana activations remain in the same window. Pending
stabilization choices and game completion prevent priority restoration.

A typed effect that ends the turn exiles the current stack and closes any
pending spell-resolution ledger entries. The turn-step owner completes the
state-based check before entering cleanup. An exiled commander’s choice can
suspend that boundary and resumes it on completion or after reconnect. The
normal cleanup owner handles discard, damage, and end-of-turn expiry.

The turn-step owner gives each inserted end step a turn-local identity. A new
insertion goes directly after the current end step and ahead of any earlier
insertions still pending there. Each actual end step opens the ordinary
priority and trigger window and uses the normal mana boundary. Cleanup follows
the final end step. The insertion ledger is recorded only after an effect
schedules a step, so ordinary saved turns keep their existing state format.

When every remaining player loses simultaneously, final departure removes the
last player's owned objects without requesting ordinary zone replacement or
APNAP choices: outside the game is not a zone (CR 104.4a and 400.11). The
existing replacement-aware removal path remains in use while any player
survives. Public knowledge and previously hidden identity retain their existing
boundaries, and the replacement snapshot model still requires a nonempty APNAP
order for ordinary transitions.

## Casting, activation, and action offers

An explicit target-player game loss uses the announced player and rechecks
their legality on resolution. The outcome owner applies current loss
prohibitions and settles the affected player through multiplayer rules.

A live battlefield ability can give its controller's instant and sorcery
spells split second. The existing stack restriction reads the current spell
controller, its as-cast type, and the source's current ability. It applies to
spell copies as well as physical spells. Mana abilities and eligible special
actions remain available through their ordinary owners.

The battlefield static casting query verifies pinned source rows and opens
full records for matching programs. The current copiable identity, face, and
required layer-six components determine which rules apply.

`rules/action_catalog.py` composes executable offers from the same pure casting
and activation queries used during command validation. Each offer contains a
canonical proposal fingerprint and an expiry revision. Execution accepts the
offer only while its source, cost, target, timing, and payability facts remain
equivalent, then commits through `rules/casting/commit.py` or
`rules/activation/commit.py`. Stale offers fail before mutation.

An Equipment can observe a nonmana activation of its attached creature after
the activation costs commit. The event compares the exact activated
incarnation with the current reciprocal attachment. The Equipment's
controller copies the recorded ability, retaining its X and modes and using
the ordinary rules for choosing new targets for the copy.

For a modal double-faced card, offer construction and command validation derive
the same spell-program key from the selected front face name. A typed land-face
program cannot authorize an unsupported spell face, and a trusted spell target
schema cannot disappear from its advertised offer.

An assembled spell text plan declares one combined set of targets. Each body
keeps its original target relations, and each selected mode keeps its own target
positions. Stack resolution binds instructions against those saved groups using
the same physical spell and controller throughout. The complete spell determines
whether all announced targets are illegal. A surviving spell skips instructions
whose required target is gone and resolves the independent instructions in order.

Splice uses source-pinned hand descriptors and a private ordered choice before
the ordinary cast commits. Each offered addition has a current price and
complete target assignment available. Acceptance rechecks the hand incarnations
and combines their fixed prices before the ordinary cost modifiers. The cast
reveals the chosen cards during its atomic announcement. Later copies retain the
already announced text and targeting source through the standard copy owners.

Color-qualified casting prices query the current controlled creature. A
combined color tap and fixed zone price reads the proposed tap before offering
the later payment. The same creature can pay both when it still qualifies after
the tap. The return owner routes it to its owner's hand.

`abilities.py` generically lowers represented colon abilities, the supported
Craft reminder grammar, and typed activation-usage limits for
printed Exhaust and ordinary once-only abilities. `activation_usage.py` is the single owner for the
usage journal: the use persists across turns, control changes, and phasing for
the same object, and the ordinary zone-change reset clears it for the new
object. Offer and commit share the same typed verdict; a commit postcondition
fails the whole transaction if the limit was not consumed. Usage-limited mana
abilities require explicit activation and are excluded from reversible
tap-mana and automatic-payment paths. Effects that permit another Exhaust use
remain unsupported. CardPrograms may grant an activated ability through a
serialized descriptor; historical card-named markers are interpreted only by
the Game Record v3 compatibility adapter.

Conjunctive activation instructions share the same current timing, predicate
and usage verdict at offer and commit. Conditions apply before payment;
sacrificing a qualifying land, exiling graveyard cards or removing the source
as a cost does not make a paid ability recheck those activation instructions
at resolution. A rejected command never consumes the allowance. Ordinary
once-per-object state is separate from Exhaust and once-per-turn state.
`rules/activation/public_state_conditions.py` delegates version-two predicates
to shared public-state evaluation at offer and acceptance, before payment. It
requests complete current object and quantity views for legality, including
layer-6 keywords and layer-7 numeric values; existing static readers retain
their cycle-safe layer-5 defaults. Required unavailable object facts remain
unresolved. Counter removal, source departure or another condition change after
legal payment does not cancel the queued result. Conditional fixed mana and
automatic payment consume the same predicate verdict.

`rules/activation/turn_event_conditions.py` reads canonical current-turn cast
and life-loss events. A countered spell was still cast; an ordinary copy was
not. Non-damage life loss qualifies, while life gain, own loss and prevented
damage do not. Missing or stale history fails closed. Descriptor-owned runtime
requirements independently require the new usage and history capabilities.

First life loss on the active player's own turn uses the existing positive-loss\njournal before the committed payment, life change, or damage result. The\nresult retains that eligibility through deferred publication. A simultaneous\ngain can offset the life total while the loss still qualifies. The same turn\njournal covers losses that occurred before a triggered ability became present.\n\nThe compiler now attaches the complete closed activated-ability value to the
source-pinned CardProgram through `activation.catalog.pinned.v1`. Runtime
discovery consumes that catalog, rule-derived basic-land-type abilities, typed
layer-6 grants, and typed token characteristics; it does not reinterpret Oracle
prose. Copy effects preserve the catalog, ability-removal effects remove it,
and a text-changing effect clears descriptors compiled from the replaced text.
Intrinsic basic-land mana abilities materialize from the current land types
after layer 4 within characteristic evaluation. Later ability removal can
remove them while the land keeps those types, and later layer-6 grants remain
distinct. Offers, direct activation, and automatic payment consume the surviving
typed abilities. Ending a removal restores the intrinsic abilities on the next
evaluation without changing the land's types.
Reusing a characteristic state rebuilds only intrinsic descriptors previously
created by that evaluator, before applying ability removal again. This private
provenance stays out of snapshots; caller-supplied reserved intrinsic IDs still
reject rather than masquerading as derived abilities.

Fixed additive basic land types use a typed layer-4 component with global,
controller-land, or current attached-land scope. One basic type or every basic
type adds its subtypes while preserving printed abilities, other types,
supertypes, and names. A source's later ability removal does not undo an already
applied type effect; removing that source or its attachment ends the effect.
Type setting and its printed-ability loss use a separate contract.
Fixed basic-land-type setting replaces land subtypes and removes printed and
copiable abilities in layer 4. Other card types, nonland subtypes, supertypes,
names, colors, and stats remain unless another instruction changes them. Later
ability grants stay separate, and intrinsic mana derives from the new types
before layer-6 removal. Negative supertype queries distinguish nonbasic lands
from lands with a basic subtype. Prospective entry applies this same ability
presence boundary before printed entry replacements and triggers are collected.
A fixed named colorless land token can enter tapped with every basic land
subtype. The token is nonbasic. Its current subtypes provide the ordinary
intrinsic mana abilities. Token quantity replacements apply to the fixed
definition before each created token enters.

Fixed global setters may select one current basic land subtype. Their
applicability uses the characteristics produced by earlier type effects. A
pure per-object dependency pass orders a type setter before a basic-subtype
predicate whose applicability it changes, respecting relation and locked-object
identity. Existing explicit dependencies and cycle timestamp fallback remain
authoritative; the pass does not create a general Oracle dependency parser.

A resolving target-land instruction may ask its controller to choose one of
the five basic land types. The choice pins the original land incarnation and
delegates to the same layer-four setting operation in a resolution-created
continuous effect through cleanup. It preserves other card types, nonland
subtypes, supertypes, name and counters while replacing land subtypes and
printed abilities; later granted abilities remain separate. The activated
ability survives departure of its source. A wholly illegal target prevents
the choice and subsequent instructions.

A fixed land-type change may stay on one battlefield incarnation through its
current controller's next actual untap. The continuous-effect journal follows
control changes. A skipped step leaves the effect in place. An actual untap
ends it before phasing or untap selection, and leaving the battlefield clears
the original effect.

A fixed land-type setting keyed to the source's battlefield departure locks
the original land and source incarnations. It survives the source phasing
and ends when either locked object leaves. If the original source has
already departed at resolution, the setting persists for the affected
land's battlefield incarnation.

The bounded enchanted-permanent conversion sets the affected object to a
colorless Forest land. It replaces old card types and subtypes in layer 4,
applies the existing basic-type printed-ability rule, and removes colors in
layer 5. Name, control, ownership and supertypes remain. Later ability grants
still apply. An affected Aura becomes unattached while remaining a land;
restoring its Aura type lets the ordinary attachment state-based rule act.
Source removal restores the prior characteristics without a gameplay cache.

Unconditional static land animation uses the existing fixed public setting
component. A complete fixed P/T sentence may select all lands or one current
basic land subtype, add Creature while retaining prior types and abilities,
and set a fixed base P/T in layer 7b. An explicit color word applies in layer 5;
otherwise the effect preserves colors. Membership remains live for entering
lands and subtype changes. Counters and ordinary modifiers apply after the
base setting. Existing control history governs attack and tap-symbol legality,
and existing World-rule timestamps remain authoritative.

Fixed settings can select designated commander creatures owned or controlled
by the source's controller through the existing public query binder. Target
ownership and control remain distinct, and noncreature commanders and ordinary
creatures do not match that subject. General ownership predicates remain outside
the setting grammar. Type additions and base P/T settings retain their separate
layers, with counters applied afterward.

Fixed settings declare their earliest source-participation layer from the
validated modifier. Type-producing settings participate from layer 4, color
settings from layer 5, and later-only settings retain the conservative layer-6
boundary. The existing component registry owns that descriptor query; no
second layer or component registry is introduced. Conditional animation,
chosen or variable P/T, unsupported subtypes and unowned result siblings
remain outside this production.

Qualified creature-subtype additions preserve all earlier creature types and
other subtype families, card types, colors, supertypes and counters. A single
effect beginning with that layer-four addition continues into its later base
stat setting after source ability loss in layer six. Timestamp order still
governs competing base settings. A combined layer-six keyword/stat effect can
similarly continue once started, while a later-only stat anthem requires its
source ability to remain present. Separate giver-owned combat rules end when
their source ability is removed.

Player-attached fixed characteristics bind the current reciprocal player
attachment to a live creature query. The Aura controller stays independent.
The closed scope optionally excludes legendary creatures and reuses the
existing modifier and layer owners. Creature-subtype removal preserves other
subtype families and applies after Changeling's characteristic definition.
Prospective entry uses the same scope before as-entry abilities and enter
triggers are considered. Counters and ordinary modifiers apply after base P/T.

An equipped creature's base stat pair can use the Equipment controller's
current signed life total. The setting uses the reciprocal attachment and
its existing timestamp in layer 7b. Independent modifications stay in layer
7c, and state-based actions use the updated toughness and marked damage.

An attack trigger can ask its controller to tap a subset of current permanents
of a fixed subtype. The set is chosen at resolution. Its size determines the
temporary power increase and damage to the declared player or planeswalker.
The damage uses the source's retained facts after it leaves.

Player-attached attack requirements stay on the current giver and use the
ordinary maximum-satisfaction solver. Receiver ability loss leaves the rule
applicable, while attack restrictions, optional costs and defender choice keep
their existing authority. Bare and compound attached declaration restrictions
and source-owned activation prohibitions use the same giver-presence boundary.
Granted keywords retain their ordinary removable-ability behavior.

Layer-six keyword qualifications depend on independent effects that change a
tested keyword's presence or absence. The shared dependency owner orders those
changes before evaluating the query; ordinary dependency cycles retain their
timestamp fallback. Disjoint absent-keyword grants add ordinary keywords
through the existing grant owner and retain current giver eligibility. A later
Flying grant removes an object from a no-Flying selector; ability removal can
make it eligible before the Reach grant applies.

Bound static declaration rules project current giver-owned instructions onto
real receiver anchors for the existing attack and block owners. Giver identity
and receiver anchor stay distinct; counters, current characteristics, control,
phasing and public giver conditions determine membership at declaration time.
Receiver ability loss does not erase these rules. The query is a pure read and
shares completed characteristic results only within that read. Existing
maximum-satisfaction, optional costs and defender choice remain authoritative.
A current-power criterion can apply a one-blocker maximum to controlled
attackers. The block solver also evaluates minimum-count restrictions such
as menace. Later membership changes do not remove blockers from an already completed
declaration.

The catalog unifies discovery for ordinary Crew, Cycling, fixed Typecycling,
fixed counter-keyword activations, and represented mana abilities without
replacing those families' specialized execution owners or capability closure.
Fixed Typecycling is limited to Basic land, one basic land subtype, artifact
land, Wizard, and Sliver queries with ordinary fixed mana costs. It shares the
source-discard activation owner with Cycling and the actor-private restrictive
search owner with other semantic searches. Two through four complete printed
Typecycling siblings on one Oracle line retain separate source spans, program
keys, costs, queries, and activation offers. Each descriptor uses its line's
legacy `abN` identity plus a bounded `:typecycling-instance:N` suffix; ordinary
single-ability descriptors retain their existing identity and codec. A malformed
sibling prevents exact admission of the line. Dual-type queries, variable, nonmana,
granted, and ability-presence queries such as Affinitycycling remain
fail-closed. Current games cannot use the isolated Game Record v3 compatibility
parser. Discard-self and exile-self activation costs use the same destination-
replacement continuation as casting costs: a competing choice rolls the
complete priority action back, keeps the continuation private to the affected
activator, and resumes the exact source-pinned action before stack placement.

An explicit public battlefield activation permission belongs to the trusted
result program. Offer discovery and command submission both check the live
source, its effective ability, and the declared timing. The activating player
chooses targets, pays costs, and controls the stack ability. The source keeps
its current controller. Sorcery timing uses the activating player's turn.

Exactly one fixed positive named-counter removal from the current battlefield
source is also part of the pinned catalog. Offer and commit read the same
public counter state, pin the source incarnation, and pay through the canonical
exact counter-removal transaction before stack placement or immediate mana
production. Version 1 retains one fixed counter name. Variable, all, repeated,
nonbattlefield and granted forms remain fail closed in this source-local owner.

A tap activation can draw and discard before checking the current graveyard
count. A qualifying original source uses its linked transformed return under
its owner's control. A targeted loyalty permission applies to the selected
graveyard incarnation for the current turn. A paid cast using that permission
carries the graveyard-to-exile rider on that exact spell.

An upkeep instruction can choose a counter branch from the current power of its
original battlefield source. Doubling uses normal counter placement. The other
branch leaves one counter and schedules life gain only for the committed removal
count. A later incarnation cannot receive either instruction.

Activated-cost parsing can split one complete fixed source-counter removal
followed by an unambiguous “and sacrifice it” conjunction after validating the
counter clause through the existing owner. The original cost text is retained.
Both typed costs keep ordinary availability, exact payment and same-source
identity; source departure precedes resolution and never refunds a countered
ability. Other antecedents, variable counts and unparsed tails remain residual.

A fixed selected-counter price chooses one creature the activating player
currently controls. The supported forms remove one +1/+1 counter, or remove
one -1/-1 counter with a single black-or-green hybrid mana price. The offer
and payment share the same public candidate query, and the counter removal
pins the chosen incarnation. The activating creature, a tapped creature or
a foreign-owned creature can pay if it is currently controlled and has the
required counter. The source can also pay a separate tap cost when present.
This selection creates no target. During hybrid payment the player can
activate mana abilities before removing the counter, and mana
procurement keeps the selected creature available for payment. The cost is
committed atomically. Other counter kinds, amounts, mixed prices, selectable
payment groups and granted forms remain residual until their own contracts
are represented.

Fixed Blight activation prices choose one currently controlled creature that
can receive the full fixed number of -1/-1 counters. This is a cost selection
with no target. The source may pay both its tap and Blight costs, and low
toughness does not disqualify a payer. Mana affordability and payment keep the
selected creature available for Blight. The counter placement owner distinguishes
an absolute prohibition from an applicable replacement of a legal cost.
Competing replacements suspend the ordinary activation transaction with a
private, incarnation-bound choice before any payment or stack mutation commits.

A casting price of fixed Blight or fixed generic mana uses the same binary
additional cost group as other mandatory alternatives. Each branch carries
the printed mana price and its own legal payment options. A Blight casting
continuation retains the announced branch, amount, and payer incarnation
through prior mana replacements and any later counter replacement choice.

Assist locks the casting proposal before inviting one authenticated helper.
The helper chooses mana activations first, then the caster chooses their own.
After both windows the helper selects a generic contribution and the caster
pays the remainder. Stored mana plans replay in order through the same
casting transaction, so an unpayable remainder commits neither the spell nor
partial resources. Mana payment history retains the actual payer of each part.
Each mana step shares current characteristic reads while validating its mode
and selected payment. That frame closes before input mana is spent or the
step changes the game state.

A resolving paid graveyard cast can retain its original semantic choice
while Assist uses those two mana windows. The saved frame binds the parent
stack object, announced cast, and intended payer. The caster's any-type
permission stays attached to that payment. An insufficient contribution
reopens the original optional cast. A completed payment commits the spell
and its departure replacement before resuming the parent instruction.


A one-generic tap filter can produce one mana of each of two distinct
colors for planeswalker spells. The ordinary activation and in-cast
mana plan share the same fixed output pairs and the source's tap
reservation. Payment uses the activation's own context. Each resulting
mana unit carries the ordinary planeswalker spell restriction.

Version-2 source-counter costs represent exactly one or two counters of any
present kinds. The source-scoped form lists every legal distribution, including
two different counter kinds, with human-readable labels and incarnation-bound
choice IDs. Commit resolves that same current distribution and removes its
exact total through the existing owner. Removing negative, keyword or stun
counters updates ordinary characteristics without inventing an untap. Hybrid
mana and sorcery timing keep their own authority. The version-1 wire remains
unchanged; variable amounts, all counters and other payment objects are outside
this source-only grammar.

Source color-protection choices reuse the same resolution choice and the
existing version-7 temporary ability bundle. Each of the five color branches
contains one typed ProtectionSpec fragment for the exact source incarnation.
The locked ability controller chooses after costs; control changes preserve
that actor, and blink cannot transfer the grant. Ordinary targeting, damage,
blocking, Aura/Equipment state-based checks and cleanup consume the existing
protection and layer-six owners. The source ordinary-keyword reader continues
to own its unversioned leaves; versioned protection bundles have their own
complete minimum-dependency validation. Mixed qualities and unsupported
sibling costs remain residual.

Fixed single-color source protection emits the same typed bundle directly.
Ordinary mana or server-random discard activation costs precede the stack
result. The grant adds protection while retaining other printed abilities,
follows the original zone object across control changes, and does not follow
a blinked incarnation. Existing protection, Aura stabilization and cleanup
owners consume the result without introducing a resolution choice.

An end-of-turn grant of ordinary abilities and protection from each color
locks in the resolving controller's current creatures. The layer-six effect
records five independent typed color protections on those incarnations. A
later entrant gains neither result, and cleanup expires both together. The
grant uses the ordinary protection rules for targeting, attachments, damage
and blocking (CR 611.2c and CR 702.16b–h).

Each-creature damage to its controller prepares one simultaneous damage
batch. Every selected current creature supplies its own source snapshot
and deals one damage to its current controller, including creatures with
zero power. The resolving spell does not replace those dealers. Ordinary
prevention, lifelink, and state actions consume the same batch.

Rounded-up half prevention reads the current amount of each damage event
when chosen. Its live recipient scope includes the static source's
controller and permanents that player controls. Competing effects use the
ordinary affected-player choice, and unpreventable damage retains its amount.

A live public static ability can make combat damage unpreventable for all
players. The current permission snapshot uses the combat flag on each damage
proposal. Noncombat damage keeps ordinary prevention. Prevention effects
still apply once for additional results, unprevented shield amounts stay
available, and redirection can still change the damage recipient.

The next-turn opponent attack rule queries current creature control at
each declaration. It contributes two solver requirements for each
matching creature, one to attack if able and one to attack an eligible
player other than the effect controller if able. It covers later entries,
retains the controller of the resolving ability, and expires at the start
of that player's next turn. Unaffordable attack costs and other declaration
constraints remain with the ordinary solver.

The player-creature damage group bound to a source's combat damage uses the
damaged seat and positive amount from that committed occurrence. At resolution
it queries the creatures that seat currently controls. The original source
deals the amount to each creature in one noncombat batch, using its current
or last known characteristics and ordinary damage replacement rules.

A declaration price can count the source controller's current enchantments.
The attack solver quotes that generic mana amount for each selected creature
attacking the source controller or one of that player's planeswalkers. The
same count and defender query govern offers and accepted declarations.

A beginning-of-combat ability can derive the amount of its haste and stat
result from one revalidated target creature. The scalar owner reads current
power once and uses zero for a negative modifier amount. The existing
characteristic transaction grants haste and locks both stat modifiers on
the same target incarnation until cleanup.

An upkeep counter-payment ability collects one optional controlled-creature
choice from each player in APNAP order. Later players see earlier public
choices. The counter owner applies one simultaneous replaceable batch, with
each accepting player recorded as the placer of their creature's counters.
The accepting opponents cannot attack the trigger controller or planeswalkers
that controller currently controls until that controller's next turn.
The rule reads the accepting seats even when placement replacements change
the counter count. Attack offers and declarations share the same restriction.

The chosen-creature attack rule holds a targeted opponent's public selection
by battlefield incarnation. On that player's next actual turn, the ordinary
declaration solver restricts the eligible set and requires its members to
attack each combat if able. The delayed trigger for that turn's end step
reads committed attack history for the retained incarnations. It destroys
the remaining chosen permanents that never attacked in that turn.

A mana-value destruction set can use the players its original source
incarnation actually damaged in combat this turn. It reads the committed
damage history at resolution and applies the announced X to nonland
permanents those players currently control. The members form one untargeted
destruction batch with the ordinary replacement continuation.

The same-player artifact ability prepares an ordinary sacrifice and return
in one movement batch. The battlefield artifact's current controller must
own the selected graveyard card. If either original target is illegal,
neither movement occurs. The sacrifice retains the first artifact's
owner's graveyard destination, and the graveyard card enters for the
player who controlled the first artifact.

A modal entry trigger can offer zero or one artifact target in one mode
and require an artifact sacrifice during resolution in another. Choosing
the sacrifice mode does not declare a target. The trigger controller must
choose one available controlled artifact. Paying applies two +1/+1
counters to the source's original battlefield object if it remains there.

A tap activation can choose a controlled creature using its current
power. Resolution revalidates the original target before applying one
layer-six effect with trample and a separately bound source-combat-damage
draw trigger. The grant follows that battlefield incarnation through control
or power changes until cleanup. The creature's controller at the damage
event controls the resulting draw trigger.

An untap can precede a temporary grant of hexproof, reach, and a triggered
ability. The grant remains available when a stun counter replaces the untap.
An actual tap then lets that creature's controller choose up to one creature.
The original source deals damage using its current or last-known power.

A temporary self-death grant can return the committed physical cards
under their owners' control, tapped. Each returned creature receives a
Wicked Role controlled by the trigger controller. A card that remains
outside the battlefield or returns without the creature type receives
no Role. The return is committed before the token owner chooses any
replacement order. The Role batch carries each returned creature's
exact identity into one token creation event. It keeps additional
ordinary tokens from replacement effects in that same event and
orders repeated Roles without changing their attachments. Resuming
any of these choices leaves the physical return committed.

A fixed reanimation spell can announce two distinct creature cards in
its controller's graveyard and require a creature sacrifice during
resolution. The ordinary target check stops the whole spell when both
targets become illegal. If either remains legal and the resolving player
can pay the sacrifice, the surviving cards enter tapped in one batch.

Random own-graveyard returns reuse public object-query facts and the canonical
simultaneous zone-transition port. Their immutable intent retains the resolving
controller, closed eligibility predicate, count and stack instruction identity.
The keyed selector belongs to the rules layer; semantic handlers only validate
and lower the instruction. All replacement choices finish before movement, so
reload or rejected choices cannot select a different subset. Returned public
cards remain known in hand, while unrelated hidden cards retain their projection.

Fixed source keyword choices compose the existing scalar option choice with
the source-incarnation characteristic owner. The ability controller chooses
one printed ordinary keyword during resolution, even if control of its source
has changed. Existing sacrifice, other-creature tap, counter and mana costs
remain paid. Departure or blink cannot transfer the effect to another
incarnation. An optional fixed P/T prefix runs once before the choice;
state-based actions wait until resolution completes. Both components expire
through the existing duration owner. Grammar admission, normal registration
and minimum runtime dependencies validate the same complete branch set.
Mixed protection choices, variable quantities and other choosers remain residual.

Ordinary two-arm activation prices use that same immutable option model when
both printed arms have the same source-tap resource. The compiler retains each
complete mana vector and the original cost text. Offer and commit apply current
generic increases to each arm and pay only the selected arm, with one source
tap. The runtime dependency reader validates option descriptors and requires
their existing mana-cost authority. Distinct nonmana resources, variable prices
and independently unsupported results remain residual.

Fixed complex activation mana costs remain inside that same catalog and action
path. One typed option records the selected colored-hybrid or two-brid vector,
the selected Phyrexian life alternative, and any required snow-mana count.
Mana production records a compact provenance lot only when the source is Snow
or the mana has a spending restriction; a unit carrying both facts stays in
one lot. Offer and commit therefore agree on current mana, life, Snow-source,
and restriction payability, and a stale option rejects before source tap, mana
spend, life payment, or stack placement. The lot journal is authoritative
checkpoint state but is not projected as mana-source identity.

An optional fixed hybrid price during resolution uses the same canonical mana
alternatives. The resolving controller can decline or select an affordable
equivalent. The payment owner revalidates that choice before the mana owner
spends it and the previously bound effect continues.

Ordinary announced activation X uses that catalog and the same proposal and
payment path. `activation_x.py` validates the optional symbol count;
`rules/activation/x_costs.py` prices each symbol at the explicit nonnegative
integer chosen by the authenticated activator, before existing generic
reductions. Source-tap costs reserve the source from its own mana payment.
Offers advertise the numeric choice, and acceptance rechecks the chosen price.
The canonical `StackItem.x_value` retains each activation's independent value
through source departure, save/load and replay; existing result owners consume
it. Non-X descriptors and records preserve the field's historical absence.
The typed target-cardinality owner also binds homogeneous exact or up-to X
targets before shared target legality, retaining the same X on the stack.
Text-defined or restricted X, unrepresented target roles and nonordinary or
nonmana X costs remain outside this boundary. Activated-ability copying has
no represented owner and gains no execution path here.

Unrestricted “any number” target sets use a separate version of the same typed
cardinality descriptor. Casting, activation, and trigger target selection bind
its maximum from the authoritative finite object universe; zero remains legal.
The existing target-plan owner enforces predicates and distinct selections,
then revalidates each original incarnation at resolution. Homogeneous zone,
tap-state, counter-placement, and fixed temporary characteristic results reuse their existing
mutation owners. Their selected-count amount reads the original target groups,
so partial target loss cannot change an already chosen count.

Quantified counter results project their target predicates to the scalar counter
owner and submit one identity-pinned batch through `counter_placement_targets`.
A fixed amount applies independently to each legal target. Named doubling reads
each target's current amount before quantity replacements, omits zero placements,
and uses the existing counter transaction. Pending choices seal the whole named
quantity input set; an external quantity or incarnation change rejects the
choice before any placement. Replacement ownership remains per affected object,
while target selection and Strive pricing retain the original chosen roles.

All-kind counter doubling uses that same counter transaction after snapshotting
all positive kinds on each selected legal permanent. Each request places the
original count again, before quantity replacements. Its closed intent mode
requires no counter name, and the ordinary named/integer intent forms retain
their existing representations. Full counter maps are sealed during pending
replacement choices. Reflexive child target schemas and ordinary schema
overrides pass through the same cardinality binder before both offers and
resolution revalidation.

`rules/casting/target_count_costs.py` prices mandatory fixed mana for every
chosen target beyond a source-defined threshold. It adds the full colored and
generic vector before taxes and reductions and seals the source contract again
at commitment. Base mana waivers retain this additional price. Offer witnesses
group candidates by their tax signatures and target count without enumerating
every possible target subset. Public cost rows include the count, tax sources,
and final mana vector; the client displays the matching payable row. Copies
retain their chosen roles and use the existing copy-target authority without
paying another casting price.

Static generic activation-cost modifiers use the existing cost-component
registry. `rules/activation/cost_modifiers.py` reads only current trusted
sources, faces, controllers, attachments and public source types. It looks up
potential providers by their current copiable Oracle identity. Other pinned
cards still need a catalog row. The lookup reuses the current read frame's
card row and decodes full records for candidate providers.
`rules/activation/pricing.py` shares their prices across availability, offers,
proposals and pre-payment validation. The chosen X enters the base price
before taxes and reductions. Minimum-one restrictions belong to each effect;
colored, colorless and snow obligations count toward the minimum, and an
already-zero cost stays zero. Distinct legal reduction-order prices remain
selectable. The paid total locks before payment changes its sources.

Fixed controller modifiers can select Equip or Cycling abilities. Equip uses
the existing built-in Equip identity. Cycling and Typecycling compare the
selected activation against a trusted registered Cycling descriptor, with its
exact bound semantic key; a similar discard-and-draw activation is not enough.
The selector adds no ability fields and does not inspect live Oracle text.
Generic reduction may reach zero while colored, colorless, discard and other
nonmana obligations remain. Other controllers and unrelated activations keep
their original prices, and current source loss revalidates an offered discount
before any cost is paid. The target-dependent modifier version adds one typed
current source, attachment or public-query target subject. Each source applies
once to the announced target set, even when several or repeated targets match.
The historical flat modifier payload stays unchanged.
The other-Equipment subject compares the provider and activated Equipment
by current physical identity. A reduction applies to the activator’s
Equip ability on a distinct Equipment and keeps the ordinary generic
mana, quote, payment, and replay owners.

The shared selection owner constructs target-cost witnesses from canonical
candidate maps and target-group constraints. Equivalent references retain cost,
group membership, owner and controller distinctions, with enough representatives
for distinct-target requirements. Affordable witnesses restrict public target
projection. Actual proposals and pre-payment checks use the validated targets,
including when selecting a hybrid, Phyrexian or snow payment option. A price
offered for another target set cannot pay a taxed target. Ordinary and Waterbend
availability retain the same canonical mana and assistance owners; the paid
total remains locked before payment changes its sources.

Fixed alternatives retain their life and snow obligations. Power-up supplies
its existing current-entry reduction facts to the same ordered price model,
and Waterbend reservations use the reduced generic amount before selecting
tapped objects. Automatic source/output plans accept only a currently zero
mana price; an explicit activation that pays mana cannot create reversible
mana undo. Unknown modifier qualifiers, variable or colored static reductions,
and unrepresented nonmana adjustments remain residual.

Ordinary printed `Crew N` is compiled once into a source-spanned activated-
ability descriptor. `crew.py` owns the immutable current-characteristic
candidate set and aggregate-power cost plan; activation offers and commits use
that same typed owner. The plan permits creatures with summoning sickness
because Crew does not use their own tap-symbol abilities, excludes the source
even if it is already a creature, counts the signed power of every selected
creature, revalidates each physical and logical identity before tapping, and
permits an empty selection for Crew 0. Resolution adds the Artifact and
Creature types without changing
supertypes and while retaining the source's existing card types and subtypes,
as required for an "artifact creature" result, and binds that layer-4 effect
to the source incarnation that created the stack object. A Vehicle that leaves
and returns is not affected.
The same cost owner applies fixed self-relative power bonuses from the
current abilities of printed creatures and typed token definitions. Crew
bonuses apply to payments for a current Vehicle. The combined Crew and Saddle
ability also contributes to Saddle payments for a current Mount.
The creature's actual power remains available to combat and other rules.
The Crew owner also decodes the historical Game Record v3 Crew syntax.
Crew prohibitions, alternative costs, becomes-crewed triggers, granted or
copied Crew, and effects that crew without activating the ability remain
explicitly unsupported.

Printed fixed `Saddle N` shares the signed-power tap payment with Crew and
uses ordinary sorcery timing. Payment captures the selected creature
incarnations, then resolution designates the original battlefield object.
The designation appears in the public object view and expires at cleanup or
when that object leaves the battlefield. Copiable values are independent of
that designation. A self-attack trigger with the while-saddled qualifier
matches the fact sealed at declaration, so a later zone change preserves the
trigger on the stack.

Fixed entry triggers can saddle the entering Mount or animate the entering
Vehicle through cleanup. Both results bind to the entrant's sealed
incarnation. A later departure of the trigger's source leaves that binding
available while the entrant is still present.

Mandatory fixed nonmana casting costs use source-spanned typed descriptors.
The counter-placement and single-object zone-change families share the ordinary
cast proposal and commit boundary, but retain distinct mutation owners. The
zone-change descriptor closes its operation, origin, destination, choice field,
and immutable object predicate for one discard, sacrifice, exile, or
return-to-owner-hand payment. Hand and graveyard choices are owned private
objects; battlefield choices are phased-in controlled permanents. Offer and
commit use the same current-characteristic query. Commit delegates the physical
move to the replacement-aware zone owner before stack placement, then dispatches
normalized discard, graveyard-departure, or battlefield-departure facts before
the cast event. Historical unversioned discard and sacrifice schemas remain in
an isolated compatibility query outside `CommanderEngine`. Unsupported cost
grammar residualizes the entire spell rather than exposing a cost-free result.

A mandatory whole-zone pair offers both payment orders. After mana payment,
each step reads the complete current set of controlled phased-in permanents
or other owned hand cards. The server moves each set simultaneously. The
casting transaction can suspend for a private replacement choice and replay
each earlier group against its sealed member identities. Either group may
be empty at its payment step.

Mandatory announced-X life, owned-graveyard exile and owned-hand discard costs retain one declared
nonnegative integer across the cost option, proposal, payment and spell result.
The life query bounds X by current life. The zone query requires exactly X
distinct qualifying owned incarnations in the declared zone, excluding the spell itself;
its version-three descriptor carries `count_parameter: "x"` rather than a fixed
count. Existing fixed descriptors retain their serialized shape. A zero payment
needs no objects and is legal. The browser's dependent payment field follows
the declared X, while acceptance and commit revalidate the same typed query.
Reducing the mana price does not change X. Casting without paying the mana cost
forces X to zero when the mana cost contains X; an additional X on a fixed-mana
spell remains chosen and payable. Completed additional payments are not refunded
when the spell is countered. Optional, random, mixed selected groups, alternative
variable prices, and combinations with Convoke, Delve or Improvise remain
outside this announced-X cost family.
Hand discard admits unrestricted, creature and land cards through the existing
private selected-card query. It shares X with the original mana and target
contracts, pays every selected card before resolution, and retains that price
after countering or partial target departure. Earlier destination choices stay
in the ordinary payment journal when a later discard suspends the transaction.

One mandatory random hand-card spell price uses a separate closed descriptor.
The shared offer and acceptance query requires another hand card and exposes
no selected-card input. The existing `rules/casting/additional_zone_costs.py`
owner handles selection for both ordinary selected prices and this automatic
price. After mana payment, the server's stable payment identity selects the
random card, excluding the spell itself. That selection is passed
to the ordinary discard-cost commit owner, including typed discard events and
destination replacement. A suspended payment seals its selected reference;
load and resume validate the same reference without repeating payment or
rerolling the selection. Countering the spell retains the paid cost. Existing
random activation and resolution forms keep their established vocabulary.

A fixed reveal leaf shares the existing alternative additional-cost algebra.
Its hand query excludes the casting spell and pins one other qualifying owned
incarnation. Choosing the fixed mana branch adds that payment before ordinary
total-cost reductions; a free base mana cost still requires the additional
price. Offer, proposal and commit recheck the same current subtype predicate.
The hand-visibility owner discloses only the chosen card without moving it.
That card remains revealed until its spell leaves the stack, including through
resolution, countering or another canonical departure. Overlapping spells
retain their independent reveal durations. Ordinary prior disclosure and
learned identity survive the final duration ending.

Fixed additional tap prices use one identity-pinned reservation over current
untapped controlled permanents. A type union counts each object once, and
worded tap costs can use newly controlled creatures without Haste or targeting.
The offer search reserves those objects before the ordinary mana and payment
owners run; it searches other selections when an early subset would consume a
required mana source. Convoke and Improvise use separate objects, while Delve
retains its graveyard payment and actual remaining mana requirements. Proposal
and post-mana checks reject a changed incarnation, controller, type, phase or
tap state before the canonical tap group commits. Free base prices retain the
mandatory taps; countered spells retain their completed payments.

Fixed Waterbend costs use the same mana solver and canonical tap owner for
casting and battlefield activations. The compiler retains Waterbend's own
generic amount separately from the ordinary total requirements. Each selected
untapped controlled artifact or creature replaces one generic mana, up to that
amount; an artifact creature counts once. Source tap-symbol costs reserve the
source separately, while other newly controlled creatures may help.
The total cost receives ordinary reductions before a Waterbend payment is
selected. An exact payable-subset search leaves required mana sources available.
Both proposal and post-mana checks retain selected physical and logical identity.
The existing mana replacement continuation carries that reservation across
save/load. One normalized `player.waterbent` occurrence is published when the
cost is paid, including an all-mana payment. Countering the spell retains costs.
Optional, linked whether-paid, variable, complex and mixed payment families
remain outside this fixed contract.

Opponent spell costs may depend on the announced target set. A compiled static
component increases generic mana once when a spell targets its source or one or
more commander creatures its controller controls. A public-subject version also
selects fixed current battlefield characteristics or the source's actual
attached incarnation, with an optional spell-type predicate. Its caster relation
uses the modifier controller even when the target has a different controller.
The proposed selected spell face supplies characteristics for a type-qualified
reduction, including an Aura back cast from another zone. Independent components add
their increases, followed by ordinary reductions. Current controller, phasing,
copied abilities and ability removal determine which components apply. The
selected cost option remains fixed while its mana is paid; this is a casting
cost rather than a Ward trigger. Activated abilities and stack copies do not
cast a spell and do not pay this tax.

A new game's Ward mana offer uses the generic cost in the same typed Ward
specification that commits payment. The payer sees Pay when the ordinary mana
owner can fund the cost. Historical checkpoints retain the original Ward offer
when replaying their recorded choice.

The casting offer queries canonical target groups and retains payable target
witnesses for each cost signature. It preserves untaxed choices when another
legal target is too expensive. Optional and modal target choices include a
server-authored price table; choosing several qualifying targets still charges
each source once. The client displays that table and the server recomputes the
actual submitted target set through the same cost and legality owners.
Distinct-target modifiers multiply their fixed generic adjustment by different
chosen references, with a creature mode restricted to current battlefield
creatures and its declared spell domain. Their count-aware witness states keep
different amounts from one source separate. Optional targets, Strive additions
and X values retain the largest supported legal range; a zero-target cheapest
quote cannot hide a legal positive-X cast. Client quote selection compares the
server's signed amounts as well as source identities, so one target count
cannot borrow another count's price or X maximum. Increases precede reductions
and colored payments remain unchanged.
An exact-X quote counts only targets compatible with that paid source
signature. An unaffordable taxed target cannot inflate an untaxed quote's
cardinality. Up-to-X selections retain their independently paid X even when
fewer compatible targets are available.

Granted static characteristic components carry version-three references to
independently closed attached keyword/stat modifiers or fixed public stat
anthems. The layer-6 grant binds its actual effect timestamp. Each surviving
occurrence uses the recipient's current controller and attachment as its source;
duplicate grants remain independent. The existing continuous owner retains
their relative order against printed abilities when Equipment is reattached,
including the Rune of Flight and Colossus Hammer example in CR 613.7a.
Legacy Role components retain their separate identity and collection path.

The legend rule groups current names of present legendary permanents under
one controller. Nameless objects never share a name; display labels do not
supply a rules name. Phased-out permanents do not participate in the group.

An upkeep instruction can copy an enchanted artifact before checking
for eight controlled artifacts with one public rules name. The bound
attachment and prior copiable values use the canonical departure hooks.
The outcome check reads the present battlefield after token creation
and any replacements, including when the copy produces no token.
An ability copy keeps the original attachment reference and uses its own
resolving controller for the token and win check.

Current legend choices use the ordinary scan to find possible conflicts.
The scan and state-based permanent snapshots share a characteristic read
frame. When a conflict is possible, the rules owner reads current abilities
and public permanent characteristics within that frame. The frame closes
before any choice is issued or state-based replacement is prepared. Typed
global and controlled exemptions remove the affected objects before APNAP
choice collection. An exempt token cannot serve as the keep choice for two
matching nontoken legends.
Removing the last applicable exemption restores the conflict at the next
state-based check.

Characteristic reads share completed results within one pure synchronous read
frame. Host, object identity, layer boundary and face/applicability flags
separate its keys. Returned data is copied, prospective identities stay alive
for the frame, and in-progress reads keep their existing recursion behavior.
Plain characteristic payloads use a detached copy that preserves internal
aliases. Typed values keep their normal copy behavior.
Leaving the frame discards the cache, so the next command or mutation reads
current state. One complete priority action catalog shares that same bounded
frame across its pure casting and activation offers, then ends the frame before
accepting a command or paying a cost. The frame shares one read of the active
battlefield casting rules. Each offer still applies those rules to the
proposed spell and caster. The catalog only tries face-down cast methods
printed on eligible card records. Each candidate still goes through the full
compiled method, timing, and payment checks. Existing target-candidate telemetry still
counts discovery work. Intrinsic basic-land mana descriptors are reused by the current subtype, color,
and ability position. The current characteristics still determine which
descriptors apply. The pure legendary-permanent scan and read-only mana-source
discovery share this frame; payment starts after discovery returns. Battle
protector repair reads types through the established layer-5 query edge.
The attacker offer builds its candidate rows from the same declaration domains
that determine legal attackers. Their characteristics share a read frame that
ends before issuing the decision or advancing empty combat.
Ordinary and alternative activation prices query a legendary-creature discount
only when the ability has a nonzero coefficient; ordinary mana abilities retain
their normal price without that unrelated battlefield scan.

Public-value cost modifiers read the current battlefield provider's layered
power or a closed controlled permanent count before payment. Negative power
produces no reduction; an unavailable creature stat fails closed. Current
controller, ability presence, phasing and activation source zone determine
applicability. Generic reductions preserve colored fees and per-effect mana
minima, and the existing transaction locks the price before mana payment.
Public-quantity activation summaries use that same selected price. Boast uses
the validated keyword metadata, declared-attack journal and once-per-turn owner.

Preparation cards have normal permanent characteristics and separate copiable
prepare-spell characteristics. The physical card casts only with its normal
characteristics. An enters-prepared replacement or a resolving source-only
result gives the permanent a noncopiable prepared designation and creates one
linked noncard copy of its inset spell in exile. The source result checks the
original battlefield incarnation and its current copiable spell. The copy owner
allocates the object and the state-based owner retains it while that incarnation
remains present and prepared. Departure or unpreparing ends that exception.

A private combat-damage library choice locks the damaged player's current top
cards. The selecting player sees the full window. The damaged player orders
only the cards actually headed to their graveyard. The selected card moves
first, and its viewer can cast that exact exile incarnation at ordinary timing
and cost with the printed mana flexibility.

Only the prepared permanent's current controller can cast the exile copy, using
ordinary timing, targets and payment. An offer or a failed payment preserves
the designation. The accepted cast unprepares the source after the spell enters
the stack; countering it does not restore preparation. Losing abilities or
becoming a different copy after preparation leaves the existing link intact.
A copy receives the alternative characteristics. Its own entry replacement
or a later instruction can give it prepared status. Token copy exceptions to
its color or base statistics leave the inset spell's values intact.

A copy produced by an exile-cast trigger can receive haste and a recurring
self-sacrifice ability while it is a spell. When that same permanent spell
resolves, its ability effect retains its timestamp on the resulting token.
The grant stays outside the spell's copiable values. Its end-step ability uses
ordinary discovery and can trigger again if an earlier instance was countered.

Phase boundaries preserve the designation, end the old exile copy, and create
a new copy on phasing in. This lifecycle does not admit general phasing actions,
which retain their existing unsupported boundary. Broader prepare or unprepare
instruction grammar remains residual.

Ordinary printed Convoke is a face-pinned typed cast-cost descriptor rather
than live keyword interpretation. `convoke.py` owns the immutable candidate,
contribution, whole-vector payment plan, and deterministic fingerprint;
`rules/casting/costs.py` owns the shared offer and submission query. The plan is
computed after represented total-cost reductions and before mana payment. A
selected creature is excluded from the mana-source plan, then revalidated for
current physical/logical identity, controller, Creature type, color, tap state,
and phasing before the canonical mana and tap owners mutate state. Hybrid,
Phyrexian, snow, broader cost ordering or restriction, payment replacement,
unrepresented grant or removal forms, and rules-text equivalents fail closed.

A current typed battlefield source can grant Convoke, Improvise, or Delve to
the caster's qualifying spell. The shared cost query checks the prospective
spell face and origin. Redundant grants share a single payment choice, and
revalidation after mana abilities protects the atomic cast if a grant is lost.

A resolving next-spell grant keeps its payment kinds on the controller's
current turn window. The next successful cast consumes the whole window even
if the caster pays entirely with mana. Cleanup clears an unused window. When
Convoke and Improvise apply through a typed grant, the cast query allocates
both sets together and validates each selected permanent before committing.

Source-pinned self and battlefield static spell-cost modifiers enter that same
total-cost stage. The selected face or current layer-6 source supplies one
strict typed metric over public effective objects, source counters, party,
color and effective-name counts, mana value, devotion, Domain, life, or the
bounded discard, sacrifice, attack, spell, and Commander-cast histories. The
metric preserves whether opponent thresholds are existential per opponent or
aggregate across all opponents. The casting owner applies increases before its
generic or colored reductions and before payment mechanics.
Offer construction and accepted-command validation call the identical query;
a control, object, or turn-fact change therefore reprices or rejects the stale
action before mutation. Target-dependent prices, open characteristic amounts,
and unjournaled history remain unsupported. This bounded pipeline does not
claim complete CR 601.2f or CR 601.2h payment ordering.

The paid graveyard casting result uses the original revalidated card and
trigger controller while the trigger resolves. Its payment scope carries
the any-type permission into the ordinary cost quote and commit, preserving
the actual mana spent and the graveyard origin. The spell's original owner
and stack incarnation determine its graveyard-to-exile replacement.

The cast hand-refill trigger checks the caster's hand after the ordinary
cast has placed its spell on the stack. The intervening recheck and draw
read the resolving trigger controller's hand, including when the original
spell has already left the stack. A matched-mana-value discard activation
filters ordinary private hand costs by legal stack target, then binds the
exact paid value into ordinary target revalidation. Copies retain the
announced value and choose no additional cost.

## Extension and event participation

The Mill owner creates one positive quantity event per affected player before
selecting any library cards. Current static replacements use the existing
affected-player ordering. Adding four and doubling can produce different amounts
depending on that order, and each qualifying source applies once. The resulting
amount selects the current top cards
for the ordinary simultaneous movement, bounded by library size. The original
count remains authoritative for cost and Dredge eligibility. Draw and Mill
continuations preserve both ordering stages with no extra private projection.

Applied static prevention can place one incarnation counter on the original
source for each qualifying damage source. The counter is independent of
whether damage could be prevented. The state-trigger owner queues its live
threshold once, then exiles only the original incarnation when it resolves.
Loss from a committed battlefield departure uses the last controller.

A declared count can read current battlefield permanents owned by the
resolving ability's controller and controlled by active opponents. It
counts owned tokens and excludes phased-out objects. The resolving stack
item retains one count for the ordered life and draw effects.

An Escape-aware entry can retain the paid lifecycle on the exact original
cast receipt. An unconditional sacrifice-unless-Escaped trigger reads that
receipt at resolution. A separate closed program gains life, draws, and
offers a land from the current hand after the draw result settles.

An exact self-departure trigger can offer payment of a chosen generic X.
The current resolving controller chooses whether to pay, then announces a
nonnegative affordable value. The payment creates a separate reflexive
target choice and stack trigger. Its player damage uses the recorded paid
amount and the original source's last-known battlefield information. Paying
zero creates the reflexive trigger and deals zero damage.


A resolving permission can offer up to two instant or sorcery casts from the
controller’s hand and graveyard within a combined mana-value budget of six.
The resolving-cast transaction quotes each offered face and its actual
as-cast mana value. A paid and accepted cast consumes its value from the
original frame's budget. Normal targets, casting prohibitions and additional
costs remain applicable. Each cast spell carries an incarnation-bound
graveyard-to-exile replacement through the existing cast rider owner.


Trigger discovery gathers current source characteristics before applying its
conservative event-interest gate. Unconditional sources with no subscription
to the current event skip trigger-participation scans. Spell-cast events,
conditional subscriptions, uncertain program metadata, and Evoke or Blitz
designations retain the ordinary checks. The gate caches no game state and
preserves the existing matching, prevention, quota and trigger-copy owners.

Reusable mechanics belong in focused rules modules and typed semantic
operations. The current tap-state owner commits only the represented single
permanent and all-effective-creature operations; it preserves stun replacement
and phased-out behavior without claiming the complete replacement or layer
systems. The token owner runs represented token events through an immutable
replacement batch before committing one timestamped batch and dispatching
enter events. The closed mandatory fixed additional-token family transforms
that same event with a typed operation, extends its type/subtype subject for
replacement rediscovery, and cannot apply one source twice.
Additional tokens retain their own definition while inheriting uniform tapped
and separately instructed temporary-keyword creation status. Intrinsic keyword
abilities remain part of the original definition. Conflicting per-definition
status in one batch rejects before creation until an explicit scope is owned.
The creation result continues to include every actual created token for later
instructions; it does not filter out additional tokens by definition.
Fixed Investigate, Afterlife, named and predefined definitions, exact targeted
copies, and next-end-step creation all converge on that same transaction.
Token Changeling and declaration restrictions are serialized as typed
characteristic fragments, while Powerstone, Junk, and Vibranium use closed
ability profiles; token display text never becomes runtime authority.
The Blood profile requires one generic mana, tapping and sacrificing its source,
and discarding one selected owned hand card. Shared activation availability and
cost validation reject missing hand cards, tapped sources and unpaid costs.
The complete payment precedes an independent private draw on the stack; token
departure does not remove that queued result.
Lander delegates its fixed basic-land search and shuffle to the ordinary private
search owner. Mutagen delegates its fixed counter to the counter transaction
owner and shares ordinary target-incarnation revalidation. Their finite builtin
result keys carry no variable effect grammar; the explicit token profiles own
their mana, source tap and sacrifice, and Mutagen's sorcery timing.
For each committed token instruction, the owner first publishes the complete
group's identity/controller/type history, then seals the final entry-time
characteristics used by entry predicates. History-dependent static power,
toughness, and keywords therefore see the completed event. Separately
instructed post-entry grants still occur after discovery, and sequential
creation instructions remain distinct. This does not alter prospective
replacement preparation or departure-time last-known information.
`replacement_decisions.py` persists competing
affected-seat choices as ordinary Game Record v3 continuations, and represented
zone-destination changes use the same exact selection journal before mutation.
`state_based_execution.permanent_sba_snapshots` captures one current public
characteristic, controller, attachment and timestamp view for the pure
state-based evaluator. The engine's compatibility facade delegates that query.
Role grouping keeps the unique latest Role for each controller and attachment;
older Roles receive ordinary nondestruction graveyard actions. Missing facts or
an unrepresented timestamp tie fail closed.
Role token creation retains the canonical token owner. The compiler pins
Enchant and child programs into the token characteristics; a typed choice
previews replacements before choosing relative timestamps. The commit owner
rechecks the attachment incarnation and exact replacement preview, reserves
ordered timestamps without reordering identity allocation, and attaches each
Aura before entry events. Same-controller Role uniqueness follows those
explicit timestamps; different controllers retain their separate Roles.



Triggers consume normalized events; replacements transform represented events
before final mutation; state-based actions run to a fixed point. Mandatory
direct counters now use a closed typed stack-target grammar and an exact
intrinsic counter-prohibition declaration. A physical spell countered through
that owner emits one pre-counter normalized occurrence, followed by a
card-graveyard occurrence only when the committed destination is the
graveyard. Countered abilities, spell copies, conditional-payment counters,
intrinsic alternate destinations, broader prohibitions, and universal draw,
damage, prevention, and entry participation remain blocked. New rules work must
identify event/replacement participation and use capability IDs from the
versioned registry.

Resolved next-cast counter protection keeps a turn-bound scope for the next
spell, creature spell, or instant or sorcery spell. The cast announcement
binds the scope using the selected spell type. Cast completion consumes the
reserved scope after payment. Cleanup expires unused scopes. Target selection
uses the counter effect's normal predicate, and independent resolution
instructions continue after the counter attempt. Legacy next-spell flags
retain their original recorded execution path.

A resolved spell can create a same-turn draw trigger for each creature spell
its controller casts. Independent resolutions create independent subscriptions
that use ordinary trigger ordering. Each qualifying cast queues a private
draw above the spell. The queued draw resolves even if the creature spell
leaves the stack. The subscriptions expire at the next turn boundary.

Every committed move of a physical nontoken card into a graveyard from another
zone also emits `card.enter_graveyard`. This after-transition occurrence seals
the destination characteristics, current logical incarnation and graveyard
owner, and discovers surviving observers through the current ability query.
It represents "from anywhere" subscriptions independently from predeparture
death or leaves-battlefield LKI, including during simultaneous deaths. A
replacement to another destination emits no graveyard-entry occurrence.

A graveyard arrival can check the observing source's quest counters and offer
the trigger controller a life-loss choice followed by life gain. Each
qualifying card uses its sealed graveyard owner. The condition reads the
original source again on resolution and uses its predeparture count if it
left after the trigger was discovered. Simultaneous departure of the source
and a qualifying card leaves the post-transition discovery without that source.

A grouped library-to-graveyard creature event records the committed arrivals
by owner. Its return may choose an original surviving incarnation while the
trigger resolves. An arrival redirected to a different zone contributes no
candidate, and another trip through the graveyard does not restore one.

The corresponding land arrival records the actual simultaneous lands for one
owner. Its mandatory result returns the surviving original group together in
one tapped battlefield entry transaction. A copy keeps the original graveyard
and arrivals while its controller receives the new permanents. A player can
choose a fixed optional mill of their own cards only if their library contains
the full count.

The historical countered-spell `card.graveyard` event remains distinct.

The simultaneous zone-transition owner separates history publication from
trigger discovery. After every replacement-aware move in a batch commits, it
records entry, death, discard, and sacrifice history for the actual final
occurrences, then discovers each occurrence's triggers. Intervening conditions
therefore see the complete simultaneous event regardless of enumeration order,
while genuinely sequential moves remain separate. Trigger discovery still uses
the existing pre-event source, characteristic, controller, and attachment LKI;
a redirected or prevented move contributes only the history of the transition
that actually occurred.

A singular opposing entry can delegate an optional tap to the committed
entry's original controller. The trigger reads the post-replacement entry
state. Resolution matches the original battlefield incarnation and offers
the tap only while it is available. Decline and unavailable payment use the
same typed token result for the resolving ability's controller.

The normalized trigger vocabulary also carries a bounded public binding
closure without adding producer-specific engines. Attack, block, damage,
Cycling, step, and zone-transition owners emit immutable occurrences; trigger
predicates compare those facts with the source's current reciprocal attachment
or the departing object's sealed attachment, owner, prior-controller, type,
color, and power facts. The exact one-or-more creature-card graveyard departure
form deduplicates within one simultaneous trigger batch. All of these programs
use the same current layer-6 ability-component query and ordinary APNAP
placement; unsupported aggregate, linked, ambiguous, or dynamic forms remain
untrusted before mutation. Bounded controller-attack, discard, sacrifice,
combat-damage, token-entry, and owner-relative graveyard-departure predicates
also consume those same occurrences. Their one-or-more variants deduplicate
only inside the producer's canonical simultaneous batch, and public damage or
zone predicates read sealed committed or last-known facts rather than live
Oracle text.

An opposing creature entry can give the trigger controller an optional life
loss choice. The result retains that entrant's original controller from the
committed occurrence and uses the ordinary untargeted life-loss owner.

A singular battlefield creature exile trigger reads the committed exile
destination and the departing object's sealed creature type. It observes each
qualifying occurrence in a simultaneous movement and includes tokens. Its
source counter resolves against the observing permanent's original
incarnation, even when a later move has already taken the exiled card elsewhere.

An optional noncreature artifact animation can read the selected
incarnation's mana value once at resolution. It retains the object's other
types and preserves the fixed base stats through the resolving controller's
next turn boundary, including across changes in the object's copied value.

In Commander, an untargeted loyalty retrieval can let its controller choose
one face-up artifact card they own in exile. The original selected incarnation
moves to its owner's hand through the ordinary replacement-aware transition.
The authoritative format profile and CR 903.11 govern outside-game access.
Known face-down cards remain ineligible.

An untargeted loyalty result can choose any number of controlled permanents
with loyalty counters. The chooser binds distinct original incarnations and
commits one removal per permanent as a single counter batch. The impulse
effect reads the applied removal total and grants normal current-turn play
permission only to the actual exiled incarnations. A suspended exile resumes
with that committed count.

Empower Jace uses the resolving controller's live Jace planeswalker tokens.
When none exist, canonical replacement-aware creation tries to make the
zero-loyalty Jace blueprint with its two compiled loyalty abilities. The
resolution then chooses one current qualifying token and places loyalty
counters before the next state-based action check. Both the intrinsic
abilities and the controlled-planeswalker red grant use ordinary signed
loyalty timing and the stack.

An owned-zone exile occurrence carries only the owner of a physical card
that actually moves from library or graveyard to exile. Graveyard departures
use the pre-event trigger-source snapshot. Other eligible moves use the
committed battlefield. The matching trigger coalesces within a simultaneous
movement batch and retains a separate occurrence for each successive move in
cascade or discover. The event carries no identifying details for face-down
exile.

Grouped creature-card departures that create a fixed token and place counters
look back to the battlefield observers and card characteristics immediately
before the move. Casting an eligible card from the graveyard snapshots those
facts before the cast proposal moves the card. The trigger joins ordinary APNAP
placement only after the cast commits. Token creation resolves before the
counter owner reads the controller's current matching subtype set.

A source combat-damage trigger can gain control of the damaged player's
artifacts. The instruction fixes the player from the combat occurrence and
selects that player's current artifacts at resolution. The control effect
retains those battlefield incarnations when the source leaves or the turn ends.

A fixed total-power condition on a source attack reads the signed power of
every creature in the original declaration across all defending recipients.
A fixed counter result can retain the matching attacker incarnations from one declaration across its defenders. The trigger records the group before placement on the stack. Subsequent subtype changes preserve that membership. The existing counter owner prepares replacements for the surviving original battlefield objects.

Trigger discovery and resolution validate the same sealed attacker identities
and power snapshots. A creature put onto the battlefield attacking never joins
that declaration. Later movement or power changes leave the historical
comparison intact.

Fixed power and toughness multipliers read each recipient's signed effective
characteristics at resolution. A controlled creature set takes all of its
measurements before applying any modifier. The continuous-effect journal locks
the additive layer 7c results to those incarnations until cleanup. Existing
layer 7d switches still apply after the recorded additions.

The combat keyword share triggers at every beginning of combat. Resolution
captures the controller's current creatures and their effective represented
keywords together. The existing layer 6 journal grants the captured labels to
those exact creature incarnations through cleanup. Qualified hexproof keeps
each source quality. Later donors and recipients do not change the grant.

An attack trigger can multiply the original attacker's stats after the
equipment or observer leaves. A source attacking a battle matches the
declared recipient kind. An activated equipped-creature multiplier instead
uses the shared attachment reference at resolution. A targeted multiplier
can share its timestamp with first strike or precede a fight on the original
target plan. The fight requires both targets to remain legal.

Named-counter zone predicates consume version-two occurrence counter maps.
The zone owner captures departure counters before any reset, including for all
members of a simultaneous move, and captures entry counters after committed
entry replacement and initialization. The trigger owner compares only the
positive counter names from the appropriate snapshot. It rejects missing facts
for this predicate, preserves known-empty facts, and never reads counters from
a returned or post-departure incarnation. Version-one occurrence payloads keep
their original representation and do not invent counter information.

Two-event triggered abilities remain one CardProgram ability and one effect
body. `rules/event_subscriptions.py` owns the immutable ordered subscription set;
the existing dispatcher selects the matching normalized event and condition
while CardProgram projection exposes both trigger entries. Every supported
subscription shares one battlefield active zone, current-ability
applicability, APNAP placement, projection, and replay boundary.
An unqualified source blocks/becomes-blocked pair consumes the canonical
declaration events: multiple blockers do not multiply its becomes-blocked
trigger. All defenders finish declaring before APNAP placement. The event pair
does not substitute the distinct per-blocker occurrence, and one source's block
cannot satisfy another source's subscription.

A blocker can gain one additional block per current Equipment attachment.
The shared declaration owner reads each reciprocal phased-in attachment
through its current public types. The same capacity determines offers and
validates accepted blockers. Later attachment changes preserve committed
block edges.

A resolving color choice can give the announced creature typed toxic and
qualified hexproof for the current turn. Its accompanying declaration rule
uses the same selected color to test a proposed blocker’s live characteristics.
The temporary abilities and the separate blocking rule share the original
target incarnation and cleanup boundary.

A controller's attacker power threshold can combine with a separate
blocker power threshold. The existing declaration owner reads both effective
values for the offer and accepted assignment. Updating power after a block
commits leaves that block in place.

The turn owner checks trusted static step-skip components before entering
untap, upkeep, or draw. It reads current source abilities, controller scope,
and the empty-hand condition where printed. A skip advances directly to the
next actual step, carrying waiting triggers to that step's normal placement
boundary. Ordinary draw replacements and restrictions on untapping individual
objects keep their own timing.

A live opposing-extra-turn replacement applies when the scheduled turn would
begin. Scheduling the extra turn still succeeds. The current source's ability
and controller determine whether its opponent skips. Where it competes with
a scheduled whole-turn skip, the affected player chooses through the existing
replacement-order capability. The continuation retains the upcoming turn and
the finite skip is consumed only when selected.

A single opponent-triggered draw can subscribe independently to a declaration
of two or more attackers directly at the controller, a second draw, and a
second committed spell cast. Each producer supplies its existing normalized
facts, and each matching occurrence triggers separately. Counters and copies
do not change the number of spells actually cast.

Independent active-player subscriptions use the drawing or casting player's
exact second occurrence and compare that player with the active seat during
event discovery. A qualifying second draw gives the source's controller one
private draw. A qualifying second cast creates the printed creature token
under that controller. Each player starts a fresh count on each turn.

An intrinsic entry replacement can establish day when the game has neither
designation. The marker applies only to a committed battlefield entry.
True switches publish one normalized event after face synchronization.
Establishing the first designation leaves switch-triggered abilities idle.

`turn_history.py` retains current-turn events plus one bounded per-player
spell-count summary for the immediately previous turn. `day_night.py` consumes
the previous active player's count during the second untap-step action, before
the ordinary untap plan, and holds resulting triggers for the upkeep APNAP
batch. Applicable paired Daybound/Nightbound components establish the unique
public designation and synchronize their represented faces immediately;
night entry selects the back face before entry characteristics are finalized.
`permanent_transform.py` is the single active-face mutation owner. It preserves
the logical object, controller, counters, damage, attachments, and timestamp,
increments a replayed transform count, and ignores an activated or triggered
instruction whose captured count is stale. Source reincarnation, ability
removal, save/load, and public projection all use those typed identities rather
than Oracle prose.

A distinct Multikicker target offer quotes a separate payable declaration for
each count. The cast binds one plus the declared repeat count to the ordinary
target group before checking its choices. The same price also quotes independent
spell X. Copies retain the committed count and X while allowing eligible
replacement targets. Resolution uses the original count and applies the full
X result to each target whose original incarnation is still legal.

Multikicker result amounts read the immutable payment count of their linked
printed instance. Stack copies retain the original decisions without another
cast or payment. The zone owner seals an entering spell's fact into its entry
trigger before object-local reset; later departure cannot erase it, and a new
unpaid incarnation starts at zero. Entry facts are added only for typed readers,
preserving historical events with no count-result reader. Malformed or different
payment instances fail closed. Numeric evaluation preserves ordinary result,
target, private-choice, rollback and replay boundaries.

Spell result amounts that count spent mana colors use the canonical committed
WUBRG set. Payment validation still rejects overpayment, and cost increases,
reductions and alternate costs retain their normal order. Actual spell copies
use zero, independently of copied optional-cost decisions. Numeric projection
refines only existing typed result owners; fixed discard, draw and keyword
consequences continue after a zero variable result. Missing or malformed
payment provenance and readers outside spell resolution fail closed.

Modal effect projection uses the canonical target plan for group identities
and cardinalities, including flat mode definitions. Original selected counts
retain later-mode reference offsets after target departure. A flat mode's
target-set reference resolves through its server-captured current group, so
an illegal target is filtered without moving another mode's target role.
Missing or malformed captured groups fail closed. Existing explicitly grouped
reference projections retain their legacy representation.

A source combat-damage mode can use a single permanent target for bounded
counter removal. The controller announces the mode and its target with the
trigger. At resolution the quantity choice offers the original permanent's
current public counter kinds and accepts up to three counters in total.
The counter owner commits the selected amounts together and publishes the
actual removal events.

A fixed alternative price can pair one life with exiling one blue card from the
caster's own hand. Cast offers enforce both prices and ordinary timing. The
casting transaction revalidates and commits them together, with applicable
mana increases and reductions. The normal mana price and printed mana value
remain available to their existing owners.

A fixed alternate price can combine white mana with four untapped creatures
the caster controls that currently have Flying. Offers reserve those four
original incarnations, then check the remaining mana payment. Casting
revalidates the donors before and after mana payment and commits their taps
with the rest of the total cost. Recently acquired creatures can pay this
tap price. Commander tax and other cost modifiers apply to the chosen base.

Source-face target-dependent reductions use the same announced-target
witnesses for offers and accepted commands. One matching target applies one
printed reduction once, including when several targets qualify. The cost owner
adds increases before reducing generic requirements, preserves colored mana,
and locks the actual paid cost before responses. Captured cost schema 2 keeps
generic increases and reductions separate; historical tax schema 1 retains its
original bytes. X previews and public price tables retain each target set's
affordable bound instead of hiding a supported larger X or allowing an
underpaid different target. Copies and ordinary counter or invalid-target
resolution continue under their existing owners.

The current committed spell-cast event adds actual mana spent as a
nonnegative integer in schema version 7. The cast commit publishes the already
sealed paid stack fact, including additional costs and reductions; it does not
reconstruct payment from mana value or current prices. Earlier event versions
retain their exact field sets. Printed Increment consumes this fact through
the ordinary APNAP trigger path and rechecks current source creature P/T before
the existing counter-placement transaction. Independent instances recheck
after earlier counters; copies do not become casts.

A paid-mana trigger that compares only power uses its own typed condition.
It captures the committed payment and the source incarnation when discovered,
then compares the same payment with the source's current power at resolution.
If that incarnation has left the battlefield or phased out, the condition
uses its last known power. Counter placement still requires the original
recipient to be on the battlefield and phased in.

A printed source can link a public entry number to an opponent-cast
comparison. The entry choice is made by the prospective controller before
battlefield arrival and retained for that incarnation. The trigger compares
the selected spell's mana value and effective stack power and toughness as
the cast is dispatched. A Vehicle's own printed statistics can qualify.
A Spacecraft's conditional Station box supplies no stack statistics. Equal
values from multiple characteristics still produce one triggered occurrence.

Committed represented casts dispatch one strict immutable `SpellCastEvent`
that pins the physical spell, logical incarnation, controller, origin, stack
reference, and canonical current card types. Ordinary Prowess is lowered once
to a source-spanned trigger program plus a typed ability fragment. Trigger
discovery requires that fragment in the source's current layer-6
characteristics, then delegates APNAP batching to the shared trigger owner and
the identity-pinned +1/+1-until-end-of-turn result to the continuous-effect
owner. Removing abilities suppresses future triggers but does not erase a
trigger already on the stack. Rules-text equivalents, qualified variants,
unsupported grants or copies, and trigger multiplication remain fail closed.

Ordinary printed Storm is also a typed stack-zone spell-cast trigger rather
than a generic keyword-coverage switch. It snapshots the count of other spells
already cast that turn before the current cast is recorded, shares the normal
APNAP cast-trigger batch, and delegates target reassignment plus copy-object
commit to `selection/storm.py`. Each copy retains represented modes and X,
revalidates only its own changed targets, resolves as an ordinary counterable
spell copy, and does not emit another cast event. The source spell may leave
without erasing the locked trigger. Unsupported grants, text changes,
Gravestorm, face-down propagation, and unrepresented copied choices remain
outside trust.

Qualified cast-trigger copies use `rules/event_spell_copy.py` to bind the
referenced spell's current information or immediate departure information.
Countering that spell or removing the observer preserves an already detected
copy trigger. Stack departure owners pin matching live and pending trigger
references before removing the spell. Immutable pending occurrences retain
their existing APNAP batch identity through the trigger write owner. Copy
creation, target assignment and permanent-copy token resolution remain with
their canonical owners; a copy creates no additional cast or mana payment.

Fixed-mana Echo and Echo with an unqualified one-card discard each use a
source-spanned trigger descriptor.
`control_history.py` owns the public acquisition timestamp and per-player upkeep
boundary used by its intervening condition; ordinary summoning-sickness turn
counts remain part of that same control-acquisition write. That owner records
a new acquisition only when the authoritative controller changes. A
new control instruction naming the same controller leaves combat relationships,
battlefield ordering and acquisition history intact, while still superseding
an older temporary restoration where applicable. Trigger discovery
freezes the ability controller, logical source identity, and acquisition fact,
then the shared payment choice emits typed mana, discard, or controlled-source
sacrifice intents. The discard offer keeps hand candidates private to the payer
and checks the original source and the selected card incarnation on resume. The additive control-history version is explicit in new Game
Record v3 checkpoints and manifests. Historical records without that version do
not acquire new hashed timestamps during replay. Other nonmana costs and
restricted-mana interactions outside the current payment owner, granted or
copied Echo, and broader control-history mechanics remain fail closed.

For represented CR 611 object modifications, resolution-created effects lock
the affected physical/logical object set after successful preparation. Static
effects keep a live source-bound `ObjectQuerySpec` and recompute membership
after earlier layers. Unsupported duration or operation families fail before
the journal mutates. The closed zone-object keyword result lowers once from a
source-spanned CardProgram descriptor to a typed semantic intent and immutable
layer-6 journal entry. It survives cleanup, control change, and source
departure, but applies only while the affected permanent retains the same
battlefield logical identity. The runtime does not parse Oracle text or execute
display rules text to reconstruct that duration.

A mandatory creature-or-planeswalker return after milling uses the resolving
controller's full graveyard after milling and its replacements finish. The
controller makes a nontargeted choice of one eligible card to return to their
hand when possible. An empty eligible set continues automatically.

New mandatory hand returns use schema version 5. Retained version 4 hand
returns keep their original creature-or-planeswalker shape. The separate
version 4 bounded battlefield return used by Tyvar carries a creature-only
selector and a mana-value maximum.

A fixed loyalty return can add black and Zombie to an actual entering
creature from the controller's graveyard. The entry transaction binds the
additions to the new battlefield incarnation before it publishes entry
triggers. The continuous layers retain the other colors and types and leave
copiable characteristics intact.

Linked reanimation grants haste only after the selected graveyard card enters
the battlefield. It captures the new incarnation separately from the creating
stack source and schedules one delayed departure through the normal trigger
owner. The end-step condition can use the resolving controller's next end step.
The delayed instruction checks the retained incarnation before it moves the
object and requires current control for sacrifice. A temporary power modifier
and haste share one timestamp and expire at cleanup.

An ordered graveyard return selects the highest creature card in the spell
controller's graveyard at resolution. It skips noncreature cards and uses no
cast target. The canonical move determines the battlefield arrival. Haste
expires at cleanup, and the next end step of any player can exile only the
retained battlefield incarnation.

An optional land entry from hand can grant fixed life when the committed
battlefield incarnation has the Cave subtype. The private choice seals the
selected hand incarnation. The movement owner checks the entered permanent
after entry replacements and emits the life instruction through the ordinary
replacement pipeline. A pending life replacement retains the completed move.

Optional private hand entry can carry the same haste and next-end-step
sacrifice. The versioned choice retains the follow-up alongside the sealed hand
identity. Declining creates no effect. The existing move owner resolves entry
replacements before the follow-up captures the new battlefield incarnation.
Creature subtype filters require the creature card type as well as the subtype.

An optional command-zone entry offers only the resolving ability controller's
own designated commanders. The selected physical card enters through the zone
movement owner without changing its command-zone cast count. The committed
battlefield incarnation gains haste for that incarnation and is retained by a
separate next-end-step trigger. That trigger returns the same incarnation to
the command zone even if the original source has left or the commander has
changed controllers.

An observer of its controller's commander uses the physical designation and
the current incarnation recorded for the entrant or the declared attacker.
Each qualifying event can create its own ability, including two designated
commanders in one declaration. The designation belongs to the original
physical card through control changes. A page result applies to the
observer's original battlefield incarnation.

Pendant of Prosperity's entry replacement offers the prospective controller
their live opponents. The selected controller becomes part of the prospective
battlefield state before later entry replacements are evaluated. The zone
transition preserves the original owner. The ordered activation captures that
owner as it commits the cost and stack item. The ability controller completes
an ordinary draw and optional private land entry before the owner's draw and
optional private land entry. Each pair runs when the two players are the same
seat. Each optional entry uses the ordinary hand-to-battlefield choice and
leaves the player's land plays available.

A creature can enter tapped and attacking from a private hand choice, a
revalidated graveyard target, or its own graveyard attack trigger. The
graveyard trigger counts only the matching declared attackers and retains
its source incarnation through the optional mana payment. An intervening
condition is checked again before the payment choice. A fixed entry counter
joins the entry replacement transaction. Entry replacement choices come
before the defending recipient choice. The existing zone owner commits the
combat assignment before entry events are collected. The entrant keeps the
selected recipient only while it remains eligible and retains its captured
identity. The assignment preserves the original declarations and attack bands.

A source-attack die table announces one controlled creature target before its
first roll. Each resolved roll creates one tapped nonlegendary copy of that
creature and uses the existing combat-entry choice. A high result offers a
repeat after the copy enters, using the same captured copiable values. The
quoted end-of-combat ability is part of those values and triggers on the
token's own incarnation through ordinary APNAP placement and zone movement.

Closed fixed source-counter sequences use the same owners. The compiler emits
`$source.zone_object`; resolution requires the current battlefield source and
its stack-pinned logical identity before constructing the counter intent. A
counter replacement may suspend, but continuation validation rejects source
reentry before either the counter or later continuous result commits. The
later result is still owned by `continuous_effect_state.py`, so a failed commit
rolls back the resumed counter transaction rather than leaving a partial
sequence.

Combat declaration relationships commit through
`combat_relationship_state.py`. After a complete declaration, the engine
adapts public combat facts into immutable canonical attack or block transition
values. Typed transition derivation owns ordinary printed Exalted, Battle Cry,
Melee, Mentor, Flanking, and positive-integer Bushido and Rampage occurrences; the shared trigger
batch owns APNAP placement, and the continuous-effect journal owns their
identity-pinned layer 7c results. Mentor instead emits a typed targeted counter
result: `relative_power_target.py` owns current and predeparture source-power
snapshots, `target_predicates.py` owns the shared target-predicate evaluation,
and the counter transaction owns the write. Transition models have no mutable
state or engine dependency. Their narrow adapters may read effective
characteristics and delegate commits to the declared combat, trigger,
continuous-effect, target, and counter owners. Conditional or prose-equivalent
variants, unsupported granted or copied fragments, trigger multiplication, and
broader attack/block transition triggers remain explicit residuals.

The same relationship owner validates a complete assignment batch before its
first write. `commit_engine_put_blocking` accepts already-entered creatures and
a specified attacker. It applies CR 509.4 independently of declaration
restrictions, preserves entry when that attacker is gone or the creature has
the wrong defending controller, and ignores an existing identical relationship.
Each new relationship emits `creature.becomes_blocked_by`; only the first makes
an unblocked attacker become blocked. Put-blocking never emits `creature.blocks`
or grants blocker-side Bushido. Attacker-side Bushido and Rampage distinguish
the first blocked event from later blocking creatures, while per-creature
Flanking and Ring triggers retain their own sealed source and blocker facts.
This post-entry primitive does not choose an attacker or expose a player
command; source-specific entry choices and compiler grammar require their own
typed integration.

Blocking counterpart snapshots capture each public characteristic term once;
multiple instances of a keyword remain independent abilities on the object.
Saved snapshots still reject duplicated terms and malformed participant facts.

Rampage uses the same sealed becomes-blocked transition and retains each typed
instance independently. Its rules helper counts the original attacker's current
blockers beyond the first only when that occurrence resolves. The existing
continuous-effect journal freezes the resulting bonus through end of turn;
later blocker departures do not change it. A departed or returned source
incarnation receives no modifier. Blocking with Rampage does not trigger it.

`ObjectQuerySpec` is a strict immutable predicate shared by those live effects
and other represented rules families. Its current schema distinguishes
all-required from any-required card types and preserves colors, subtypes,
supertypes, keywords, token/tap/phasing state, public relations, visibility,
source exclusion, excluded controllers, minimum color cardinality, and closed
public permanent-state predicates such as a named counter minimum. Historical
schema-v1 through schema-v6 payloads retain their original field sets so Game
Record v3 replay does not silently rewrite old descriptors.

Version-three permanent-state predicates add an explicit any-kind counter
minimum. `counter_snapshot.permanent_counter_total` validates and sums individual
public counters; zero entries do not qualify and malformed amounts reject.
Named-counter predicates and state schemas one and two keep their field sets.
Static queries use current counters after stabilization. Direct targets share
the same matcher and revalidate at resolution, while resolved characteristic
sets retain their incarnation locks. Public collection and source-total
quantities use this counter owner without reading later-layer characteristics.
A blocking source can lose defender for its current battlefield incarnation.
The block trigger uses the existing normalized occurrence and binds the
continuous result to that original object. Its subtype variant replaces the
creature subtype group in layer four on a creature or kindred permanent.
The defender removal applies in layer six with the resolution timestamp.
A zone change creates a fresh object for later declarations.

An attack legally declared under a conditional Defender exception remains
declared when the final qualifying counter is removed afterward.

`continuous_stat_operations.py` applies fixed set, additive and switch
operations to detached characteristic proposals. Recipient-local scalar
modifiers use the same owner in layer 7c, reading that recipient after earlier
copy, type and color layers. Counter quantities read its canonical public
counter snapshot; ordinary counter P/T changes still apply separately. Mana
symbol quantities read the current copiable mana cost, including the empty
cost of a face-down object. `mana_symbol_counts.py` shares symbol validation
with collection and devotion counts. These effects retain live source and
subject applicability, validate their closed codecs and capability dependencies,
and store no mutable quantity cache. Existing operation payloads retain their
serialized fields.

Temporary power and toughness switches resolve through the same continuous
effect owner and lock each current battlefield incarnation. Source, targeted,
and whole-battlefield switches share the layer 7d operation. It follows
modifiers and counters and expires at cleanup. A whole-battlefield switch
includes untargetable creatures and leaves later entrants unaffected. Declared
target sets use the canonical announcement and resolution revalidation owners.

Keyword-qualified characteristic counts use explicit quantity schema six and
read candidate characteristics through layer six. Their later P/T modifiers
are not materialized in an earlier view. This retains current keyword grants
and removal without exposing later statistics or permitting a count-controlled
ability grant. Ordinary quantities retain their layer-five boundary; see
[ADR 0126](../adr/0126-keyword-layer-characteristic-quantities.md).

`shared_creature_type_model.py` extends the recipient quantity owner with
distinct-object shared-type membership. A typed, current public battlefield
snapshot feeds a version-two operation; the recipient's current creature types
determine matching members and its exact incarnation determines self exclusion.
Typeless creatures share no creature type, and Kindred noncreatures do not
satisfy a creature count. The attachment relation remains identity-based, while
the count's `you control` refers to the modifier source's controller.
`shared_type_anthems.py` obtains these facts only after the cycle-safe earlier
layer boundary and keeps no mutable game-state cache. Snapshot membership
refreshes with the ordinary static-effect collection, including copy, control,
phasing, departure, and attachment changes.

Version-nine queries add `colors_none` for negative-color battlefield sets.
The shared matcher checks current color membership, so colorless objects match
and a multicolored object containing the excluded color does not. Static
characteristic effects recheck the live set after layer five; resolution
characteristic effects lock the current incarnations. Schemas one through eight
retain their serialized field sets. Specialized consumers keep their own
admission boundaries, and compiler/runtime binding both require the separate
negative-color query capability when the field is used.

Version-seven queries carry a fixed typed numeric characteristic predicate for
represented battlefield creature selection. They use the same comparison
value as direct targets and require exact effective stats. Live layer matching
and quantity expressions reject this field until their own read timing is
represented; adding it to a query does not implicitly grant those consumers.

The public battlefield compiler uses that same query for live layer-6 and
layer-7c applicability, public-state-gated targets, resolution-time set locks,
typed queried ability and declaration-fragment grants, and untap participation.
One descriptor may add fixed keywords and declaration fragments over the same
query without duplicating applicability. Landwalk as-though permissions remain
source-owned rule fragments: the block evaluator ignores only the selected
Landwalk variants and never removes an attacker ability. Attached-blocker
permissions consult the reciprocal current attachment identity, and cannot
follow a returned incarnation. A declaration read frame shares each current
blocker's Landwalk exceptions across its candidate pairs. A new frame reads
source permissions again. Effective source ability loss ends a live
permission; ability loss on the recipient does not erase an Aura-owned rule. Bounded block-as-though rules likewise remain giver-owned: ignoring attacker Shadow differs from assuming blocker Shadow, Dragon reach applies only against a current Dragon, and controlled tapped blockers use the same eligibility reader in offers and commands. These assumptions affect only blocking, preserve other restrictions and do not change actual keywords or tap state. Positive ability presence is evaluated
after generic same-layer additions and removals of the required ability.
Resolution-time characteristic selection rejects ability-qualified sets.
Its explicit numeric creature filter reads completed effective power/toughness
before creating the new effect and locks the selected incarnations. Live
static quantities retain the separate layer-5 boundary.

One conditional self-color and typed-ability compound begins at layer 5. Its
fixed color replaces the previous colors; its ability and additive portions
apply in layers 6 and 7c. Source participation is checked before layer 5, so
later ability removal preserves already-started portions under CR 613.6.
Layer-6 timestamps still determine whether a separately removed grant remains.
Current controller facts govern the live condition. Losing that condition
ends new activation and trigger availability while stack abilities retain their
original controller and ordinary target revalidation.

Current-turn history conditions use immutable `PublicHistoryQuerySpec` values
through the shared public-condition resolver. They count committed typed
occurrences using the actor or life-event recipient recorded at the occurrence,
without reading the object's current zone or controller. Repeated entries and
token deaths count separately. Life gained and life lost remain independent;
a per-player threshold does not add different players' amounts together.
Missing or stale history is unavailable, including inside Boolean conditions
and zero-count comparisons. Intervening conditions retain the existing checks
at occurrence and resolution under the trigger's locked controller.

An end-step damage trigger can count the scheduled player's current
creatures against the turn's declared attack incarnations. Creatures
that entered attacking never entered that declaration history. The
ordinary damage owner retains its original source and handles prevention.

Movement facts come from the committed zone-change occurrence after replacement.
A hand or graveyard arrival of a permanent uses its destination owner and its
prior battlefield types. A card exile condition also counts face-down arrivals.
Sacrifice predicates use the previous controller and the artifact's prior
subtypes. Source-excluding death queries compare logical incarnations.

A source-attack result can lock the creatures currently attacking at
resolution and give them +1/+1 until end of turn. The typed Food entry fact
records the effective artifact subtype and original controller at the
committed entry. If that controller has a Food entry this turn, the normal
tap-state owner untaps the locked creatures and they get an additional +2/+2
until end of turn. Untapping does not remove them from combat.

Qualified history modes also seal a completed cast's original zone and an
arriving card's graveyard types. Cast-origin conditions count a spell even if
it is later countered. Descent counts permanent cards arriving from anywhere
in their owner's graveyard; it excludes tokens and uses the arriving card's
types rather than a departed permanent's temporary characteristics. Later
departure does not erase an arrival. These facts reuse the existing turn
journal and require explicit complete-history modes.

Qualified spell ordinals share that read-only history selector. The exact
committed cast must appear once with the same caster and sealed card types;
its position within matching casts determines the ordinal. Earlier matching
casts count even before the observer entered, and countering a spell does not
erase its cast. A later response does not change the prefix through the
original occurrence. Missing history or an absent or ambiguous occurrence is
unavailable. Current object characteristics and observation counts cannot
replace these facts.

Cast-trigger result amounts use a separate scalar origin for that spell's
committed mana value. It includes chosen X while the spell is on the stack,
even after a cost reduction or a counter moves the physical card elsewhere.
The reader uses the original cast facts, and rejects unavailable or malformed
information. Existing result owners still choose the damage source, recipient
and mutation; a granted commander ability therefore deals damage from that
commander while reading the cast spell's value.

The scheduled opponent-upkeep creature tap binds its mandatory target to the
active player recorded at that upkeep. The existing intervening-condition
owner checks distinct card types in the trigger controller's graveyard at
occurrence and resolution. Noncard objects do not supply graveyard card facts.
Ordinary target placement and resolution revalidation enforce the bound player.

Schema-five public conditions have a separate numeric creature-existence
predicate. Intervening triggers and resolution instructions read complete
current effective power or toughness under their locked controller. They
recheck intervening conditions at occurrence and resolution, include counters
and represented buffs, and reject unavailable numeric facts. Static
characteristic conditions reject this schema because their cycle-safe read
boundary remains at layer five.

The fixed Ferocious keyword spell binds one ordinary creature target for the
whole resolution. It applies double strike before it checks the resolving
controller's current power-four creature predicate. A successful check adds
trample to the same target. Both grants use the ordinary end-of-turn duration.
The completed trample grant remains until cleanup when the predicate later
changes.

`rules/defender_declaration.py` evaluates the separate numeric Defender
exception after the full characteristic query has finished. The source's
current trusted face and ability must still provide the declaration component.
Offers and acceptance share this check, which disregards only Defender while
the numeric condition holds. A later condition change affects the next
declaration, without removing a creature from an already declared attack.

Fixed public static conditions snapshot the same layer-5 query boundary along
with canonical aggregate hand/draw counts, typed current-turn spell-cast
history, named source and player counters, and the public monarch designation.
The snapshot contains no hidden object identity and is recomputed under the
source's current controller. Query counts may use authoritative tap,
attachment, counter, and modified state, but never later-layer ability presence
or dynamic power/toughness.

The inherent radiation ability enters the ordinary trigger batch at the start
of the active player's precombat main phase. It rechecks that player's rad
counter count at resolution and uses the simultaneous Mill owner's committed
public results. Each identifiable nonland causes one life loss and one rad
counter removal, settled together before life-loss triggers are dispatched.
Earlier Game Record checkpoints retain their original counter behavior.

A first-main-phase Mill can offer a combined fixed mana and life price after
the cards finish moving. The same resolution then lets the controller choose
one of the current public milled incarnations to put in hand. Declining,
failure to pay either part, public destination replacements, and an empty
Mill result retain the order and scope of the original instructions.

A targeted Mill can read the resolving spell controller's current life through
the existing signed current-life binding. It seals the nonnegative amount
before the ordinary Mill owner applies replacements and selects library cards.

An intrinsic blocker restriction can read whether the actual defending player
has a rad counter. The blocker offer and command validation read the current
count through the declared attack's defending player, including a planeswalker
controller and a Battle protector. A counter gained after blocker declaration
leaves the committed blocker assignments and blocked status in place.

A linked Mill instruction selects from the committed movements. The public
result reader follows each physical card to its actual destination and
requires the same face-up incarnation there. A controller's fixed Mill can
then return all those cards with an Adventure to hand as one replacement-aware
group. The suspended follow-up retains the exact identities without milling
again. The Adventure reduction uses the same printed alternative-face fact
and applies only to a prospective face-up permanent spell its controller casts.

A source attack trigger can mill three and offer one land from the committed
result. Its optional choice retains the same public incarnation through
replay, including face-up destination replacements, and rechecks it before
moving it to hand. Earlier spell-based Mill selections retain their original
receipt shape.
An optional self-combat Mill reads the damage actually dealt to the player
from the original trigger. If the controller accepts, the Mill owner commits
its movements before offering the optional creature-to-hand choice. Only
current public creature cards from that movement qualify, including a
face-up replacement destination. The selected move retains the exact
incarnation across reload. Declining or milling no eligible creature ends
the instruction without a second choice.

A fixed four-card self-entry Mill can offer one land from that same
public receipt. Its Town life result follows the selected movement only
when the original card actually arrives in its owner's hand and retains
the Town subtype. A stale or redirected movement grants no life.

Combat declaration restrictions consume that same snapshot for fixed public
conditions rather than maintaining a combat-local condition registry. Direct
source-stat comparisons read current effective power or toughness at the
declaration boundary. Attached source-controller restrictions retain their
originating source, while all-ability and nonmana activation prohibitions on
the affected object remain ordinary current layer-6 fragments. Activation
permission matching keeps the printed Oracle identity for registered programs
and uses the current copiable identity to validate pinned catalog rows. It
decodes a full source record for matching programs and reads attached fragments
through their existing characteristic owner. See
[ADR 0099](../adr/0099-typed-public-declaration-conditions.md).

An artifact-or-Dragon search uses one private offer over either current card
characteristic. Entry is checked after selection. An eligible nonpermanent
stays in the library and its identity stays private. The ordinary entry
transaction publishes actual public results and then shuffles the library,
including after an empty selection.

## Visibility and replay

The kernel holds authoritative information but never builds network responses.
Every accepted strategic command is recorded and must replay to the exact state
hash with the same rules, cards, and semantics fingerprints.

A controller-upkeep creature sacrifice uses the current eligible creatures
in the mandatory fixed object-choice owner. It automatically falls back
only when the legal set is empty. The source default keeps the original
trigger controller and battlefield incarnation. A destination replacement
on the chosen creature uses the ordinary committed sacrifice path.

## Unsupported cases and evidence

Unsupported grammar or behavior fails closed through semantic/preflight or
runtime fidelity gates. The generated
[rules status](../RULES_COMPLETENESS_STATUS.md) is the authority for remaining
families. Primary evidence is the deterministic test suite, replay tests,
privacy tests, mutation/rollback evidence, and source-pinned conformance
artifacts.

Targeted activation announcement and payment share the ordinary stack owner.
The announcement exists inside the command transaction before costs can move
its source. Canonical zone transitions capture its source information, and
payment finalization preserves that frame rather than rebuilding it from the
post-cost card. Failed and suspended payments retain the command's atomic
rollback boundary. [Target legality](target-legality.md) owns the acting-object
and source-information distinctions.

Version-four intrinsic entry-copy selectors carry one closed eligibility
predicate. The owner uses the entering controller's current-turn declared
attack journal, the candidate card's exact current graveyard-arrival incarnation,
or the entering spell's actual accepted mana payment. Noncast entries and spell
copies have zero spent mana. Graveyard arrival is distinct from creature death:
it records origin and arrived incarnation even when a noncreature permanent
becomes a creature card in that zone. Copy choices remain nontargeted and use
the existing immutable replacement preparation and selection journal.

## Life results of selected zone replacements

A selected zone replacement can create a typed life event from its original
source snapshot. The zone and life replacement journals are prepared before
closing the same movement transaction. A later life choice belongs to the
affected player even when another player is paying a cost. After physical
movement, life commits through the normal life owner and the linked ability
retains only an actual exile arrival.

Version-five intrinsic copy entry carries a closed conditional exception for an
explicit Embalm creation origin. The graveyard-copy recipe owns the noncopiable
creation designation; generic token status or copied name does not supply it.
Prospective token objects use the same intrinsic copy snapshot coordinator as
physical cards. The shared entry-result owner validates and commits copied
values before token entry observers, while the token owner retains allocation,
counter and trigger ownership. Added Changeling is the existing copiable
layer-4 CDA, so layer-6 ability removal does not undo its earlier type effect.

`rules/optional_target_results.py` validates the explicit dependency of a fixed
controller-and-power life result on one optionally announced original target.
Its guard runs before semantic value evaluation, so a zero-target instruction
does not query a missing object. Selected targets retain the ordinary resolution
legality, exile, departure-information, scalar and life-change authorities.
The same guard can bind a search to the controller of an optionally targeted
nonbasic land. A legal target's controller may search even if destruction is
prevented. The prompt and private search belong to that controller, using
last-known information if the land left the battlefield.

The [chosen-counter decision](../adr/0167-chosen-counter-removal.md) uses a public
scalar choice at resolution. Its immutable continuation pins the target
incarnation and offered kinds, then rechecks current counters and the resolving
controller. Completion returns the existing counter-removal intent. Counterless
recipients continue without a choice; the counter transition owner retains all
mutation and event authority.

Target all-counter variants preserve the existing `RemoveAllCountersIntent`
and counter transition owner. Named-target codec3 carries one canonical kind;
its payload requires independent runtime authority without coverage. Optional
all-kind removal uses zero-or-one target validation and the existing missing-card
resolution guard. Neither path adds a counter mutation owner or changes legacy
named-source codec2 behavior.

Event optional draws keep the ability controller distinct from the sealed
defending chooser and drawer. The existing optional-draw handler preserves
marker1 in its immutable continuation and delegates accepted draws to ordinary
permissions, replacements and projection. Empty libraries permit the choice;
draw prohibitions do not. Unversioned optional draws retain their prior payloads.

A tap mana ability can place a typed nest counter on the original source
after the mana is added. The explicit and payment-time branches share the
same counter transaction and preserve any replacement choice. A tap and
self-sacrifice activation can use the original source's last-known total
across all counter kinds. The ordinary token owner applies that amount once
when the ability resolves.

## Named spell casts across a game

The cast commit owner records the effective English names of each actual spell
after payment. The ledger records counts by caster for the whole game. An
unplayed stack copy does not create a cast occurrence. A named-result spell
receives a versioned receipt for its original caster, stack reference and hand
owner. Saved games without a cast-name ledger keep their prior format.

A complete named hand-cast win uses the resolving controller's own history and
excludes the current cast from the count. The fallback moves the resolving
object using the usual hidden-library insertion and then gains life through the
existing life owner. The library owner retains the top six in order and places
the spell at the bottom when there are fewer than six cards.


### Public upkeep reveal and shared creature types

The mandatory reveal variant publishes the controller's exact top card before
issuing an ordinary resolving free cast. It compares effective creature
types on the revealed creature card and current controlled creatures,
including Changeling. A declined or unavailable cast moves that same public
card to the bottom. The earlier private look and optional reveal preserve
their original cast, land-play, and decline behavior.


A counterless self-death return keeps the complete predeparture counter
map and the committed graveyard incarnations. Its intervening condition
reads the same map on resolution. The owner receives the remaining cards
tapped with two stun counters through ordinary entry replacement. The
next untap attempts use the ordinary stun-counter owner.

### Paid noncreature cast and source transformation

The trigger reads the normalized cast's actual payment and the spell's
committed noncreature characteristics. Its intervening condition retains the
original paid amount. Resolution places a counter through the ordinary counter
owner, reads the current counter total on that incarnation, and transforms it
through the ordinary transform owner using its captured transform count.

A repeating private land entry uses the outstanding trigger's ordinary
resolution. The chosen optional cost settles through the zone owner,
then the draw settles before the next fresh hand offer. A replacement can
divert the accepted movement while the draw and repeat still follow.
Resulting triggers wait until the original resolution ends.

### Untap and animate one land until the next turn

A Surveil loyalty result can use the committed single-card arrangement
to return an eligible graveyard arrival to its owner's hand. The choice
retains the normal private library projection and destination replacement
transaction. The hand movement reads the exact graveyard incarnation
and its current characteristics.

A minus-X loyalty result taps its original revalidated artifact or
creature and places the announced number of stun counters through the
ordinary counter placement owner. An announced zero still taps the
target.

The loyalty ability revalidates one land the activator controls, then untaps
and animates that same incarnation. A land that is already untapped still
becomes a 5/5 Elemental creature with haste and keeps its previous types and
abilities. The animation lasts until the activator's next turn. It expires
through the existing next-turn owner and cannot follow a card that moves.

### Search for a Dragon and copy the selected card

The resolving activator can find one Dragon permanent card in their library.
The private choice carries the exact library incarnation through replacement
ordering. The source can copy the resulting face-up public card, including
when a replacement redirected it to exile. The copy affects only the
source's original battlefield incarnation and is committed before the
library shuffle. The shuffle still resolves after an empty search or
the source's departure.

### Search using a sacrificed permanent's mana value

A sorcery-speed activation can search its controller's library for a card
with mana value exactly one greater than the permanent sacrificed to pay for
it. The activation keeps the sacrificed object's battlefield mana value
before the zone change, including its copy characteristics. For a creature
search the activator pays one generic mana, chooses green mana or two life,
taps the source and sacrifices one creature they control. The search choice
uses the paid permanent's type criterion, keeps library choices private and
uses the ordinary entry and shuffle transaction, including when its controller
declines to find a card.

### Qualified library casting

A source-entry ability can scan each library until it exiles that player's
first nonland card. Each round uses the existing simultaneous movement owner.
The resolving controller casts from the captured exile incarnations in any
order, and the offer rechecks choices after each cast. An uncast card remains
in exile. The source's transformed combat ability can give the damaged player
poison counters using the damage event's sealed amount and the ordinary
player-counter replacement owner.

An activated ability can pair a fixed-mana payment with unattaching its own
Equipment from the current creature. The ability's controller pays that cost
even when another player controls the creature. The ordinary attachment owner
publishes the unattachment and retains the activation on the stack.

An untargeted resolving ability can offer one Equipment attached to a creature
the resolving player controls. The Equipment may belong to any player. The
public choice rechecks both original incarnations, then uses ordinary
unattachment, tap and temporary indestructible for the same creature.
Declining leaves the attachment in place. The attack observer reads equipped
status from the declared attackers and groups the draw by directly attacked
player.

A fixed qualified search can feed an immediate cast from the library. The
searcher sees the current private search window and may fail to find. When a
card is found, its retained library incarnation supplies the legal spell
proposals and costs. A successful cast enters the stack before the searcher's
library is shuffled.

A private six-card inspection can offer a creature whose library mana value
fits the resolving controller's current land count. The choice retains the
inspected incarnations and sealed eligibility. Acceptance reveals only the
selected card, before any entry replacement. The existing battlefield-entry
owner places it and orders the remainder using the resolving instruction's
deterministic random sample. Declining sends the entire inspected prefix to
the bottom without a public reveal.

A colorless nonland search keeps its choices private through validation,
then exiles the selected cards together and shuffles. The resolving
controller receives a free spell-cast permission for each actual face-up
exile incarnation until cleanup. Normal timing, legal spell faces,
additional costs, and the zero-X rule apply through ordinary casting.

### Targeted private library search

The resolving player searches only the targeted opponent's permitted library
window. A nonempty unqualified window requires one selected card. The target
shuffles through the existing search transaction after the move.

When the selected card reaches face-down exile, only the searcher can look at
it. That same exile incarnation grants the searcher ordinary spell and land
play from exile. Normal costs, timing, and land-play limits apply. Older
opponent-library designs keep their existing grants and payment behavior.

A sorcery-speed tap activation can separately target a controlled Aura or
Equipment and a controlled creature. Resolution retains both target
incarnations through ordinary legality checks. The canonical Aura and
Equipment attachment rules decide whether to move the attachment, and an
illegal pair leaves the existing attachment in place.

### Life payment from designated commander colors

The activation price counts distinct colors from the payer's pregame
commander designations. The ordinary activation owner quotes and rechecks
the amount before committing the mana, tap, and life costs. A designated
colorless commander gives a zero-life price. A player with no commander
cannot pay this cost. The ordinary private draw resolves on the stack
after payment.

The variable departure payment retains its version-one generic cost and
player-only targeting. Version two restricts the original event to death and
the price to red mana. After payment, the shared reflexive owner locks that
amount and offers the original source’s ordinary damageable target domain.
Paying zero creates the reflexive trigger. Declining leaves the stack without
that child trigger.

An opponent's nontoken sacrifice can retain the committed physical card
identities in their first public destinations. The trigger checks the
predeparture controller and resolves for its own controller. Cards that
changed incarnations are omitted. The ordinary simultaneous entry owner
handles the remaining cards, including an Aura's untargeted entry choice.

## Graveyard return with a combined mana-value ceiling

An untargeted return can choose up to two distinct creature cards from the
resolving controller's current graveyard. The choice binds each original
incarnation and validates the combined mana value before one ordinary
simultaneous entry batch. An earlier selected Spree mode completes its search,
actual destination change, and shuffle before the game reads the public
graveyard for this choice.

For the entry trigger that mills three first, the resolving controller may
choose any number of artifact creature cards with combined mana value at
most six. The choice includes cards already in that player's graveyard and
cards that arrived during the mill. Each card must have both types. X in a
graveyard card's mana cost counts as zero. The server rechecks the selected
incarnations and their combined mana value before returning them together.
The player may select no cards.

## Defending-player graveyard return

The attack occurrence retains its original defending player and controller.
The defender chooses a nonland card in that controller's public graveyard.
If the original defender has left the game, the controller chooses another
opponent if possible. The return owner revalidates the chosen incarnation.
Its graveyard mana value supplies the temporary power increase to the
original attacker if that battlefield incarnation remains available.

A current static mana-retention component preserves its specified color across normal step and phase loss. The mana pool keeps existing restrictions and snow provenance for retained units. A self power and toughness modifier that counts unspent green mana reads the current controller’s authoritative pool when characteristics are evaluated.


## Graveyard-arrival copy choices

A once-per-turn entry trigger can read the other creatures its controller
received in one committed group. The zone owner identifies direct graveyard
entries and retains the actual resolving spell's graveyard cast origin.
The trigger offers one model as an untargeted choice during resolution.
The token owner uses the chosen incarnation's current copiable values or
the values recorded at its last public departure. Ordinary entries and the
trigger source are excluded from the qualifying group.

## Graveyard thresholds and linked Saga returns

An activation that requires a minimum in an opponent's graveyard checks
each current opponent's public card count separately at announcement. A
linked exile and transformed return can use that condition and still
resolve after the graveyard changes. A terminal Saga chapter can first
reanimate the current creature-card set, then perform the linked
front-face return on its original battlefield incarnation. Reanimation
commits through the simultaneous battlefield entry owner.
