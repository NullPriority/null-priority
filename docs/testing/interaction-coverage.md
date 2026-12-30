---
title: "Interaction coverage"
status: "current"
authoritative_source: "platform/reusable-piece-interaction-evidence.json, capability evidence, mechanic contracts, conformance records, semantic programs, and tests"
verified: "2026-08-10"
audience: "rules and test contributors"
maintenance: "hand-maintained"
---

# Interaction coverage

Rule-by-rule and card-by-card tests are necessary but cannot establish the
composition of effects. Interaction assurance tracks reusable capabilities,
applicable pairs, high-risk three-way combinations, official rulings, and
discrepancies found by differential or mutation testing.

For each rules slice, record:

- the `interaction` evidence class, exact test ID, and exact piece pair or
  higher-order tuple in `platform/reusable-piece-interaction-evidence.json`;
- participating capability or temporary mechanic-contract IDs;
- legal and illegal orderings, targets, costs, and visibility contexts;
- replacement/prevention competition and trigger/APNAP ordering;
- zone changes, last-known information, copy/control changes, and state-based
  action boundaries that can alter the result;
- whether the case has direct, property, mutation, replay, and privacy evidence;
- unresolved semantic/compiler dependencies.

Coverage must be derived into machine-readable reports. A green unit test for
one card does not promote its untested interactions. Two pieces citing the same
general contract test are not covered unless an explicit declaration says that
test asserts their interaction. Higher-order declarations project only the
pairs they actually name. An exact compiler node does not promote an untrusted
runtime dependency. The versioned capability registry is the authoritative
fine-grained trust graph for migrated slices; current mechanic contracts and
conformance cases remain migration inputs where fine-grained capability
mappings do not yet exist.

Zero uncovered high-risk debt is always relative to the currently modeled,
applicable interaction set. Reports distinguish successful supported
composition, demonstrated fail-closed rejection of an explicitly unsupported
composition, and unknown or unmodeled composition. A rejection witness must not
be reported as successful playability of the pair.
Runtime-admission witnesses exercise the actual trust boundary, including a
pause before unsupported resolution. Preserve the source's normal zone, legal
timing, and sufficient payment so the witness isolates the unrepresented operation.
A nearby accepted control demonstrates that the supported owner remains usable.
Bounded material-sibling admission cohorts retain pinned original records and
their rulings. Each declared residual pair must be observed in a normally
constructed program that rejects both strict and compatible admission without
a construction failure. A separate closed original control must retain normal
admission for each represented capability. These checks establish admission
behavior. Pairs of executable capabilities still require composition evidence.

When an original gains complete admission, its positive test checks the
represented capabilities and both runtime admission modes. Constructed
siblings retain the unresolved choices independently. These include devour
beside variable-cost damage allocation, a regeneration prohibition restricted
by greatest power, and upkeep charge counters used to size a prevention or
destruction effect.

Devour entry has an original-card target-revalidation witness: its entry
counters and sacrifices persist when the triggered ability's sole target
leaves, while CR 608.2b stops both the targeted loss and the independent life
gain. The legal-target control still uses the entry counters. Current Equipment
recipient reads also compose with a later temporary grant that includes a new
attacking token, and an original Miracle reveal proceeds through the draw and
cast choices to targeted damage. These declarations name their native witnesses.
An original Miracle permanent-target witness also excludes land targets and
distinguishes legal owner-library movement from a target bounced in response:
the new hand incarnation stays in hand when every target becomes illegal.
Original multi-ability carriers also retain branch-isolation witnesses. A
one-per-opponent targeted spell draws nothing; its separate untargeted Cycling
branch destroys all applicable artifacts before its private draw. Ordinary
target cardinality does not constrain that trigger or become a draw target.
Modal reanimation separately revalidates its sole-target entry-counter mode
and its fixed target-set mode after an actual graveyard-exile response. The
first mode applies no entry counters when its target is illegal; the second
returns only surviving legal targets without borrowing the other mode's policy.
A returned original graveyard spell also proceeds through normal casting and
player or creature targeting, including a bounced-target response. Its consumed
upkeep continuation cannot return it again after the spell reaches the graveyard.
Original per-opponent destruction also composes with a legally cast Disturb
Aura's own exile replacement while the other selected permanents reach their
graveyards. A separately labeled constructed carrier exercises per-opponent
destruction and a cycle-triggered mill through normal complete admission. The
trigger mills every opponent before the private Cycling draw; it does not borrow
the spell's target cardinality. These controls do not admit an unresolved
original carrier or change the compound-result admission boundary.

