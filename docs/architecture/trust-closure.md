---
title: "CardProgram trust and applicable closure"
status: "current"
authoritative_source: "quorune/card_programs/trust.py, binding.py, preflight.py, and the versioned capability registry"
verified: "2026-08-05"
audience: "rules, compiler, runtime, replay, and room-policy contributors"
maintenance: "hand-maintained"
---

# CardProgram trust and applicable closure

Trust is an executable, fingerprinted contract rather than one broad boolean.
The trust code owns no game state and performs no mutation. It consumes pinned
CardPrograms, the capability registry/evidence index, the selected profile,
registered handlers/components, and any dynamic capabilities; it produces
deterministic intrinsic, format, match, and dynamic closure reports.

Prospective characteristic reads check history requirements against their own
state snapshot. The engine owns the shared program trust cache and clears it
when the catalog version changes.

The compact v2 evidence reader checks the digest of every shard before
using native reference expansion. Rust checks ordinals, references and
identity order and emits the canonical declaration bytes. Python retains
the schema, metadata, required evidence and profile coverage checks and
compares the final fingerprint. A different validator, malformed compact
shape or unavailable native reader uses the full diagnostic path.
Construction and legality can share a single resolved inventory during
a pinned read. Special entries, companion rules and preview-card dates
retain the complete Commander checks.

## Trust bases

Every CardProgram V2 reports exactly one basis:

- `capability_closed`: every represented material ability has a current trusted
  intrinsic capability closure and no hidden compatibility-only path;
- `legacy_reviewed`: execution relies on source-pinned reviewed semantic-pack
  behavior whose fine-grained closure is incomplete;
- `mixed`: both bases occur in one card;
- `provisional`: behavior exists but its assurance is incomplete;
- `unresolved`: a material residual, stale source, arbiter dependency, or
  blocked capability remains;
- `non_rules_governed`: the represented text is intentionally outside the
  deterministic traditional-rules profile.

Legacy-reviewed behavior can keep the declared pool operational through the
explicit compatibility policy. It is never reported as capability-closed.
Compatibility provenance pins the source hashes, stable card/ability and
handler/component identities, tests, replay identity, and removal condition.

Preflight recognizes current generated static-handler coverage alongside
reviewed static coverage only for trusted, source-hash-matched programs.
Provisional or source-drifted handlers cannot close a static remainder.
Compatibility classification retains its separate intrinsic and format-layer
blockers; a generated handler label alone does not establish strict readiness.
Preflight carries each material trigger residual into the assessed CardProgram
with its face and source span. A bound ability on a different clause or a
reviewed compatibility program for another trigger cannot clear that residual.
The assessment governs deck readiness. Prepared room startup keeps the same
registered descriptors as a fresh compile so cache reuse preserves game-record
fingerprints and each registered ability keeps its individual binding result.
Evoke preflight masks reminder text at its original offsets and requires
strict runtime coverage for every material occurrence.

Preflight accounts native coverage through exact current source spans and
registered runtime binding. A printed keyword can be owned by its trigger,
and keywords inside represented token text remain tied to that token owner's
span. Native coverage does not clear an unrelated material line; provisional,
source-drifted, or unbound owners retain their blockers.

An intrinsic counter prohibition supplies counter protection independently of
the spell's resolution body. For a current empty resolution, the shared stack
owner requires compiler admission of the complete declaration-only source.
Stack copy capture and record provenance use the same authority.
An accepted arbiter action supplies the instructions for unregistered
resolution. Its continuation carries those instructions and records no
registered program use.

Printed declare-attackers casting restrictions have a separate typed runtime
component and capability from the resolution body. Both advertised actions and
accepted casting proposals check the selected face and actual caster before
payment. A requirement that the caster was attacked consumes a versioned,
immutable declaration fact from the current combat, rather than current
attackers or turn-wide history. Attacks on planeswalkers and battles do not
satisfy that player requirement. Withdrawing the restriction owner or its
compiler contribution leaves the complete source unready.

Resolved single-creature attack requirements use the existing declaration-rule
journal and maximum-requirement solver. Their closed instruction, creature
target, declaration owner, duration and resolution revalidation dependencies
are checked independently of declared coverage. They add no haste, override no
attack restriction, and do not require optional attack payments. The resolved
entry follows its recipient's battlefield incarnation through every combat of
the turn and expires through ordinary cleanup.