Every semantic scope expansion reviews newly reachable ambient interactions,
even when no capability ID changes. An unchanged denominator is acceptable only
with a reason grounded in existing evidence. Select stateful and higher-order
cases by reachable behavior, failure history, shared authority, and risk rather
than attempting every pair or three-way combination. Relevant official rulings
inform the expected result; their presence alone is not conformance evidence.

The matrix includes both printed-card co-occurrence and cross-card composition.
`platform/reusable-piece-policy.json` declares bounded ambient high-risk piece
pairs whose interaction is reachable even when no single card prints both
pieces. An explicit evidence declaration also makes its exact pair visible.
Each generated row records whether it came from corpus co-occurrence, an
ambient high-risk declaration, explicit interaction evidence, or a combination.
Adding an ambient pair without evidence therefore creates an uncovered
high-risk row; evidence can cover it only by naming a registered test and the
exact participating pieces.

The current keyword-counter assurance grid treats the boundary between
canonical counter placement, layer-6 characteristic projection, and each
independent executable consumer as ambient high risk. It covers replacement
ordering, Flying, Vigilance, Double strike, Lifelink, Deathtouch, Trample,
Menace, Indestructible, and ordinary permanent Hexproof only through their
named capability pairs. Other entries in the CR 122.1b vocabulary remain
unknown until an exact consumer interaction is declared and certified.

Fixed public characteristic settings have explicit composition witnesses with
both Aura targeting and Equip recipient changes. Whole-hand discard has a
player-target revalidation witness in which the target concedes before the
spell resolves, preserving every surviving hand and exact replay. Original
carriers combining quantity counters, public-quantity mana or whole-hand
discard with unresolved prevention, replacement, Saga or choice siblings have
separate whole-CardProgram admission witnesses. Those declarations establish
fail-closed rejection; they do not claim the unresolved siblings are playable.

Composite, type-replacing, keyword-event and recipient-relative Aura and Equip
grants name their actual cast, attachment, receiver and removal witnesses.
Player-attached characteristic scopes retain separate evidence. A charge-paid
temporary block restriction also checks the locked receiver after the equipped
creature departs. Modal whole-hand discard composes with a nonbasic-permanent
target only while that target remains legal; losing every target prevents the
untargeted discard mode as well. Public-set movement has a cross-card target
response witness, while incomplete face, replacement and copy siblings retain
their whole-program admission rejection.

Typed Aura restrictions and defender-permission grants have an original-card
cast, illegal-target, actual-removal and replay witness. Player Shroud also
composes with source-maintenance payment and canonical sacrifice redirection:
declining the private payment removes the protection source and restores legal
targeting. Fixed resolution mana beside unrepresented replacement siblings
uses original complete-card admission witnesses; those combinations remain
rejected even when the mana prefix is exact.

Conditional land entry also composes with targeted owner-library results through
original-card land plays. The entry threshold determines whether an untapped-entry
trigger exists; the chosen graveyard incarnation is then revalidated independently
after a response moves it. Residual regeneration, targeting, and multiple-damage
siblings retain separate whole-program admission rejection witnesses.

Source-departure exile has actual Aura attachment and state-based departure
witnesses, a target-incarnation revalidation witness, and a constructed Equip
witness that distinguishes reattachment from source departure. Restricted Equip
also has a constructed live turn-condition witness. Original Equipment carriers
with unresolved copy or attack-alone siblings remain rejected at whole-program
admission. Random discard revalidates a departed player before sampling any
surviving hand. Controller sacrifice can select a Hexproof permanent because
that choice does not target it.

## Browser interaction evidence

Maintain [the UI registry](../../platform/ui-interactions.json) alongside the
[registry schema](../../schemas/ui-interactions.schema.json). Run these commands
from the repository root with the worktree environment.

```powershell
.\.venv\Scripts\python.exe scripts/ui_interactions.py --check
.\.venv\Scripts\python.exe scripts/ui_interactions.py
.\.venv\Scripts\python.exe scripts/ui_interactions.py --json
```

Use `--probe-contracts` to reproduce reviewed request failures against synthetic
snapshots. This runs preparation and serialization without commands or effects.
Discovery traces local helpers, probes the production form adapter with
representative schemas and context, and indexes reviewed native bindings.
Response key reads include internal continuation fields. Use the issued form
and the command witness to establish what crosses the wire.

The registry names three source review files. Use
[object families](../../platform/ui-object-families.json) for reference and ordering
producers, [automatic families](../../platform/ui-automatic-families.json) for paths
with no observed direct input and [scalar families](../../platform/ui-scalar-families.json)
for the remaining scalar, native, cast and map variants. A reviewed request
failure has its family in the main registry. The checker rejects duplicate
group ownership, unknown registrations and missing reviews.

The call audit reads the registered dispatcher and checks the bound signatures
without invoking a handler. A failure identifies an incompatible ordinary call.
A successful bind says nothing about legal play or support. The completion
audit independently checks whether the typed continuation is used as a mapping.
Review indirect reads, concessions, automatic continuations, helper branches
and legacy effects separately. The JSON includes source locations, call
shapes, route exceptions and a legend. These checks do not grant capabilities.

The check validates references and prints the discovery totals. The default
report orders families by priority and lists unmapped signatures. JSON adds
registered handler owners, versions, continuation and privacy metadata,
declared tests and capability dependencies. Missing handler metadata and
dependencies absent from the capability shards require review. The isolated
vote registry is listed separately from default dispatch.

A family row describes a bounded slice. The listed decisions and controls are
indexes, not a claim that every combination is reachable. Candidate controls
remain separate. Discovery covers literal completion branches, form control
literals, the registered semantic choices and the outcome schema. Dynamic
producers and card-specific semantics need individual review. An indexed
operation can still have unclassified variants.

The persistent-state index joins public and principal-scoped projection fields
to reviewed browser readers. It reports literal key access, unresolved dynamic
updates and absent direct readers. A read can serve logic alone. Inspect the
rendered surface separately before recording display or recovery evidence.
A reviewed alternative records a separate lifecycle field, a sanitized label,
a deliberate redaction or a transport owner. It leaves the direct-reader
status unchanged. Check `needs_reader_review` for fields with neither path.

The classification separates source candidates, observed automatic paths,
request failures and unidentified producers. The unmapped list tracks curated
family links independently. A source candidate can still be unreachable.
`browser_server_verified` records headless UI actions through the normal game
transport after test-only setup. `browser_verified` can use synthetic views.

Add exact test names with their exercised scope. Keep declared tests separate
from observed headless browser and server acceptance witnesses. Review evidence
again when owners change. The source review identifies the checkout before
local edits. Scenario boundaries are proposed adversarial checks, including
design-only mechanics. Neither a fixture nor a handler certifies a playable card.

### Reusable animation and decision reviews

Open the prepared `animations.html` to play one movement on the game table.
Choose **Highlights** for common paths or **Cards**, **Entries**, **Effects** or **Players**
to filter the full catalog. Selecting a row replays it. Use **Play** or Space
to replay it again, or enable **Loop**. Choose a table to hear that map’s score.
Click inside the viewer to enable game audio. The mixer affects this preview
only. Keep hardware acceleration on for 3D and turn off reduced motion when
reviewing the full movement. The viewer uses consecutive fixture projections
and the client’s normal motion planners. It does not issue gameplay commands.