An untargeted current-turn requirement on opponents' creatures uses the
resolving ability's controller and live battlefield membership. Later
eligible creatures join the requirement until cleanup. The declaration solver
keeps every legal defender available.

## Closure layers

An intrinsic Ascend spell declaration is checked independently before binding
the following public self-replacement. It is not an unowned branch prefix;
both the declaration and complete alternative branches retain their required
capabilities. Fixed counter groups likewise declare every validated recipient
predicate, including actual commander designation for optional commander targets.

Optional discard payments under an action-limited trigger retain the outer
optional-result owner and the independently closed mandatory payment. A
conjoined damage/life result can be split only when its first compiled result
is direct damage. Payments, conditions and reflexive instructions retain their
complete child result, so declining a payment or countering the sole target
cannot produce a life result outside that child.

Implementation-component resolution caches immutable export names by exact
decoded Python source in a bounded LRU. The capacity retains the registry's
working set across repeated validation. A source edit, malformed replacement,
unreadable file or deletion still changes the resolution result immediately;
file size and timestamps do not establish trust. Default registry loads retain
their existing capability and evidence validation scope. Within one
implementation validation, candidates with the same missing containing
directory share that absence check. The next validation checks current paths
and source bytes again.

Default registry construction creates a fresh registry and rereads the current
evidence bytes. A bounded cache reuses only a successful validation fingerprint
for identical evidence content, registry identity and validation policy. Missing,
unreadable, changed or malformed evidence still fails through the current
reader and full validator. Failed validation is never cached. Mutable registry
and game objects are not shared between constructions; the public evidence
loader continues to return a fresh expanded document and perform full validation.
Compound base-characteristic reads pass their already-read card definition to
the static-fragment, activation, Station and Prepare readers. The record is local
to that read and is not retained across operations. Each reader still applies
its current face, source and trust checks; standalone calls read the definition
through the ordinary card-record owner.
Within a pure characteristic read frame, the database can reuse a row from
its current connection. Each lookup still decodes an independent record.
Open transactions read directly from SQLite.
Trigger prevention discovery checks the typed event catalog before reading
battlefield sources. Additional occurrences still use the normal participation
query for every trigger that would be collected.

Typed trigger participation evaluates current characteristic inputs inside one
existing read frame per collection pass. Explicit event-time source snapshots
remain separate inputs. The frame ends before the caller resumes, so later
ability removal, control changes and source departures receive fresh reads.
The permanent and type-specific notifications for one committed entry can
reuse the same live reads. Each notification retains its own event facts and
trigger order. Trigger admission clears the read scope before later observers.
Departure snapshots share characteristic reads for both individual and
simultaneous moves. The read frame closes before zone replacement and
mutation. Player-speed discovery and Battle protector scans also share
characteristic reads during their own collection passes.
Trigger discovery checks each program's registered event subscriptions while
scanning past sources that cannot observe the event. It shares a read frame
for that scan and closes the frame before processing an observing source.
Oracle program candidates can also share this frame. Registry loads and edits
invalidate the candidates, and each lookup returns a fresh ordered list.
Deck preflight can match a unique printed loyalty ability to its strictly
bound source span across faces. Its transformation check recognizes
`transform` and `transformed` only in verified source spans.
Current static fragments use the registry's current programs. Historical
replay registries can also contribute their legacy handlers, with the
current program taking precedence for a shared key.

The intrinsic layer is derived from the card's costs, targets, effects, event
handlers, and runtime components. The format layer represents capabilities
always active for the selected rules profile. Match closure conservatively
unions all loaded programs and known format dependencies. Dynamic closure
binds capabilities introduced during play.

Intrinsic CardProgram classification also applies the canonical descriptor
runtime minima to abilities with a capability closure. A malformed descriptor
or an undeclared minimum makes that classification unresolved, even when all
Oracle spans compiled exactly. The corpus generator consumes this same trust
owner; compiler exactness, strict runtime admission, and native gameplay
evidence remain separate claims. Classification does not repair the missing
implementation or declaration and does not confer gameplay evidence.