In **Entries**, compare the same legend with and without its commander
treatment. **Mana value** keeps the colorless look constant while the
impact builds up to its cap at ten mana. A commander has its own weight
and crown. **Entry styles** plays the available deck presets on the same
print without changing your saved look. **Card colors** follows the
permanent's visible colors. Filter by **Two colors**, **Three colors**,
**Four colors** or **Five colors** to compare how the impact spreads and
settles. The viewer uses a real printed face in each example. **Other
arrivals** includes four creatures returning together. Try it at a short
window height to check the creature row, the transfer from the graveyard
and access to other permanents.

Use `preview-3d.html` for the decision controls. Copy a link to keep the
selected case, phase, viewport and board density. **Issue notes** records
feedback locally by interaction and category. Export a category or the
whole review for a teammate. Folder sync is optional and needs an explicit
folder selection on browsers that support it.

For a new source revision, run the following once at the repository root
using a local CPython 3.12 environment with the matching native extension
and installed web dependencies. Use an absolute path to a new, untracked
output directory for `$preview`. Set `$db` to a full pinned SQLite catalog,
`$precons` to the local MTGJSON precon directory, and `MTG_CARD_DB` to the
compact test database. The image adapter caches the approved visible scans.
Only public deck lists and isolated synthetic test games are used.

~~~powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
New-Item -ItemType Directory -Path $preview
& $py -B scripts/ui_interactions.py --json > "$preview/report.json"
& $py -B web/tests/support/export_interaction_audit.py
& $py -B web/tests/support/interaction_art.py --db $db --output $preview
& $py -B web/tests/support/interaction_table.py --db $db --precons $precons --cache local/interaction-audit/images --output $preview
node web/scripts/build-interaction-audit.mjs "$preview/preview-3d.html" "$preview/report.json" --with-art
node web/scripts/build-interaction-audit.mjs "$preview/animations.html" "$preview/report.json" --with-art --animations
~~~

Keep the generated files in their original directory alongside `card-art`
and `sound`. The viewer loads the selected soundtrack on demand. Browsing
or replaying a case needs no rebuild, server or internet connection.
Keep the generated assets out of Git and release packages.

### Checking changes from the integration branch

Compare the currently registered handler names with each maintained family
group after pulling. Preserve automatic paths and incompatible signatures
as separate findings. A missing group requires source review. For a newly
issued branch, use the same test scene to verify the response shape, public
and private views, and post-reload state before marking a witness verified.

### Adversarial scenarios

`scripts/ui_scenario_status.py` relates the reviewed scenario slices to
named tests and to optional browser run metadata. Inspect `scenario_status`
in the JSON report. A test whose parameterized cases share a source line
can show the decision family observed at that site, but the line alone
cannot identify the case. Keep design-only operations separate from
runnable cases. Re-evaluate compiler and service boundaries before
crediting a vote or secret choice with a completed result.

### Decision routes and accepted actions

Run `python scripts/ui_interactions.py --check` from the repository root.
The route inventory pairs issuer locations with the main completion router,
engine overrides and supplement dispatch. Inspect unresolved expressions
and unlinked kinds before classifying a new interaction. Site discovery
uses Python syntax and cannot establish that a published profile issues it.

For a deeper local review pass `--db` and repeat `--card` with exact names.
Inspect direct, modal and nested operations separately from handler capability
closure and whole-program trust. An explicit compiler failure remains a gap.
Use `--browser-report` once per disjoint Playwright JSON run. Only first-pass
successes from tagged live interaction tests with an accepted, matching
issued action qualify. An operation in decision context may be an alias.
A blank operation never identifies an automatic effect. Read control counts
as offered top-level fields, including optional fields left unanswered.
The v2 annotations also record the control types with submitted fields, including defaults and fields from active cost variants. The scoped Pass turn witness uses the same annotation format.
The report omits command IDs, answers, credentials, logs and attachments.
Keep raw test outputs private and discard them after review.