Typed event-subscription sets require the multi-event capability at runtime,
including their represented spell-cast and entry producer requirements.
The binder derives these minima from the descriptor even when a coverage
marker or declared dependency was removed.
Counter placement events also require the normalized placement capability,
including singular placement and placement in a typed subscription set.
Current modal tap/block and spell-cast descriptors also retain their primitive
event requirements independently from coverage. Their mode schemas continue to
bind every child owner; removing an event label cannot hide a missing producer.
An ordered result inside a fixed payment is validated in its child scope
through the existing payment and component shapes. The single outer payment
instruction does not turn that result into a bare one-effect ordered program;
malformed wrappers and unowned children still fail closed.
Version-four reflexive payments also derive the represented payment and child
result dependencies from the typed wrapper during runtime binding.

The current fine-grained registry does not yet inventory the complete
traditional or Commander format layer. Consequently capability-only strict
match readiness reports
`format_profile:capability_inventory_incomplete:<profile>`. Reviewed
compatibility remains separately available. This fail-closed blocker is
intentional; an empty format declaration is not proof that CR or Commander
ambient rules are complete.

Deck-level strict closure also reports every missing CardProgram, legacy or
mixed trust basis, and unbound per-card runtime dependency. The bounded
Commander match-readiness reference set keeps those categories separate from
format inventory and from reviewed-compatible execution; removing one category
does not silently promote the match while another remains.

Unrelated blocked registry entries do not block a match. A blocked capability
does block when it enters the match or dynamic reachable set. Conservative
overblocking is allowed; underblocking is not.

An opposing noncreature cast can compare its committed stack mana value with
the source's effective power. Trigger discovery reads power once. The queued
trigger resolves after later changes to the source or the original spell.

## Runtime binding and replay

Strict binding compares every declared ability closure to the current registry
and evidence fingerprints, then adds capability dependencies declared by each
registered semantic handler and runtime component. Missing declarations,
handler schema/event drift, untrusted closure, or a fingerprint mismatch fail
closed. The global inventories are metadata aggregations; family registries
remain the execution owners.

To trace a clause that parses but cannot bind, open [the CardProgram trust
tests](../../tests/test_card_program_trust.py) and find
`test_intrinsic_classification_retains_descriptor_admission_blockers`. A
compiled temporary keyword removal keeps its exact Oracle IR while a
missing capability blocks strict admission. The
[runtime requirements owner](../../quorune/card_programs/runtime_requirements.py)
derives that capability independently of the declaration. For a stale
binding on a compiled program, see `test_runtime_binding_fails_closed_on_stale_closure`.

A component whose historical registration inventories several typed variants
requires the dependencies of its validated represented variant. The inventory
still retains every variant; an unknown payload or unregistered variant fails
closed. Composed effects validate their original child target scope and source
span before combining requirements. Quantity, condition and token producers
retain the dependencies of the complete represented model. A typed normal and
paid Overload pair can replace an unbound reviewed alternative only after both
variants bind strictly and their source hashes, costs, targets and effects agree.
An empty scoped scalar target resolves to no object only when the canonical
stack target schema declares that exact group optional with a maximum of one.
Missing target authority, mandatory roles, larger sets and substituted targets
retain their rejection; an omitted optional attachment cannot block another
independently legal instruction.

Paid activation creature amounts use scalar version thirteen and an explicit
versioned activation fact. The existing selected-cost owner captures the actual
creature's signed battlefield characteristics before its sacrifice, together
with the paid incarnation, source and semantic key. Resolution validates that
fact against the committed cost; an ability copy retains it without another
payment. The previous spell-cost scalar version keeps its spell-only scope.
Unknown results, multi-creature prices and absent historical facts fail closed.
Represented nonmana results may use that same fact in draw, mill, damage,
token quantity or characteristics, source modifiers, counters and ordered
fixed clauses. Projection validates every complete fixed result through its
existing primitive owner and preserves the original target schema. A paid
quantity does not confer target-selection, mana-ability or unknown-result
authority. Source results remain bound to the activation's original incarnation.

An activation-catalogue carrier with no resolution effects is structural
discovery metadata, not a hidden legacy rules program. Preflight may recognize a printed Equip through its source-matching trusted keyword owner on the exact parsed ability line. The fixed price, target restriction and sorcery timing must agree; provisional discovery catalogs do not establish coverage. Source drift and missing keyword capability retain the residual. Preflight also uses the canonical activation-cost specializer for its normalized printed abilities. Complete keyword-only static lines are covered only by their trusted printed keyword owner; unrelated static siblings and unknown cost symbols keep their residuals. Binding validates its
registered closed descriptor and schema/event identity without inventing a
behavioral capability closure. Any attached resolution effect still requires
its actual registered capabilities; a catalogue identity cannot excuse it.
Announced activation X additionally requires the existing complete-card
admission certificate at discovery. The compiler carries that certificate
through catalog attachment; missing certificates, unknown bodies and partial
siblings do not expose a paid X activation. Executable X catalogs separately
declare their ordinary activation-X capability dependency.

New Game Record v3 manifests pin capability registry/evidence, semantic-handler,
runtime-component, CardProgram, and CardProgram-trust fingerprints. A command
that resolves a semantic program also records a compact binding fingerprint and
the handler/component IDs used. Exact replay recomputes and compares them.
Historic v3 records without these additive fields retain their prior semantic
fingerprint verification.

Primary tests are `test_card_program_trust.py`, `test_preflight_v080.py`,
`test_game_record_v3.py`, and `test_semantic_searches.py`. Capability evidence
and mutation declarations are checked independently; see the
[capability guide](../extension/mechanic-capability.md),
[runtime-component architecture](runtime-components.md), and
[mutation testing guide](../testing/mutation.md).

Trust computation is deterministic metadata work. It is performed at compile,
preflight, load, and replay boundaries rather than inside characteristic hot
paths.

Terminal spell-self exile retains separate body and destination authority.
The stored marker, source context, template wrapper and exile destination must
agree, and the runtime binder independently requires the resolving-spell exit
capability. Removing its declaration or changing those fields rejects strict
admission. Existing price owners validate any surrounding additional cost
before the independently closed body is promoted.

The dynamic requirement reader validates typed `cast_x_effect_amount` values
across effects, handlers, target and cost data. Each requires
`quantity_expression.declared_effect_amount` independently of its surrounding
operation. Removing that annotation or supplying a malformed amount cannot
retain strict runtime trust. The expression still reads the canonical stack
declaration; it introduces no new expression registry or gameplay state.

Canonical public characteristic-set descriptors also require their resolution,
recipient-query, ordinary-keyword and typed quantity owners independently of
the program's annotations. The runtime binder decodes each stat amount and
validates the projected fixed set. Removing an owner, adding an unknown field,
or supplying an invalid quantity rejects strict admission before mutation.

The persisted `closed-effect-program` kind also requires its ordered-program
capability independently of the component owners and retains its bounded
effect count. Removing that capability or leaving a malformed single-effect
ordered program cannot retain strict runtime admission.
Typed public-query and scalar result values require their own quantity owner
throughout effects, handlers, target and cost data. Explicit instruction
bindings additionally require declared-amount authority. These requirements
come from decoding the stored value, including its schema and binding identity,
and do not depend on its surrounding operation or declared capability list.
Characteristic producer discovery distinguishes versioned public-state
conditions from activation conditions that share a `kind` value. A city-blessing
activation requires its activation owner independently; its distinct condition
schema does not acquire a characteristic-only dependency.
Validated public-quantity mana descriptors delegate their nested producer to
the mana-production owner. Their codec forbids result declaration bindings and
scalar arithmetic; a similar-looking result value cannot use that delegation.

Rule assurance schema selectors distinguish JSON booleans from numeric
version markers. An evidence index or declaration source cannot select
version one with `true`, including when the rest of its fingerprinted
contents are valid. Existing numeric version-one encodings retain their
reader behavior; generators emit the canonical integer marker.

Session creation, one synchronous save including derived review publication,
and one synchronous Game Record replay share one validated read-only capability
registry/evidence snapshot across their nested trust checks. This is an
invocation boundary: the next call re-reads and validates
registry, evidence, and implementation inputs, including edits with unchanged
file metadata. Nested component batches reuse the current snapshot; normal
return and exceptions clear it. No process-wide metadata cache grants trust,
and a session load that needs no capability validation remains lazy.
